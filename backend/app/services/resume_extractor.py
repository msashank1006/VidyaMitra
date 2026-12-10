from io import BytesIO
from pathlib import Path
import re
import secrets
from typing import List, Optional, Set, Tuple
import zipfile

from docx import Document
from pypdf import PdfReader
from pypdf.errors import PdfReadError

ALLOWED_EXTENSIONS = {"pdf", "docx"}
ALLOWED_DOCUMENT_EXTENSIONS = {"pdf", "docx", "txt"}
MAX_PDF_PAGES = 30
MAX_DOCX_UNCOMPRESSED_BYTES = 25 * 1024 * 1024  # 25 MB zip-bomb guard
MAX_DOCX_ARCHIVE_ENTRIES = 500


class ResumeExtractionError(ValueError):
    """Raised when an uploaded resume is invalid, encrypted, corrupted, or empty."""


def clean_extracted_text(raw_text: str) -> str:
    """Normalize whitespace and control characters in extracted resume text."""
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def validate_and_extract_document_with_pages(
    filename: str,
    content_bytes: bytes,
    max_size_bytes: int,
    allowed_extensions: Optional[Set[str]] = None,
) -> Tuple[str, str, str, List[Tuple[Optional[int], str]]]:
    """Validate PDF, DOCX, or TXT upload and extract clean text plus genuine page spans."""
    exts = allowed_extensions or ALLOWED_DOCUMENT_EXTENSIONS
    safe_name = Path(filename or "document").name.strip() or "document"
    ext = Path(safe_name).suffix.lower().lstrip(".")
    if ext not in exts:
        allowed_label = ", ".join(sorted(e.upper() for e in exts))
        raise ResumeExtractionError(f"Only {allowed_label} files are supported.")

    size = len(content_bytes)
    if size == 0:
        raise ResumeExtractionError("The uploaded file is empty.")
    if size > max_size_bytes:
        max_mb = max(1, max_size_bytes // (1024 * 1024))
        raise ResumeExtractionError(f"File size exceeds the {max_mb} MB limit.")

    if ext == "pdf":
        pages = _extract_pdf_pages(content_bytes)
        cleaned = clean_extracted_text("\n\n".join(text for _, text in pages))
        if not cleaned:
            raise ResumeExtractionError(
                "No extractable text found. Scanned or image-only PDFs are not supported without OCR."
            )
        return ext, safe_name, cleaned, pages

    if ext == "docx":
        raw_text = _extract_docx_text(content_bytes)
        cleaned = clean_extracted_text(raw_text)
        if not cleaned:
            raise ResumeExtractionError("The uploaded DOCX document contains no readable text.")
        return ext, safe_name, cleaned, [(None, cleaned)]

    raw_text = _extract_txt_text(content_bytes)
    cleaned = clean_extracted_text(raw_text)
    if not cleaned:
        raise ResumeExtractionError("The uploaded TXT document contains no readable text.")
    return ext, safe_name, cleaned, [(None, cleaned)]


def validate_and_extract_resume(
    filename: str,
    content_bytes: bytes,
    max_size_bytes: int,
) -> Tuple[str, str, str]:
    """Validate PDF or DOCX file extension, size, magic bytes, and extract clean text."""
    ext, safe_name, cleaned, _ = validate_and_extract_document_with_pages(
        filename=filename,
        content_bytes=content_bytes,
        max_size_bytes=max_size_bytes,
        allowed_extensions=ALLOWED_EXTENSIONS,
    )
    return ext, safe_name, cleaned


def _extract_txt_text(content_bytes: bytes) -> str:
    if b"\x00" in content_bytes:
        raise ResumeExtractionError("Invalid TXT file (binary content detected).")
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return content_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ResumeExtractionError("The TXT file encoding is unsupported or corrupted.")


def _extract_pdf_pages(content_bytes: bytes) -> List[Tuple[Optional[int], str]]:
    if not content_bytes.lstrip().startswith(b"%PDF-"):
        raise ResumeExtractionError("Invalid PDF file signature.")

    try:
        reader = PdfReader(BytesIO(content_bytes))
    except (PdfReadError, Exception) as exc:
        raise ResumeExtractionError("The PDF file appears corrupted or unreadable.") from exc

    if reader.is_encrypted:
        raise ResumeExtractionError("Encrypted or password-protected PDFs are not supported.")

    if len(reader.pages) > MAX_PDF_PAGES:
        raise ResumeExtractionError(f"PDF exceeds maximum {MAX_PDF_PAGES} pages.")

    pages: List[Tuple[Optional[int], str]] = []
    for page_idx, page in enumerate(reader.pages, start=1):
        try:
            text = clean_extracted_text(page.extract_text() or "")
        except Exception:
            text = ""
        if text:
            pages.append((page_idx, text))
    return pages


def _extract_docx_text(content_bytes: bytes) -> str:
    if not content_bytes.startswith(b"PK\x03\x04"):
        raise ResumeExtractionError("Invalid DOCX file signature.")

    try:
        with zipfile.ZipFile(BytesIO(content_bytes)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_DOCX_ARCHIVE_ENTRIES:
                raise ResumeExtractionError("DOCX archive exceeds safe entry limits.")
            total_uncompressed = sum(info.file_size for info in infos)
            if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise ResumeExtractionError("DOCX archive exceeds safe uncompressed size limits.")
            if "word/document.xml" not in zf.namelist():
                raise ResumeExtractionError("Invalid DOCX structure (missing document body).")
    except zipfile.BadZipFile as exc:
        raise ResumeExtractionError("The DOCX file appears corrupted or unreadable.") from exc

    try:
        doc = Document(BytesIO(content_bytes))
    except Exception as exc:
        raise ResumeExtractionError("Unable to parse DOCX document.") from exc

    parts = [p.text for p in doc.paragraphs if p.text and p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            row_cells = [cell.text.strip() for cell in row.cells if cell.text and cell.text.strip()]
            if row_cells:
                parts.append(" | ".join(row_cells))
    return "\n".join(parts)


def store_private_resume_file(upload_dir: Path, file_type: str, content_bytes: bytes) -> str:
    """Persist uploaded bytes under an opaque random filename inside upload_dir."""
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{secrets.token_hex(16)}.{file_type}"
    target = (upload_dir / stored_name).resolve()
    if target.parent != upload_dir.resolve():
        raise ResumeExtractionError("Invalid storage path.")
    target.write_bytes(content_bytes)
    return stored_name


def delete_private_resume_file(upload_dir: Path, stored_filename: str) -> None:
    """Safely remove a stored resume file if it exists inside upload_dir."""
    if not stored_filename or "/" in stored_filename or "\\" in stored_filename:
        return
    target = (upload_dir / stored_filename).resolve()
    if target.parent == upload_dir.resolve() and target.exists():
        target.unlink()

import hashlib
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from langchain_text_splitters import RecursiveCharacterTextSplitter

DEFAULT_DOC_CHUNK_SIZE_CHARS = 650
DEFAULT_DOC_CHUNK_OVERLAP_CHARS = 100

_CANONICAL_SECTION_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^(?:professional\s+summary|career\s+summary|executive\s+summary|summary|career\s+objective|objective|profile\s+summary)$", re.I), "Professional Summary"),
    (re.compile(r"^(?:technical\s+skills|core\s+competencies|skills\s+and\s+tools|skills|technologies|tech\s+stack)$", re.I), "Technical Skills"),
    (re.compile(r"^(?:work\s+experience|professional\s+experience|experience|employment\s+history|internships?)$", re.I), "Experience"),
    (re.compile(r"^(?:academic\s+projects|personal\s+projects|key\s+projects|projects)$", re.I), "Projects"),
    (re.compile(r"^(?:education|academic\s+background|qualifications|academic\s+details)$", re.I), "Education"),
    (re.compile(r"^(?:certifications?|licenses?\s*(?:&|and)\s*certifications?)$", re.I), "Certifications"),
    (re.compile(r"^(?:achievements?|awards?|honors?\s*(?:&|and)\s*awards?|accomplishments?)$", re.I), "Achievements"),
    (re.compile(r"^(?:relevant\s+coursework|coursework|courses?)$", re.I), "Relevant Coursework"),
    (re.compile(r"^(?:responsibilities|role\s+responsibilities|key\s+responsibilities)$", re.I), "Responsibilities"),
    (re.compile(r"^(?:requirements|required\s+qualifications|preferred\s+qualifications|qualifications|skills\s+required)$", re.I), "Requirements"),
)


def compute_content_hash(text: str) -> str:
    """Return stable SHA-256 hex digest of normalized document text for deduplication."""
    normalized = re.sub(r"\s+", " ", (text or "").strip())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def detect_section_heading(line: str) -> Optional[str]:
    """Detect canonical resume/document section headings strictly from standalone heading lines."""
    raw = (line or "").strip()
    if not raw or len(raw) > 55:
        return None
    cleaned = re.sub(r"^[\-\*•#\d.\)\s]+", "", raw)
    cleaned = re.sub(r"[:\-–—]+$", "", cleaned).strip()
    if not cleaned or len(cleaned.split()) > 6:
        return None
    for pattern, canonical in _CANONICAL_SECTION_PATTERNS:
        if pattern.match(cleaned):
            return canonical
    return None


def _split_page_into_sections(page_text: str, initial_section: str = "") -> Tuple[List[Tuple[str, str]], str]:
    """Segment a single page/document string into (section_name, block_text) tuples."""
    blocks: List[Tuple[str, str]] = []
    current_section = initial_section
    buffer: List[str] = []

    for line in (page_text or "").splitlines():
        detected = detect_section_heading(line)
        if detected is not None:
            joined = "\n".join(buffer).strip()
            if joined:
                blocks.append((current_section, joined))
            current_section = detected
            buffer = [line.strip()]
        else:
            buffer.append(line)

    tail = "\n".join(buffer).strip()
    if tail:
        blocks.append((current_section, tail))
    return blocks, current_section


def build_section_aware_chunks(
    *,
    document_id: int,
    doc_version: int,
    page_spans: Sequence[Tuple[Optional[int], str]],
    chunk_size: int = DEFAULT_DOC_CHUNK_SIZE_CHARS,
    chunk_overlap: int = DEFAULT_DOC_CHUNK_OVERLAP_CHARS,
) -> List[Dict[str, Any]]:
    """Split extracted page spans into section-aware overlapping chunks with grounded metadata."""
    safe_size = max(200, min(int(chunk_size), 2000))
    safe_overlap = max(0, min(int(chunk_overlap), safe_size // 2))
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=safe_size,
        chunk_overlap=safe_overlap,
        separators=["\n\n", "\n", ". ", "; ", " ", ""],
    )

    chunks_out: List[Dict[str, Any]] = []
    carry_section = ""
    chunk_index = 0

    for page_num, page_text in page_spans:
        clean_page = (page_text or "").strip()
        if not clean_page:
            continue
        sections, carry_section = _split_page_into_sections(clean_page, initial_section=carry_section)
        for sec_name, sec_text in sections:
            split_texts = [t.strip() for t in splitter.split_text(sec_text) if t and t.strip()]
            for piece in split_texts:
                short_digest = hashlib.sha256(piece.encode("utf-8")).hexdigest()[:10]
                chunk_uid = f"doc_{document_id}_v{doc_version}_c{chunk_index}_{short_digest}"
                chunks_out.append(
                    {
                        "chunk_uid": chunk_uid,
                        "chunk_index": chunk_index,
                        "section_name": sec_name,
                        "page_number": int(page_num) if page_num is not None else None,
                        "content": piece,
                        "doc_version": int(doc_version),
                    }
                )
                chunk_index += 1

    return chunks_out

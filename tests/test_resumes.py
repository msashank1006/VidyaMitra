from io import BytesIO
import re
import sys
from pathlib import Path
from docx import Document
from pypdf import PdfWriter
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402
from app.services.resume_extractor import ResumeExtractionError, validate_and_extract_resume  # noqa: E402
from app.services.sms_service import FakeSMSProvider, set_sms_provider_override  # noqa: E402


def _extract_otp(message: str) -> str:
    return re.search(r"\b(\d{6})\b", message).group(1)


def _make_docx_bytes(text: str) -> bytes:
    buf = BytesIO()
    doc = Document()
    if text:
        doc.add_paragraph(text)
    doc.save(buf)
    return buf.getvalue()


def _make_minimal_pdf_bytes(text: str) -> bytes:
    # Minimal valid PDF 1.4 with a single page containing Tj text operator
    safe = text.replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for o in objs:
        offsets.append(out.tell())
        out.write(o)
    xref_pos = out.tell()
    out.write(f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.write(f"trailer << /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))
    return out.getvalue()


@pytest.fixture(autouse=True)
def isolated_resume_env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test_resumes.db"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("JWT_SECRET_KEY", "test_jwt_secret_key_that_is_over_32_characters_long")
    monkeypatch.setenv("OTP_HMAC_SECRET", "test_otp_hmac_secret_that_is_over_32_characters_long")
    monkeypatch.setenv("CSRF_SECRET", "test_csrf_secret_that_is_over_32_characters_long")
    get_settings.cache_clear()

    fake_sms = FakeSMSProvider()
    set_sms_provider_override(fake_sms)
    yield fake_sms
    set_sms_provider_override(None)
    get_settings.cache_clear()


def _login_user(client: TestClient, fake_sms: FakeSMSProvider, email: str, mobile: str):
    reg = client.post("/api/auth/register", json={
        "full_name": "Resume Tester", "email": email, "mobile_number": mobile, "password": "StrongPassword!2026"
    })
    otp = _extract_otp(fake_sms.sent_messages[-1]["message"])
    client.post("/api/auth/verify-otp", json={"challenge_id": reg.json()["challenge_id"], "otp": otp, "purpose": "registration"})
    client.post("/api/auth/login", json={"email": email, "password": "StrongPassword!2026"})
    return client.cookies.get("vidyamitra_csrf")


def test_resume_validation_rejects_bad_types_empty_oversize_and_encrypted():
    with pytest.raises(ResumeExtractionError):
        validate_and_extract_resume("malware.exe", b"MZ...", 5 * 1024 * 1024)
    with pytest.raises(ResumeExtractionError):
        validate_and_extract_resume("empty.pdf", b"", 5 * 1024 * 1024)
    with pytest.raises(ResumeExtractionError):
        validate_and_extract_resume("big.pdf", b"%PDF-" + b"a" * (5 * 1024 * 1024), 5 * 1024 * 1024)
    with pytest.raises(ResumeExtractionError):
        validate_and_extract_resume("corrupt.pdf", b"%PDF-corrupted", 5 * 1024 * 1024)

    # Encrypted PDF rejected
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("secret")
    enc_buf = BytesIO()
    writer.write(enc_buf)
    with pytest.raises(ResumeExtractionError):
        validate_and_extract_resume("locked.pdf", enc_buf.getvalue(), 5 * 1024 * 1024)


def test_resume_upload_pdf_docx_ownership_and_delete(isolated_resume_env):
    fake_sms = isolated_resume_env
    pdf_bytes = _make_minimal_pdf_bytes("Asha Rao Python FastAPI Developer")
    docx_bytes = _make_docx_bytes("Projects: VidyaMitra AI Career Agent")

    with TestClient(app) as client_a:
        csrf_a = _login_user(client_a, fake_sms, "res_a@example.com", "+919876543401")

        # CSRF required
        no_csrf = client_a.post("/api/resumes/upload", files={"file": ("cv.pdf", pdf_bytes, "application/pdf")})
        assert no_csrf.status_code == 403

        # PDF upload
        up_pdf = client_a.post(
            "/api/resumes/upload",
            headers={"X-CSRF-Token": csrf_a},
            files={"file": ("../../cv.pdf", pdf_bytes, "application/pdf")},
        )
        assert up_pdf.status_code == 201
        pdf_id = up_pdf.json()["id"]
        assert up_pdf.json()["original_filename"] == "cv.pdf"
        assert "Python FastAPI" in up_pdf.json()["extracted_text"]

        # DOCX upload
        up_docx = client_a.post(
            "/api/resumes/upload",
            headers={"X-CSRF-Token": csrf_a},
            files={"file": ("resume.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert up_docx.status_code == 201
        assert "VidyaMitra" in up_docx.json()["extracted_text"]

        assert len(client_a.get("/api/resumes").json()) == 2

    # User B cannot read or delete User A's resume
    with TestClient(app) as client_b:
        csrf_b = _login_user(client_b, fake_sms, "res_b@example.com", "+919876543402")
        assert client_b.get(f"/api/resumes/{pdf_id}").status_code == 404
        assert client_b.delete(f"/api/resumes/{pdf_id}", headers={"X-CSRF-Token": csrf_b}).status_code == 404

    with TestClient(app) as client_a:
        client_a.post("/api/auth/login", json={"email": "res_a@example.com", "password": "StrongPassword!2026"})
        csrf_a = client_a.cookies.get("vidyamitra_csrf")
        assert client_a.delete(f"/api/resumes/{pdf_id}", headers={"X-CSRF-Token": csrf_a}).status_code == 200
        assert client_a.get(f"/api/resumes/{pdf_id}").status_code == 404

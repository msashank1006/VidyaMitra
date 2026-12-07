from io import BytesIO
from pathlib import Path
import re
import sys
from fastapi.testclient import TestClient
from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.database.migrations import initialize_database  # noqa: E402
from app.main import app  # noqa: E402
from app.services.sms_service import FakeSMSProvider, set_sms_provider_override  # noqa: E402


def _make_png_bytes(width=120, height=120, color=(139, 92, 246)) -> bytes:
    buf = BytesIO()
    img = Image.new("RGB", (width, height), color)
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_jpeg_with_exif() -> bytes:
    buf = BytesIO()
    img = Image.new("RGB", (140, 100), (34, 211, 238))
    exif = Image.Exif()
    exif[271] = "TestCameraMaker"
    img.save(buf, format="JPEG", exif=exif)
    return buf.getvalue()


def _register_and_login(client: TestClient, sms: FakeSMSProvider, email: str, mobile: str):
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    reg = client.post(
        "/api/auth/register",
        json={"full_name": "Avatar Student", "email": email, "mobile_number": mobile, "password": "StrongPassword!2026"},
        headers={"X-CSRF-Token": csrf},
    )
    assert reg.status_code == 201
    otp = re.search(r"\b(\d{6})\b", sms.sent_messages[-1]["message"]).group(1)
    assert client.post(
        "/api/auth/verify-otp",
        json={"challenge_id": reg.json()["challenge_id"], "otp": otp, "purpose": "registration"},
        headers={"X-CSRF-Token": csrf},
    ).status_code == 200
    assert client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPassword!2026"},
        headers={"X-CSRF-Token": csrf},
    ).status_code == 200
    return client.get("/api/auth/csrf").json()["csrf_token"]


def test_profile_avatar_upload_replace_delete_exif_strip_and_isolation(monkeypatch, tmp_path):
    db_file = str(tmp_path / "test_avatar.db")
    avatar_dir = tmp_path / "avatars"
    monkeypatch.setenv("DATABASE_PATH", db_file)
    monkeypatch.setenv("AVATAR_UPLOAD_DIR", str(avatar_dir))
    monkeypatch.setenv("MAX_AVATAR_UPLOAD_SIZE_MB", "1")
    monkeypatch.setenv("SMS_PROVIDER", "test_local")
    get_settings.cache_clear()
    initialize_database(db_file)

    sms = FakeSMSProvider()
    set_sms_provider_override(sms)

    try:
        with TestClient(app) as client1, TestClient(app) as client2, TestClient(app) as anon:
            # Unauthenticated check
            assert anon.get("/api/profile/avatar").status_code == 401

            csrf1 = _register_and_login(client1, sms, "av1@example.com", "+919876543210")
            _register_and_login(client2, sms, "av2@example.com", "+919876543211")
            user1_id = client1.get("/api/auth/me").json()["id"]

            # Reject SVG
            svg_resp = client1.post(
                "/api/profile/avatar",
                files={"avatar": ("bad.svg", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "image/svg+xml")},
                headers={"X-CSRF-Token": csrf1},
            )
            assert svg_resp.status_code == 400
            assert list(avatar_dir.glob("*")) == []

            # Reject disguised text file
            fake_resp = client1.post(
                "/api/profile/avatar",
                files={"avatar": ("hack.png", b"not a real png payload", "image/png")},
                headers={"X-CSRF-Token": csrf1},
            )
            assert fake_resp.status_code == 400
            assert list(avatar_dir.glob("*")) == []

            # Reject oversized (> 1 MB configured for test)
            big_resp = client1.post(
                "/api/profile/avatar",
                files={"avatar": ("big.png", b"0" * (1024 * 1024 + 128), "image/png")},
                headers={"X-CSRF-Token": csrf1},
            )
            assert big_resp.status_code == 413

            # Upload JPEG with EXIF -> strips EXIF, converts to WebP
            up1 = client1.post(
                "/api/profile/avatar",
                data={"offset_x": "0.1", "offset_y": "-0.1", "zoom": "1.2"},
                files={"avatar": ("photo.jpg", _make_jpeg_with_exif(), "image/jpeg")},
                headers={"X-CSRF-Token": csrf1},
            )
            assert up1.status_code == 200
            assert up1.json()["avatar_url"].startswith("/api/profile/avatar?v=")
            stored_files_1 = list(avatar_dir.glob("*.webp"))
            assert len(stored_files_1) == 1

            # Verify /auth/me & /dashboard sync avatar_url
            assert client1.get("/api/auth/me").json()["avatar_url"] == up1.json()["avatar_url"]
            assert client1.get("/api/dashboard").json()["avatar_url"] == up1.json()["avatar_url"]

            # Retrieve own avatar and verify EXIF stripped & decoded cleanly
            get1 = client1.get("/api/profile/avatar")
            assert get1.status_code == 200
            with Image.open(BytesIO(get1.content)) as saved_img:
                assert saved_img.format == "WEBP"
                assert len(saved_img.getexif()) == 0

            # Cross-user isolation
            assert client2.get(f"/api/profile/avatar/{user1_id}").status_code == 403

            # Replace with PNG -> old file deleted, 1 file remains
            up2 = client1.post(
                "/api/profile/avatar",
                files={"avatar": ("new.png", _make_png_bytes(), "image/png")},
                headers={"X-CSRF-Token": csrf1},
            )
            assert up2.status_code == 200
            stored_files_2 = list(avatar_dir.glob("*.webp"))
            assert len(stored_files_2) == 1
            assert stored_files_2[0].name != stored_files_1[0].name

            # Delete avatar -> restores default empty avatar_url and deletes file
            del_resp = client1.delete("/api/profile/avatar", headers={"X-CSRF-Token": csrf1})
            assert del_resp.status_code == 200
            assert del_resp.json()["avatar_url"] == ""
            assert list(avatar_dir.glob("*.webp")) == []
            assert client1.get("/api/profile/avatar").status_code == 404
    finally:
        set_sms_provider_override(None)
        get_settings.cache_clear()

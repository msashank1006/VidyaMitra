import re
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.database.repository import (  # noqa: E402
    create_career_plan,
    create_learning_task,
    create_resume,
    create_resume_analysis,
)
from app.main import app  # noqa: E402
from app.services.sms_service import FakeSMSProvider, set_sms_provider_override  # noqa: E402


def _extract_otp(message: str) -> str:
    match = re.search(r"\b(\d{6})\b", message)
    assert match is not None
    return match.group(1)


@pytest.fixture(autouse=True)
def isolated_profile_env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_profile_dashboard.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("JWT_SECRET_KEY", "test_jwt_secret_key_that_is_over_32_characters_long")
    monkeypatch.setenv("OTP_HMAC_SECRET", "test_otp_hmac_secret_that_is_over_32_characters_long")
    monkeypatch.setenv("CSRF_SECRET", "test_csrf_secret_that_is_over_32_characters_long")
    monkeypatch.setenv("SMS_PROVIDER", "test_local")
    get_settings.cache_clear()

    fake_sms = FakeSMSProvider()
    set_sms_provider_override(fake_sms)
    yield fake_sms
    set_sms_provider_override(None)
    get_settings.cache_clear()


def _create_logged_in_client(client: TestClient, fake_sms: FakeSMSProvider, email: str, mobile: str, name: str = "Student User"):
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": name,
            "email": email,
            "mobile_number": mobile,
            "password": "StrongPassword!2026",
        },
    )
    assert reg.status_code == 201
    otp = _extract_otp(fake_sms.sent_messages[-1]["message"])
    ver = client.post(
        "/api/auth/verify-otp",
        json={"challenge_id": reg.json()["challenge_id"], "otp": otp, "purpose": "registration"},
    )
    assert ver.status_code == 200
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPassword!2026"},
    )
    assert login.status_code == 200
    return login.json()["user"]["id"], client.cookies.get("vidyamitra_csrf")


def test_profile_and_dashboard_require_authentication():
    with TestClient(app) as client:
        assert client.get("/api/profile").status_code == 401
        assert client.get("/api/profile/completion").status_code == 401
        assert client.get("/api/profile/skills").status_code == 401
        assert client.get("/api/dashboard").status_code == 401


def test_profile_crud_completion_validation_and_csrf(isolated_profile_env):
    fake_sms = isolated_profile_env
    with TestClient(app) as client:
        _, csrf = _create_logged_in_client(client, fake_sms, "prof@example.com", "+919876543301", "Asha Rao")

        # Initial empty profile & dashboard
        initial = client.get("/api/profile")
        assert initial.status_code == 200
        assert initial.json()["email"] == "prof@example.com"
        assert initial.json()["completion"]["percentage"] < 20

        # CSRF required on PATCH /api/profile
        no_csrf = client.patch("/api/profile", json={"location": "Bengaluru"})
        assert no_csrf.status_code == 403

        # Reject unsafe URL scheme & out-of-range CGPA
        bad_url = client.patch(
            "/api/profile",
            headers={"X-CSRF-Token": csrf},
            json={"github_url": "javascript:alert(1)"},
        )
        assert bad_url.status_code == 400

        bad_cgpa = client.patch(
            "/api/profile",
            headers={"X-CSRF-Token": csrf},
            json={"academic_score": 11.5, "score_scale": "cgpa_10"},
        )
        assert bad_cgpa.status_code == 400

        # Valid update persists and recalculates completion; email remains read-only
        updated = client.patch(
            "/api/profile",
            headers={"X-CSRF-Token": csrf},
            json={
                "full_name": "Asha K Rao",
                "email": "attacker@evil.com",
                "location": "Bengaluru",
                "bio": "Aspiring backend developer.",
                "college": "RVCE",
                "education": "B.Tech",
                "branch": "CSE",
                "graduation_year": 2027,
                "academic_score": 8.9,
                "score_scale": "cgpa_10",
                "target_role": "Backend Python Developer",
                "experience_level": "student",
                "career_interests": "APIs and Generative AI",
                "github_url": "https://github.com/asharao",
            },
        )
        assert updated.status_code == 200
        data = updated.json()
        assert data["full_name"] == "Asha K Rao"
        assert data["email"] == "prof@example.com"
        assert data["academic_score"] == 8.9
        assert data["completion"]["percentage"] > 80


def test_skills_duplicate_prevention_and_cross_user_isolation(isolated_profile_env):
    fake_sms = isolated_auth = isolated_profile_env
    with TestClient(app) as client_a:
        uid_a, csrf_a = _create_logged_in_client(client_a, fake_sms, "usera@example.com", "+919876543302", "User A")

        s1 = client_a.post(
            "/api/profile/skills",
            headers={"X-CSRF-Token": csrf_a},
            json={"skill_name": "Python", "category": "technical"},
        )
        assert s1.status_code == 201
        skill_id = s1.json()["id"]

        # Duplicate with different case/whitespace rejected with 409
        dup = client_a.post(
            "/api/profile/skills",
            headers={"X-CSRF-Token": csrf_a},
            json={"skill_name": "  python  ", "category": "technical"},
        )
        assert dup.status_code == 409

    # Separate client for User B cannot delete User A's skill or read User A's skills
    with TestClient(app) as client_b:
        _, csrf_b = _create_logged_in_client(client_b, fake_sms, "userb@example.com", "+919876543303", "User B")
        assert client_b.get("/api/profile/skills").json() == []
        del_other = client_b.delete(
            f"/api/profile/skills/{skill_id}",
            headers={"X-CSRF-Token": csrf_b},
        )
        assert del_other.status_code == 404


def test_dashboard_real_aggregation_and_empty_state(isolated_profile_env):
    fake_sms = isolated_profile_env
    with TestClient(app) as client:
        uid, csrf = _create_logged_in_client(client, fake_sms, "dash@example.com", "+919876543304", "Dash Student")

        empty_dash = client.get("/api/dashboard")
        assert empty_dash.status_code == 200
        d0 = empty_dash.json()
        assert d0["welcome_name"] == "Dash Student"
        assert d0["latest_resume_score"] is None
        assert d0["skills_count"] == 0
        assert d0["recent_activity"] == []

        # Add real skill & DB records
        client.post(
            "/api/profile/skills",
            headers={"X-CSRF-Token": csrf},
            json={"skill_name": "FastAPI", "category": "technical"},
        )
        rid = create_resume(uid, "my_cv.pdf", "stored_cv.pdf", "pdf", 12345, "Python FastAPI")
        create_resume_analysis(rid, uid, "Python Developer", 86, {"overall_score": 86}, "llama-3")
        pid = create_career_plan(uid, "Python Developer", {"weeks": 4})
        create_learning_task(pid, uid, "Build Auth API", "Done", "weekly", 1)

        pop_dash = client.get("/api/dashboard")
        assert pop_dash.status_code == 200
        d1 = pop_dash.json()
        assert d1["resumes_count"] == 1
        assert d1["analyses_count"] == 1
        assert d1["latest_resume_score"] == 86
        assert d1["skills_count"] == 1
        assert d1["career_plans_count"] == 1
        assert d1["total_learning_tasks"] == 1
        assert len(d1["recent_activity"]) >= 3

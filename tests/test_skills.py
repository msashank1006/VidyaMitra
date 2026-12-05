import re
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.groq_client import BaseAIClient, set_ai_client_override  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402
from app.services.sms_service import FakeSMSProvider, set_sms_provider_override  # noqa: E402


class MockSkillGapAI(BaseAIClient):
    def __init__(self, payload):
        self.payload = payload
        self.last_prompt = ""

    async def generate_json(self, system_prompt, user_prompt, temperature=0.2):
        self.last_prompt = user_prompt
        return self.payload


def _extract_otp(msg: str) -> str:
    return re.search(r"\b(\d{6})\b", msg).group(1)


@pytest.fixture(autouse=True)
def isolated_skills_env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test_skills.db"))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("JWT_SECRET_KEY", "test_jwt_secret_key_that_is_over_32_characters_long")
    monkeypatch.setenv("OTP_HMAC_SECRET", "test_otp_hmac_secret_that_is_over_32_characters_long")
    monkeypatch.setenv("CSRF_SECRET", "test_csrf_secret_that_is_over_32_characters_long")
    get_settings.cache_clear()
    fake_sms = FakeSMSProvider()
    set_sms_provider_override(fake_sms)
    yield fake_sms
    set_ai_client_override(None)
    set_sms_provider_override(None)
    get_settings.cache_clear()


def test_skill_gap_analysis_persistence_and_match_calculation(isolated_skills_env):
    fake_sms = isolated_skills_env
    mock_payload = {
        "required_technical_skills": ["Python", "FastAPI", "Docker", "PostgreSQL"],
        "required_soft_skills": ["Communication"],
        "matched_skills": ["Python", "FastAPI"],
        "missing_skills": ["Docker", "PostgreSQL"],
        "uncertain_skills": ["Communication"],
        "priority_gaps": [{"skill": "Docker", "priority": "high", "reason": "Containerization for deployments"}],
        "learning_recommendations": ["Containerize a FastAPI service with Docker"],
        "suggested_projects": ["Dockerized REST API with SQLite/PostgreSQL"],
    }
    mock_ai = MockSkillGapAI(mock_payload)
    set_ai_client_override(mock_ai)

    with TestClient(app) as client:
        reg = client.post("/api/auth/register", json={
            "full_name": "Gap Tester", "email": "gap@example.com", "mobile_number": "+919876543601", "password": "StrongPassword!2026"
        })
        otp = _extract_otp(fake_sms.sent_messages[-1]["message"])
        client.post("/api/auth/verify-otp", json={"challenge_id": reg.json()["challenge_id"], "otp": otp, "purpose": "registration"})
        client.post("/api/auth/login", json={"email": "gap@example.com", "password": "StrongPassword!2026"})
        csrf = client.cookies.get("vidyamitra_csrf")

        client.post("/api/profile/skills", headers={"X-CSRF-Token": csrf}, json={"skill_name": "Python", "category": "technical"})
        client.post("/api/profile/skills", headers={"X-CSRF-Token": csrf}, json={"skill_name": "FastAPI", "category": "technical"})

        resp = client.post("/api/skills/analyze", headers={"X-CSRF-Token": csrf}, json={"target_role": "Backend Python Developer"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["match_percentage"] == 40  # 2 matched out of 5 required
        assert "Python" in mock_ai.last_prompt
        assert len(client.get("/api/skills/gaps").json()) == 1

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
from app.rag.embeddings import BaseEmbeddingProvider, set_embedding_provider_override  # noqa: E402
from app.rag.knowledge_rag import ingest_knowledge_base  # noqa: E402
from app.services.sms_service import FakeSMSProvider, set_sms_provider_override  # noqa: E402


class TestEmbedder(BaseEmbeddingProvider):
    model_name = "test-embedder"

    def embed_texts(self, texts):
        return [[1.0 if "resume" in t.lower() else 0.2, 0.5, 0.3, 0.1] for t in texts]


class MultiModuleMockAI(BaseAIClient):
    async def generate_json(self, system_prompt, user_prompt, temperature=0.2):
        low = system_prompt.lower()
        if "interviewer" in low:
            return {
                "questions": [
                    {"question_number": 1, "question_text": "Explain RESTful API status codes.", "focus_area": "APIs"},
                    {"question_number": 2, "question_text": "How do you prevent SQL injection?", "focus_area": "Security"},
                ]
            }
        if "evaluate the candidate's interview answer" in low:
            return {
                "score": 88,
                "rubric": {"correctness": 90, "relevance": 88, "clarity": 86, "completeness": 88},
                "strengths": ["Clear explanation of parameterized queries"],
                "improvements": ["Mention ORM/driver bindings"],
                "suggested_answer": "Use parameterized SQL queries with placeholders.",
            }
        if "career planning assistant" in low:
            return {
                "recommended_role": "Backend Python Developer",
                "reason": "Strong Python foundation",
                "development_areas": ["Docker", "Testing"],
                "weekly_milestones": [
                    {"week": 1, "title": "Build FastAPI CRUD", "description": "Use SQLite", "milestone_type": "weekly", "estimated_hours": 6, "resources": ["FastAPI Docs"]},
                    {"week": 2, "title": "Add Pytest Suite", "description": "Test auth & DB", "milestone_type": "project", "estimated_hours": 6, "resources": ["Pytest Docs"]},
                ],
                "suggested_projects": ["Task API with Auth"],
                "dsa_schedule": ["Arrays & HashMaps"],
                "interview_prep": ["REST & SQL"],
                "placement_tasks": ["Update Resume"],
            }
        return {}

    async def generate_text(self, messages, temperature=0.3):
        return "Based on resume_and_ats_guide.txt, keep your resume to 1 page and use clear section headings."


@pytest.fixture(autouse=True)
def isolated_ai_env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test_ai_modules.db"))
    monkeypatch.setenv("CHROMA_PERSIST_DIRECTORY", str(tmp_path / "chroma_ai"))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("JWT_SECRET_KEY", "test_jwt_secret_key_that_is_over_32_characters_long")
    monkeypatch.setenv("OTP_HMAC_SECRET", "test_otp_hmac_secret_that_is_over_32_characters_long")
    monkeypatch.setenv("CSRF_SECRET", "test_csrf_secret_that_is_over_32_characters_long")
    get_settings.cache_clear()

    fake_sms = FakeSMSProvider()
    set_sms_provider_override(fake_sms)
    set_embedding_provider_override(TestEmbedder())
    set_ai_client_override(MultiModuleMockAI())
    yield fake_sms
    set_ai_client_override(None)
    set_embedding_provider_override(None)
    set_sms_provider_override(None)
    get_settings.cache_clear()


def _login(client: TestClient, fake_sms: FakeSMSProvider, email: str, mobile: str):
    reg = client.post("/api/auth/register", json={
        "full_name": "AI Student", "email": email, "mobile_number": mobile, "password": "StrongPassword!2026"
    })
    otp = re.search(r"\b(\d{6})\b", fake_sms.sent_messages[-1]["message"]).group(1)
    client.post("/api/auth/verify-otp", json={"challenge_id": reg.json()["challenge_id"], "otp": otp, "purpose": "registration"})
    client.post("/api/auth/login", json={"email": email, "password": "StrongPassword!2026"})
    return client.cookies.get("vidyamitra_csrf")


def test_assistant_interview_career_and_progress_end_to_end(isolated_ai_env):
    fake_sms = isolated_ai_env
    with TestClient(app) as client:
        csrf = _login(client, fake_sms, "e2e@example.com", "+919876543801")

        # Phase 14: Student cannot index via HTTP (403); startup/CLI ingestion populates RAG chat
        assert client.post("/api/knowledge/index", headers={"X-CSRF-Token": csrf}).status_code == 403
        ingest_knowledge_base()
        chat = client.post("/api/assistant/chat", headers={"X-CSRF-Token": csrf}, json={"message": "How should I format my resume?"})
        assert chat.status_code == 200
        citations = chat.json()["assistant_message"]["citations"]
        assert len(citations) >= 1
        citation_keys = [(c["source_name"], c["category"]) for c in citations]
        assert len(citation_keys) == len(set(citation_keys))
        assert len(client.get("/api/assistant/history").json()) == 2
        assert client.delete("/api/assistant/history", headers={"X-CSRF-Token": csrf}).status_code == 200
        assert client.get("/api/assistant/history").json() == []

        # Phase 15: Interview start, answer, duplicate rejection, and completion
        iv = client.post("/api/interview/start", headers={"X-CSRF-Token": csrf}, json={
            "job_role": "Backend Python Developer", "interview_type": "technical", "difficulty": "intermediate", "num_questions": 2
        })
        assert iv.status_code == 201
        sid = iv.json()["id"]
        assert len(iv.json()["questions"]) == 2

        a1 = client.post("/api/interview/answer", headers={"X-CSRF-Token": csrf}, json={
            "session_id": sid, "question_number": 1, "user_answer": "200 OK, 201 Created, 400 Bad Request, 401 Unauthorized."
        })
        assert a1.status_code == 200
        assert a1.json()["status"] == "in_progress"

        # Duplicate answer rejected with 409
        dup_a1 = client.post("/api/interview/answer", headers={"X-CSRF-Token": csrf}, json={
            "session_id": sid, "question_number": 1, "user_answer": "Retry"
        })
        assert dup_a1.status_code == 409

        a2 = client.post("/api/interview/answer", headers={"X-CSRF-Token": csrf}, json={
            "session_id": sid, "question_number": 2, "user_answer": "Always use parameterized queries with ? placeholders."
        })
        assert a2.status_code == 200
        assert a2.json()["status"] == "completed"
        assert a2.json()["overall_score"] == 88

        # Phase 16: Career roadmap generation & task completion
        plan = client.post("/api/career/roadmap", headers={"X-CSRF-Token": csrf}, json={
            "target_role": "Backend Python Developer", "timeframe": "1-month"
        })
        assert plan.status_code == 201
        tasks = plan.json()["tasks"]
        assert len(tasks) == 2
        t_upd = client.patch(f"/api/career/tasks/{tasks[0]['id']}", headers={"X-CSRF-Token": csrf}, json={"is_completed": True})
        assert t_upd.status_code == 200
        assert t_upd.json()["is_completed"] is True

        # Phase 17: Real Progress Tracker reflects all completed modules
        prog = client.get("/api/progress")
        assert prog.status_code == 200
        pdata = prog.json()
        assert pdata["average_interview_score"] == 88.0
        assert pdata["completed_tasks"] == 1
        assert pdata["total_tasks"] == 2
        assert pdata["task_completion_percentage"] == 50
        assert pdata["overall_preparation_percentage"] > 0


def test_assistant_chart_sanitization_blocks_malformed_and_preserves_valid():
    from app.api.assistant import sanitize_assistant_charts

    raw = (
        "Here is your comparison:\n\n"
        "```chart\n"
        '{"type":"bar","title":"Study Split","dataKind":"illustrative_example","xLabel":"Topic","yLabel":"Hours","data":[{"label":"DSA","value":6},{"label":"Projects","value":4}]}\n'
        "```\n\n"
        "```chart\n"
        '{"type":"eval_js","title":"Bad","data":[{"label":"x","value":1}]}\n'
        "```\n\n"
        "```chart\n"
        '{"type":"bar","title":"Bool Hack","data":[{"label":"x","value":true}]}\n'
        "```\n\n"
        "```chart\n"
        "not valid json <script>alert(1)</script>\n"
        "```"
    )
    cleaned = sanitize_assistant_charts(raw)
    assert '"type":"bar"' in cleaned
    assert "Study Split" in cleaned
    assert "eval_js" not in cleaned
    assert "Bool Hack" not in cleaned
    assert "alert(1)" not in cleaned

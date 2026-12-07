import hashlib
import re
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402
from app.rag.embeddings import (  # noqa: E402
    BaseEmbeddingProvider,
    chunk_document,
    cosine_similarity,
    set_embedding_provider_override,
)
from app.rag.knowledge_rag import (  # noqa: E402
    ingest_knowledge_base,
    list_indexed_documents,
    retrieve_relevant_chunks,
)
from app.services.sms_service import FakeSMSProvider, set_sms_provider_override  # noqa: E402


class DeterministicTestEmbedder(BaseEmbeddingProvider):
    """Fast deterministic 16-d embedder for automated RAG unit tests."""

    model_name = "test-minilm-stub"

    def embed_texts(self, texts):
        vectors = []
        for t in texts:
            low = t.lower()
            # Keyword-sensitive dimensions + hash features for semantic testability
            vec = [0.0] * 16
            keywords = ["resume", "ats", "interview", "star", "sql", "python", "career", "roadmap"]
            for i, kw in enumerate(keywords):
                if kw in low:
                    vec[i] = 1.0
            digest = hashlib.sha256(low.encode("utf-8")).digest()
            for j in range(8, 16):
                vec[j] = digest[j] / 255.0 * 0.1
            norm = sum(x * x for x in vec) ** 0.5 or 1.0
            vectors.append([x / norm for x in vec])
        return vectors


@pytest.fixture(autouse=True)
def isolated_rag_env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test_rag.db"))
    monkeypatch.setenv("CHROMA_PERSIST_DIRECTORY", str(tmp_path / "chroma_db"))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("JWT_SECRET_KEY", "test_jwt_secret_key_that_is_over_32_characters_long")
    monkeypatch.setenv("OTP_HMAC_SECRET", "test_otp_hmac_secret_that_is_over_32_characters_long")
    monkeypatch.setenv("CSRF_SECRET", "test_csrf_secret_that_is_over_32_characters_long")
    get_settings.cache_clear()

    set_embedding_provider_override(DeterministicTestEmbedder())
    fake_sms = FakeSMSProvider()
    set_sms_provider_override(fake_sms)
    yield fake_sms, tmp_path
    set_embedding_provider_override(None)
    set_sms_provider_override(None)
    get_settings.cache_clear()


def test_chunking_and_cosine_similarity():
    long_text = " ".join(["Python FastAPI SQLite resume interview"] * 60)
    chunks = chunk_document(long_text, chunk_size=300, chunk_overlap=50)
    assert len(chunks) >= 2
    assert all(len(c) <= 300 for c in chunks)
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)


def test_idempotent_ingestion_and_chromadb_retrieval(isolated_rag_env):
    _, tmp_path = isolated_rag_env
    chroma_dir = tmp_path / "chroma_unit"

    first = ingest_knowledge_base(chroma_dir=chroma_dir)
    assert first["indexed_files"] >= 4
    assert first["total_chunks"] >= 4

    # Re-running ingestion skips unchanged files (idempotent)
    second = ingest_knowledge_base(chroma_dir=chroma_dir)
    assert second["indexed_files"] == 0
    assert second["skipped_unchanged_files"] == first["indexed_files"]

    docs = list_indexed_documents(chroma_dir=chroma_dir)
    assert len(docs) >= 4

    hits = retrieve_relevant_chunks("How should I format my resume for ATS?", top_k=2, chroma_dir=chroma_dir)
    assert len(hits) >= 1
    assert hits[0]["source_name"] == "resume_and_ats_guide.txt"


def test_knowledge_api_endpoints_protected_and_functional(isolated_rag_env, monkeypatch):
    fake_sms, _ = isolated_rag_env
    with TestClient(app) as client:
        assert client.get("/api/knowledge/documents").status_code == 401
        # Unauthenticated indexing is rejected
        assert client.post("/api/knowledge/index").status_code == 403

        reg = client.post("/api/auth/register", json={
            "full_name": "RAG Tester", "email": "rag@example.com", "mobile_number": "+919876543701", "password": "StrongPassword!2026"
        })
        otp = re.search(r"\b(\d{6})\b", fake_sms.sent_messages[-1]["message"]).group(1)
        client.post("/api/auth/verify-otp", json={"challenge_id": reg.json()["challenge_id"], "otp": otp, "purpose": "registration"})
        client.post("/api/auth/login", json={"email": "rag@example.com", "password": "StrongPassword!2026"})
        csrf = client.cookies.get("vidyamitra_csrf")

        # Ordinary authenticated students must NOT trigger knowledge indexing (token unset)
        student_idx = client.post("/api/knowledge/index", headers={"X-CSRF-Token": csrf})
        assert student_idx.status_code == 403

        # Even when an admin token is configured, ordinary students without or with wrong token get 403
        admin_secret = "local_admin_knowledge_token_at_least_32_chars_long"
        monkeypatch.setenv("KNOWLEDGE_ADMIN_TOKEN", admin_secret)
        get_settings.cache_clear()

        assert client.post("/api/knowledge/index", headers={"X-CSRF-Token": csrf}).status_code == 403
        assert client.post(
            "/api/knowledge/index",
            headers={"X-CSRF-Token": csrf, "X-Knowledge-Admin-Token": "wrong_token"},
        ).status_code == 403

        # Non-local forwarded client IP must be rejected even with valid admin token
        monkeypatch.setenv("TRUSTED_PROXIES", "testclient")
        get_settings.cache_clear()
        assert client.post(
            "/api/knowledge/index",
            headers={"X-Knowledge-Admin-Token": admin_secret, "X-Forwarded-For": "203.0.113.10"},
        ).status_code == 403
        monkeypatch.delenv("TRUSTED_PROXIES", raising=False)
        get_settings.cache_clear()

        # Untrusted Origin rejected even with valid admin token
        assert client.post(
            "/api/knowledge/index",
            headers={"X-Knowledge-Admin-Token": admin_secret, "Origin": "https://evil.example.com"},
        ).status_code == 403

        # Trusted local administrative request succeeds
        idx = client.post("/api/knowledge/index", headers={"X-Knowledge-Admin-Token": admin_secret})
        assert idx.status_code == 200
        assert idx.json()["indexed_files"] >= 4

        # Ordinary authenticated student can still list documents and run semantic search
        docs = client.get("/api/knowledge/documents")
        assert docs.status_code == 200
        assert len(docs.json()) >= 4

        search = client.post(
            "/api/knowledge/search",
            headers={"X-CSRF-Token": csrf},
            json={"query": "STAR method interview", "top_k": 2},
        )
        assert search.status_code == 200
        assert len(search.json()) >= 1


def test_production_rejects_weak_knowledge_admin_token():
    from app.config import Settings

    bad_prod = Settings(
        APP_ENV="production",
        JWT_SECRET_KEY="A" * 40,
        OTP_HMAC_SECRET="B" * 40,
        CSRF_SECRET="C" * 40,
        COOKIE_SECURE=True,
        SMS_PROVIDER="msg91",
        DEV_SMS_OUTBOX_ENABLED=False,
        KNOWLEDGE_ADMIN_TOKEN="too_short",
    )
    with pytest.raises(ValueError):
        bad_prod.validate_security_config()


def test_lightweight_rag_fallback_retrieves_without_chromadb():
    from app.config import Settings
    from app.rag.embeddings import LightweightHashEmbeddingProvider, cosine_similarity
    from app.rag.knowledge_rag import list_indexed_documents, retrieve_relevant_chunks

    embedder = LightweightHashEmbeddingProvider(dims=128)
    vecs = embedder.embed_texts(["ATS resume keywords", "ATS resume keywords"])
    assert len(vecs) == 2
    assert len(vecs[0]) == 128
    assert cosine_similarity(vecs[0], vecs[1]) == pytest.approx(1.0, abs=1e-4)

    light_cfg = Settings(RAG_BACKEND="lightweight", EMBEDDING_PROVIDER="hash")
    docs = list_indexed_documents(settings=light_cfg)
    assert len(docs) >= 4

    hits = retrieve_relevant_chunks(
        "How should I format my resume for ATS?",
        top_k=2,
        settings=light_cfg,
    )
    assert len(hits) >= 1
    assert hits[0]["source_name"] == "resume_and_ats_guide.txt"
    assert 0.0 <= hits[0]["similarity"] <= 1.0

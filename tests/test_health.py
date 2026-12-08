import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

# Ensure backend/ is on sys.path so `app` imports cleanly from root pytest runs
BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.database.exceptions import DatabaseConnectionError, DatabaseLockError  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_api_database(tmp_path, monkeypatch):
    """Ensure every API test uses an isolated temporary SQLite database."""
    db_file = tmp_path / "test_api_isolated.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    get_settings.cache_clear()
    yield db_file
    get_settings.cache_clear()


def test_root_endpoint():
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["service"] == "VidyaMitra Backend API"
        assert data["status"] == "running"
        assert data["docs_url"] == "/docs"
        assert data["health_url"] == "/api/health"
        assert "X-Request-ID" in response.headers


def test_health_endpoint_preserves_contract():
    with TestClient(app) as client:
        response = client.get("/api/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["app_name"] == "VidyaMitra"
        assert data["environment"] == "development"
        assert data["version"] == "0.1.0"
        assert "timestamp" in data
        serialized = str(data).lower()
        assert "vidyamitra.db" not in serialized
        assert "test_api_isolated" not in serialized
        assert "select " not in serialized


def test_database_health_endpoint():
    with TestClient(app) as client:
        response = client.get("/api/health/db")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ready"
        assert data["database"] == "sqlite"
        assert data["schema_version"] >= 2
        assert "timestamp" in data
        assert "test_api_isolated" not in str(data).lower()


def test_database_health_returns_503_on_connection_failure(monkeypatch):
    with TestClient(app) as client:
        def _fail():
            raise DatabaseConnectionError("Cannot open database")

        monkeypatch.setattr("app.api.health.check_database_health", _fail)
        db_resp = client.get("/api/health/db")
        assert db_resp.status_code == 503
        assert "cannot open" not in db_resp.text.lower()
        assert "sqlite" not in db_resp.json()["message"].lower()

        health_resp = client.get("/api/health")
        assert health_resp.status_code == 200
        assert health_resp.json()["status"] == "degraded"


def test_database_health_returns_503_on_lock_error(monkeypatch):
    with TestClient(app) as client:
        def _locked():
            raise DatabaseLockError("Database is locked")

        monkeypatch.setattr("app.api.health.check_database_health", _locked)
        db_resp = client.get("/api/health/db")
        assert db_resp.status_code == 503


def test_database_health_returns_503_on_missing_tables_or_zero_version(monkeypatch):
    with TestClient(app) as client:
        monkeypatch.setattr(
            "app.api.health.check_database_health",
            lambda: {"ready": False, "schema_version": 0, "missing_tables": ["users"]},
        )
        db_resp = client.get("/api/health/db")
        assert db_resp.status_code == 503
        assert "users" not in db_resp.text.lower()


def test_cors_allows_react_dev_origin():
    with TestClient(app) as client:
        response = client.get(
            "/api/health",
            headers={"Origin": "http://localhost:5173"},
        )
        assert response.status_code == 200
        assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_swagger_docs_and_openapi_available():
    with TestClient(app) as client:
        docs_response = client.get("/docs")
        assert docs_response.status_code == 200
        openapi_response = client.get("/openapi.json")
        assert openapi_response.status_code == 200
        assert openapi_response.json()["info"]["title"] == "VidyaMitra API"


def test_not_found_uses_centralized_error_format():
    with TestClient(app) as client:
        response = client.get("/api/nonexistent-endpoint")
        assert response.status_code == 404
        data = response.json()
        assert data["error"] == "http_error"
        assert "message" in data
        assert "request_id" in data


def test_live_liveness_endpoint_has_zero_db_overhead(monkeypatch):
    with TestClient(app) as client:
        def _fail_db():
            raise DatabaseConnectionError("DB unreachable")

        monkeypatch.setattr("app.api.health.check_database_health", _fail_db)
        resp = client.get("/api/health/live")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "healthy"
        assert data["app_name"] == "VidyaMitra"
        assert "timestamp" in data


def test_cors_preflight_allows_local_vite_ports_and_rejects_untrusted_origins():
    with TestClient(app) as client:
        local_origins = (
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5174",
            "http://127.0.0.1:5174",
        )
        preflight_targets = (
            ("/api/health", "GET"),
            ("/api/auth/me", "GET"),
            ("/api/auth/otp-config", "GET"),
            ("/api/auth/login", "POST"),
        )
        for origin in local_origins:
            for path, method in preflight_targets:
                resp = client.options(
                    path,
                    headers={
                        "Origin": origin,
                        "Access-Control-Request-Method": method,
                        "Access-Control-Request-Headers": "content-type, x-csrf-token",
                    },
                )
                assert resp.status_code == 200
                assert resp.headers.get("access-control-allow-origin") == origin
                assert resp.headers.get("access-control-allow-credentials") == "true"
                allow_headers = (resp.headers.get("access-control-allow-headers") or "").lower()
                assert "x-csrf-token" in allow_headers

        for bad_origin in (
            "https://evil.example.com",
            "http://evil-localhost:5174",
            "http://localhost:9999",
        ):
            bad_resp = client.options(
                "/api/auth/login",
                headers={
                    "Origin": bad_origin,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type",
                },
            )
            assert bad_resp.status_code == 400

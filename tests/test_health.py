import sys
from pathlib import Path
from fastapi.testclient import TestClient

# Ensure backend/ is on sys.path so `app` imports cleanly from root pytest runs
BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402

client = TestClient(app)


def test_root_endpoint():
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["service"] == "VidyaMitra Backend API"
    assert data["status"] == "running"
    assert data["docs_url"] == "/docs"
    assert data["health_url"] == "/api/health"
    assert "X-Request-ID" in response.headers


def test_health_endpoint():
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["app_name"] == "VidyaMitra"
    assert data["environment"] == "development"
    assert data["version"] == "0.1.0"
    assert "timestamp" in data


def test_cors_allows_react_dev_origin():
    response = client.get(
        "/api/health",
        headers={"Origin": "http://localhost:5173"},
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_swagger_docs_and_openapi_available():
    docs_response = client.get("/docs")
    assert docs_response.status_code == 200
    openapi_response = client.get("/openapi.json")
    assert openapi_response.status_code == 200
    assert openapi_response.json()["info"]["title"] == "VidyaMitra API"


def test_not_found_uses_centralized_error_format():
    response = client.get("/api/nonexistent-endpoint")
    assert response.status_code == 404
    data = response.json()
    assert data["error"] == "http_error"
    assert "message" in data
    assert "request_id" in data

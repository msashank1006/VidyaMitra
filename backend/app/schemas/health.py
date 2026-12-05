from pydantic import BaseModel


class RootResponse(BaseModel):
    """Response schema for the root API endpoint."""

    service: str
    version: str
    status: str
    docs_url: str
    health_url: str


class HealthResponse(BaseModel):
    """Response schema for the /api/health endpoint."""

    status: str
    app_name: str
    environment: str
    version: str
    timestamp: str


class DatabaseHealthResponse(BaseModel):
    """Response schema for the /api/health/db readiness endpoint."""

    status: str
    database: str
    schema_version: int
    timestamp: str

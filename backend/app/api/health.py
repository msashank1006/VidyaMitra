from datetime import datetime, timezone
import logging
from fastapi import APIRouter, Depends, HTTPException, status

from app.config import Settings, get_settings
from app.database.exceptions import DatabaseError
from app.database.repository import check_database_health
from app.schemas.health import DatabaseHealthResponse, HealthResponse

logger = logging.getLogger("vidyamitra.health")
router = APIRouter(tags=["Health"])


@router.get("/health/live", response_model=HealthResponse, summary="Lightweight Liveness Check")
def liveness_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return fast process liveness with zero database, AI, or model overhead."""
    return HealthResponse(
        status="healthy",
        app_name=settings.APP_NAME,
        environment=settings.APP_ENV,
        version=settings.APP_VERSION,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


@router.get("/health", response_model=HealthResponse, summary="Backend Health Check")
def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return service health metadata and verify database connectivity."""
    overall_status = "healthy"
    try:
        db_status = check_database_health()
        if not db_status.get("ready"):
            overall_status = "degraded"
    except DatabaseError:
        logger.warning("Database health check failed during /api/health")
        overall_status = "degraded"

    return HealthResponse(
        status=overall_status,
        app_name=settings.APP_NAME,
        environment=settings.APP_ENV,
        version=settings.APP_VERSION,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


@router.get(
    "/health/db",
    response_model=DatabaseHealthResponse,
    summary="Database Readiness Check",
)
def database_health_check() -> DatabaseHealthResponse:
    """Verify SQLite connectivity (SELECT 1) and required schema initialization."""
    try:
        db_status = check_database_health()
    except DatabaseError as exc:
        logger.error("Database readiness check failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        ) from exc

    if not db_status.get("ready"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database schema is not ready.",
        )

    return DatabaseHealthResponse(
        status="ready",
        database=str(db_status.get("database") or "sqlite"),
        schema_version=int(db_status.get("schema_version", 0)),
        timestamp=datetime.now(timezone.utc).isoformat(),
    )

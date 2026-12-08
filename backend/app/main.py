from contextlib import asynccontextmanager
import logging
import time
import uuid
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.assistant import router as assistant_router
from app.api.auth import router as auth_router
from app.api.career import router as career_router
from app.api.dashboard import router as dashboard_router
from app.api.health import router as health_router
from app.api.interview import router as interview_router
from app.api.knowledge import router as knowledge_router
from app.api.profile import router as profile_router
from app.api.progress import router as progress_router
from app.api.resumes import router as resumes_router
from app.api.skills import router as skills_router
from app.config import get_settings
from app.database.migrations import initialize_database
from app.rag.knowledge_rag import ingest_knowledge_base
from app.schemas.health import RootResponse
from app.utils.exceptions import register_exception_handlers
from app.utils.logging_config import request_id_ctx, setup_logging

settings = get_settings()
setup_logging(settings.LOG_LEVEL)
logger = logging.getLogger("vidyamitra.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Validate security configuration and initialize SQLite schema on startup."""
    get_settings().validate_security_config()
    schema_version = initialize_database()
    logger.info("SQLite database initialized (schema_version=%s)", schema_version)
    current_settings = get_settings()
    if current_settings.AUTO_INDEX_KNOWLEDGE_ON_STARTUP:
        summary = ingest_knowledge_base(settings=current_settings)
        logger.info("Knowledge base startup ingestion complete: %s", summary)
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    app = FastAPI(
        title=f"{settings.APP_NAME} API",
        description="Backend REST API for VidyaMitra – The Intelligent Career Agent.",
        version=settings.APP_VERSION,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_origin_regex=settings.local_dev_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_logging_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_ctx.set(request_id)
        start_time = time.perf_counter()
        try:
            response = await call_next(request)
            elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
            response.headers["X-Request-ID"] = request_id
            logger.info(
                "%s %s -> %s (%.2f ms)",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
            )
            return response
        finally:
            request_id_ctx.reset(token)

    register_exception_handlers(app)
    app.include_router(health_router, prefix="/api")
    app.include_router(auth_router, prefix="/api")
    app.include_router(profile_router, prefix="/api")
    app.include_router(dashboard_router, prefix="/api")
    app.include_router(resumes_router, prefix="/api")
    app.include_router(skills_router, prefix="/api")
    app.include_router(knowledge_router, prefix="/api")
    app.include_router(assistant_router, prefix="/api")
    app.include_router(interview_router, prefix="/api")
    app.include_router(career_router, prefix="/api")
    app.include_router(progress_router, prefix="/api")

    @app.get("/", response_model=RootResponse, tags=["Root"], summary="API Root")
    def read_root() -> RootResponse:
        """Return basic API metadata and documentation links."""
        return RootResponse(
            service=f"{settings.APP_NAME} Backend API",
            version=settings.APP_VERSION,
            status="running",
            docs_url="/docs",
            health_url="/api/health",
        )

    return app


app = create_app()

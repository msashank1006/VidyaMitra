import logging
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.database.exceptions import (
    DatabaseError,
    DatabaseIntegrityError,
    DatabaseLockError,
    InvalidJSONDataError,
)
from app.utils.logging_config import request_id_ctx

logger = logging.getLogger("vidyamitra.exceptions")


def register_exception_handlers(app: FastAPI) -> None:
    """Register centralized exception handlers without leaking internal secrets."""

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        request_id = request_id_ctx.get()
        logger.warning("Validation error on %s: %s", request.url.path, exc.errors())
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "error": "validation_error",
                "message": "Invalid request parameters.",
                "details": exc.errors(),
                "request_id": request_id,
            },
        )

    @app.exception_handler(DatabaseIntegrityError)
    async def db_integrity_exception_handler(
        request: Request, exc: DatabaseIntegrityError
    ) -> JSONResponse:
        request_id = request_id_ctx.get()
        logger.warning("Database integrity error on %s: %s", request.url.path, exc)
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "error": "database_integrity_error",
                "message": str(exc),
                "request_id": request_id,
            },
        )

    @app.exception_handler(InvalidJSONDataError)
    async def db_json_exception_handler(
        request: Request, exc: InvalidJSONDataError
    ) -> JSONResponse:
        request_id = request_id_ctx.get()
        logger.warning("Invalid JSON payload on %s: %s", request.url.path, exc)
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "error": "invalid_json_data",
                "message": str(exc),
                "request_id": request_id,
            },
        )

    @app.exception_handler(DatabaseLockError)
    async def db_lock_exception_handler(
        request: Request, exc: DatabaseLockError
    ) -> JSONResponse:
        request_id = request_id_ctx.get()
        logger.error("Database lock error on %s: %s", request.url.path, exc)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "error": "database_busy",
                "message": "The database is temporarily busy. Please try again.",
                "request_id": request_id,
            },
        )

    @app.exception_handler(DatabaseError)
    async def db_exception_handler(
        request: Request, exc: DatabaseError
    ) -> JSONResponse:
        request_id = request_id_ctx.get()
        logger.error("Database error on %s: %s", request.url.path, exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "database_error",
                "message": "A database error occurred while processing your request.",
                "request_id": request_id,
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        request_id = request_id_ctx.get()
        logger.warning(
            "HTTP %s on %s: %s", exc.status_code, request.url.path, exc.detail
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": "http_error",
                "message": str(exc.detail),
                "request_id": request_id,
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        request_id = request_id_ctx.get()
        logger.exception("Unhandled error on %s: %s", request.url.path, exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "internal_server_error",
                "message": "An unexpected server error occurred. Please try again later.",
                "request_id": request_id,
            },
        )

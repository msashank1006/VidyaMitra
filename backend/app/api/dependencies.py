import hmac
from typing import Any, Dict
from fastapi import Depends, HTTPException, Request, status

from app.config import Settings, get_settings
from app.database.auth_repository import is_session_active
from app.database.repository import get_user_by_id
from app.services.security import TokenValidationError, decode_access_token

ACCESS_COOKIE_NAME = "vidyamitra_access"
REFRESH_COOKIE_NAME = "vidyamitra_refresh"
CSRF_COOKIE_NAME = "vidyamitra_csrf"
_LOCAL_ADMIN_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


def _normalize_origin(raw: str | None) -> str:
    return (raw or "").strip().rstrip("/")


def require_knowledge_admin(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Restrict knowledge base indexing to a trusted local administrative workflow."""
    origin = _normalize_origin(request.headers.get("Origin"))
    if origin and origin not in settings.cors_origins_list:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Untrusted request origin.",
        )

    configured_token = settings.KNOWLEDGE_ADMIN_TOKEN.strip()
    if not configured_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Knowledge base indexing is restricted to startup or CLI administration.",
        )

    if settings.KNOWLEDGE_INDEX_LOCAL_ONLY:
        client_ip = get_client_ip(request, settings)
        allowed_hosts = set(_LOCAL_ADMIN_HOSTS)
        if settings.APP_ENV.lower() != "production":
            allowed_hosts.add("testclient")
        if client_ip not in allowed_hosts:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Knowledge base indexing is restricted to trusted local hosts.",
            )

    provided_token = request.headers.get("X-Knowledge-Admin-Token", "").strip()
    if not provided_token or not hmac.compare_digest(configured_token, provided_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrative authorization is required for knowledge indexing.",
        )


def get_client_ip(request: Request, settings: Settings) -> str:
    """Return client IP safely, supporting trusted Render/Vercel proxies."""
    direct_ip = request.client.host if request.client else "unknown"
    trusted = {
        item.strip() for item in settings.TRUSTED_PROXIES.split(",") if item.strip()
    }
    if settings.should_trust_proxy_headers or (trusted and direct_ip in trusted):
        forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        if forwarded:
            return forwarded
        real_ip = request.headers.get("X-Real-IP", "").strip()
        if real_ip:
            return real_ip
    return direct_ip


def require_csrf(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Enforce Origin check and double-submit CSRF token validation on state changes."""
    origin = _normalize_origin(request.headers.get("Origin"))
    if origin and origin not in settings.cors_origins_list:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Untrusted request origin.",
        )

    cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
    header_token = request.headers.get("X-CSRF-Token")
    if (
        not cookie_token
        or not header_token
        or not hmac.compare_digest(cookie_token, header_token)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed.",
        )


def get_current_user(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> Dict[str, Any]:
    """Validate HttpOnly JWT access cookie and active SQLite session."""
    token = request.cookies.get(ACCESS_COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    try:
        payload = decode_access_token(token, settings)
        user_id = int(payload["sub"])
        session_id = str(payload["sid"])
    except (TokenValidationError, ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication session.",
        ) from exc

    if not is_session_active(session_id=session_id, user_id=user_id):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is no longer active.",
        )

    user = get_user_by_id(user_id)
    if (
        user is None
        or user["account_status"] != "active"
        or user["is_mobile_verified"] != 1
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is not active.",
        )

    user["session_id"] = session_id
    return user

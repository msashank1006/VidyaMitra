from functools import lru_cache
import os
from pathlib import Path
import re
from typing import List, Optional
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent


def _strip_wrapping_quotes(val: str) -> str:
    cleaned = str(val or "").strip()
    if len(cleaned) >= 2 and (
        (cleaned[0] == '"' and cleaned[-1] == '"')
        or (cleaned[0] == "'" and cleaned[-1] == "'")
    ):
        return cleaned[1:-1].strip()
    return cleaned


class Settings(BaseSettings):
    """Centralized backend configuration loaded from environment variables."""

    APP_NAME: str = "VidyaMitra"
    APP_VERSION: str = "0.1.0"
    APP_ENV: str = "development"
    DEBUG: bool = True
    LOG_LEVEL: str = "INFO"
    BACKEND_CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    FRONTEND_URL: str = ""

    # SQLite & Persistent Turso (libSQL) Database Configuration
    DATABASE_PATH: str = "vidyamitra.db"
    DB_BUSY_TIMEOUT_MS: int = 5000
    TURSO_DATABASE_URL: str = ""
    TURSO_AUTH_TOKEN: str = ""

    # Resume, Document & Avatar Upload Configuration
    UPLOAD_DIR: str = "uploads"
    ASSISTANT_UPLOAD_DIR: str = "uploads/documents"
    MAX_UPLOAD_SIZE_MB: int = 5
    AVATAR_UPLOAD_DIR: str = "uploads/avatars"
    MAX_AVATAR_UPLOAD_SIZE_MB: int = 5

    # GroqCloud AI Configuration
    GROQ_API_KEY: str = ""
    GROQ_MODEL_ID: str = "openai/gpt-oss-120b"
    GROQ_TIMEOUT_SECONDS: float = 30.0
    GROQ_MAX_RETRIES: int = 2

    # Speech-to-Text & Video/Voice Interview Configuration
    GROQ_STT_MODEL_ID: str = "whisper-large-v3-turbo"
    GROQ_STT_TIMEOUT_SECONDS: float = 45.0
    MAX_AUDIO_UPLOAD_SIZE_MB: int = 15
    MAX_VOICE_ANSWER_DURATION_SECONDS: int = 180
    INTERVIEW_RUBRIC_VERSION: str = "v3-semantic-hybrid"
    INTERVIEW_TEMP_AUDIO_DIR: str = "temp_audio"

    # Embeddings & RAG Configuration (supports auto, onnx, local, huggingface_api, lightweight)
    EMBEDDING_MODEL_NAME: str = "sentence-transformers/all-MiniLM-L6-v2"
    EMBEDDING_PROVIDER: str = "auto"
    HUGGINGFACE_API_TOKEN: str = ""
    ONNX_MODEL_REPO: str = "sentence-transformers/all-MiniLM-L6-v2"
    ONNX_MODEL_FILENAME: str = "onnx/model_quint8_avx2.onnx"
    ONNX_CACHE_DIR: str = "../vector_storage/onnx_minilm"
    ONNX_MAX_SEQ_LENGTH: int = 256
    ONNX_BATCH_SIZE: int = 8
    ONNX_INTRA_THREADS: int = 1
    ONNX_INTER_THREADS: int = 1
    RAG_BACKEND: str = "auto"
    CHROMA_PERSIST_DIRECTORY: str = "../vector_storage/chroma_db"
    KNOWLEDGE_BASE_DIR: str = "../knowledge_base"
    RAG_TOP_K: int = 4
    RAG_CHUNK_SIZE_CHARS: int = 650
    RAG_CHUNK_OVERLAP_CHARS: int = 100
    RAG_MIN_SIMILARITY: float = 0.12
    KNOWLEDGE_ADMIN_TOKEN: str = ""
    KNOWLEDGE_INDEX_LOCAL_ONLY: bool = True
    AUTO_INDEX_KNOWLEDGE_ON_STARTUP: bool = False

    # JWT & Session Configuration
    JWT_SECRET_KEY: str = "dev_only_change_me_jwt_secret_key_32_chars_min"
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "vidyamitra-api"
    JWT_AUDIENCE: str = "vidyamitra-client"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = 10

    # OTP & Registration Security
    OTP_HMAC_SECRET: str = "dev_only_change_me_otp_hmac_secret_32_chars_min"
    OTP_EXPIRE_MINUTES: int = 5
    OTP_MAX_ATTEMPTS: int = 5
    OTP_RESEND_COOLDOWN_SECONDS: int = 60
    OTP_RESEND_LIMIT_15M: int = 3
    PENDING_REGISTRATION_TTL_HOURS: int = 24

    # SMS Provider Configuration
    SMS_PROVIDER: str = "test_local"
    SMS_TIMEOUT_SECONDS: float = 5.0
    DEV_SMS_OUTBOX_ENABLED: bool = True
    MSG91_AUTH_KEY: str = ""
    MSG91_TEMPLATE_ID: str = ""
    MSG91_SENDER_ID: str = ""
    MSG91_OTP_API_URL: str = "https://control.msg91.com/api/v5/otp"
    MSG91_WIDGET_ID: str = ""
    MSG91_WIDGET_TOKEN_AUTH: str = ""
    MSG91_WIDGET_VERIFY_URL: str = "https://control.msg91.com/api/v5/widget/verifyAccessToken"

    # Cookie, Proxy & CSRF Configuration
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"
    COOKIE_DOMAIN: str = ""
    CSRF_SECRET: str = "dev_only_change_me_csrf_secret_32_chars_min"
    TRUSTED_PROXIES: str = ""
    TRUST_PROXY_HEADERS: bool = False

    # Authentication Rate Limiting
    AUTH_LOGIN_MAX_ATTEMPTS: int = 5
    AUTH_LOGIN_WINDOW_SECONDS: int = 300
    AUTH_OTP_SEND_MAX_PER_HOUR: int = 8

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator(
        "FRONTEND_URL",
        "TURSO_DATABASE_URL",
        "TURSO_AUTH_TOKEN",
        "GROQ_API_KEY",
        "HUGGINGFACE_API_TOKEN",
        "JWT_SECRET_KEY",
        "OTP_HMAC_SECRET",
        "CSRF_SECRET",
        "MSG91_AUTH_KEY",
        "MSG91_WIDGET_ID",
        "MSG91_WIDGET_TOKEN_AUTH",
        "MSG91_TEMPLATE_ID",
        "MSG91_SENDER_ID",
        "MSG91_WIDGET_VERIFY_URL",
        "MSG91_OTP_API_URL",
        "COOKIE_DOMAIN",
        "KNOWLEDGE_ADMIN_TOKEN",
        mode="before",
    )
    @classmethod
    def _clean_string_setting(cls, v):
        if v is None:
            return ""
        return _strip_wrapping_quotes(v)

    @field_validator("COOKIE_SAMESITE", mode="before")
    @classmethod
    def _validate_cookie_samesite(cls, v):
        cleaned = _strip_wrapping_quotes("" if v is None else str(v)).lower() or "lax"
        if cleaned not in ("lax", "strict", "none"):
            raise ValueError("COOKIE_SAMESITE must be 'lax', 'strict', or 'none'.")
        return cleaned

    @property
    def cors_origins_list(self) -> List[str]:
        """Parse comma-separated CORS origins and normalized FRONTEND_URL."""
        origins = [
            _strip_wrapping_quotes(origin).rstrip("/")
            for origin in self.BACKEND_CORS_ORIGINS.split(",")
            if _strip_wrapping_quotes(origin)
        ]
        fe = self.FRONTEND_URL.strip().rstrip("/")
        if fe and fe not in origins:
            origins.append(fe)
        return origins

    @property
    def local_dev_origin_regex(self) -> Optional[str]:
        """Allow standard local Vite dev/preview ports only in local development."""
        if self.APP_ENV.strip().lower() in ("development", "local"):
            return r"^http://(localhost|127\.0\.0\.1):(517[3-9]|4173)$"
        return None

    def is_origin_allowed(self, origin: str) -> bool:
        """Check whether an Origin header matches configured origins or local Vite dev ports."""
        normalized = _strip_wrapping_quotes(origin).rstrip("/")
        if not normalized:
            return False
        if normalized in self.cors_origins_list:
            return True
        dev_pattern = self.local_dev_origin_regex
        return bool(dev_pattern and re.fullmatch(dev_pattern, normalized))

    @property
    def use_turso(self) -> bool:
        return bool(self.TURSO_DATABASE_URL.strip() and self.TURSO_AUTH_TOKEN.strip())

    @property
    def should_trust_proxy_headers(self) -> bool:
        return bool(
            self.TRUST_PROXY_HEADERS
            or self.TRUSTED_PROXIES.strip() == "*"
            or os.getenv("RENDER", "").strip().lower() == "true"
        )

    @property
    def resolved_database_path(self) -> str:
        """Resolve DATABASE_PATH consistently relative to backend/ regardless of CWD."""
        raw = self.DATABASE_PATH.strip()
        if raw == ":memory:":
            return raw
        path = Path(raw)
        if not path.is_absolute():
            path = BACKEND_ROOT / path
        return str(path.resolve())

    @property
    def resolved_upload_dir(self) -> Path:
        path = Path(self.UPLOAD_DIR.strip())
        if not path.is_absolute():
            path = BACKEND_ROOT / path
        path.mkdir(parents=True, exist_ok=True)
        return path.resolve()

    @property
    def resolved_assistant_upload_dir(self) -> Path:
        path = Path(self.ASSISTANT_UPLOAD_DIR.strip())
        if not path.is_absolute():
            path = BACKEND_ROOT / path
        path.mkdir(parents=True, exist_ok=True)
        return path.resolve()

    @property
    def resolved_avatar_dir(self) -> Path:
        path = Path(self.AVATAR_UPLOAD_DIR.strip())
        if not path.is_absolute():
            path = BACKEND_ROOT / path
        path.mkdir(parents=True, exist_ok=True)
        return path.resolve()

    @property
    def resolved_temp_audio_dir(self) -> Path:
        path = Path(self.INTERVIEW_TEMP_AUDIO_DIR.strip())
        if not path.is_absolute():
            path = BACKEND_ROOT / path
        path.mkdir(parents=True, exist_ok=True)
        return path.resolve()

    @property
    def resolved_chroma_dir(self) -> Path:
        path = Path(self.CHROMA_PERSIST_DIRECTORY.strip())
        if not path.is_absolute():
            path = BACKEND_ROOT / path
        path.mkdir(parents=True, exist_ok=True)
        return path.resolve()

    @property
    def resolved_knowledge_dir(self) -> Path:
        path = Path(self.KNOWLEDGE_BASE_DIR.strip())
        if not path.is_absolute():
            path = BACKEND_ROOT / path
        return path.resolve()

    @property
    def resolved_onnx_cache_dir(self) -> Path:
        path = Path(self.ONNX_CACHE_DIR.strip())
        if not path.is_absolute():
            path = BACKEND_ROOT / path
        path.mkdir(parents=True, exist_ok=True)
        return path.resolve()

    def validate_security_config(self) -> None:
        """Reject insecure or weak authentication settings in production."""
        if self.JWT_ALGORITHM != "HS256":
            raise ValueError("Unsupported JWT_ALGORITHM; only HS256 is permitted.")
        samesite = self.COOKIE_SAMESITE.strip().lower()
        if samesite not in ("lax", "strict", "none"):
            raise ValueError("COOKIE_SAMESITE must be 'lax', 'strict', or 'none'.")
        if samesite == "none" and not self.COOKIE_SECURE:
            raise ValueError("COOKIE_SAMESITE=none requires COOKIE_SECURE=True.")

        if self.APP_ENV.lower() == "production":
            for name, val in (
                ("JWT_SECRET_KEY", self.JWT_SECRET_KEY),
                ("OTP_HMAC_SECRET", self.OTP_HMAC_SECRET),
                ("CSRF_SECRET", self.CSRF_SECRET),
            ):
                if (
                    len(val) < 32
                    or "dev_only" in val.lower()
                    or "replace_with" in val.lower()
                ):
                    raise ValueError(f"{name} must be a strong secret in production.")
            if self.JWT_SECRET_KEY == self.OTP_HMAC_SECRET:
                raise ValueError("OTP_HMAC_SECRET must be distinct from JWT_SECRET_KEY.")
            if not self.COOKIE_SECURE:
                raise ValueError("COOKIE_SECURE must be True in production.")
            provider_mode = self.SMS_PROVIDER.strip().lower()
            if provider_mode in ("test_local", "fake") or self.DEV_SMS_OUTBOX_ENABLED:
                raise ValueError("Test-only SMS settings cannot be enabled in production.")
            if provider_mode == "msg91":
                required_fields = (
                    ("MSG91_AUTH_KEY", self.MSG91_AUTH_KEY),
                    ("MSG91_TEMPLATE_ID", self.MSG91_TEMPLATE_ID),
                )
            elif provider_mode == "msg91_widget":
                required_fields = (
                    ("MSG91_AUTH_KEY", self.MSG91_AUTH_KEY),
                    ("MSG91_WIDGET_ID", self.MSG91_WIDGET_ID),
                    ("MSG91_WIDGET_TOKEN_AUTH", self.MSG91_WIDGET_TOKEN_AUTH),
                )
            else:
                required_fields = ()
            for name, val in required_fields:
                cleaned = val.strip()
                if (
                    not cleaned
                    or cleaned.lower().startswith("your_")
                    or "replace_with" in cleaned.lower()
                ):
                    raise ValueError(
                        f"{name} must be configured when SMS_PROVIDER={provider_mode} in production."
                    )
            if "*" in self.cors_origins_list:
                raise ValueError("Wildcard CORS origins are forbidden with credentials.")
            admin_token = self.KNOWLEDGE_ADMIN_TOKEN.strip()
            if admin_token and (
                len(admin_token) < 32
                or "dev_only" in admin_token.lower()
                or "replace_with" in admin_token.lower()
            ):
                raise ValueError("KNOWLEDGE_ADMIN_TOKEN must be a strong secret when configured in production.")


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()

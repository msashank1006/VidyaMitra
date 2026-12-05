from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Centralized backend configuration loaded from environment variables."""

    APP_NAME: str = "VidyaMitra"
    APP_VERSION: str = "0.1.0"
    APP_ENV: str = "development"
    DEBUG: bool = True
    LOG_LEVEL: str = "INFO"
    BACKEND_CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # SQLite Database Configuration
    DATABASE_PATH: str = "vidyamitra.db"
    DB_BUSY_TIMEOUT_MS: int = 5000

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origins_list(self) -> List[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [
            origin.strip()
            for origin in self.BACKEND_CORS_ORIGINS.split(",")
            if origin.strip()
        ]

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


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()

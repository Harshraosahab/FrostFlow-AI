"""Application configuration loaded from environment variables."""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BACKEND_DIR / ".env")


def _parse_origins(raw_origins: str) -> list[str]:
    """Split a comma-separated CORS origins string into a clean list."""
    return [origin.strip() for origin in raw_origins.split(",") if origin.strip()]


@dataclass(frozen=True)
class Settings:
    """Immutable application settings."""

    app_name: str
    app_env: str
    cors_origins: tuple[str, ...]
    mongodb_uri: str
    database_name: str
    mongodb_connect_timeout_ms: int


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings from environment variables."""
    default_origins = "http://localhost:5173,http://127.0.0.1:5173"
    parsed_origins = _parse_origins(os.getenv("CORS_ORIGINS", default_origins))
    timeout_raw = os.getenv("MONGODB_CONNECT_TIMEOUT_MS", "3000")
    try:
        timeout_ms = max(500, int(timeout_raw))
    except ValueError:
        timeout_ms = 3000

    return Settings(
        app_name=os.getenv("APP_NAME", "FrostFlow AI"),
        app_env=os.getenv("APP_ENV", "development"),
        cors_origins=tuple(parsed_origins),
        mongodb_uri=os.getenv("MONGODB_URI", "mongodb://localhost:27017"),
        database_name=os.getenv("DATABASE_NAME", "frostflow_ai"),
        mongodb_connect_timeout_ms=timeout_ms,
    )

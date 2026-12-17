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


def _parse_int_env(name: str, default: int, minimum: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Immutable application settings."""

    app_name: str
    app_env: str
    cors_origins: tuple[str, ...]
    mongodb_uri: str
    database_name: str
    mongodb_connect_timeout_ms: int
    forecast_horizon_days: int = 7
    forecast_history_default_days: int = 30
    forecast_min_active_days: int = 3
    forecast_min_observations: int = 3
    forecast_min_ml_days: int = 14
    forecast_cache_ttl_seconds: int = 60
    nominatim_base_url: str = "https://nominatim.openstreetmap.org"
    nominatim_user_agent: str = "FrostFlowAI/0.7 (humanitarian-winter-relief-platform)"
    geo_hotspot_min_requests: int = 2
    geo_hotspot_score_threshold: float = 45.0


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings from environment variables."""
    default_origins = "http://localhost:5173,http://127.0.0.1:5173"
    parsed_origins = _parse_origins(os.getenv("CORS_ORIGINS", default_origins))

    return Settings(
        app_name=os.getenv("APP_NAME", "FrostFlow AI"),
        app_env=os.getenv("APP_ENV", "development"),
        cors_origins=tuple(parsed_origins),
        mongodb_uri=os.getenv("MONGODB_URI", "mongodb://localhost:27017"),
        database_name=os.getenv("DATABASE_NAME", "frostflow_ai"),
        mongodb_connect_timeout_ms=_parse_int_env(
            "MONGODB_CONNECT_TIMEOUT_MS", 3000, minimum=500
        ),
        forecast_horizon_days=_parse_int_env("FORECAST_HORIZON_DAYS", 7, minimum=1),
        forecast_history_default_days=_parse_int_env(
            "FORECAST_HISTORY_DEFAULT_DAYS", 30, minimum=7
        ),
        forecast_min_active_days=_parse_int_env(
            "FORECAST_MIN_ACTIVE_DAYS", 3, minimum=1
        ),
        forecast_min_observations=_parse_int_env(
            "FORECAST_MIN_OBSERVATIONS", 3, minimum=1
        ),
        forecast_min_ml_days=_parse_int_env("FORECAST_MIN_ML_DAYS", 14, minimum=10),
        forecast_cache_ttl_seconds=_parse_int_env(
            "FORECAST_CACHE_TTL_SECONDS", 60, minimum=0
        ),
        nominatim_base_url=os.getenv(
            "NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org"
        ).rstrip("/"),
        nominatim_user_agent=os.getenv(
            "NOMINATIM_USER_AGENT",
            "FrostFlowAI/0.7 (humanitarian-winter-relief-platform)",
        ),
        geo_hotspot_min_requests=_parse_int_env(
            "GEO_HOTSPOT_MIN_REQUESTS", 2, minimum=2
        ),
        geo_hotspot_score_threshold=float(
            os.getenv("GEO_HOTSPOT_SCORE_THRESHOLD", "45.0")
        ),
    )

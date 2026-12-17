"""Health check service logic."""

from app.core.config import Settings
from app.schemas.health import HealthResponse


def get_health_status(settings: Settings) -> HealthResponse:
    """Return the current service health status payload."""
    return HealthResponse(
        status="healthy",
        application=settings.app_name,
    )

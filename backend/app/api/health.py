"""Health check API endpoint."""

from fastapi import APIRouter, Depends, status

from app.core.config import Settings, get_settings
from app.schemas.health import HealthResponse
from app.services.health_service import get_health_status

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Service health check",
)
def read_health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Verify the backend service is running and responsive."""
    return get_health_status(settings)

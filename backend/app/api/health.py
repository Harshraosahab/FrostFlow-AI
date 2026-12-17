"""Health check API endpoints."""

from fastapi import APIRouter, Depends, status

from app.core.config import Settings, get_settings
from app.core.database import DatabaseManager, get_db_manager
from app.schemas.error import ErrorResponse
from app.schemas.health import DatabaseHealthResponse, HealthResponse
from app.services.health_service import get_database_health, get_health_status

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Service and database health check",
    description="Verify the FastAPI application is running and report current MongoDB connectivity.",
)
async def read_health(
    settings: Settings = Depends(get_settings),
    db_manager: DatabaseManager = Depends(get_db_manager),
) -> HealthResponse:
    """Verify the backend service is running and report database connectivity."""
    return await get_health_status(settings, db_manager)


@router.get(
    "/health/db",
    response_model=DatabaseHealthResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ErrorResponse,
            "description": "MongoDB is unreachable or ping failed.",
        }
    },
    summary="Database connectivity check",
    description="Ping MongoDB directly and return 503 if the database is unreachable.",
)
async def read_database_health(
    db_manager: DatabaseManager = Depends(get_db_manager),
) -> DatabaseHealthResponse:
    """Verify active MongoDB connectivity."""
    return await get_database_health(db_manager)

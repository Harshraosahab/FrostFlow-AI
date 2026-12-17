"""Health check service logic."""

from fastapi import status

from app.core.config import Settings
from app.core.database import DatabaseManager
from app.core.exceptions import AppException
from app.schemas.health import DatabaseHealthResponse, HealthResponse


async def get_health_status(
    settings: Settings, db_manager: DatabaseManager
) -> HealthResponse:
    """Return top-level API health along with live database reachability."""
    is_db_connected = await db_manager.ping()
    return HealthResponse(
        status="healthy" if is_db_connected else "degraded",
        application=settings.app_name,
        database="connected" if is_db_connected else "disconnected",
    )


async def get_database_health(db_manager: DatabaseManager) -> DatabaseHealthResponse:
    """Return connected database status or raise 503 if unreachable."""
    is_db_connected = await db_manager.ping()
    if not is_db_connected:
        raise AppException(
            detail="Database connection test failed.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="database_unavailable",
        )
    return DatabaseHealthResponse(
        status="connected",
        database=db_manager.database_name,
    )

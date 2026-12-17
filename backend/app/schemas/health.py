"""Health check response schemas."""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Response model for top-level service and database health checks."""

    status: Literal["healthy", "degraded"]
    application: str
    database: Literal["connected", "disconnected"]


class DatabaseHealthResponse(BaseModel):
    """Response model for dedicated database connectivity checks."""

    status: Literal["connected"]
    database: str

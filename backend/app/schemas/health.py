"""Health check response schema."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Response model for service health status checks."""

    status: str
    application: str

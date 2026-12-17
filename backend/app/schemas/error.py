"""Structured API error response schema."""

from pydantic import BaseModel


class ErrorResponse(BaseModel):
    """Standardized error payload returned by API exception handlers."""

    detail: str
    error_code: str

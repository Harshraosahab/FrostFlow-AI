"""Pydantic schemas for allocation records (storage and retrieval only in Part 3)."""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import strip_text


class AllocationStatus(str, Enum):
    """Allowed statuses for stored allocation records."""

    PENDING = "pending"
    APPROVED = "approved"
    CANCELLED = "cancelled"


class AllocationCreate(BaseModel):
    """Payload to record an allocation entry referencing an existing request and inventory item."""

    request_id: str = Field(..., min_length=1, max_length=64)
    inventory_id: str = Field(..., min_length=1, max_length=64)
    allocated_quantity: int = Field(..., gt=0, le=1_000_000)
    status: AllocationStatus = AllocationStatus.PENDING

    @field_validator("request_id", "inventory_id", mode="before")
    @classmethod
    def _clean_ids(cls, value: str) -> str:
        if isinstance(value, str):
            return strip_text(value) or ""
        return value


class AllocationResponse(BaseModel):
    """Public allocation record representation."""

    id: str
    request_id: str
    inventory_id: str
    allocated_quantity: int
    status: AllocationStatus
    created_at: datetime
    updated_at: datetime


class AllocationListResponse(BaseModel):
    """Paginated list of allocation records."""

    items: list[AllocationResponse]
    total: int
    limit: int
    offset: int

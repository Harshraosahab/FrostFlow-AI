"""Pydantic schemas and domain enums for relief requests."""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import strip_text


class ReliefCategory(str, Enum):
    """Allowed winter relief supply categories."""

    BLANKETS = "blankets"
    FOOD = "food"
    WINTER_CLOTHING = "winter_clothing"
    MEDICAL_KITS = "medical_kits"
    OTHER = "other"


class ReliefPriority(str, Enum):
    """Allowed urgency priority levels."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ReliefStatus(str, Enum):
    """Allowed lifecycle statuses for relief requests."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    FULFILLED = "fulfilled"


class ReliefRequestCreate(BaseModel):
    """Payload to create a new relief request."""

    requester_name: str = Field(..., min_length=2, max_length=120)
    location: str = Field(..., min_length=2, max_length=160)
    category: ReliefCategory
    quantity: int = Field(..., gt=0, le=1_000_000)
    unit: str = Field(default="units", min_length=1, max_length=40)
    priority: ReliefPriority
    description: str = Field(..., min_length=5, max_length=2000)

    @field_validator("requester_name", "location", "unit", "description", mode="before")
    @classmethod
    def _clean_strings(cls, value: str) -> str:
        if isinstance(value, str):
            return strip_text(value) or ""
        return value


class ReliefRequestUpdate(BaseModel):
    """Payload to partially update an existing relief request."""

    requester_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    location: Optional[str] = Field(default=None, min_length=2, max_length=160)
    category: Optional[ReliefCategory] = None
    quantity: Optional[int] = Field(default=None, gt=0, le=1_000_000)
    unit: Optional[str] = Field(default=None, min_length=1, max_length=40)
    priority: Optional[ReliefPriority] = None
    description: Optional[str] = Field(default=None, min_length=5, max_length=2000)
    status: Optional[ReliefStatus] = None

    @field_validator("requester_name", "location", "unit", "description", mode="before")
    @classmethod
    def _clean_optional_strings(cls, value: Optional[str]) -> Optional[str]:
        return strip_text(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def _require_any_field(self) -> "ReliefRequestUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided for update.")
        return self


class ReliefRequestResponse(BaseModel):
    """Public relief request representation."""

    id: str
    requester_name: str
    location: str
    category: ReliefCategory
    quantity: int
    unit: str
    priority: ReliefPriority
    description: str
    status: ReliefStatus
    created_at: datetime
    updated_at: datetime


class ReliefRequestListResponse(BaseModel):
    """Paginated list of relief requests."""

    items: list[ReliefRequestResponse]
    total: int
    limit: int
    offset: int

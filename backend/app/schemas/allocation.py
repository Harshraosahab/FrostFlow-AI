"""Pydantic schemas for allocation records, recommendations, commits, and releases."""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import strip_text
from app.schemas.relief_request import ReliefCategory, ReliefPriority, ReliefStatus


class AllocationStatus(str, Enum):
    """Allowed lifecycle statuses for stored allocation records."""

    # Part 6 intelligent allocation lifecycle
    RECOMMENDED = "recommended"
    RESERVING = "reserving"
    RESERVED = "reserved"
    FAILED = "failed"
    RELEASING = "releasing"
    RELEASED = "released"
    # Part 3 basic record statuses preserved for backwards compatibility
    PENDING = "pending"
    APPROVED = "approved"
    CANCELLED = "cancelled"


class RecommendationOutcome(str, Enum):
    """Outcome states returned by POST /api/allocations/recommend."""

    RECOMMENDED = "recommended"
    INSUFFICIENT_STOCK = "insufficient_stock"
    ALREADY_ALLOCATED = "already_allocated"
    NOT_ELIGIBLE = "not_eligible"


class AllocationCreate(BaseModel):
    """Part 3 basic payload to record an allocation link without stock reservation."""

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


class AllocationRecommendRequest(BaseModel):
    """Optional scope selector for POST /api/allocations/recommend."""

    request_id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    request_ids: Optional[list[str]] = Field(default=None, max_length=200)

    @field_validator("request_id", mode="before")
    @classmethod
    def _clean_request_id(cls, value: Optional[str]) -> Optional[str]:
        return strip_text(value) if isinstance(value, str) else value


class ScoreBreakdown(BaseModel):
    """Transparent breakdown of an allocation recommendation score."""

    priority_score: float = Field(..., ge=0.0, le=60.0)
    waiting_time_score: float = Field(..., ge=0.0, le=15.0)
    stock_coverage_score: float = Field(..., ge=0.0, le=25.0)
    total_score: float = Field(..., ge=0.0, le=100.0)


class AllocationRecommendationItem(BaseModel):
    """Single explainable recommendation produced by the allocation engine."""

    request_id: str
    requester_name: str
    request_location: str
    category: ReliefCategory
    requested_quantity: int
    unit: str
    priority: ReliefPriority
    request_status: ReliefStatus
    waiting_hours: float = Field(..., ge=0.0)
    matching_inventory_id: Optional[str] = None
    matching_inventory_name: Optional[str] = None
    matching_inventory_location: Optional[str] = None
    physical_quantity: Optional[int] = None
    reserved_quantity: Optional[int] = None
    available_unreserved_quantity: Optional[int] = None
    recommended_quantity: int = Field(..., ge=0)
    shortage_quantity: int = Field(..., ge=0)
    score: float = Field(..., ge=0.0, le=100.0)
    score_breakdown: ScoreBreakdown
    allocation_status: RecommendationOutcome
    explanation: str
    existing_allocation_id: Optional[str] = None


class AllocationRecommendResponse(BaseModel):
    """Response model for POST /api/allocations/recommend."""

    generated_at: datetime
    total_evaluated: int
    eligible_count: int
    recommended_count: int
    insufficient_stock_count: int
    already_allocated_count: int
    not_eligible_count: int
    recommendations: list[AllocationRecommendationItem]


class AllocationCommitRequest(BaseModel):
    """Explicit confirmation payload for POST /api/allocations/commit."""

    request_id: str = Field(..., min_length=1, max_length=64)
    inventory_id: str = Field(..., min_length=1, max_length=64)
    allocated_quantity: int = Field(..., gt=0, le=1_000_000)
    confirm: bool = Field(
        ...,
        description="Must be true to explicitly confirm stock reservation.",
    )
    idempotency_key: Optional[str] = Field(default=None, min_length=1, max_length=128)

    @field_validator("request_id", "inventory_id", "idempotency_key", mode="before")
    @classmethod
    def _clean_fields(cls, value: Optional[str]) -> Optional[str]:
        if isinstance(value, str):
            stripped = strip_text(value)
            return stripped if stripped else None
        return value


class AllocationResponse(BaseModel):
    """Public allocation record representation."""

    id: str
    request_id: str
    inventory_id: str
    allocated_quantity: int
    status: AllocationStatus
    reservation_token: Optional[str] = None
    failure_reason: Optional[str] = None
    released_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class AllocationCommitResponse(BaseModel):
    """Response returned by POST /api/allocations/commit."""

    allocation: AllocationResponse
    inventory_available_quantity: int
    inventory_reserved_quantity: int
    inventory_unreserved_quantity: int
    idempotent_replay: bool = False


class AllocationReleaseResponse(BaseModel):
    """Response returned by POST /api/allocations/{allocation_id}/release."""

    allocation: AllocationResponse
    released_quantity: int
    inventory_available_quantity: int
    inventory_reserved_quantity: int
    inventory_unreserved_quantity: int


class AllocationListResponse(BaseModel):
    """Paginated list of allocation records."""

    items: list[AllocationResponse]
    total: int
    limit: int
    offset: int

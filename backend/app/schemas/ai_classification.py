"""Pydantic schemas for AI-powered relief request classification endpoints."""

from typing import Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.relief_request import (
    ReliefCategory,
    ReliefPriority,
    ReliefRequestResponse,
)


class ClassifyRequest(BaseModel):
    """Natural-language relief request input for classification."""

    message: str = Field(..., min_length=5, max_length=2000)

    @field_validator("message")
    @classmethod
    def _ensure_non_blank(cls, value: str) -> str:
        if not value or not value.strip() or len(value.strip()) < 5:
            raise ValueError("Message must contain at least 5 non-whitespace characters.")
        return value


class ExtractedItem(BaseModel):
    """Structured item and quantity extracted from a natural-language request."""

    item_name: str
    category: str
    quantity: Optional[int] = None
    unit: str = "units"
    raw_text: str
    confidence: float = Field(..., ge=0.0, le=1.0)


class FieldConfidence(BaseModel):
    """Confidence scores for individual extracted fields."""

    category: float = Field(..., ge=0.0, le=1.0)
    quantity: float = Field(..., ge=0.0, le=1.0)
    location: float = Field(..., ge=0.0, le=1.0)
    priority: float = Field(..., ge=0.0, le=1.0)


class ClassificationResponse(BaseModel):
    """Structured classification output returned by POST /api/ai/classify."""

    original_message: str
    category: str
    detected_categories: list[str]
    primary_db_category: ReliefCategory
    items: list[ExtractedItem]
    location: Optional[str] = None
    priority: str
    priority_level: ReliefPriority
    confidence: float = Field(..., ge=0.0, le=1.0)
    field_confidence: FieldConfidence
    needs_review: bool
    review_reasons: list[str]
    classification_method: str


class ClassifyAndCreateRequest(BaseModel):
    """Payload to classify a message and persist the validated relief request."""

    message: str = Field(..., min_length=5, max_length=2000)
    requester_name: str = Field(
        default="AI Assisted Intake", min_length=2, max_length=120
    )
    location: Optional[str] = Field(default=None, min_length=2, max_length=160)
    category: Optional[ReliefCategory] = None
    quantity: Optional[int] = Field(default=None, gt=0, le=1_000_000)
    unit: Optional[str] = Field(default=None, min_length=1, max_length=40)
    priority: Optional[ReliefPriority] = None
    description: Optional[str] = Field(default=None, min_length=5, max_length=2000)
    idempotency_key: Optional[str] = Field(default=None, min_length=1, max_length=128)

    @field_validator("message")
    @classmethod
    def _ensure_non_blank_message(cls, value: str) -> str:
        if not value or not value.strip() or len(value.strip()) < 5:
            raise ValueError("Message must contain at least 5 non-whitespace characters.")
        return value

    @field_validator(
        "requester_name", "location", "unit", "description", "idempotency_key", mode="before"
    )
    @classmethod
    def _strip_optional_fields(cls, value: Optional[str]) -> Optional[str]:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped if stripped else None
        return value


class ClassifyAndCreateResponse(BaseModel):
    """Combined response containing the stored relief request and classification output."""

    request: ReliefRequestResponse
    classification: ClassificationResponse
    idempotent_replay: bool = False

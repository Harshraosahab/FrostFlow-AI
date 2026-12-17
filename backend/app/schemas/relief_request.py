"""Pydantic schemas and domain enums for relief requests."""

import math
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


class LocationPrecision(str, Enum):
    """Granularity of geographic coordinates."""

    EXACT = "exact"
    LOCALITY = "locality"
    CITY = "city"
    DISTRICT = "district"
    UNKNOWN = "unknown"


class LocationSource(str, Enum):
    """Provenance of stored geographic coordinates."""

    MANUAL_VERIFIED = "manual_verified"
    GEOCODING_PROVIDER = "geocoding_provider"
    IMPORTED_VERIFIED = "imported_verified"
    NOT_GEOCODED = "not_geocoded"


def normalize_location_text(value: str) -> str:
    """Normalize a location label into a consistent lowercase grouping key."""
    return " ".join(value.strip().split()).lower()


def _validate_finite_coord(value: Optional[float]) -> Optional[float]:
    if value is not None and not math.isfinite(value):
        raise ValueError("Coordinate must be a finite number.")
    return value


class ReliefRequestCreate(BaseModel):
    """Payload to create a new relief request."""

    requester_name: str = Field(..., min_length=2, max_length=120)
    location: str = Field(..., min_length=2, max_length=160)
    category: ReliefCategory
    quantity: int = Field(..., gt=0, le=1_000_000)
    unit: str = Field(default="units", min_length=1, max_length=40)
    priority: ReliefPriority
    description: str = Field(..., min_length=5, max_length=2000)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    location_precision: Optional[LocationPrecision] = None
    location_source: Optional[LocationSource] = None
    location_verified: Optional[bool] = None

    @field_validator("requester_name", "location", "unit", "description", mode="before")
    @classmethod
    def _clean_strings(cls, value: str) -> str:
        if isinstance(value, str):
            return strip_text(value) or ""
        return value

    @field_validator("latitude", "longitude")
    @classmethod
    def _check_finite(cls, value: Optional[float]) -> Optional[float]:
        return _validate_finite_coord(value)

    @model_validator(mode="after")
    def _validate_coordinate_pair(self) -> "ReliefRequestCreate":
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Both latitude and longitude must be provided together.")
        return self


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
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    location_precision: Optional[LocationPrecision] = None
    location_source: Optional[LocationSource] = None
    location_verified: Optional[bool] = None

    @field_validator("requester_name", "location", "unit", "description", mode="before")
    @classmethod
    def _clean_optional_strings(cls, value: Optional[str]) -> Optional[str]:
        return strip_text(value) if isinstance(value, str) else value

    @field_validator("latitude", "longitude")
    @classmethod
    def _check_finite(cls, value: Optional[float]) -> Optional[float]:
        return _validate_finite_coord(value)

    @model_validator(mode="after")
    def _require_any_field(self) -> "ReliefRequestUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided for update.")
        if ("latitude" in self.model_fields_set) != ("longitude" in self.model_fields_set):
            raise ValueError("Both latitude and longitude must be updated together.")
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Both latitude and longitude must be provided together.")
        return self


class ReliefRequestResponse(BaseModel):
    """Public relief request representation."""

    id: str
    requester_name: str
    location: str
    location_text: Optional[str] = None
    normalized_location: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location_source: LocationSource = LocationSource.NOT_GEOCODED
    location_precision: LocationPrecision = LocationPrecision.UNKNOWN
    location_verified: bool = False
    geocoded_at: Optional[datetime] = None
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

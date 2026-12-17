"""Pydantic schemas for geocoding, location verification, and geographic analytics."""

import math
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.analytics import TrendDirection
from app.schemas.common import strip_text
from app.schemas.relief_request import (
    LocationPrecision,
    LocationSource,
    ReliefCategory,
    ReliefPriority,
    ReliefStatus,
)


class PriorityBreakdown(BaseModel):
    """Request counts by priority tier."""

    critical: int = Field(default=0, ge=0)
    high: int = Field(default=0, ge=0)
    medium: int = Field(default=0, ge=0)
    low: int = Field(default=0, ge=0)


class CategoryQuantityItem(BaseModel):
    """Requested volume summary for one supply category within a location."""

    category: ReliefCategory
    quantity: int = Field(..., ge=0)
    request_count: int = Field(..., ge=0)


class GeocodeRequest(BaseModel):
    """Input payload for POST /api/geo/geocode."""

    location_query: str = Field(..., min_length=2, max_length=200)

    @field_validator("location_query", mode="before")
    @classmethod
    def _clean_query(cls, value: str) -> str:
        if isinstance(value, str):
            return strip_text(value) or ""
        return value


class GeocodeCandidate(BaseModel):
    """Single geocoding match returned for human review."""

    display_name: str
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    precision: LocationPrecision
    source: LocationSource = LocationSource.GEOCODING_PROVIDER
    osm_type: Optional[str] = None
    importance: Optional[float] = None


class GeocodeResponse(BaseModel):
    """Response model for POST /api/geo/geocode."""

    query: str
    status: str  # resolved | ambiguous | not_found | provider_unavailable
    ambiguous: bool
    cached: bool = False
    provider: str = "openstreetmap_nominatim"
    provider_available: bool = True
    candidates: list[GeocodeCandidate]
    message: str


class LocationVerificationUpdate(BaseModel):
    """Payload for PATCH /api/geo/requests/{request_id}/location."""

    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    location_precision: LocationPrecision = LocationPrecision.CITY
    location_source: LocationSource = LocationSource.GEOCODING_PROVIDER
    location_verified: bool = True
    normalized_location: Optional[str] = Field(default=None, min_length=2, max_length=160)

    @field_validator("latitude", "longitude")
    @classmethod
    def _ensure_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Coordinate must be a finite number.")
        return value

    @field_validator("normalized_location", mode="before")
    @classmethod
    def _clean_norm(cls, value: Optional[str]) -> Optional[str]:
        return strip_text(value) if isinstance(value, str) else value


class GeoOverviewResponse(BaseModel):
    """Summary geographic metrics for GET /api/geo/overview."""

    generated_at: datetime
    total_matching_requests: int = Field(..., ge=0)
    located_requests_count: int = Field(..., ge=0)
    unlocated_requests_count: int = Field(..., ge=0)
    awaiting_verification_count: int = Field(..., ge=0)
    hotspot_count: int = Field(..., ge=0)
    critical_located_count: int = Field(..., ge=0)
    shortage_locations_count: int = Field(..., ge=0)


class RegionalDemandItem(BaseModel):
    """Regional demand aggregation for one normalized location."""

    location_key: str
    display_name: str
    request_count: int = Field(..., ge=0)
    total_demand: int = Field(..., ge=0)
    priority_breakdown: PriorityBreakdown
    main_categories: list[CategoryQuantityItem]
    dominant_category: Optional[ReliefCategory] = None
    demand_trend: TrendDirection
    trend_explanation: str
    has_coordinates: bool
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location_precision: LocationPrecision = LocationPrecision.UNKNOWN
    location_verified: bool = False
    located_requests_count: int = Field(default=0, ge=0)
    verified_requests_count: int = Field(default=0, ge=0)
    hotspot_score: float = Field(default=0.0, ge=0.0, le=100.0)
    is_hotspot: bool = False


class RegionalDemandResponse(BaseModel):
    """Response model for GET /api/geo/locations."""

    generated_at: datetime
    total_locations: int
    locations: list[RegionalDemandItem]


class HotspotScoreBreakdown(BaseModel):
    """Deterministic component breakdown for a geographic hotspot score."""

    volume_score: float = Field(..., ge=0.0, le=30.0)
    quantity_score: float = Field(..., ge=0.0, le=25.0)
    severity_score: float = Field(..., ge=0.0, le=35.0)
    growth_score: float = Field(..., ge=0.0, le=10.0)
    total_score: float = Field(..., ge=0.0, le=100.0)


class GeoHotspotItem(BaseModel):
    """Hotspot evaluation for a normalized geographic location."""

    location_key: str
    display_name: str
    request_count: int
    total_demand: int
    priority_breakdown: PriorityBreakdown
    hotspot_score: float = Field(..., ge=0.0, le=100.0)
    is_hotspot: bool
    score_breakdown: HotspotScoreBreakdown
    explanation: str
    has_coordinates: bool
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class GeoHotspotsResponse(BaseModel):
    """Response model for GET /api/geo/hotspots."""

    generated_at: datetime
    min_requests_threshold: int
    score_threshold: float
    hotspot_count: int
    hotspots: list[GeoHotspotItem]


class GeoShortageItem(BaseModel):
    """Defensible regional demand vs. explicitly located inventory comparison."""

    location_key: str
    display_name: str
    total_demand: int
    inventory_available: bool
    matched_inventory_count: int = 0
    physical_quantity: int = 0
    reserved_quantity: int = 0
    available_unreserved_quantity: int = 0
    potential_shortage: int = 0
    potential_surplus: int = 0
    supply_status: str  # sufficient | potential_shortage | supply_info_unavailable
    note: str


class GeoShortagesResponse(BaseModel):
    """Response model for GET /api/geo/shortages."""

    generated_at: datetime
    shortage_locations_count: int
    unavailable_locations_count: int
    items: list[GeoShortageItem]


class GeoMapMarker(BaseModel):
    """Map-ready location marker (strictly valid coordinates only)."""

    location_key: str
    display_name: str
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    location_precision: LocationPrecision
    location_verified: bool
    request_count: int
    total_demand: int
    priority_breakdown: PriorityBreakdown
    dominant_priority: ReliefPriority
    main_categories: list[CategoryQuantityItem]
    hotspot_score: float
    is_hotspot: bool
    hotspot_explanation: str
    shortage_info: GeoShortageItem
    sample_request_ids: list[str]


class UnlocatedRequestItem(BaseModel):
    """Request missing valid coordinates, surfaced outside the map markers."""

    id: str
    requester_name: str
    location_text: str
    normalized_location: str
    priority: ReliefPriority
    category: ReliefCategory
    quantity: int
    unit: str
    status: ReliefStatus
    location_source: LocationSource
    location_precision: LocationPrecision
    location_verified: bool
    created_at: datetime


class GeoMapDataResponse(BaseModel):
    """Combined map-ready markers and unlocated requests for GET /api/geo/map-data."""

    generated_at: datetime
    marker_count: int
    unlocated_count: int
    markers: list[GeoMapMarker]
    unlocated_requests: list[UnlocatedRequestItem]

"""Cloud integration status and anonymized analytics snapshot schemas."""

from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.analytics import (
    DataSourceMode,
    DataSufficiencyStatus,
    ModelEvaluationMetrics,
    ReliabilityLabel,
    TrendDirection,
)
from app.schemas.geo import HotspotScoreBreakdown, PriorityBreakdown
from app.schemas.relief_request import LocationPrecision, ReliefCategory


class CloudServiceStatus(BaseModel):
    """Non-sensitive configuration and check status for a single AWS service."""

    configured: bool
    status: Literal[
        "disabled",
        "not_configured",
        "configured_unverified",
        "not_checked",
        "connected",
        "unavailable",
        "error",
    ]
    checked: bool = False
    message: str


class CloudServicesStatus(BaseModel):
    """Per-service AWS status summary."""

    model_config = ConfigDict(populate_by_name=True)

    s3: CloudServiceStatus
    sns: CloudServiceStatus
    lambda_function: CloudServiceStatus = Field(..., alias="lambda")


class CloudStatusResponse(BaseModel):
    """Structured, non-sensitive response for GET /api/cloud/status."""

    enabled: bool
    status: Literal[
        "disabled",
        "misconfigured",
        "credentials_missing",
        "configured_unverified",
        "connected",
        "unavailable",
    ]
    region: Optional[str] = None
    profile_configured: bool
    configuration_complete: bool
    configuration_issues: list[str]
    credentials_available: Optional[bool] = None
    credentials_check: Literal["not_performed", "available", "missing", "error"]
    connectivity_verified: bool
    services: CloudServicesStatus
    checks_not_performed: list[str]
    message: str


# --- Part 8.2: Anonymized Cloud Snapshot Schemas ---


class CloudSnapshotCreateRequest(BaseModel):
    """Input payload for POST /api/cloud/snapshots (no bucket/key parameters accepted)."""

    model_config = ConfigDict(extra="forbid")

    source: DataSourceMode = DataSourceMode.LIVE_DATABASE
    history_days: int = Field(default=30, ge=7, le=180)


class SnapshotDateRange(BaseModel):
    """Inclusive UTC date range covered by the snapshot."""

    start_date: date
    end_date: date


class SnapshotPrivacyMetadata(BaseModel):
    """Explicit record of PII and coordinate exclusions applied to the snapshot."""

    anonymized: Literal[True] = True
    pii_excluded: Literal[True] = True
    exact_coordinates_excluded: Literal[True] = True
    excluded_fields: list[str]


class SnapshotCategoryDemand(BaseModel):
    """Aggregated demand summary for one supply category."""

    category: ReliefCategory
    total_demand: int = Field(..., ge=0)
    request_count: int = Field(..., ge=0)
    active_days: int = Field(..., ge=0)
    daily_average: float = Field(..., ge=0.0)


class SnapshotDailyCategoryPoint(BaseModel):
    """Compact daily demand aggregate per category."""

    category: ReliefCategory
    quantity: int = Field(..., ge=0)
    request_count: int = Field(..., ge=0)


class SnapshotDailyDemandPoint(BaseModel):
    """Aggregated daily historical demand across categories."""

    date: date
    total_quantity: int = Field(..., ge=0)
    total_request_count: int = Field(..., ge=0)
    by_category: list[SnapshotDailyCategoryPoint]


class SnapshotCategoryForecast(BaseModel):
    """Anonymized forecast summary for one supply category."""

    category: ReliefCategory
    total_predicted_demand: int = Field(..., ge=0)
    recent_trend: TrendDirection
    forecasting_method: str
    data_sufficiency: DataSufficiencyStatus
    reliability: ReliabilityLabel
    evaluation_metrics: Optional[ModelEvaluationMetrics] = None
    potential_shortage: Optional[int] = Field(default=None, ge=0)
    potential_surplus: Optional[int] = Field(default=None, ge=0)


class SnapshotForecastSummary(BaseModel):
    """Executive forecast summary bundled inside the analytics snapshot."""

    horizon_days: int = Field(..., ge=1)
    forecast_period_start: date
    forecast_period_end: date
    total_historical_demand: int = Field(..., ge=0)
    total_predicted_demand: int = Field(..., ge=0)
    increasing_demand_categories: list[ReliefCategory]
    decreasing_demand_categories: list[ReliefCategory]
    stable_demand_categories: list[ReliefCategory]
    insufficient_data_categories: list[ReliefCategory]
    highest_predicted_demand_categories: list[ReliefCategory]
    overall_reliability: ReliabilityLabel
    data_sufficiency_summary: str
    categories: list[SnapshotCategoryForecast]


class SnapshotGeographicAggregate(BaseModel):
    """Regional demand aggregate with exact coordinates intentionally excluded."""

    location_key: str
    display_name: str
    request_count: int = Field(..., ge=0)
    total_demand: int = Field(..., ge=0)
    priority_breakdown: PriorityBreakdown
    dominant_category: Optional[ReliefCategory] = None
    demand_trend: TrendDirection
    location_precision: LocationPrecision
    location_verified: bool
    hotspot_score: float = Field(..., ge=0.0, le=100.0)
    is_hotspot: bool


class SnapshotHotspotItem(BaseModel):
    """Regional hotspot evaluation without exact individual coordinates."""

    location_key: str
    display_name: str
    request_count: int = Field(..., ge=0)
    total_demand: int = Field(..., ge=0)
    priority_breakdown: PriorityBreakdown
    hotspot_score: float = Field(..., ge=0.0, le=100.0)
    is_hotspot: bool
    score_breakdown: HotspotScoreBreakdown
    explanation: str


class SnapshotHotspotsSummary(BaseModel):
    """Aggregated hotspot section for a snapshot."""

    min_requests_threshold: int = Field(..., ge=1)
    score_threshold: float = Field(..., ge=0.0)
    hotspot_count: int = Field(..., ge=0)
    items: list[SnapshotHotspotItem]


class SnapshotShortageItem(BaseModel):
    """Location-matched supply shortage summary."""

    location_key: str
    display_name: str
    total_demand: int = Field(..., ge=0)
    inventory_available: bool
    physical_quantity: int = Field(..., ge=0)
    reserved_quantity: int = Field(..., ge=0)
    available_unreserved_quantity: int = Field(..., ge=0)
    potential_shortage: int = Field(..., ge=0)
    potential_surplus: int = Field(..., ge=0)
    supply_status: str
    note: str


class SnapshotShortagesSummary(BaseModel):
    """Aggregated shortage section for a snapshot."""

    shortage_locations_count: int = Field(..., ge=0)
    unavailable_locations_count: int = Field(..., ge=0)
    items: list[SnapshotShortageItem]


class AnalyticsSnapshot(BaseModel):
    """Validated, anonymized demand & geographic analytics snapshot stored in S3."""

    model_config = ConfigDict(extra="forbid")

    snapshot_id: str
    created_at: datetime
    schema_version: str
    data_source: Literal["live_database", "demonstration_dataset"]
    is_demonstration_data: bool
    date_range: SnapshotDateRange
    total_request_count: int = Field(..., ge=0)
    total_demand: int = Field(..., ge=0)
    demand_by_category: list[SnapshotCategoryDemand]
    priority_counts: Optional[PriorityBreakdown] = None
    daily_historical_demand: list[SnapshotDailyDemandPoint]
    forecast_summary: Optional[SnapshotForecastSummary] = None
    geographic_aggregates: Optional[list[SnapshotGeographicAggregate]] = None
    regional_hotspots: Optional[SnapshotHotspotsSummary] = None
    regional_shortages: Optional[SnapshotShortagesSummary] = None
    unavailable_sections: list[str]
    privacy: SnapshotPrivacyMetadata


class CloudSnapshotUploadResponse(BaseModel):
    """Response returned by POST /api/cloud/snapshots after S3 confirms upload."""

    snapshot_id: str
    object_key: str
    created_at: datetime
    uploaded_at: datetime
    schema_version: str
    data_source: Literal["live_database", "demonstration_dataset"]
    is_demonstration_data: bool
    status: Literal["uploaded"] = "uploaded"
    size_bytes: int = Field(..., ge=0)
    etag: Optional[str] = None
    server_side_encryption: str
    message: str


class CloudSnapshotSummary(BaseModel):
    """Metadata-only summary for a snapshot returned by GET /api/cloud/snapshots."""

    snapshot_id: str
    object_key: str
    created_at: Optional[datetime] = None
    last_modified: Optional[datetime] = None
    size_bytes: int = Field(..., ge=0)
    etag: Optional[str] = None
    data_source: Optional[Literal["live_database", "demonstration_dataset"]] = None


class CloudSnapshotListResponse(BaseModel):
    """Paginated response returned by GET /api/cloud/snapshots."""

    items: list[CloudSnapshotSummary]
    count: int = Field(..., ge=0)
    next_token: Optional[str] = None
    truncated: bool = False


# --- Part 8.3: Lambda Processed Snapshot Schemas ---


class ProcessedCategoryDemand(BaseModel):
    """Category demand metric with share of total demand computed by Lambda."""

    category: str
    total_demand: int = Field(..., ge=0)
    request_count: int = Field(..., ge=0)
    active_days: Optional[int] = Field(default=None, ge=0)
    daily_average: Optional[float] = Field(default=None, ge=0.0)
    share_of_total_demand_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)


class ProcessedPriorityCounts(BaseModel):
    """Priority tier counts preserved without inventing missing values."""

    critical: Optional[int] = Field(default=None, ge=0)
    high: Optional[int] = Field(default=None, ge=0)
    medium: Optional[int] = Field(default=None, ge=0)
    low: Optional[int] = Field(default=None, ge=0)


class ProcessedPriorityPercentages(BaseModel):
    """Priority tier shares; null when total counted is zero or missing."""

    critical: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    high: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    medium: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    low: Optional[float] = Field(default=None, ge=0.0, le=100.0)


class ProcessedPriorityDistribution(BaseModel):
    """Priority distribution block produced by Lambda."""

    counts: ProcessedPriorityCounts
    total_counted: int = Field(..., ge=0)
    percentages: ProcessedPriorityPercentages


class ProcessedDailyDemandSummary(BaseModel):
    """Daily historical demand summary produced by Lambda."""

    days_count: int = Field(..., ge=0)
    active_days_count: int = Field(..., ge=0)
    total_quantity: Optional[int] = Field(default=None, ge=0)
    total_request_count: Optional[int] = Field(default=None, ge=0)
    average_daily_quantity: Optional[float] = Field(default=None, ge=0.0)
    peak_day: Optional[str] = None
    peak_day_quantity: Optional[int] = Field(default=None, ge=0)


class ProcessedForecastSummary(BaseModel):
    """Forecast summary extracted from a raw snapshot when available."""

    available: bool = True
    horizon_days: Optional[int] = None
    forecast_period_start: Optional[str] = None
    forecast_period_end: Optional[str] = None
    total_historical_demand: Optional[int] = None
    total_predicted_demand: Optional[int] = None
    overall_reliability: Optional[str] = None
    data_sufficiency_summary: Optional[str] = None
    increasing_demand_categories: list[str] = Field(default_factory=list)
    decreasing_demand_categories: list[str] = Field(default_factory=list)
    stable_demand_categories: list[str] = Field(default_factory=list)
    insufficient_data_categories: list[str] = Field(default_factory=list)
    highest_predicted_demand_categories: list[str] = Field(default_factory=list)


class ProcessedGeographicAvailability(BaseModel):
    """Explicit geographic availability indicator (never treats unavailable as zero)."""

    available: bool
    reason: Optional[str] = None
    locations_count: Optional[int] = Field(default=None, ge=0)
    hotspots_count: Optional[int] = Field(default=None, ge=0)
    shortage_locations_count: Optional[int] = Field(default=None, ge=0)
    unavailable_sections: list[str] = Field(default_factory=list)


class ProcessedSnapshotAnalytics(BaseModel):
    """Aggregated analytics payload computed by the Lambda snapshot processor."""

    date_range: SnapshotDateRange
    total_requests: int = Field(..., ge=0)
    total_demand: int = Field(..., ge=0)
    demand_by_category: list[ProcessedCategoryDemand]
    priority_distribution: Optional[ProcessedPriorityDistribution] = None
    daily_demand_summary: ProcessedDailyDemandSummary
    forecast_summary: Optional[ProcessedForecastSummary] = None
    geographic_availability: ProcessedGeographicAvailability


class ProcessedValidationSummary(BaseModel):
    """Validation checks recorded by the Lambda snapshot processor."""

    valid: bool
    schema_version: str
    checks_passed: list[str]
    warnings: list[str] = Field(default_factory=list)


class ProcessedSnapshotResult(BaseModel):
    """Validated processed analytics result stored at snapshots/processed/<id>.json."""

    snapshot_id: str
    source_object_key: str
    processed_at: datetime
    processing_status: Literal["completed", "failed"]
    schema_version: str
    data_source: Literal["live_database", "demonstration_dataset"]
    is_demonstration_data: bool
    analytics: ProcessedSnapshotAnalytics
    validation_summary: ProcessedValidationSummary


class SnapshotProcessingStatusResponse(BaseModel):
    """Current processing state for a snapshot returned by GET .../processing-status."""

    snapshot_id: str
    source_object_key: str
    processed_object_key: str
    processing_status: Literal["pending", "processing", "completed", "failed"]
    raw_exists: Optional[bool] = None
    processed_exists: bool
    processed_at: Optional[datetime] = None
    schema_version: Optional[str] = None
    data_source: Optional[Literal["live_database", "demonstration_dataset"]] = None
    is_demonstration_data: Optional[bool] = None
    message: str


# --- Part 8.4: SNS Notification Status Schema ---


class CloudNotificationStatusResponse(BaseModel):
    """Non-sensitive Amazon SNS notification configuration status."""

    aws_enabled: bool
    sns_enabled: bool
    topic_configured: bool
    topic_arn_valid: bool
    notification_capability: Literal[
        "disabled",
        "misconfigured",
        "configured_unverified",
    ]
    region: Optional[str] = None
    configuration_issues: list[str]
    message: str

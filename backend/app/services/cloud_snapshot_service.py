"""Anonymized analytics snapshot generation, validation, and S3 orchestration."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Any, Optional

from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.core.config import Settings
from app.core.database import RELIEF_REQUESTS_COLLECTION
from app.integrations.aws.exceptions import (
    AWSOperationError,
    AWSS3ObjectNotFoundError,
)
from app.integrations.aws.s3_service import (
    DEFAULT_SNAPSHOT_LIST_LIMIT,
    SNAPSHOT_SCHEMA_VERSION,
    S3Service,
    build_processed_snapshot_key,
    build_snapshot_object_key,
    generate_snapshot_id,
)
from app.ml.aggregator import INCLUDED_DEMAND_STATUSES, _parse_utc_date
from app.ml.demo_dataset import build_demo_relief_records
from app.schemas.analytics import DataSourceMode
from app.schemas.cloud import (
    AnalyticsSnapshot,
    CloudSnapshotListResponse,
    CloudSnapshotSummary,
    CloudSnapshotUploadResponse,
    ProcessedSnapshotResult,
    SnapshotCategoryDemand,
    SnapshotCategoryForecast,
    SnapshotDailyCategoryPoint,
    SnapshotDailyDemandPoint,
    SnapshotDateRange,
    SnapshotForecastSummary,
    SnapshotGeographicAggregate,
    SnapshotHotspotItem,
    SnapshotHotspotsSummary,
    SnapshotPrivacyMetadata,
    SnapshotProcessingStatusResponse,
    SnapshotShortageItem,
    SnapshotShortagesSummary,
)
from app.schemas.geo import PriorityBreakdown
from app.schemas.relief_request import ReliefPriority
from app.services import analytics_service, geo_service
from app.services.db_helpers import raise_database_exception

logger = logging.getLogger(__name__)

EXCLUDED_PRIVACY_FIELDS: tuple[str, ...] = (
    "requester_name",
    "phone",
    "phone_number",
    "email",
    "email_address",
    "address",
    "street_address",
    "description",
    "original_message",
    "request_id",
    "id",
    "_id",
    "sample_request_ids",
    "unlocated_requests",
    "latitude",
    "longitude",
    "lat",
    "lon",
    "access_key",
    "secret_key",
    "session_token",
    "token",
    "password",
    "aws_access_key_id",
    "aws_secret_access_key",
)

_FORBIDDEN_KEYS = frozenset(EXCLUDED_PRIVACY_FIELDS)


def validate_snapshot_privacy(payload: Any, path: str = "$") -> None:
    """Recursively reject any PII, raw request, credential, or exact coordinate field."""
    if isinstance(payload, dict):
        for key, value in payload.items():
            key_lower = str(key).strip().lower()
            if key_lower in _FORBIDDEN_KEYS:
                raise AWSOperationError(
                    detail=f"Snapshot privacy validation failed: forbidden field '{key_lower}' at {path}.",
                    error_code="aws_snapshot_privacy_violation",
                )
            validate_snapshot_privacy(value, f"{path}.{key}")
    elif isinstance(payload, list):
        for index, item in enumerate(payload):
            validate_snapshot_privacy(item, f"{path}[{index}]")


def _compute_priority_counts_from_records(
    records: list[dict[str, Any]],
    start_date: date,
    end_date: date,
) -> PriorityBreakdown:
    """Count matching non-deleted requests by priority without retaining IDs or PII."""
    counts = {
        ReliefPriority.CRITICAL.value: 0,
        ReliefPriority.HIGH.value: 0,
        ReliefPriority.MEDIUM.value: 0,
        ReliefPriority.LOW.value: 0,
    }
    valid_statuses = set(INCLUDED_DEMAND_STATUSES)

    for doc in records:
        if doc.get("deleted") is True:
            continue
        status_val = str(doc.get("status", "")).lower()
        if status_val not in valid_statuses:
            continue
        rec_date = _parse_utc_date(doc.get("created_at"))
        if rec_date is None or rec_date < start_date or rec_date > end_date:
            continue
        priority_val = str(doc.get("priority", "")).lower()
        if priority_val in counts:
            counts[priority_val] += 1

    return PriorityBreakdown(**counts)


async def _fetch_priority_counts_live(
    db: AsyncDatabase,
    start_date: date,
    end_date: date,
) -> PriorityBreakdown:
    """Fetch only priority/status/created_at fields (never PII or IDs) for aggregation."""
    try:
        cursor = db[RELIEF_REQUESTS_COLLECTION].find(
            {"deleted": {"$ne": True}},
            {
                "_id": 0,
                "priority": 1,
                "status": 1,
                "created_at": 1,
                "deleted": 1,
            },
        )
        records = await cursor.to_list(length=50_000)
    except PyMongoError as exc:
        raise_database_exception(exc)
    return _compute_priority_counts_from_records(records, start_date, end_date)


def _build_daily_historical_demand(
    demand_history_categories: list[Any],
) -> list[SnapshotDailyDemandPoint]:
    """Pivot per-category daily series into compact date-indexed aggregates."""
    by_date: dict[date, list[SnapshotDailyCategoryPoint]] = defaultdict(list)
    for cat_hist in demand_history_categories:
        for point in cat_hist.daily_series:
            by_date[point.date].append(
                SnapshotDailyCategoryPoint(
                    category=cat_hist.category,
                    quantity=point.quantity,
                    request_count=point.request_count,
                )
            )

    result: list[SnapshotDailyDemandPoint] = []
    for day in sorted(by_date.keys()):
        points = by_date[day]
        result.append(
            SnapshotDailyDemandPoint(
                date=day,
                total_quantity=sum(p.quantity for p in points),
                total_request_count=sum(p.request_count for p in points),
                by_category=points,
            )
        )
    return result


async def build_anonymized_snapshot(
    *,
    db: AsyncDatabase,
    settings: Settings,
    source: DataSourceMode = DataSourceMode.LIVE_DATABASE,
    history_days: int = 30,
    created_at: Optional[datetime] = None,
) -> AnalyticsSnapshot:
    """Assemble and validate an anonymized analytics snapshot from existing services."""
    now_utc = created_at.astimezone(timezone.utc) if created_at else datetime.now(timezone.utc)
    snapshot_id = generate_snapshot_id(now_utc)
    is_demo = source == DataSourceMode.DEMONSTRATION_DATASET
    unavailable_sections: list[str] = []

    end_date = now_utc.date()
    from datetime import timedelta

    start_date = end_date - timedelta(days=max(1, history_days) - 1)

    demand_history = await analytics_service.get_demand_history(
        db=db,
        settings=settings,
        start_date=start_date,
        end_date=end_date,
        source=source,
    )
    forecast = await analytics_service.get_demand_forecast(
        db=db,
        settings=settings,
        history_days=history_days,
        source=source,
    )
    forecast_summary_resp = await analytics_service.get_forecast_summary(
        db=db,
        settings=settings,
        history_days=history_days,
        source=source,
    )

    demand_by_category = [
        SnapshotCategoryDemand(
            category=cat.category,
            total_demand=cat.total_demand,
            request_count=cat.request_count,
            active_days=cat.active_days,
            daily_average=cat.daily_average,
        )
        for cat in demand_history.categories
    ]
    total_request_count = sum(cat.request_count for cat in demand_history.categories)
    daily_historical_demand = _build_daily_historical_demand(demand_history.categories)

    if is_demo:
        demo_records = build_demo_relief_records(
            days=max(28, history_days), reference_date=end_date
        )
        priority_counts: Optional[PriorityBreakdown] = _compute_priority_counts_from_records(
            demo_records, demand_history.start_date, demand_history.end_date
        )
    else:
        priority_counts = await _fetch_priority_counts_live(
            db, demand_history.start_date, demand_history.end_date
        )

    forecast_categories = [
        SnapshotCategoryForecast(
            category=item.category,
            total_predicted_demand=item.total_predicted_demand,
            recent_trend=item.recent_trend,
            forecasting_method=item.forecasting_method,
            data_sufficiency=item.data_sufficiency,
            reliability=item.reliability,
            evaluation_metrics=item.evaluation_metrics,
            # Avoid mixing live MongoDB warehouse inventory into demonstration snapshots.
            potential_shortage=None if is_demo else item.inventory_comparison.potential_shortage,
            potential_surplus=None if is_demo else item.inventory_comparison.potential_surplus,
        )
        for item in forecast.categories
    ]

    forecast_summary = SnapshotForecastSummary(
        horizon_days=forecast_summary_resp.horizon_days,
        forecast_period_start=forecast_summary_resp.forecast_period_start,
        forecast_period_end=forecast_summary_resp.forecast_period_end,
        total_historical_demand=forecast_summary_resp.total_historical_demand,
        total_predicted_demand=forecast_summary_resp.total_predicted_demand,
        increasing_demand_categories=forecast_summary_resp.increasing_demand_categories,
        decreasing_demand_categories=forecast_summary_resp.decreasing_demand_categories,
        stable_demand_categories=forecast_summary_resp.stable_demand_categories,
        insufficient_data_categories=forecast_summary_resp.insufficient_data_categories,
        highest_predicted_demand_categories=forecast_summary_resp.highest_predicted_demand_categories,
        overall_reliability=forecast_summary_resp.overall_reliability,
        data_sufficiency_summary=forecast_summary_resp.data_sufficiency_summary,
        categories=forecast_categories,
    )

    geographic_aggregates: Optional[list[SnapshotGeographicAggregate]] = None
    regional_hotspots: Optional[SnapshotHotspotsSummary] = None
    regional_shortages: Optional[SnapshotShortagesSummary] = None

    if is_demo:
        # Demonstration records are synthetic category-level series without regional coordinates.
        unavailable_sections.extend(
            ["geographic_aggregates", "regional_hotspots", "regional_shortages"]
        )
    else:
        locations_resp = await geo_service.get_regional_demand(
            db=db,
            start_date=demand_history.start_date,
            end_date=demand_history.end_date,
        )
        hotspots_resp = await geo_service.get_geo_hotspots(
            db=db,
            start_date=demand_history.start_date,
            end_date=demand_history.end_date,
        )
        shortages_resp = await geo_service.get_geo_shortages(
            db=db,
            start_date=demand_history.start_date,
            end_date=demand_history.end_date,
        )

        # Strip latitude, longitude, and any individual request identifiers.
        geographic_aggregates = [
            SnapshotGeographicAggregate(
                location_key=loc.location_key,
                display_name=loc.display_name,
                request_count=loc.request_count,
                total_demand=loc.total_demand,
                priority_breakdown=loc.priority_breakdown,
                dominant_category=loc.dominant_category,
                demand_trend=loc.demand_trend,
                location_precision=loc.location_precision,
                location_verified=loc.location_verified,
                hotspot_score=loc.hotspot_score,
                is_hotspot=loc.is_hotspot,
            )
            for loc in locations_resp.locations
        ]

        regional_hotspots = SnapshotHotspotsSummary(
            min_requests_threshold=hotspots_resp.min_requests_threshold,
            score_threshold=hotspots_resp.score_threshold,
            hotspot_count=hotspots_resp.hotspot_count,
            items=[
                SnapshotHotspotItem(
                    location_key=h.location_key,
                    display_name=h.display_name,
                    request_count=h.request_count,
                    total_demand=h.total_demand,
                    priority_breakdown=h.priority_breakdown,
                    hotspot_score=h.hotspot_score,
                    is_hotspot=h.is_hotspot,
                    score_breakdown=h.score_breakdown,
                    explanation=h.explanation,
                )
                for h in hotspots_resp.hotspots
            ],
        )

        regional_shortages = SnapshotShortagesSummary(
            shortage_locations_count=shortages_resp.shortage_locations_count,
            unavailable_locations_count=shortages_resp.unavailable_locations_count,
            items=[
                SnapshotShortageItem(
                    location_key=s.location_key,
                    display_name=s.display_name,
                    total_demand=s.total_demand,
                    inventory_available=s.inventory_available,
                    physical_quantity=s.physical_quantity,
                    reserved_quantity=s.reserved_quantity,
                    available_unreserved_quantity=s.available_unreserved_quantity,
                    potential_shortage=s.potential_shortage,
                    potential_surplus=s.potential_surplus,
                    supply_status=s.supply_status,
                    note=s.note,
                )
                for s in shortages_resp.items
            ],
        )

    snapshot = AnalyticsSnapshot(
        snapshot_id=snapshot_id,
        created_at=now_utc,
        schema_version=SNAPSHOT_SCHEMA_VERSION,
        data_source="demonstration_dataset" if is_demo else "live_database",
        is_demonstration_data=is_demo,
        date_range=SnapshotDateRange(
            start_date=demand_history.start_date,
            end_date=demand_history.end_date,
        ),
        total_request_count=total_request_count,
        total_demand=demand_history.total_historical_demand,
        demand_by_category=demand_by_category,
        priority_counts=priority_counts,
        daily_historical_demand=daily_historical_demand,
        forecast_summary=forecast_summary,
        geographic_aggregates=geographic_aggregates,
        regional_hotspots=regional_hotspots,
        regional_shortages=regional_shortages,
        unavailable_sections=unavailable_sections,
        privacy=SnapshotPrivacyMetadata(
            excluded_fields=list(EXCLUDED_PRIVACY_FIELDS),
        ),
    )

    # Validate final serialized dictionary for schema & privacy before returning/uploading.
    validate_snapshot_privacy(snapshot.model_dump(mode="json"))
    return snapshot


async def create_and_upload_snapshot(
    *,
    db: AsyncDatabase,
    settings: Settings,
    s3_service: S3Service,
    source: DataSourceMode = DataSourceMode.LIVE_DATABASE,
    history_days: int = 30,
) -> CloudSnapshotUploadResponse:
    """Validate AWS/S3 configuration, build an anonymized snapshot, and upload to S3."""
    # Fail fast before aggregating data if AWS integration or bucket is not configured.
    s3_service.ensure_configured()

    snapshot = await build_anonymized_snapshot(
        db=db,
        settings=settings,
        source=source,
        history_days=history_days,
    )
    payload_json = snapshot.model_dump_json()

    upload_result = s3_service.upload_json_snapshot(
        snapshot_id=snapshot.snapshot_id,
        payload_json=payload_json,
        created_at=snapshot.created_at,
        schema_version=snapshot.schema_version,
        data_source=snapshot.data_source,
    )

    return CloudSnapshotUploadResponse(
        snapshot_id=upload_result.snapshot_id,
        object_key=upload_result.object_key,
        created_at=snapshot.created_at,
        uploaded_at=upload_result.uploaded_at,
        schema_version=snapshot.schema_version,
        data_source=snapshot.data_source,
        is_demonstration_data=snapshot.is_demonstration_data,
        status="uploaded",
        size_bytes=upload_result.size_bytes,
        etag=upload_result.etag,
        server_side_encryption=upload_result.server_side_encryption,
        message="Anonymized analytics snapshot uploaded to Amazon S3.",
    )


def list_cloud_snapshots(
    *,
    s3_service: S3Service,
    limit: int = DEFAULT_SNAPSHOT_LIST_LIMIT,
    continuation_token: Optional[str] = None,
) -> CloudSnapshotListResponse:
    """List recent snapshot metadata from S3 without downloading object bodies."""
    result = s3_service.list_recent_snapshots(
        limit=limit,
        continuation_token=continuation_token,
    )
    items = [
        CloudSnapshotSummary(
            snapshot_id=obj.snapshot_id,
            object_key=obj.object_key,
            created_at=obj.created_at,
            last_modified=obj.last_modified,
            size_bytes=obj.size_bytes,
            etag=obj.etag,
            data_source=None,
        )
        for obj in result.items
    ]
    return CloudSnapshotListResponse(
        items=items,
        count=len(items),
        next_token=result.next_token,
        truncated=result.truncated,
    )


def retrieve_cloud_snapshot(
    *,
    s3_service: S3Service,
    snapshot_id: str,
) -> AnalyticsSnapshot:
    """Validate snapshot_id, retrieve JSON from S3, and validate against AnalyticsSnapshot."""
    raw_payload = s3_service.get_snapshot_by_id(snapshot_id)
    try:
        snapshot = AnalyticsSnapshot.model_validate(raw_payload)
    except Exception as exc:
        logger.warning("Stored snapshot failed schema validation (%s).", exc.__class__.__name__)
        raise AWSOperationError(
            detail="Stored cloud snapshot does not match the expected schema.",
            error_code="aws_snapshot_schema_invalid",
        ) from exc
    return snapshot


def retrieve_processed_snapshot(
    *,
    s3_service: S3Service,
    snapshot_id: str,
) -> ProcessedSnapshotResult:
    """Validate snapshot_id and retrieve its Lambda-processed analytics result from S3."""
    expected_source_key = build_snapshot_object_key(snapshot_id)
    try:
        raw_payload = s3_service.get_processed_snapshot_by_id(snapshot_id)
    except AWSS3ObjectNotFoundError as exc:
        raise AWSS3ObjectNotFoundError(
            detail="Processed analytics result is not available yet for this snapshot.",
            error_code="aws_processed_snapshot_not_found",
        ) from exc

    try:
        result = ProcessedSnapshotResult.model_validate(raw_payload)
    except Exception as exc:
        logger.warning("Processed snapshot failed schema validation (%s).", exc.__class__.__name__)
        raise AWSOperationError(
            detail="Stored processed snapshot does not match the expected schema.",
            error_code="aws_processed_snapshot_invalid",
        ) from exc

    if result.snapshot_id != snapshot_id or result.source_object_key != expected_source_key:
        logger.warning("Processed snapshot ownership mismatch for %s.", snapshot_id)
        raise AWSOperationError(
            detail="Stored processed snapshot does not match the requested snapshot ID.",
            error_code="aws_processed_snapshot_invalid",
        )

    return result


def get_snapshot_processing_status(
    *,
    s3_service: S3Service,
    snapshot_id: str,
) -> SnapshotProcessingStatusResponse:
    """Check whether Lambda processing has completed for a raw snapshot.

    Never reports completed merely because the raw snapshot upload succeeded.
    """
    source_key = build_snapshot_object_key(snapshot_id)
    processed_key = build_processed_snapshot_key(snapshot_id)

    try:
        result = retrieve_processed_snapshot(
            s3_service=s3_service,
            snapshot_id=snapshot_id,
        )
    except AWSS3ObjectNotFoundError:
        raw_exists = s3_service.raw_snapshot_exists(snapshot_id)
        if not raw_exists:
            raise AWSS3ObjectNotFoundError(
                detail="The requested cloud snapshot was not found.",
                error_code="aws_s3_object_not_found",
            )
        return SnapshotProcessingStatusResponse(
            snapshot_id=snapshot_id,
            source_object_key=source_key,
            processed_object_key=processed_key,
            processing_status="pending",
            raw_exists=True,
            processed_exists=False,
            message=(
                "Raw snapshot is stored in S3, but no processed analytics result "
                "has been produced yet."
            ),
        )
    except AWSOperationError as exc:
        if exc.error_code in {"aws_processed_snapshot_invalid", "aws_snapshot_invalid_json"}:
            return SnapshotProcessingStatusResponse(
                snapshot_id=snapshot_id,
                source_object_key=source_key,
                processed_object_key=processed_key,
                processing_status="failed",
                raw_exists=None,
                processed_exists=True,
                message=exc.detail,
            )
        raise

    if result.processing_status == "failed":
        return SnapshotProcessingStatusResponse(
            snapshot_id=snapshot_id,
            source_object_key=source_key,
            processed_object_key=processed_key,
            processing_status="failed",
            raw_exists=True,
            processed_exists=True,
            processed_at=result.processed_at,
            schema_version=result.schema_version,
            data_source=result.data_source,
            is_demonstration_data=result.is_demonstration_data,
            message="Snapshot processing reported a failure.",
        )

    return SnapshotProcessingStatusResponse(
        snapshot_id=snapshot_id,
        source_object_key=source_key,
        processed_object_key=processed_key,
        processing_status="completed",
        raw_exists=True,
        processed_exists=True,
        processed_at=result.processed_at,
        schema_version=result.schema_version,
        data_source=result.data_source,
        is_demonstration_data=result.is_demonstration_data,
        message="Processed analytics result is available in S3.",
    )

"""Service layer for demand history aggregation, forecasting, caching, and inventory comparison."""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.core.config import Settings
from app.core.database import INVENTORY_COLLECTION, RELIEF_REQUESTS_COLLECTION
from app.ml.aggregator import (
    INCLUDED_DEMAND_STATUSES,
    aggregate_daily_demand,
    default_history_window,
)
from app.ml.demo_dataset import build_demo_relief_records
from app.ml.forecaster import ForecastConfig, forecast_category_demand
from app.schemas.analytics import (
    CategoryForecastResult,
    DataSourceMode,
    DataSufficiencyStatus,
    DemandHistoryResponse,
    ForecastResponse,
    ForecastSummaryResponse,
    ReliabilityLabel,
    TrendDirection,
)
from app.schemas.inventory import compute_unreserved_quantity
from app.schemas.relief_request import ReliefCategory
from app.services.db_helpers import raise_database_exception

_FORECAST_CACHE: dict[tuple[Any, ...], tuple[float, ForecastResponse]] = {}


def invalidate_forecast_cache() -> None:
    """Clear cached forecasts after relief request or inventory mutations."""
    _FORECAST_CACHE.clear()


async def _fetch_live_requests(db: AsyncDatabase) -> list[dict[str, Any]]:
    try:
        cursor = db[RELIEF_REQUESTS_COLLECTION].find(
            {},
            {
                "_id": 0,
                "id": 1,
                "category": 1,
                "quantity": 1,
                "status": 1,
                "priority": 1,
                "created_at": 1,
                "deleted": 1,
            },
        )
        return await cursor.to_list(length=50_000)
    except PyMongoError as exc:
        raise_database_exception(exc)


async def _fetch_inventory_by_category(
    db: AsyncDatabase,
) -> dict[ReliefCategory, dict[str, int]]:
    summary: dict[ReliefCategory, dict[str, int]] = {
        cat: {
            "physical_stock": 0,
            "reserved_stock": 0,
            "current_available_stock": 0,
        }
        for cat in ReliefCategory
    }

    try:
        cursor = db[INVENTORY_COLLECTION].find(
            {},
            {
                "_id": 0,
                "category": 1,
                "available_quantity": 1,
                "reserved_quantity": 1,
            },
        )
        items = await cursor.to_list(length=10_000)
    except PyMongoError as exc:
        raise_database_exception(exc)

    for doc in items:
        cat_raw = str(doc.get("category", "")).lower()
        try:
            cat = ReliefCategory(cat_raw)
        except ValueError:
            continue

        available = max(0, int(doc.get("available_quantity") or 0))
        reserved = max(0, int(doc.get("reserved_quantity") or 0))
        unreserved = compute_unreserved_quantity(available, reserved)

        summary[cat]["physical_stock"] += available
        summary[cat]["reserved_stock"] += reserved
        summary[cat]["current_available_stock"] += unreserved

    return summary


async def get_demand_history(
    db: AsyncDatabase,
    settings: Settings,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    category: Optional[ReliefCategory] = None,
    source: DataSourceMode = DataSourceMode.LIVE_DATABASE,
) -> DemandHistoryResponse:
    """Return daily historical demand grouped by supply category."""
    default_start, default_end = default_history_window(
        settings.forecast_history_default_days
    )
    eff_start = start_date or default_start
    eff_end = end_date or default_end

    if source == DataSourceMode.DEMONSTRATION_DATASET:
        span_days = max(28, (eff_end - eff_start).days + 1)
        records = build_demo_relief_records(days=span_days, reference_date=eff_end)
    else:
        records = await _fetch_live_requests(db)

    aggregated = aggregate_daily_demand(
        records=records,
        start_date=eff_start,
        end_date=eff_end,
        category_filter=category,
    )

    return DemandHistoryResponse(
        data_source=(
            "demonstration_dataset"
            if source == DataSourceMode.DEMONSTRATION_DATASET
            else "live_database"
        ),
        is_demonstration_data=(source == DataSourceMode.DEMONSTRATION_DATASET),
        start_date=aggregated.start_date,
        end_date=aggregated.end_date,
        included_statuses=list(INCLUDED_DEMAND_STATUSES),
        excluded_records_count=aggregated.excluded_records_count,
        total_historical_demand=aggregated.total_historical_demand,
        categories=aggregated.categories,
    )


async def get_demand_forecast(
    db: AsyncDatabase,
    settings: Settings,
    category: Optional[ReliefCategory] = None,
    history_days: Optional[int] = None,
    source: DataSourceMode = DataSourceMode.LIVE_DATABASE,
    refresh: bool = False,
) -> ForecastResponse:
    """Compute or return cached 7-day demand forecasts across categories."""
    eff_history_days = history_days or settings.forecast_history_default_days
    cache_key = (
        db.name,
        source.value,
        category.value if category else "ALL",
        eff_history_days,
        settings.forecast_horizon_days,
        settings.forecast_min_active_days,
        settings.forecast_min_observations,
        settings.forecast_min_ml_days,
    )

    now_monotonic = time.monotonic()
    if not refresh and settings.forecast_cache_ttl_seconds > 0:
        cached_entry = _FORECAST_CACHE.get(cache_key)
        if cached_entry is not None:
            cached_at, cached_payload = cached_entry
            if (now_monotonic - cached_at) < settings.forecast_cache_ttl_seconds:
                return cached_payload.model_copy(update={"cached": True})

    start_dt, end_dt = default_history_window(eff_history_days)
    if source == DataSourceMode.DEMONSTRATION_DATASET:
        records = build_demo_relief_records(
            days=max(28, eff_history_days), reference_date=end_dt
        )
    else:
        records = await _fetch_live_requests(db)

    inventory_by_cat = await _fetch_inventory_by_category(db)
    aggregated = aggregate_daily_demand(
        records=records,
        start_date=start_dt,
        end_date=end_dt,
        category_filter=category,
    )

    config = ForecastConfig(
        horizon_days=settings.forecast_horizon_days,
        min_active_days=settings.forecast_min_active_days,
        min_observations=settings.forecast_min_observations,
        min_ml_days=settings.forecast_min_ml_days,
    )

    category_results: list[CategoryForecastResult] = [
        forecast_category_demand(
            history=cat_hist,
            config=config,
            inventory_summary=inventory_by_cat.get(cat_hist.category),
        )
        for cat_hist in aggregated.categories
    ]

    forecast_start = end_dt + timedelta(days=1)
    forecast_end = end_dt + timedelta(days=settings.forecast_horizon_days)

    result = ForecastResponse(
        generated_at=datetime.now(timezone.utc),
        data_source=(
            "demonstration_dataset"
            if source == DataSourceMode.DEMONSTRATION_DATASET
            else "live_database"
        ),
        is_demonstration_data=(source == DataSourceMode.DEMONSTRATION_DATASET),
        horizon_days=settings.forecast_horizon_days,
        history_days=eff_history_days,
        min_active_days_required=settings.forecast_min_active_days,
        min_observations_required=settings.forecast_min_observations,
        min_ml_days_required=settings.forecast_min_ml_days,
        forecast_period_start=forecast_start,
        forecast_period_end=forecast_end,
        cached=False,
        categories=category_results,
    )

    if settings.forecast_cache_ttl_seconds > 0:
        _FORECAST_CACHE[cache_key] = (now_monotonic, result)

    return result


async def get_forecast_summary(
    db: AsyncDatabase,
    settings: Settings,
    history_days: Optional[int] = None,
    source: DataSourceMode = DataSourceMode.LIVE_DATABASE,
    refresh: bool = False,
) -> ForecastSummaryResponse:
    """Summarize demand trends, reliability, and top predicted categories."""
    forecast = await get_demand_forecast(
        db=db,
        settings=settings,
        category=None,
        history_days=history_days,
        source=source,
        refresh=refresh,
    )

    increasing: list[ReliefCategory] = []
    decreasing: list[ReliefCategory] = []
    stable: list[ReliefCategory] = []
    insufficient: list[ReliefCategory] = []

    total_historical = 0
    total_predicted = 0

    for item in forecast.categories:
        total_historical += item.historical_total
        total_predicted += item.total_predicted_demand

        if item.data_sufficiency == DataSufficiencyStatus.INSUFFICIENT_DATA:
            insufficient.append(item.category)
        elif item.recent_trend == TrendDirection.INCREASING:
            increasing.append(item.category)
        elif item.recent_trend == TrendDirection.DECREASING:
            decreasing.append(item.category)
        else:
            stable.append(item.category)

    sufficient_items = [
        item
        for item in forecast.categories
        if item.data_sufficiency != DataSufficiencyStatus.INSUFFICIENT_DATA
        and item.total_predicted_demand > 0
    ]
    sufficient_items.sort(
        key=lambda item: item.total_predicted_demand, reverse=True
    )
    highest_categories = [item.category for item in sufficient_items[:3]]

    total_cats = len(forecast.categories)
    sufficient_count = total_cats - len(insufficient)
    if sufficient_count == 0:
        overall_reliability = ReliabilityLabel.INSUFFICIENT
        sufficiency_summary = (
            f"All {total_cats} categories currently have insufficient historical data "
            f"(minimum {forecast.min_observations_required} requests across "
            f"{forecast.min_active_days_required} active days required)."
        )
    elif len(insufficient) > 0:
        overall_reliability = ReliabilityLabel.MEDIUM
        sufficiency_summary = (
            f"{sufficient_count} of {total_cats} categories have sufficient data for forecasting; "
            f"{len(insufficient)} category(ies) require more historical requests."
        )
    else:
        has_high = any(
            item.reliability == ReliabilityLabel.HIGH for item in forecast.categories
        )
        overall_reliability = (
            ReliabilityLabel.HIGH if has_high else ReliabilityLabel.MEDIUM
        )
        sufficiency_summary = (
            f"All {total_cats} categories meet minimum historical data requirements."
        )

    return ForecastSummaryResponse(
        generated_at=forecast.generated_at,
        data_source=forecast.data_source,
        is_demonstration_data=forecast.is_demonstration_data,
        horizon_days=forecast.horizon_days,
        forecast_period_start=forecast.forecast_period_start,
        forecast_period_end=forecast.forecast_period_end,
        total_historical_demand=total_historical,
        total_predicted_demand=total_predicted,
        increasing_demand_categories=increasing,
        decreasing_demand_categories=decreasing,
        stable_demand_categories=stable,
        insufficient_data_categories=insufficient,
        highest_predicted_demand_categories=highest_categories,
        overall_reliability=overall_reliability,
        data_sufficiency_summary=sufficiency_summary,
    )

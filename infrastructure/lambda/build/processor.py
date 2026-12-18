"""Pure-stdlib analytics processing for FrostFlow AI raw snapshot v1.0 documents."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional


def _round_pct(numerator: int, denominator: int) -> Optional[float]:
    if denominator <= 0:
        return None
    return round((numerator / denominator) * 100.0, 2)


def _process_demand_by_category(
    raw_categories: list[dict[str, Any]],
    total_demand: int,
) -> list[dict[str, Any]]:
    processed: list[dict[str, Any]] = []
    for item in raw_categories:
        if not isinstance(item, dict):
            continue
        category = item.get("category")
        cat_demand = item.get("total_demand")
        cat_requests = item.get("request_count")
        active_days = item.get("active_days")
        daily_avg = item.get("daily_average")

        share_pct = (
            _round_pct(cat_demand, total_demand)
            if isinstance(cat_demand, int) and not isinstance(cat_demand, bool) and total_demand > 0
            else None
        )
        processed.append(
            {
                "category": category,
                "total_demand": cat_demand,
                "request_count": cat_requests,
                "active_days": active_days,
                "daily_average": daily_avg,
                "share_of_total_demand_pct": share_pct,
            }
        )
    processed.sort(
        key=lambda row: (-(row["total_demand"] if isinstance(row.get("total_demand"), int) else -1), str(row.get("category", "")))
    )
    return processed


def _process_priority_distribution(raw_priority: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw_priority, dict):
        return None
    tiers = ("critical", "high", "medium", "low")
    counts: dict[str, Optional[int]] = {}
    valid_total = 0
    for tier in tiers:
        value = raw_priority.get(tier)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            counts[tier] = value
            valid_total += value
        else:
            counts[tier] = None

    percentages: dict[str, Optional[float]] = {
        tier: _round_pct(counts[tier], valid_total)  # type: ignore[arg-type]
        if counts[tier] is not None and valid_total > 0
        else None
        for tier in tiers
    }
    return {
        "counts": counts,
        "total_counted": valid_total,
        "percentages": percentages,
    }


def _process_daily_demand_summary(raw_daily: list[dict[str, Any]]) -> dict[str, Any]:
    valid_days = [
        item for item in raw_daily
        if isinstance(item, dict) and isinstance(item.get("date"), str)
    ]
    if not valid_days:
        return {
            "days_count": 0,
            "active_days_count": 0,
            "total_quantity": None,
            "total_request_count": None,
            "average_daily_quantity": None,
            "peak_day": None,
            "peak_day_quantity": None,
        }

    total_qty = 0
    total_reqs = 0
    active_days = 0
    peak_day: Optional[str] = None
    peak_qty = -1

    for entry in valid_days:
        qty = entry.get("total_quantity")
        reqs = entry.get("total_request_count")
        if isinstance(qty, int) and not isinstance(qty, bool) and qty >= 0:
            total_qty += qty
            if qty > 0:
                active_days += 1
            if qty > peak_qty:
                peak_qty = qty
                peak_day = entry["date"]
        if isinstance(reqs, int) and not isinstance(reqs, bool) and reqs >= 0:
            total_reqs += reqs

    return {
        "days_count": len(valid_days),
        "active_days_count": active_days,
        "total_quantity": total_qty,
        "total_request_count": total_reqs,
        "average_daily_quantity": round(total_qty / len(valid_days), 2),
        "peak_day": peak_day if peak_qty >= 0 else None,
        "peak_day_quantity": peak_qty if peak_qty >= 0 else None,
    }


def _process_forecast_summary(raw_forecast: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw_forecast, dict):
        return None
    return {
        "available": True,
        "horizon_days": raw_forecast.get("horizon_days"),
        "forecast_period_start": raw_forecast.get("forecast_period_start"),
        "forecast_period_end": raw_forecast.get("forecast_period_end"),
        "total_historical_demand": raw_forecast.get("total_historical_demand"),
        "total_predicted_demand": raw_forecast.get("total_predicted_demand"),
        "overall_reliability": raw_forecast.get("overall_reliability"),
        "data_sufficiency_summary": raw_forecast.get("data_sufficiency_summary"),
        "increasing_demand_categories": list(raw_forecast.get("increasing_demand_categories") or []),
        "decreasing_demand_categories": list(raw_forecast.get("decreasing_demand_categories") or []),
        "stable_demand_categories": list(raw_forecast.get("stable_demand_categories") or []),
        "insufficient_data_categories": list(raw_forecast.get("insufficient_data_categories") or []),
        "highest_predicted_demand_categories": list(raw_forecast.get("highest_predicted_demand_categories") or []),
    }


def _process_geographic_availability(snapshot: dict[str, Any]) -> dict[str, Any]:
    unavailable_sections = list(snapshot.get("unavailable_sections") or [])
    geo_aggs = snapshot.get("geographic_aggregates")
    hotspots = snapshot.get("regional_hotspots")
    shortages = snapshot.get("regional_shortages")

    geo_marked_unavailable = (
        geo_aggs is None or "geographic_aggregates" in unavailable_sections
    )
    if geo_marked_unavailable:
        reason = (
            "Geographic aggregates are not included in demonstration dataset snapshots."
            if snapshot.get("is_demonstration_data")
            else "Geographic aggregates are unavailable in this snapshot."
        )
        return {
            "available": False,
            "reason": reason,
            "locations_count": None,
            "hotspots_count": None,
            "shortage_locations_count": None,
            "unavailable_sections": unavailable_sections,
        }

    locations_count = len(geo_aggs) if isinstance(geo_aggs, list) else None
    hotspots_count = (
        hotspots.get("hotspot_count")
        if isinstance(hotspots, dict) and isinstance(hotspots.get("hotspot_count"), int)
        else None
    )
    shortage_locations_count = (
        shortages.get("shortage_locations_count")
        if isinstance(shortages, dict) and isinstance(shortages.get("shortage_locations_count"), int)
        else None
    )

    return {
        "available": True,
        "reason": None,
        "locations_count": locations_count,
        "hotspots_count": hotspots_count,
        "shortage_locations_count": shortage_locations_count,
        "unavailable_sections": unavailable_sections,
    }


def process_raw_snapshot(
    snapshot: dict[str, Any],
    *,
    source_object_key: str,
    validation_summary: dict[str, Any],
    processed_at: Optional[datetime] = None,
) -> dict[str, Any]:
    """Build the processed analytics output document for a validated raw snapshot."""
    ts_utc = (processed_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    total_requests = snapshot["total_request_count"]
    total_demand = snapshot["total_demand"]

    analytics = {
        "date_range": {
            "start_date": snapshot["date_range"]["start_date"],
            "end_date": snapshot["date_range"]["end_date"],
        },
        "total_requests": total_requests,
        "total_demand": total_demand,
        "demand_by_category": _process_demand_by_category(
            snapshot["demand_by_category"],
            total_demand,
        ),
        "priority_distribution": _process_priority_distribution(
            snapshot.get("priority_counts")
        ),
        "daily_demand_summary": _process_daily_demand_summary(
            snapshot["daily_historical_demand"]
        ),
        "forecast_summary": _process_forecast_summary(
            snapshot.get("forecast_summary")
        ),
        "geographic_availability": _process_geographic_availability(snapshot),
    }

    return {
        "snapshot_id": snapshot["snapshot_id"],
        "source_object_key": source_object_key,
        "processed_at": ts_utc.isoformat(),
        "processing_status": "completed",
        "schema_version": snapshot["schema_version"],
        "data_source": snapshot["data_source"],
        "is_demonstration_data": snapshot["is_demonstration_data"],
        "analytics": analytics,
        "validation_summary": validation_summary,
    }

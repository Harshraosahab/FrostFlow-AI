"""Geographic analytics, hotspot scoring, shortage comparison, and location verification."""

import math
import re
import time
from collections import Counter, defaultdict
from datetime import date, datetime, time as dt_time, timedelta, timezone
from typing import Any, Optional

from fastapi import status
from pymongo import DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.core.config import get_settings
from app.core.database import INVENTORY_COLLECTION, RELIEF_REQUESTS_COLLECTION
from app.core.exceptions import AppException
from app.ml.forecaster import ForecastConfig, detect_demand_trend
from app.schemas.analytics import (
    CategoryDemandHistory,
    DailyDemandPoint,
    TrendDirection,
)
from app.schemas.geo import (
    CategoryQuantityItem,
    GeoHotspotItem,
    GeoHotspotsResponse,
    GeoMapDataResponse,
    GeoMapMarker,
    GeoOverviewResponse,
    GeoShortageItem,
    GeoShortagesResponse,
    HotspotScoreBreakdown,
    LocationVerificationUpdate,
    PriorityBreakdown,
    RegionalDemandItem,
    RegionalDemandResponse,
    UnlocatedRequestItem,
)
from app.schemas.inventory import compute_unreserved_quantity
from app.schemas.relief_request import (
    LocationPrecision,
    LocationSource,
    ReliefCategory,
    ReliefPriority,
    ReliefRequestResponse,
    ReliefStatus,
    normalize_location_text,
)
from app.services.db_helpers import (
    clean_document,
    contains_regex,
    raise_database_exception,
    utc_now,
)

_GEO_CACHE_TTL_SECONDS = 30.0
_geo_snapshot_cache: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}

_PRIORITY_RANK = {
    ReliefPriority.CRITICAL.value: 4,
    ReliefPriority.HIGH.value: 3,
    ReliefPriority.MEDIUM.value: 2,
    ReliefPriority.LOW.value: 1,
}


def invalidate_geo_cache() -> None:
    """Clear cached geographic aggregations when request or inventory data changes."""
    _geo_snapshot_cache.clear()


def _extract_valid_coordinates(doc: dict[str, Any]) -> Optional[tuple[float, float]]:
    """Return finite, range-checked (lat, lon) or None if missing/invalid."""
    lat = doc.get("latitude")
    lon = doc.get("longitude")
    if lat is None or lon is None:
        return None
    if isinstance(lat, bool) or isinstance(lon, bool):
        return None
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat_f) and math.isfinite(lon_f)):
        return None
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0):
        return None
    return (lat_f, lon_f)


def _safe_utc_datetime(raw: Any) -> Optional[datetime]:
    if isinstance(raw, datetime):
        if raw.tzinfo is None:
            return raw.replace(tzinfo=timezone.utc)
        return raw.astimezone(timezone.utc)
    if isinstance(raw, str):
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return (
                parsed.replace(tzinfo=timezone.utc)
                if parsed.tzinfo is None
                else parsed.astimezone(timezone.utc)
            )
        except ValueError:
            return None
    return None


def _location_tokens(normalized_value: str) -> set[str]:
    return {
        part.strip()
        for part in re.split(r"[,;/|-]+", normalized_value)
        if part.strip()
    }


def _inventory_matches_location(inv_location_norm: str, target_location_key: str) -> bool:
    """Return True only when an inventory record explicitly declares the target location."""
    if not inv_location_norm or not target_location_key or target_location_key == "unknown":
        return False
    if inv_location_norm == target_location_key:
        return True
    return target_location_key in _location_tokens(inv_location_norm)


def _build_request_query(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    priority: Optional[ReliefPriority] = None,
    category: Optional[ReliefCategory] = None,
    location: Optional[str] = None,
    req_status: Optional[ReliefStatus] = None,
) -> dict[str, Any]:
    if start_date and end_date and start_date > end_date:
        raise AppException(
            detail="start_date cannot be after end_date.",
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code="invalid_date_range",
        )

    query: dict[str, Any] = {}
    if start_date or end_date:
        date_filter: dict[str, datetime] = {}
        if start_date:
            date_filter["$gte"] = datetime.combine(
                start_date, dt_time.min, tzinfo=timezone.utc
            )
        if end_date:
            date_filter["$lte"] = datetime.combine(
                end_date, dt_time.max, tzinfo=timezone.utc
            )
        query["created_at"] = date_filter

    if priority is not None:
        query["priority"] = priority.value
    if category is not None:
        query["category"] = category.value
    if req_status is not None:
        query["status"] = req_status.value
    if location and location.strip():
        regex = contains_regex(location)
        query["$or"] = [
            {"location": regex},
            {"location_text": regex},
            {"normalized_location": regex},
        ]
    return query


def _compute_location_trend(
    docs: list[dict[str, Any]],
    dominant_category: Optional[ReliefCategory],
    forecast_config: ForecastConfig,
) -> tuple[TrendDirection, str]:
    daily_qty: dict[date, int] = defaultdict(int)
    daily_count: dict[date, int] = defaultdict(int)
    valid_requests = 0

    for doc in docs:
        created = _safe_utc_datetime(doc.get("created_at"))
        if created is None:
            continue
        raw_qty = doc.get("quantity")
        if not isinstance(raw_qty, (int, float)) or isinstance(raw_qty, bool) or raw_qty <= 0:
            continue
        day = created.date()
        daily_qty[day] += int(raw_qty)
        daily_count[day] += 1
        valid_requests += 1

    if not daily_qty:
        return (
            TrendDirection.INSUFFICIENT_DATA,
            "No dated requests with positive quantities recorded for trend analysis.",
        )

    min_day = min(daily_qty.keys())
    max_day = max(daily_qty.keys())
    span_days = (max_day - min_day).days + 1

    series: list[DailyDemandPoint] = []
    for offset in range(span_days):
        day = min_day + timedelta(days=offset)
        series.append(
            DailyDemandPoint(
                date=day,
                quantity=daily_qty.get(day, 0),
                request_count=daily_count.get(day, 0),
            )
        )

    total_demand = sum(daily_qty.values())
    history = CategoryDemandHistory(
        category=dominant_category or ReliefCategory.OTHER,
        total_demand=total_demand,
        request_count=valid_requests,
        active_days=len(daily_qty),
        total_days=len(series),
        daily_average=round(total_demand / max(1, len(series)), 2),
        daily_series=series,
    )
    return detect_demand_trend(history, forecast_config)


async def _build_geo_snapshot(
    db: AsyncDatabase,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    priority: Optional[ReliefPriority] = None,
    category: Optional[ReliefCategory] = None,
    location: Optional[str] = None,
    req_status: Optional[ReliefStatus] = None,
) -> dict[str, Any]:
    cache_key = (
        db.name,
        start_date.isoformat() if start_date else None,
        end_date.isoformat() if end_date else None,
        priority.value if priority else None,
        category.value if category else None,
        normalize_location_text(location) if location and location.strip() else None,
        req_status.value if req_status else None,
    )

    now_mono = time.monotonic()
    cached = _geo_snapshot_cache.get(cache_key)
    if cached is not None and (now_mono - cached[0]) < _GEO_CACHE_TTL_SECONDS:
        return cached[1]

    query = _build_request_query(
        start_date=start_date,
        end_date=end_date,
        priority=priority,
        category=category,
        location=location,
        req_status=req_status,
    )

    inv_query: dict[str, Any] = {}
    if category is not None:
        inv_query["category"] = category.value

    try:
        request_docs = await (
            db[RELIEF_REQUESTS_COLLECTION]
            .find(query, {"_id": 0})
            .sort("created_at", DESCENDING)
            .to_list(length=5000)
        )
        inventory_docs = await (
            db[INVENTORY_COLLECTION]
            .find(inv_query, {"_id": 0})
            .to_list(length=2000)
        )
    except PyMongoError as exc:
        raise_database_exception(exc)

    settings = get_settings()
    forecast_config = ForecastConfig(
        horizon_days=settings.forecast_horizon_days,
        min_active_days=settings.forecast_min_active_days,
        min_observations=settings.forecast_min_observations,
        min_ml_days=settings.forecast_min_ml_days,
    )

    grouped_docs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unlocated_items: list[UnlocatedRequestItem] = []

    located_requests_count = 0
    unlocated_requests_count = 0
    awaiting_verification_count = 0
    critical_located_count = 0

    for doc in request_docs:
        raw_loc = str(doc.get("location_text") or doc.get("location") or "").strip()
        loc_key = str(
            doc.get("normalized_location")
            or (normalize_location_text(raw_loc) if raw_loc else "")
            or "unknown"
        )
        grouped_docs[loc_key].append(doc)

        coords = _extract_valid_coordinates(doc)
        is_verified = bool(doc.get("location_verified", False))
        try:
            priority_enum = ReliefPriority(doc.get("priority", ReliefPriority.MEDIUM.value))
            category_enum = ReliefCategory(doc.get("category", ReliefCategory.OTHER.value))
            status_enum = ReliefStatus(doc.get("status", ReliefStatus.PENDING.value))
            source_enum = LocationSource(
                doc.get("location_source", LocationSource.NOT_GEOCODED.value)
            )
            precision_enum = LocationPrecision(
                doc.get("location_precision", LocationPrecision.UNKNOWN.value)
            )
        except ValueError:
            continue

        if coords is not None:
            located_requests_count += 1
            if not is_verified:
                awaiting_verification_count += 1
            if priority_enum == ReliefPriority.CRITICAL:
                critical_located_count += 1
        else:
            unlocated_requests_count += 1
            awaiting_verification_count += 1
            unlocated_items.append(
                UnlocatedRequestItem(
                    id=str(doc["id"]),
                    requester_name=str(doc.get("requester_name") or "Unknown"),
                    location_text=raw_loc or "Unknown",
                    normalized_location=loc_key,
                    priority=priority_enum,
                    category=category_enum,
                    quantity=max(1, int(doc.get("quantity") or 1)),
                    unit=str(doc.get("unit") or "units"),
                    status=status_enum,
                    location_source=source_enum,
                    location_precision=precision_enum,
                    location_verified=is_verified,
                    created_at=_safe_utc_datetime(doc.get("created_at")) or utc_now(),
                )
            )

    raw_groups: list[dict[str, Any]] = []
    max_req_count = 1
    max_total_demand = 1

    for loc_key, docs in grouped_docs.items():
        display_candidates: Counter[str] = Counter()
        priority_counts = Counter()
        cat_quantities: Counter[str] = Counter()
        cat_requests: Counter[str] = Counter()
        total_demand = 0

        best_verified_coord_doc: Optional[dict[str, Any]] = None
        best_any_coord_doc: Optional[dict[str, Any]] = None
        loc_with_coords = 0
        loc_verified = 0

        for doc in docs:
            label = str(doc.get("location_text") or doc.get("location") or "").strip()
            if label:
                display_candidates[label] += 1

            raw_qty = doc.get("quantity")
            qty = (
                int(raw_qty)
                if isinstance(raw_qty, (int, float))
                and not isinstance(raw_qty, bool)
                and raw_qty > 0
                else 0
            )
            total_demand += qty
            prio = str(doc.get("priority") or ReliefPriority.MEDIUM.value)
            cat = str(doc.get("category") or ReliefCategory.OTHER.value)
            priority_counts[prio] += 1
            cat_quantities[cat] += qty
            cat_requests[cat] += 1

            coords = _extract_valid_coordinates(doc)
            if coords is not None:
                loc_with_coords += 1
                is_ver = bool(doc.get("location_verified", False))
                if is_ver:
                    loc_verified += 1
                    if best_verified_coord_doc is None:
                        best_verified_coord_doc = doc
                if best_any_coord_doc is None:
                    best_any_coord_doc = doc

        display_name = (
            display_candidates.most_common(1)[0][0]
            if display_candidates
            else loc_key.title()
        )
        main_categories: list[CategoryQuantityItem] = []
        for cat_key, qty_val in cat_quantities.most_common():
            try:
                cat_enum = ReliefCategory(cat_key)
            except ValueError:
                cat_enum = ReliefCategory.OTHER
            main_categories.append(
                CategoryQuantityItem(
                    category=cat_enum,
                    quantity=qty_val,
                    request_count=cat_requests[cat_key],
                )
            )

        dominant_category = main_categories[0].category if main_categories else None
        trend, trend_explanation = _compute_location_trend(
            docs, dominant_category, forecast_config
        )

        chosen_coord_doc = best_verified_coord_doc or best_any_coord_doc
        chosen_coords = (
            _extract_valid_coordinates(chosen_coord_doc)
            if chosen_coord_doc is not None
            else None
        )
        try:
            loc_precision = (
                LocationPrecision(
                    chosen_coord_doc.get("location_precision", LocationPrecision.UNKNOWN.value)
                )
                if chosen_coord_doc is not None
                else LocationPrecision.UNKNOWN
            )
        except ValueError:
            loc_precision = LocationPrecision.UNKNOWN

        req_count = len(docs)
        max_req_count = max(max_req_count, req_count)
        max_total_demand = max(max_total_demand, total_demand)

        raw_groups.append(
            {
                "loc_key": loc_key,
                "display_name": display_name,
                "docs": docs,
                "request_count": req_count,
                "total_demand": total_demand,
                "priority_breakdown": PriorityBreakdown(
                    critical=priority_counts[ReliefPriority.CRITICAL.value],
                    high=priority_counts[ReliefPriority.HIGH.value],
                    medium=priority_counts[ReliefPriority.MEDIUM.value],
                    low=priority_counts[ReliefPriority.LOW.value],
                ),
                "main_categories": main_categories,
                "dominant_category": dominant_category,
                "demand_trend": trend,
                "trend_explanation": trend_explanation,
                "has_coordinates": chosen_coords is not None,
                "latitude": chosen_coords[0] if chosen_coords else None,
                "longitude": chosen_coords[1] if chosen_coords else None,
                "location_precision": loc_precision,
                "location_verified": loc_verified > 0,
                "located_requests_count": loc_with_coords,
                "verified_requests_count": loc_verified,
            }
        )

    volume_denominator = max(max_req_count, 5)
    quantity_denominator = max(max_total_demand, 500)

    regional_items: list[RegionalDemandItem] = []
    hotspot_items: list[GeoHotspotItem] = []
    shortage_items: list[GeoShortageItem] = []
    markers: list[GeoMapMarker] = []

    shortage_locations_count = 0
    unavailable_locations_count = 0
    hotspot_count = 0

    for group in raw_groups:
        pb: PriorityBreakdown = group["priority_breakdown"]
        req_count: int = group["request_count"]
        total_demand: int = group["total_demand"]
        trend: TrendDirection = group["demand_trend"]

        volume_score = round(min(30.0, (req_count / volume_denominator) * 30.0), 1)
        quantity_score = round(min(25.0, (total_demand / quantity_denominator) * 25.0), 1)

        weighted_severity = pb.critical * 4.0 + pb.high * 2.0 + pb.medium * 1.0 + pb.low * 0.5
        severity_ratio = weighted_severity / max(1.0, req_count * 4.0)
        severity_score = round(min(35.0, severity_ratio * 35.0), 1)

        growth_map = {
            TrendDirection.INCREASING: 10.0,
            TrendDirection.STABLE: 5.0,
            TrendDirection.INSUFFICIENT_DATA: 2.0,
            TrendDirection.DECREASING: 0.0,
        }
        growth_score = growth_map.get(trend, 2.0)
        total_score = round(
            min(100.0, volume_score + quantity_score + severity_score + growth_score), 1
        )

        meets_min_requests = req_count >= settings.geo_hotspot_min_requests
        is_hotspot = (
            meets_min_requests and total_score >= settings.geo_hotspot_score_threshold
        )
        if is_hotspot:
            hotspot_count += 1
            explanation = (
                f"Flagged as hotspot (score {total_score:.1f}/100 >= {settings.geo_hotspot_score_threshold:.1f}) "
                f"from {req_count} requests totaling {total_demand} units "
                f"({pb.critical} critical, {pb.high} high priority; trend: {trend.value})."
            )
        elif not meets_min_requests:
            explanation = (
                f"Not classified as a hotspot: {req_count} request recorded; "
                f"minimum {settings.geo_hotspot_min_requests} requests required (score {total_score:.1f}/100)."
            )
        else:
            explanation = (
                f"Score {total_score:.1f}/100 is below the hotspot threshold of "
                f"{settings.geo_hotspot_score_threshold:.1f} across {req_count} requests ({total_demand} units)."
            )

        breakdown = HotspotScoreBreakdown(
            volume_score=volume_score,
            quantity_score=quantity_score,
            severity_score=severity_score,
            growth_score=growth_score,
            total_score=total_score,
        )

        # Defensible inventory matching: only explicitly located inventory matching this location key
        matched_inv = [
            inv
            for inv in inventory_docs
            if _inventory_matches_location(
                normalize_location_text(str(inv.get("location") or "")),
                group["loc_key"],
            )
        ]

        if matched_inv:
            phys_qty = sum(max(0, int(inv.get("available_quantity") or 0)) for inv in matched_inv)
            res_qty = sum(max(0, int(inv.get("reserved_quantity") or 0)) for inv in matched_inv)
            unres_qty = compute_unreserved_quantity(phys_qty, res_qty)
            shortage = max(0, total_demand - unres_qty)
            surplus = max(0, unres_qty - total_demand)
            if shortage > 0:
                supply_status = "potential_shortage"
                shortage_locations_count += 1
                inv_note = (
                    f"Matched {len(matched_inv)} local inventory record(s) with {unres_qty} "
                    f"unreserved units vs. {total_demand} requested ({shortage} unit shortfall)."
                )
            else:
                supply_status = "sufficient"
                inv_note = (
                    f"Matched {len(matched_inv)} local inventory record(s) with {unres_qty} "
                    f"unreserved units vs. {total_demand} requested ({surplus} unit buffer)."
                )
            shortage_item = GeoShortageItem(
                location_key=group["loc_key"],
                display_name=group["display_name"],
                total_demand=total_demand,
                inventory_available=True,
                matched_inventory_count=len(matched_inv),
                physical_quantity=phys_qty,
                reserved_quantity=res_qty,
                available_unreserved_quantity=unres_qty,
                potential_shortage=shortage,
                potential_surplus=surplus,
                supply_status=supply_status,
                note=inv_note,
            )
        else:
            unavailable_locations_count += 1
            shortage_item = GeoShortageItem(
                location_key=group["loc_key"],
                display_name=group["display_name"],
                total_demand=total_demand,
                inventory_available=False,
                matched_inventory_count=0,
                physical_quantity=0,
                reserved_quantity=0,
                available_unreserved_quantity=0,
                potential_shortage=0,
                potential_surplus=0,
                supply_status="supply_info_unavailable",
                note=(
                    "No inventory records explicitly match this location; "
                    "regional shortage cannot be determined without local stock records."
                ),
            )

        regional_items.append(
            RegionalDemandItem(
                location_key=group["loc_key"],
                display_name=group["display_name"],
                request_count=req_count,
                total_demand=total_demand,
                priority_breakdown=pb,
                main_categories=group["main_categories"],
                dominant_category=group["dominant_category"],
                demand_trend=trend,
                trend_explanation=group["trend_explanation"],
                has_coordinates=group["has_coordinates"],
                latitude=group["latitude"],
                longitude=group["longitude"],
                location_precision=group["location_precision"],
                location_verified=group["location_verified"],
                located_requests_count=group["located_requests_count"],
                verified_requests_count=group["verified_requests_count"],
                hotspot_score=total_score,
                is_hotspot=is_hotspot,
            )
        )

        hotspot_items.append(
            GeoHotspotItem(
                location_key=group["loc_key"],
                display_name=group["display_name"],
                request_count=req_count,
                total_demand=total_demand,
                priority_breakdown=pb,
                hotspot_score=total_score,
                is_hotspot=is_hotspot,
                score_breakdown=breakdown,
                explanation=explanation,
                has_coordinates=group["has_coordinates"],
                latitude=group["latitude"],
                longitude=group["longitude"],
            )
        )

        shortage_items.append(shortage_item)

        if group["has_coordinates"] and group["latitude"] is not None and group["longitude"] is not None:
            if pb.critical > 0:
                dom_prio = ReliefPriority.CRITICAL
            elif pb.high > 0:
                dom_prio = ReliefPriority.HIGH
            elif pb.medium > 0:
                dom_prio = ReliefPriority.MEDIUM
            else:
                dom_prio = ReliefPriority.LOW

            markers.append(
                GeoMapMarker(
                    location_key=group["loc_key"],
                    display_name=group["display_name"],
                    latitude=group["latitude"],
                    longitude=group["longitude"],
                    location_precision=group["location_precision"],
                    location_verified=group["location_verified"],
                    request_count=req_count,
                    total_demand=total_demand,
                    priority_breakdown=pb,
                    dominant_priority=dom_prio,
                    main_categories=group["main_categories"],
                    hotspot_score=total_score,
                    is_hotspot=is_hotspot,
                    hotspot_explanation=explanation,
                    shortage_info=shortage_item,
                    sample_request_ids=[str(d["id"]) for d in group["docs"][:5]],
                )
            )

    regional_items.sort(key=lambda item: (-item.hotspot_score, -item.total_demand, item.display_name))
    hotspot_items.sort(key=lambda item: (-int(item.is_hotspot), -item.hotspot_score, -item.request_count))
    shortage_items.sort(
        key=lambda item: (
            0 if item.supply_status == "potential_shortage" else (1 if item.inventory_available else 2),
            -item.potential_shortage,
            -item.total_demand,
        )
    )
    markers.sort(
        key=lambda m: (-_PRIORITY_RANK[m.dominant_priority.value], -m.hotspot_score, -m.total_demand)
    )

    generated_at = utc_now()
    overview = GeoOverviewResponse(
        generated_at=generated_at,
        total_matching_requests=len(request_docs),
        located_requests_count=located_requests_count,
        unlocated_requests_count=unlocated_requests_count,
        awaiting_verification_count=awaiting_verification_count,
        hotspot_count=hotspot_count,
        critical_located_count=critical_located_count,
        shortage_locations_count=shortage_locations_count,
    )

    snapshot = {
        "generated_at": generated_at,
        "overview": overview,
        "locations": RegionalDemandResponse(
            generated_at=generated_at,
            total_locations=len(regional_items),
            locations=regional_items,
        ),
        "hotspots": GeoHotspotsResponse(
            generated_at=generated_at,
            min_requests_threshold=settings.geo_hotspot_min_requests,
            score_threshold=settings.geo_hotspot_score_threshold,
            hotspot_count=hotspot_count,
            hotspots=hotspot_items,
        ),
        "shortages": GeoShortagesResponse(
            generated_at=generated_at,
            shortage_locations_count=shortage_locations_count,
            unavailable_locations_count=unavailable_locations_count,
            items=shortage_items,
        ),
        "map_data": GeoMapDataResponse(
            generated_at=generated_at,
            marker_count=len(markers),
            unlocated_count=len(unlocated_items),
            markers=markers,
            unlocated_requests=unlocated_items,
        ),
    }

    _geo_snapshot_cache[cache_key] = (now_mono, snapshot)
    return snapshot


async def get_geo_overview(
    db: AsyncDatabase,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    priority: Optional[ReliefPriority] = None,
    category: Optional[ReliefCategory] = None,
    location: Optional[str] = None,
    req_status: Optional[ReliefStatus] = None,
) -> GeoOverviewResponse:
    snapshot = await _build_geo_snapshot(
        db, start_date, end_date, priority, category, location, req_status
    )
    return snapshot["overview"]


async def get_regional_demand(
    db: AsyncDatabase,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    priority: Optional[ReliefPriority] = None,
    category: Optional[ReliefCategory] = None,
    location: Optional[str] = None,
    req_status: Optional[ReliefStatus] = None,
) -> RegionalDemandResponse:
    snapshot = await _build_geo_snapshot(
        db, start_date, end_date, priority, category, location, req_status
    )
    return snapshot["locations"]


async def get_geo_hotspots(
    db: AsyncDatabase,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    priority: Optional[ReliefPriority] = None,
    category: Optional[ReliefCategory] = None,
    location: Optional[str] = None,
    req_status: Optional[ReliefStatus] = None,
) -> GeoHotspotsResponse:
    snapshot = await _build_geo_snapshot(
        db, start_date, end_date, priority, category, location, req_status
    )
    return snapshot["hotspots"]


async def get_geo_shortages(
    db: AsyncDatabase,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    priority: Optional[ReliefPriority] = None,
    category: Optional[ReliefCategory] = None,
    location: Optional[str] = None,
    req_status: Optional[ReliefStatus] = None,
) -> GeoShortagesResponse:
    snapshot = await _build_geo_snapshot(
        db, start_date, end_date, priority, category, location, req_status
    )
    return snapshot["shortages"]


async def get_geo_map_data(
    db: AsyncDatabase,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    priority: Optional[ReliefPriority] = None,
    category: Optional[ReliefCategory] = None,
    location: Optional[str] = None,
    req_status: Optional[ReliefStatus] = None,
) -> GeoMapDataResponse:
    snapshot = await _build_geo_snapshot(
        db, start_date, end_date, priority, category, location, req_status
    )
    return snapshot["map_data"]


async def verify_request_location(
    db: AsyncDatabase,
    request_id: str,
    payload: LocationVerificationUpdate,
) -> ReliefRequestResponse:
    """Confirm or manually update coordinates for a relief request while preserving user text."""
    try:
        existing = await db[RELIEF_REQUESTS_COLLECTION].find_one(
            {"id": request_id}, {"_id": 0}
        )
    except PyMongoError as exc:
        raise_database_exception(exc)

    if existing is None:
        raise AppException(
            detail=f"Relief request '{request_id}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="request_not_found",
        )

    now = utc_now()
    existing_location = str(existing.get("location") or "")
    existing_location_text = str(existing.get("location_text") or existing_location)

    updates: dict[str, Any] = {
        "latitude": round(payload.latitude, 6),
        "longitude": round(payload.longitude, 6),
        "location_precision": payload.location_precision.value,
        "location_source": payload.location_source.value,
        "location_verified": payload.location_verified,
        "location_text": existing_location_text,
        "updated_at": now,
    }

    if payload.normalized_location:
        updates["normalized_location"] = normalize_location_text(
            payload.normalized_location
        )
    elif not existing.get("normalized_location") and existing_location_text:
        updates["normalized_location"] = normalize_location_text(existing_location_text)

    if payload.location_source == LocationSource.GEOCODING_PROVIDER:
        updates["geocoded_at"] = now

    try:
        updated = await db[RELIEF_REQUESTS_COLLECTION].find_one_and_update(
            {"id": request_id},
            {"$set": updates},
            projection={"_id": 0},
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError as exc:
        raise_database_exception(exc)

    if updated is None:
        raise AppException(
            detail=f"Relief request '{request_id}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="request_not_found",
        )

    from app.services.analytics_service import invalidate_forecast_cache

    invalidate_forecast_cache()
    invalidate_geo_cache()

    cleaned = clean_document(updated)
    if not cleaned.get("location_text") and cleaned.get("location"):
        cleaned["location_text"] = cleaned["location"]
    if not cleaned.get("normalized_location") and cleaned.get("location"):
        cleaned["normalized_location"] = normalize_location_text(cleaned["location"])
    return ReliefRequestResponse(**cleaned)

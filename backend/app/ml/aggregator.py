"""Historical relief request aggregation by category and UTC day.

Status handling convention:
- Included statuses: `pending`, `approved`, `fulfilled` (active and realized relief demand).
- Excluded statuses: `rejected`, soft-deleted records (`deleted: true`), and records with
  missing/invalid `created_at`, non-positive/non-numeric `quantity`, or unknown `category`.
- Deduplication: Each request `id` is counted at most once.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Optional

import pandas as pd

from app.schemas.analytics import CategoryDemandHistory, DailyDemandPoint
from app.schemas.relief_request import ReliefCategory, ReliefStatus

INCLUDED_DEMAND_STATUSES: tuple[str, ...] = (
    ReliefStatus.PENDING.value,
    ReliefStatus.APPROVED.value,
    ReliefStatus.FULFILLED.value,
)
_VALID_CATEGORIES: set[str] = {cat.value for cat in ReliefCategory}


@dataclass(frozen=True)
class AggregatedDemandResult:
    """Normalized daily historical demand across requested categories."""

    start_date: date
    end_date: date
    excluded_records_count: int
    total_historical_demand: int
    categories: list[CategoryDemandHistory]


def _parse_utc_date(raw_value: Any) -> Optional[date]:
    """Parse datetime or ISO date string safely into a UTC calendar date."""
    if isinstance(raw_value, datetime):
        dt = (
            raw_value.replace(tzinfo=timezone.utc)
            if raw_value.tzinfo is None
            else raw_value.astimezone(timezone.utc)
        )
        return dt.date()
    if isinstance(raw_value, date):
        return raw_value
    if isinstance(raw_value, str):
        try:
            parsed = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                return parsed.date()
            return parsed.astimezone(timezone.utc).date()
        except ValueError:
            return None
    return None


def _parse_positive_quantity(raw_qty: Any) -> Optional[int]:
    """Validate integer/numeric quantity > 0, excluding booleans and NaNs."""
    if isinstance(raw_qty, bool):
        return None
    if isinstance(raw_qty, (int, float)):
        if pd.isna(raw_qty) or raw_qty <= 0:
            return None
        return int(round(raw_qty))
    return None


def aggregate_daily_demand(
    records: Iterable[dict[str, Any]],
    start_date: date,
    end_date: date,
    category_filter: Optional[ReliefCategory] = None,
) -> AggregatedDemandResult:
    """Aggregate relief request documents into a contiguous daily grid per category."""
    if end_date < start_date:
        start_date, end_date = end_date, start_date

    target_categories = (
        [category_filter]
        if category_filter is not None
        else list(ReliefCategory)
    )

    seen_ids: set[str] = set()
    valid_rows: list[dict[str, Any]] = []
    excluded_count = 0

    for idx, doc in enumerate(records):
        if not isinstance(doc, dict):
            excluded_count += 1
            continue

        if doc.get("deleted") is True:
            excluded_count += 1
            continue

        raw_id = doc.get("id")
        dedup_id = str(raw_id) if raw_id else f"__row_{idx}"
        if dedup_id in seen_ids:
            continue
        seen_ids.add(dedup_id)

        status_val = str(doc.get("status", "")).lower()
        if status_val not in INCLUDED_DEMAND_STATUSES:
            excluded_count += 1
            continue

        cat_val = str(doc.get("category", "")).lower()
        if cat_val not in _VALID_CATEGORIES:
            excluded_count += 1
            continue

        qty_val = _parse_positive_quantity(doc.get("quantity"))
        req_date = _parse_utc_date(doc.get("created_at"))
        if qty_val is None or req_date is None:
            excluded_count += 1
            continue

        if req_date < start_date or req_date > end_date:
            continue

        valid_rows.append(
            {
                "category": cat_val,
                "date": req_date,
                "quantity": qty_val,
            }
        )

    date_index = pd.date_range(start=start_date, end=end_date, freq="D").date
    total_days = len(date_index)

    if valid_rows:
        df = pd.DataFrame(valid_rows)
        grouped = (
            df.groupby(["category", "date"], as_index=False)
            .agg(quantity=("quantity", "sum"), request_count=("quantity", "count"))
        )
    else:
        grouped = pd.DataFrame(columns=["category", "date", "quantity", "request_count"])

    category_histories: list[CategoryDemandHistory] = []
    grand_total = 0

    for cat in target_categories:
        cat_df = grouped[grouped["category"] == cat.value]
        lookup = {
            row["date"]: (int(row["quantity"]), int(row["request_count"]))
            for _, row in cat_df.iterrows()
        }

        series: list[DailyDemandPoint] = []
        cat_total = 0
        cat_requests = 0
        active_days = 0

        for day in date_index:
            qty, req_cnt = lookup.get(day, (0, 0))
            if qty > 0:
                active_days += 1
            cat_total += qty
            cat_requests += req_cnt
            series.append(
                DailyDemandPoint(date=day, quantity=qty, request_count=req_cnt)
            )

        grand_total += cat_total
        daily_avg = round(cat_total / total_days, 2) if total_days > 0 else 0.0

        category_histories.append(
            CategoryDemandHistory(
                category=cat,
                total_demand=cat_total,
                request_count=cat_requests,
                active_days=active_days,
                total_days=total_days,
                daily_average=daily_avg,
                daily_series=series,
            )
        )

    return AggregatedDemandResult(
        start_date=start_date,
        end_date=end_date,
        excluded_records_count=excluded_count,
        total_historical_demand=grand_total,
        categories=category_histories,
    )


def default_history_window(history_days: int, reference_date: Optional[date] = None) -> tuple[date, date]:
    """Compute inclusive (start_date, end_date) covering `history_days` up to UTC today."""
    end_dt = reference_date or datetime.now(timezone.utc).date()
    start_dt = end_dt - timedelta(days=max(1, history_days) - 1)
    return start_dt, end_dt

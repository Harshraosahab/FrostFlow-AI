"""Isolated in-memory demonstration dataset for forecasting previews.

This module is strictly separate from MongoDB `relief_requests`. It is never
inserted into production or test collections and is only served when callers
explicitly request `source=demo`.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Any


def build_demo_relief_records(
    days: int = 28, reference_date: date | None = None
) -> list[dict[str, Any]]:
    """Generate a deterministic, realistic 28-day winter demand history in memory."""
    end_day = reference_date or datetime.now(timezone.utc).date()
    start_day = end_day - timedelta(days=max(14, days) - 1)

    records: list[dict[str, Any]] = []
    seq = 1

    # Deliberately vary patterns across categories:
    # - blankets: steady growth (increasing trend)
    # - food: weekday/weekend seasonality + moderate rise
    # - winter_clothing: gradual cooling/decreasing after peak
    # - medical_kits: stable baseline with winter spikes
    # - other: intentionally sparse (2 observations -> tests insufficient_data!)
    for offset in range((end_day - start_day).days + 1):
        day = start_day + timedelta(days=offset)
        day_dt = datetime(day.year, day.month, day.day, 10, 0, tzinfo=timezone.utc)
        dow_boost = 1.15 if day.weekday() in (4, 5) else 1.0

        blanket_qty = int(round((55 + offset * 5.2 + 8 * math.sin(offset / 2.2)) * dow_boost))
        records.append(
            {
                "id": f"demo-req-{seq}",
                "category": "blankets",
                "quantity": max(20, blanket_qty),
                "status": "approved" if offset < days - 3 else "pending",
                "priority": "high",
                "created_at": day_dt,
            }
        )
        seq += 1

        food_qty = int(round((110 + offset * 2.2 + 18 * math.cos(offset / 3.0)) * dow_boost))
        records.append(
            {
                "id": f"demo-req-{seq}",
                "category": "food",
                "quantity": max(40, food_qty),
                "status": "fulfilled" if offset < days - 5 else "pending",
                "priority": "high",
                "created_at": day_dt,
            }
        )
        seq += 1

        clothing_qty = int(round(max(25, 130 - offset * 2.6 + 8 * math.sin(offset / 2.0))))
        records.append(
            {
                "id": f"demo-req-{seq}",
                "category": "winter_clothing",
                "quantity": clothing_qty,
                "status": "approved",
                "priority": "medium",
                "created_at": day_dt,
            }
        )
        seq += 1

        medical_qty = int(round(45 + 10 * math.sin(offset / 1.8)))
        records.append(
            {
                "id": f"demo-req-{seq}",
                "category": "medical_kits",
                "quantity": max(15, medical_qty),
                "status": "pending" if offset >= days - 2 else "fulfilled",
                "priority": "critical" if offset % 7 == 0 else "high",
                "created_at": day_dt,
            }
        )
        seq += 1

        # Leave `other` sparse (only 2 days) to demonstrate honest insufficient_data flagging.
        if offset in (days - 10, days - 2):
            records.append(
                {
                    "id": f"demo-req-{seq}",
                    "category": "other",
                    "quantity": 30,
                    "status": "pending",
                    "priority": "low",
                    "created_at": day_dt,
                }
            )
            seq += 1

    return records

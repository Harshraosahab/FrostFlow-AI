"""Deterministic, explainable allocation scoring and matching engine.

This module is strictly pure and read-only: it never modifies MongoDB
collections, never reserves stock, and never fabricates locations or GPS data.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from app.schemas.allocation import (
    AllocationRecommendationItem,
    RecommendationOutcome,
    ScoreBreakdown,
)
from app.schemas.inventory import compute_unreserved_quantity
from app.schemas.relief_request import ReliefCategory, ReliefPriority, ReliefStatus

ACTIVE_ALLOCATION_STATUSES: tuple[str, ...] = ("reserving", "reserved", "approved")
ELIGIBLE_REQUEST_STATUSES: tuple[str, ...] = (
    ReliefStatus.PENDING.value,
    ReliefStatus.APPROVED.value,
)

_PRIORITY_WEIGHTS: dict[str, float] = {
    ReliefPriority.CRITICAL.value: 60.0,
    ReliefPriority.HIGH.value: 40.0,
    ReliefPriority.MEDIUM.value: 24.0,
    ReliefPriority.LOW.value: 10.0,
}


def _ensure_utc(value: Any) -> datetime:
    if isinstance(value, datetime):
        return (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return (
                parsed.replace(tzinfo=timezone.utc)
                if parsed.tzinfo is None
                else parsed.astimezone(timezone.utc)
            )
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def _compute_waiting_hours(created_at: Any, now: datetime) -> float:
    dt = _ensure_utc(created_at)
    hours = max(0.0, (now - dt).total_seconds() / 3600.0)
    return round(hours, 2)


def _select_best_inventory(
    inventory_docs: list[dict[str, Any]],
    category: str,
    requested_quantity: int,
) -> tuple[Optional[dict[str, Any]], int]:
    """Select the best matching inventory document in the requested category.

    Ranking rule (deterministic, no fabricated distances):
    1. Prefer items that can fully cover `requested_quantity` (`unreserved >= requested_quantity`),
       choosing the highest unreserved balance to avoid fragmenting smaller depots.
    2. Otherwise, choose the matching-category item with the largest positive unreserved stock
       so shortages can be reported accurately.
    """
    candidates: list[tuple[int, int, str, dict[str, Any]]] = []
    for doc in inventory_docs:
        if str(doc.get("category", "")).lower() != category:
            continue
        available = max(0, int(doc.get("available_quantity") or 0))
        reserved = max(0, int(doc.get("reserved_quantity") or 0))
        unreserved = compute_unreserved_quantity(available, reserved)
        can_fulfill = 1 if unreserved >= requested_quantity else 0
        candidates.append((can_fulfill, unreserved, str(doc.get("id", "")), doc))

    if not candidates:
        return None, 0

    # Sort by can_fulfill DESC, unreserved DESC, id ASC for strict determinism.
    candidates.sort(key=lambda item: (-item[0], -item[1], item[2]))
    _, best_unreserved, _, best_doc = candidates[0]
    return best_doc, best_unreserved


def evaluate_request_recommendation(
    request_doc: dict[str, Any],
    inventory_docs: list[dict[str, Any]],
    active_allocation_by_request: dict[str, dict[str, Any]],
    now: Optional[datetime] = None,
) -> AllocationRecommendationItem:
    """Compute a deterministic recommendation and explanation for one relief request."""
    ref_now = now or datetime.now(timezone.utc)
    request_id = str(request_doc["id"])
    category_val = str(request_doc["category"]).lower()
    priority_val = str(request_doc["priority"]).lower()
    status_val = str(request_doc["status"]).lower()
    requested_qty = int(request_doc["quantity"])

    priority_score = _PRIORITY_WEIGHTS.get(priority_val, 10.0)
    waiting_hours = _compute_waiting_hours(request_doc.get("created_at"), ref_now)
    waiting_score = min(15.0, round(waiting_hours * 0.25, 2))

    existing_alloc = active_allocation_by_request.get(request_id)
    best_inv, best_unreserved = _select_best_inventory(
        inventory_docs=inventory_docs,
        category=category_val,
        requested_quantity=requested_qty,
    )

    inv_id = str(best_inv["id"]) if best_inv else None
    inv_name = str(best_inv["item_name"]) if best_inv else None
    inv_location = str(best_inv["location"]) if best_inv else None
    inv_physical = int(best_inv["available_quantity"]) if best_inv else None
    inv_reserved = int(best_inv["reserved_quantity"]) if best_inv else None
    inv_unreserved = best_unreserved if best_inv else 0

    if existing_alloc is not None:
        outcome = RecommendationOutcome.ALREADY_ALLOCATED
        coverage_score = 0.0
        recommended_qty = 0
        shortage_qty = 0
        explanation = (
            f"Request already has an active allocation ({existing_alloc['id']}, "
            f"status '{existing_alloc['status']}'). Duplicate active allocations are blocked."
        )
    elif status_val not in ELIGIBLE_REQUEST_STATUSES:
        outcome = RecommendationOutcome.NOT_ELIGIBLE
        coverage_score = 0.0
        recommended_qty = 0
        shortage_qty = 0
        explanation = (
            f"Request status is '{status_val}', which is not eligible for new stock allocation "
            "(only 'pending' and 'approved' requests are eligible)."
        )
    elif best_inv is None or inv_unreserved <= 0:
        outcome = RecommendationOutcome.INSUFFICIENT_STOCK
        coverage_score = 0.0
        recommended_qty = 0
        shortage_qty = requested_qty
        explanation = (
            f"No unreserved inventory available in category '{category_val}' to satisfy "
            f"{requested_qty} {request_doc.get('unit', 'units')} "
            f"(priority {priority_val}, waiting {waiting_hours:.1f}h)."
        )
    elif inv_unreserved < requested_qty:
        outcome = RecommendationOutcome.INSUFFICIENT_STOCK
        coverage_score = round(15.0 * (inv_unreserved / requested_qty), 2)
        recommended_qty = 0
        shortage_qty = requested_qty - inv_unreserved
        explanation = (
            f"Insufficient unreserved stock in '{inv_name}' ({inv_location}): "
            f"{inv_unreserved} available vs {requested_qty} requested "
            f"(shortage of {shortage_qty} {request_doc.get('unit', 'units')})."
        )
    else:
        outcome = RecommendationOutcome.RECOMMENDED
        coverage_score = 25.0
        recommended_qty = requested_qty
        shortage_qty = 0
        total_preview = round(priority_score + waiting_score + coverage_score, 2)
        explanation = (
            f"Recommended '{inv_name}' ({inv_location}) with {inv_unreserved} unreserved units "
            f"for {requested_qty} requested. Score {total_preview}/100 "
            f"(priority {priority_val}: {priority_score}, waiting {waiting_hours:.1f}h: {waiting_score}, "
            f"full stock coverage: {coverage_score})."
        )

    total_score = round(priority_score + waiting_score + coverage_score, 2)
    breakdown = ScoreBreakdown(
        priority_score=priority_score,
        waiting_time_score=waiting_score,
        stock_coverage_score=coverage_score,
        total_score=total_score,
    )

    return AllocationRecommendationItem(
        request_id=request_id,
        requester_name=str(request_doc["requester_name"]),
        request_location=str(request_doc["location"]),
        category=ReliefCategory(category_val),
        requested_quantity=requested_qty,
        unit=str(request_doc.get("unit", "units")),
        priority=ReliefPriority(priority_val),
        request_status=ReliefStatus(status_val),
        waiting_hours=waiting_hours,
        matching_inventory_id=inv_id,
        matching_inventory_name=inv_name,
        matching_inventory_location=inv_location,
        physical_quantity=inv_physical,
        reserved_quantity=inv_reserved,
        available_unreserved_quantity=inv_unreserved if best_inv else 0,
        recommended_quantity=recommended_qty,
        shortage_quantity=shortage_qty,
        score=total_score,
        score_breakdown=breakdown,
        allocation_status=outcome,
        explanation=explanation,
        existing_allocation_id=str(existing_alloc["id"]) if existing_alloc else None,
    )


def rank_recommendations(
    items: list[AllocationRecommendationItem],
) -> list[AllocationRecommendationItem]:
    """Sort recommendations deterministically: actionable/highest-score first."""
    outcome_order = {
        RecommendationOutcome.RECOMMENDED: 0,
        RecommendationOutcome.INSUFFICIENT_STOCK: 1,
        RecommendationOutcome.ALREADY_ALLOCATED: 2,
        RecommendationOutcome.NOT_ELIGIBLE: 3,
    }
    return sorted(
        items,
        key=lambda item: (
            outcome_order.get(item.allocation_status, 9),
            -item.score,
            -item.waiting_hours,
            item.request_id,
        ),
    )

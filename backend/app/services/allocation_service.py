"""Business logic and concurrency-safe MongoDB operations for allocations."""

import asyncio
import logging
import uuid
from datetime import timedelta
from typing import Any, Optional

from fastapi import status
from pymongo import DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.database import (
    ALLOCATIONS_COLLECTION,
    INVENTORY_COLLECTION,
    RELIEF_REQUESTS_COLLECTION,
)
from app.core.exceptions import AppException
from app.schemas.allocation import (
    AllocationCommitRequest,
    AllocationCommitResponse,
    AllocationCreate,
    AllocationListResponse,
    AllocationRecommendRequest,
    AllocationRecommendResponse,
    AllocationReleaseResponse,
    AllocationResponse,
    AllocationStatus,
    RecommendationOutcome,
)
from app.schemas.inventory import compute_unreserved_quantity
from app.services.allocation_engine import (
    ACTIVE_ALLOCATION_STATUSES,
    ELIGIBLE_REQUEST_STATUSES,
    evaluate_request_recommendation,
    rank_recommendations,
)
from app.services.db_helpers import clean_document, raise_database_exception, utc_now

logger = logging.getLogger(__name__)


def _to_response(document: dict[str, Any]) -> AllocationResponse:
    return AllocationResponse(**clean_document(document))


async def create_allocation(
    db: AsyncDatabase, payload: AllocationCreate
) -> AllocationResponse:
    """Part 3 basic record storage referencing an existing request and inventory item.

    Does not deduct or reserve inventory stock automatically.
    """
    try:
        request_doc = await db[RELIEF_REQUESTS_COLLECTION].find_one(
            {"id": payload.request_id}, {"_id": 0, "id": 1}
        )
        if request_doc is None:
            raise AppException(
                detail=f"Referenced relief request '{payload.request_id}' was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                error_code="request_not_found",
            )

        inventory_doc = await db[INVENTORY_COLLECTION].find_one(
            {"id": payload.inventory_id}, {"_id": 0, "id": 1}
        )
        if inventory_doc is None:
            raise AppException(
                detail=f"Referenced inventory item '{payload.inventory_id}' was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                error_code="inventory_not_found",
            )

        now = utc_now()
        document = {
            "id": str(uuid.uuid4()),
            "request_id": payload.request_id,
            "inventory_id": payload.inventory_id,
            "allocated_quantity": payload.allocated_quantity,
            "status": payload.status.value,
            "created_at": now,
            "updated_at": now,
        }
        await db[ALLOCATIONS_COLLECTION].insert_one(dict(document))
    except DuplicateKeyError as exc:
        raise AppException(
            detail="An active allocation already exists for this relief request.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="request_already_allocated",
        ) from exc
    except PyMongoError as exc:
        raise_database_exception(exc)

    return _to_response(document)


async def recommend_allocations(
    db: AsyncDatabase,
    payload: Optional[AllocationRecommendRequest] = None,
) -> AllocationRecommendResponse:
    """Generate read-only, deterministic allocation recommendations from live MongoDB data."""
    req_filter: dict[str, Any] = {}
    explicit_single_id = payload.request_id if payload else None
    explicit_ids = payload.request_ids if payload else None

    if explicit_single_id:
        req_filter["id"] = explicit_single_id
    elif explicit_ids:
        req_filter["id"] = {"$in": explicit_ids}

    try:
        request_docs = await db[RELIEF_REQUESTS_COLLECTION].find(
            req_filter, {"_id": 0}
        ).to_list(length=500)

        if explicit_single_id and not request_docs:
            raise AppException(
                detail=f"Relief request '{explicit_single_id}' was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                error_code="request_not_found",
            )

        inventory_docs = await db[INVENTORY_COLLECTION].find(
            {}, {"_id": 0}
        ).to_list(length=1000)

        active_allocs = await db[ALLOCATIONS_COLLECTION].find(
            {"status": {"$in": list(ACTIVE_ALLOCATION_STATUSES)}},
            {"_id": 0},
        ).to_list(length=1000)
    except PyMongoError as exc:
        raise_database_exception(exc)

    active_by_request = {str(a["request_id"]): a for a in active_allocs}
    now = utc_now()

    evaluated = [
        evaluate_request_recommendation(
            request_doc=req,
            inventory_docs=inventory_docs,
            active_allocation_by_request=active_by_request,
            now=now,
        )
        for req in request_docs
    ]
    ranked = rank_recommendations(evaluated)

    eligible_count = sum(
        1 for item in ranked if item.allocation_status != RecommendationOutcome.NOT_ELIGIBLE
    )
    recommended_count = sum(
        1 for item in ranked if item.allocation_status == RecommendationOutcome.RECOMMENDED
    )
    insufficient_count = sum(
        1
        for item in ranked
        if item.allocation_status == RecommendationOutcome.INSUFFICIENT_STOCK
    )
    already_allocated_count = sum(
        1
        for item in ranked
        if item.allocation_status == RecommendationOutcome.ALREADY_ALLOCATED
    )
    not_eligible_count = sum(
        1 for item in ranked if item.allocation_status == RecommendationOutcome.NOT_ELIGIBLE
    )

    return AllocationRecommendResponse(
        generated_at=now,
        total_evaluated=len(ranked),
        eligible_count=eligible_count,
        recommended_count=recommended_count,
        insufficient_stock_count=insufficient_count,
        already_allocated_count=already_allocated_count,
        not_eligible_count=not_eligible_count,
        recommendations=ranked,
    )


async def _build_commit_response(
    db: AsyncDatabase,
    allocation_doc: dict[str, Any],
    is_replay: bool,
) -> AllocationCommitResponse:
    inv_doc = await db[INVENTORY_COLLECTION].find_one(
        {"id": allocation_doc["inventory_id"]}, {"_id": 0}
    )
    available = int(inv_doc["available_quantity"]) if inv_doc else 0
    reserved = int(inv_doc["reserved_quantity"]) if inv_doc else 0
    unreserved = compute_unreserved_quantity(available, reserved)
    return AllocationCommitResponse(
        allocation=_to_response(allocation_doc),
        inventory_available_quantity=available,
        inventory_reserved_quantity=reserved,
        inventory_unreserved_quantity=unreserved,
        idempotent_replay=is_replay,
    )


async def _compensate_inventory_reservation(
    db: AsyncDatabase,
    inventory_id: str,
    reservation_token: str,
    quantity: int,
) -> None:
    """Safely release only the reservation belonging to `reservation_token`."""
    try:
        await db[INVENTORY_COLLECTION].update_one(
            {
                "id": inventory_id,
                f"active_reservations.{reservation_token}": {"$exists": True},
                "reserved_quantity": {"$gte": quantity},
            },
            {
                "$inc": {"reserved_quantity": -quantity},
                "$unset": {f"active_reservations.{reservation_token}": ""},
                "$set": {"updated_at": utc_now()},
            },
        )
    except PyMongoError as exc:
        logger.error(
            "Compensation failed for inventory %s token %s: %s",
            inventory_id,
            reservation_token,
            exc.__class__.__name__,
        )


async def _handle_existing_idempotency_record(
    db: AsyncDatabase, idempotency_key: str
) -> Optional[AllocationCommitResponse]:
    """Wait briefly if another concurrent request is mid-reserving, then resolve."""
    for _ in range(8):
        existing = await db[ALLOCATIONS_COLLECTION].find_one(
            {"idempotency_key": idempotency_key}, {"_id": 0}
        )
        if existing is None:
            return None
        current_status = existing.get("status")
        if current_status == AllocationStatus.RESERVED.value:
            return await _build_commit_response(db, existing, is_replay=True)
        if current_status == AllocationStatus.RESERVING.value:
            await asyncio.sleep(0.05)
            continue
        if current_status == AllocationStatus.FAILED.value:
            raise AppException(
                detail=existing.get("failure_reason")
                or "Previous allocation attempt with this idempotency key failed.",
                status_code=status.HTTP_409_CONFLICT,
                error_code="allocation_failed",
            )
        raise AppException(
            detail=f"Idempotency key already belongs to allocation in status '{current_status}'.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="duplicate_idempotency_key",
        )

    raise AppException(
        detail="Concurrent allocation with this idempotency key is still processing.",
        status_code=status.HTTP_409_CONFLICT,
        error_code="allocation_in_progress",
    )


async def commit_allocation(
    db: AsyncDatabase,
    payload: AllocationCommitRequest,
    header_idempotency_key: Optional[str] = None,
) -> tuple[AllocationCommitResponse, bool]:
    """Atomically reserve inventory stock and persist a confirmed allocation record.

    Uses an intent-reserve-confirm-compensate state machine compatible with standalone MongoDB.
    """
    if payload.confirm is not True:
        raise AppException(
            detail="Explicit confirmation (confirm=true) is required to commit an allocation.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code="confirmation_required",
        )

    idempotency_key = payload.idempotency_key or header_idempotency_key
    if not idempotency_key:
        raise AppException(
            detail="An idempotency key is required (body idempotency_key or Idempotency-Key header).",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code="idempotency_key_required",
        )

    try:
        replay = await _handle_existing_idempotency_record(db, idempotency_key)
        if replay is not None:
            return replay, True

        request_doc = await db[RELIEF_REQUESTS_COLLECTION].find_one(
            {"id": payload.request_id}, {"_id": 0}
        )
        if request_doc is None:
            raise AppException(
                detail=f"Referenced relief request '{payload.request_id}' was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                error_code="request_not_found",
            )
        if str(request_doc.get("status", "")).lower() not in ELIGIBLE_REQUEST_STATUSES:
            raise AppException(
                detail=f"Relief request '{payload.request_id}' has status '{request_doc.get('status')}' and is not eligible.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                error_code="request_not_eligible",
            )

        inventory_doc = await db[INVENTORY_COLLECTION].find_one(
            {"id": payload.inventory_id}, {"_id": 0}
        )
        if inventory_doc is None:
            raise AppException(
                detail=f"Referenced inventory item '{payload.inventory_id}' was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                error_code="inventory_not_found",
            )
        if str(inventory_doc.get("category", "")).lower() != str(
            request_doc.get("category", "")
        ).lower():
            raise AppException(
                detail=(
                    f"Inventory category '{inventory_doc.get('category')}' does not match "
                    f"request category '{request_doc.get('category')}'."
                ),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                error_code="category_mismatch",
            )

        allocation_id = str(uuid.uuid4())
        reservation_token = str(uuid.uuid4())
        now = utc_now()

        intent_doc = {
            "id": allocation_id,
            "request_id": payload.request_id,
            "inventory_id": payload.inventory_id,
            "allocated_quantity": payload.allocated_quantity,
            "status": AllocationStatus.RESERVING.value,
            "reservation_token": reservation_token,
            "idempotency_key": idempotency_key,
            "failure_reason": None,
            "released_at": None,
            "created_at": now,
            "updated_at": now,
        }

        try:
            await db[ALLOCATIONS_COLLECTION].insert_one(dict(intent_doc))
        except DuplicateKeyError as exc:
            replay = await _handle_existing_idempotency_record(db, idempotency_key)
            if replay is not None:
                return replay, True
            raise AppException(
                detail=f"Relief request '{payload.request_id}' already has an active allocation.",
                status_code=status.HTTP_409_CONFLICT,
                error_code="request_already_allocated",
            ) from exc

        # Atomic conditional stock reservation verifying available - reserved >= allocated_quantity.
        updated_inventory = await db[INVENTORY_COLLECTION].find_one_and_update(
            {
                "id": payload.inventory_id,
                "$expr": {
                    "$gte": [
                        {"$subtract": ["$available_quantity", "$reserved_quantity"]},
                        payload.allocated_quantity,
                    ]
                },
            },
            {
                "$inc": {"reserved_quantity": payload.allocated_quantity},
                "$set": {
                    "updated_at": utc_now(),
                    f"active_reservations.{reservation_token}": {
                        "allocation_id": allocation_id,
                        "quantity": payload.allocated_quantity,
                        "created_at": now,
                    },
                },
            },
            projection={"_id": 0},
            return_document=ReturnDocument.AFTER,
        )

        if updated_inventory is None:
            failure_msg = (
                f"Insufficient unreserved stock on inventory '{payload.inventory_id}' "
                f"for requested {payload.allocated_quantity} units."
            )
            await db[ALLOCATIONS_COLLECTION].update_one(
                {"id": allocation_id, "status": AllocationStatus.RESERVING.value},
                {
                    "$set": {
                        "status": AllocationStatus.FAILED.value,
                        "failure_reason": failure_msg,
                        "updated_at": utc_now(),
                    }
                },
            )
            raise AppException(
                detail=failure_msg,
                status_code=status.HTTP_409_CONFLICT,
                error_code="insufficient_stock",
            )

        # Confirm allocation status -> reserved; compensate stock if confirmation fails.
        try:
            confirmed = await db[ALLOCATIONS_COLLECTION].find_one_and_update(
                {"id": allocation_id, "status": AllocationStatus.RESERVING.value},
                {
                    "$set": {
                        "status": AllocationStatus.RESERVED.value,
                        "updated_at": utc_now(),
                    }
                },
                projection={"_id": 0},
                return_document=ReturnDocument.AFTER,
            )
            if confirmed is None:
                raise RuntimeError("Allocation intent missing during confirmation.")
        except Exception as confirm_exc:
            await _compensate_inventory_reservation(
                db=db,
                inventory_id=payload.inventory_id,
                reservation_token=reservation_token,
                quantity=payload.allocated_quantity,
            )
            await db[ALLOCATIONS_COLLECTION].update_one(
                {"id": allocation_id},
                {
                    "$set": {
                        "status": AllocationStatus.FAILED.value,
                        "failure_reason": "Allocation confirmation failed; inventory reservation rolled back.",
                        "updated_at": utc_now(),
                    }
                },
            )
            if isinstance(confirm_exc, PyMongoError):
                raise_database_exception(confirm_exc)
            raise AppException(
                detail="Allocation confirmation failed; stock reservation was safely released.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                error_code="allocation_confirmation_failed",
            ) from confirm_exc

    except PyMongoError as exc:
        raise_database_exception(exc)

    from app.services.analytics_service import invalidate_forecast_cache
    from app.services.geo_service import invalidate_geo_cache

    invalidate_forecast_cache()
    invalidate_geo_cache()

    available = int(updated_inventory["available_quantity"])
    reserved = int(updated_inventory["reserved_quantity"])
    return (
        AllocationCommitResponse(
            allocation=_to_response(confirmed),
            inventory_available_quantity=available,
            inventory_reserved_quantity=reserved,
            inventory_unreserved_quantity=compute_unreserved_quantity(
                available, reserved
            ),
            idempotent_replay=False,
        ),
        False,
    )


async def release_allocation(
    db: AsyncDatabase, allocation_id: str
) -> AllocationReleaseResponse:
    """Safely release a reserved allocation and return stock without deleting history."""
    try:
        existing = await db[ALLOCATIONS_COLLECTION].find_one(
            {"id": allocation_id}, {"_id": 0}
        )
        if existing is None:
            raise AppException(
                detail=f"Allocation '{allocation_id}' was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                error_code="allocation_not_found",
            )

        if existing.get("status") != AllocationStatus.RESERVED.value:
            raise AppException(
                detail=(
                    f"Allocation '{allocation_id}' has status '{existing.get('status')}' "
                    "and cannot be released (only 'reserved' allocations can be released)."
                ),
                status_code=status.HTTP_409_CONFLICT,
                error_code="invalid_allocation_state",
            )

        claimed = await db[ALLOCATIONS_COLLECTION].find_one_and_update(
            {"id": allocation_id, "status": AllocationStatus.RESERVED.value},
            {
                "$set": {
                    "status": AllocationStatus.RELEASING.value,
                    "updated_at": utc_now(),
                }
            },
            projection={"_id": 0},
            return_document=ReturnDocument.AFTER,
        )
        if claimed is None:
            raise AppException(
                detail=f"Allocation '{allocation_id}' is already being released or no longer reserved.",
                status_code=status.HTTP_409_CONFLICT,
                error_code="invalid_allocation_state",
            )

        qty = int(claimed["allocated_quantity"])
        inv_id = str(claimed["inventory_id"])
        token = claimed.get("reservation_token")

        inv_filter: dict[str, Any] = {
            "id": inv_id,
            "reserved_quantity": {"$gte": qty},
        }
        inv_update: dict[str, Any] = {
            "$inc": {"reserved_quantity": -qty},
            "$set": {"updated_at": utc_now()},
        }
        if token:
            inv_filter[f"active_reservations.{token}"] = {"$exists": True}
            inv_update["$unset"] = {f"active_reservations.{token}": ""}

        try:
            updated_inventory = await db[INVENTORY_COLLECTION].find_one_and_update(
                inv_filter,
                inv_update,
                projection={"_id": 0},
                return_document=ReturnDocument.AFTER,
            )
        except PyMongoError:
            # Restore reserved status if inventory release hits a transient DB error.
            await db[ALLOCATIONS_COLLECTION].update_one(
                {"id": allocation_id, "status": AllocationStatus.RELEASING.value},
                {
                    "$set": {
                        "status": AllocationStatus.RESERVED.value,
                        "updated_at": utc_now(),
                    }
                },
            )
            raise

        if updated_inventory is None:
            await db[ALLOCATIONS_COLLECTION].update_one(
                {"id": allocation_id, "status": AllocationStatus.RELEASING.value},
                {
                    "$set": {
                        "status": AllocationStatus.RESERVED.value,
                        "updated_at": utc_now(),
                    }
                },
            )
            raise AppException(
                detail="Matching inventory reservation could not be verified for release.",
                status_code=status.HTTP_409_CONFLICT,
                error_code="inventory_reservation_mismatch",
            )

        now = utc_now()
        released_doc = await db[ALLOCATIONS_COLLECTION].find_one_and_update(
            {"id": allocation_id, "status": AllocationStatus.RELEASING.value},
            {
                "$set": {
                    "status": AllocationStatus.RELEASED.value,
                    "released_at": now,
                    "updated_at": now,
                }
            },
            projection={"_id": 0},
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError as exc:
        raise_database_exception(exc)

    from app.services.analytics_service import invalidate_forecast_cache
    from app.services.geo_service import invalidate_geo_cache

    invalidate_forecast_cache()
    invalidate_geo_cache()

    available = int(updated_inventory["available_quantity"])
    reserved = int(updated_inventory["reserved_quantity"])
    return AllocationReleaseResponse(
        allocation=_to_response(released_doc),
        released_quantity=qty,
        inventory_available_quantity=available,
        inventory_reserved_quantity=reserved,
        inventory_unreserved_quantity=compute_unreserved_quantity(available, reserved),
    )


async def recover_incomplete_allocations(
    db: AsyncDatabase, stale_after_seconds: int = 30
) -> int:
    """Recover stale `reserving` allocation intents and compensate any held stock tokens."""
    cutoff = utc_now() - timedelta(seconds=max(0, stale_after_seconds))
    recovered_count = 0

    stale_docs = await db[ALLOCATIONS_COLLECTION].find(
        {
            "status": AllocationStatus.RESERVING.value,
            "created_at": {"$lte": cutoff},
        },
        {"_id": 0},
    ).to_list(length=500)

    for doc in stale_docs:
        token = doc.get("reservation_token")
        qty = int(doc.get("allocated_quantity") or 0)
        inv_id = str(doc.get("inventory_id", ""))
        if token and qty > 0 and inv_id:
            await _compensate_inventory_reservation(db, inv_id, token, qty)

        result = await db[ALLOCATIONS_COLLECTION].update_one(
            {"id": doc["id"], "status": AllocationStatus.RESERVING.value},
            {
                "$set": {
                    "status": AllocationStatus.FAILED.value,
                    "failure_reason": "Recovered incomplete allocation intent; any held reservation was released.",
                    "updated_at": utc_now(),
                }
            },
        )
        if result.modified_count > 0:
            recovered_count += 1

    return recovered_count


async def list_allocations(
    db: AsyncDatabase,
    request_id: Optional[str] = None,
    inventory_id: Optional[str] = None,
    allocation_status: Optional[AllocationStatus] = None,
    limit: int = 20,
    offset: int = 0,
) -> AllocationListResponse:
    """Retrieve stored allocation records with optional filtering and pagination."""
    query: dict[str, Any] = {}
    if request_id and request_id.strip():
        query["request_id"] = request_id.strip()
    if inventory_id and inventory_id.strip():
        query["inventory_id"] = inventory_id.strip()
    if allocation_status is not None:
        query["status"] = allocation_status.value

    collection = db[ALLOCATIONS_COLLECTION]
    try:
        total = await collection.count_documents(query)
        cursor = (
            collection.find(query, {"_id": 0})
            .sort("created_at", DESCENDING)
            .skip(offset)
            .limit(limit)
        )
        documents = await cursor.to_list(length=limit)
    except PyMongoError as exc:
        raise_database_exception(exc)

    return AllocationListResponse(
        items=[_to_response(doc) for doc in documents],
        total=total,
        limit=limit,
        offset=offset,
    )


async def get_allocation(
    db: AsyncDatabase, allocation_id: str
) -> AllocationResponse:
    """Retrieve a single allocation record by public ID."""
    try:
        document = await db[ALLOCATIONS_COLLECTION].find_one(
            {"id": allocation_id}, {"_id": 0}
        )
    except PyMongoError as exc:
        raise_database_exception(exc)

    if document is None:
        raise AppException(
            detail=f"Allocation '{allocation_id}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="allocation_not_found",
        )
    return _to_response(document)

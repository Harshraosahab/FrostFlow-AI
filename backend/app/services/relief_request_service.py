"""Business logic and MongoDB operations for relief requests."""

import uuid
from typing import Any, Optional

from fastapi import status
from pymongo import DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.database import RELIEF_REQUESTS_COLLECTION
from app.core.exceptions import AppException
from app.schemas.common import DeleteResponse
from app.schemas.relief_request import (
    LocationPrecision,
    LocationSource,
    ReliefCategory,
    ReliefPriority,
    ReliefRequestCreate,
    ReliefRequestListResponse,
    ReliefRequestResponse,
    ReliefRequestUpdate,
    ReliefStatus,
    normalize_location_text,
)
from app.services.db_helpers import (
    clean_document,
    contains_regex,
    raise_database_exception,
    utc_now,
)


def _invalidate_caches() -> None:
    from app.services.analytics_service import invalidate_forecast_cache
    from app.services.geo_service import invalidate_geo_cache

    invalidate_forecast_cache()
    invalidate_geo_cache()


def _to_response(document: dict[str, Any]) -> ReliefRequestResponse:
    cleaned = clean_document(document)
    location_value = cleaned.get("location", "")
    if not cleaned.get("location_text") and location_value:
        cleaned["location_text"] = location_value
    if not cleaned.get("normalized_location") and location_value:
        cleaned["normalized_location"] = normalize_location_text(location_value)
    return ReliefRequestResponse(**cleaned)


async def create_relief_request(
    db: AsyncDatabase, payload: ReliefRequestCreate
) -> ReliefRequestResponse:
    """Insert a new relief request document into MongoDB."""
    created, _ = await create_relief_request_idempotent(db, payload, idempotency_key=None)
    return created


async def create_relief_request_idempotent(
    db: AsyncDatabase,
    payload: ReliefRequestCreate,
    idempotency_key: Optional[str] = None,
) -> tuple[ReliefRequestResponse, bool]:
    """Insert a relief request or return an existing one if the idempotency key already exists."""
    collection = db[RELIEF_REQUESTS_COLLECTION]

    if idempotency_key:
        try:
            existing = await collection.find_one(
                {"idempotency_key": idempotency_key}, {"_id": 0}
            )
            if existing is not None:
                return _to_response(existing), True
        except PyMongoError as exc:
            raise_database_exception(exc)

    now = utc_now()
    has_coords = payload.latitude is not None and payload.longitude is not None
    if has_coords:
        resolved_source = (
            payload.location_source.value
            if payload.location_source is not None
            else LocationSource.MANUAL_VERIFIED.value
        )
        resolved_precision = (
            payload.location_precision.value
            if payload.location_precision is not None
            else LocationPrecision.EXACT.value
        )
        if payload.location_verified is not None:
            resolved_verified = payload.location_verified
        else:
            resolved_verified = resolved_source in (
                LocationSource.MANUAL_VERIFIED.value,
                LocationSource.IMPORTED_VERIFIED.value,
            )
        resolved_geocoded_at = (
            now
            if resolved_source == LocationSource.GEOCODING_PROVIDER.value
            else None
        )
    else:
        resolved_source = LocationSource.NOT_GEOCODED.value
        resolved_precision = LocationPrecision.UNKNOWN.value
        resolved_verified = False
        resolved_geocoded_at = None

    document: dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "requester_name": payload.requester_name,
        "location": payload.location,
        "location_text": payload.location,
        "normalized_location": normalize_location_text(payload.location),
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "location_source": resolved_source,
        "location_precision": resolved_precision,
        "location_verified": resolved_verified,
        "geocoded_at": resolved_geocoded_at,
        "category": payload.category.value,
        "quantity": payload.quantity,
        "unit": payload.unit,
        "priority": payload.priority.value,
        "description": payload.description,
        "status": ReliefStatus.PENDING.value,
        "created_at": now,
        "updated_at": now,
    }
    if idempotency_key:
        document["idempotency_key"] = idempotency_key

    try:
        await collection.insert_one(dict(document))
    except DuplicateKeyError as exc:
        if idempotency_key:
            existing = await collection.find_one(
                {"idempotency_key": idempotency_key}, {"_id": 0}
            )
            if existing is not None:
                return _to_response(existing), True
        raise_database_exception(exc)
    except PyMongoError as exc:
        raise_database_exception(exc)

    _invalidate_caches()
    return _to_response(document), False


async def list_relief_requests(
    db: AsyncDatabase,
    priority: Optional[ReliefPriority] = None,
    request_status: Optional[ReliefStatus] = None,
    category: Optional[ReliefCategory] = None,
    location: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> ReliefRequestListResponse:
    """Query relief requests with optional filters and pagination."""
    query: dict[str, Any] = {}
    if priority is not None:
        query["priority"] = priority.value
    if request_status is not None:
        query["status"] = request_status.value
    if category is not None:
        query["category"] = category.value
    if location and location.strip():
        query["location"] = contains_regex(location)
    if search and search.strip():
        pattern = contains_regex(search)
        query["$or"] = [
            {"id": pattern},
            {"location": pattern},
            {"requester_name": pattern},
        ]

    collection = db[RELIEF_REQUESTS_COLLECTION]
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

    return ReliefRequestListResponse(
        items=[_to_response(doc) for doc in documents],
        total=total,
        limit=limit,
        offset=offset,
    )


async def get_relief_request(
    db: AsyncDatabase, request_id: str
) -> ReliefRequestResponse:
    """Fetch a single relief request by its public ID."""
    try:
        document = await db[RELIEF_REQUESTS_COLLECTION].find_one(
            {"id": request_id}, {"_id": 0}
        )
    except PyMongoError as exc:
        raise_database_exception(exc)

    if document is None:
        raise AppException(
            detail=f"Relief request '{request_id}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="request_not_found",
        )
    return _to_response(document)


async def update_relief_request(
    db: AsyncDatabase, request_id: str, payload: ReliefRequestUpdate
) -> ReliefRequestResponse:
    """Apply partial updates to an existing relief request."""
    updates: dict[str, Any] = {}
    for field_name, field_value in payload.model_dump(exclude_unset=True).items():
        if hasattr(field_value, "value"):
            updates[field_name] = field_value.value
        else:
            updates[field_name] = field_value

    if "location" in updates and updates["location"] is not None:
        new_norm = normalize_location_text(updates["location"])
        updates["location_text"] = updates["location"]
        updates["normalized_location"] = new_norm
        if "latitude" not in updates:
            try:
                existing_doc = await db[RELIEF_REQUESTS_COLLECTION].find_one(
                    {"id": request_id},
                    {"_id": 0, "location": 1, "normalized_location": 1},
                )
            except PyMongoError as exc:
                raise_database_exception(exc)
            if existing_doc is not None:
                prev_norm = existing_doc.get("normalized_location") or normalize_location_text(
                    existing_doc.get("location", "")
                )
                if prev_norm != new_norm:
                    updates["latitude"] = None
                    updates["longitude"] = None
                    updates["location_source"] = LocationSource.NOT_GEOCODED.value
                    updates["location_precision"] = LocationPrecision.UNKNOWN.value
                    updates["location_verified"] = False
                    updates["geocoded_at"] = None

    if "latitude" in updates and updates["latitude"] is None:
        updates["location_source"] = LocationSource.NOT_GEOCODED.value
        updates["location_precision"] = LocationPrecision.UNKNOWN.value
        updates["location_verified"] = False
        updates["geocoded_at"] = None

    updates["updated_at"] = utc_now()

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
    _invalidate_caches()
    return _to_response(updated)


async def delete_relief_request(
    db: AsyncDatabase, request_id: str
) -> DeleteResponse:
    """Delete a relief request by public ID."""
    try:
        result = await db[RELIEF_REQUESTS_COLLECTION].delete_one({"id": request_id})
    except PyMongoError as exc:
        raise_database_exception(exc)

    if result.deleted_count == 0:
        raise AppException(
            detail=f"Relief request '{request_id}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="request_not_found",
        )
    _invalidate_caches()
    return DeleteResponse(deleted=True, id=request_id)

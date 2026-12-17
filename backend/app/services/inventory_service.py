"""Business logic and MongoDB operations for inventory items."""

import uuid
from typing import Any, Optional

from fastapi import status
from pymongo import DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.core.database import INVENTORY_COLLECTION
from app.core.exceptions import AppException
from app.schemas.common import DeleteResponse
from app.schemas.inventory import (
    InventoryCreate,
    InventoryListResponse,
    InventoryResponse,
    InventoryUpdate,
    compute_unreserved_quantity,
    derive_stock_status,
)
from app.schemas.relief_request import ReliefCategory
from app.services.db_helpers import (
    clean_document,
    contains_regex,
    raise_database_exception,
    utc_now,
)


def _to_response(document: dict[str, Any]) -> InventoryResponse:
    cleaned = clean_document(document)
    available = cleaned["available_quantity"]
    reserved = cleaned["reserved_quantity"]
    return InventoryResponse(
        **cleaned,
        unreserved_quantity=compute_unreserved_quantity(available, reserved),
        stock_status=derive_stock_status(available, reserved),
    )


async def create_inventory_item(
    db: AsyncDatabase, payload: InventoryCreate
) -> InventoryResponse:
    """Insert a new inventory item into MongoDB."""
    now = utc_now()
    document = {
        "id": str(uuid.uuid4()),
        "item_name": payload.item_name,
        "category": payload.category.value,
        "available_quantity": payload.available_quantity,
        "reserved_quantity": payload.reserved_quantity,
        "unit": payload.unit,
        "location": payload.location,
        "created_at": now,
        "updated_at": now,
    }
    try:
        await db[INVENTORY_COLLECTION].insert_one(dict(document))
    except PyMongoError as exc:
        raise_database_exception(exc)

    from app.services.analytics_service import invalidate_forecast_cache
    from app.services.geo_service import invalidate_geo_cache

    invalidate_forecast_cache()
    invalidate_geo_cache()
    return _to_response(document)


async def list_inventory_items(
    db: AsyncDatabase,
    search: Optional[str] = None,
    category: Optional[ReliefCategory] = None,
    location: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> InventoryListResponse:
    """Query inventory items with optional search, filters, and pagination."""
    query: dict[str, Any] = {}
    if search and search.strip():
        query["item_name"] = contains_regex(search)
    if category is not None:
        query["category"] = category.value
    if location and location.strip():
        query["location"] = contains_regex(location)

    collection = db[INVENTORY_COLLECTION]
    try:
        total = await collection.count_documents(query)
        cursor = (
            collection.find(query, {"_id": 0})
            .sort("updated_at", DESCENDING)
            .skip(offset)
            .limit(limit)
        )
        documents = await cursor.to_list(length=limit)
    except PyMongoError as exc:
        raise_database_exception(exc)

    return InventoryListResponse(
        items=[_to_response(doc) for doc in documents],
        total=total,
        limit=limit,
        offset=offset,
    )


async def get_inventory_item(
    db: AsyncDatabase, inventory_id: str
) -> InventoryResponse:
    """Retrieve a single inventory item by public ID."""
    try:
        document = await db[INVENTORY_COLLECTION].find_one(
            {"id": inventory_id}, {"_id": 0}
        )
    except PyMongoError as exc:
        raise_database_exception(exc)

    if document is None:
        raise AppException(
            detail=f"Inventory item '{inventory_id}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="inventory_not_found",
        )
    return _to_response(document)


async def update_inventory_item(
    db: AsyncDatabase, inventory_id: str, payload: InventoryUpdate
) -> InventoryResponse:
    """Validate and apply partial updates to an inventory item."""
    collection = db[INVENTORY_COLLECTION]
    try:
        existing = await collection.find_one({"id": inventory_id}, {"_id": 0})
    except PyMongoError as exc:
        raise_database_exception(exc)

    if existing is None:
        raise AppException(
            detail=f"Inventory item '{inventory_id}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="inventory_not_found",
        )

    updates: dict[str, Any] = {}
    for field_name, field_value in payload.model_dump(exclude_unset=True).items():
        if hasattr(field_value, "value"):
            updates[field_name] = field_value.value
        else:
            updates[field_name] = field_value

    next_available = updates.get("available_quantity", existing["available_quantity"])
    next_reserved = updates.get("reserved_quantity", existing["reserved_quantity"])
    if next_reserved > next_available:
        raise AppException(
            detail="reserved_quantity cannot exceed available_quantity.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code="invalid_stock_quantity",
        )

    updates["updated_at"] = utc_now()

    try:
        updated = await collection.find_one_and_update(
            {"id": inventory_id},
            {"$set": updates},
            projection={"_id": 0},
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError as exc:
        raise_database_exception(exc)

    if updated is None:
        raise AppException(
            detail=f"Inventory item '{inventory_id}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="inventory_not_found",
        )
    from app.services.analytics_service import invalidate_forecast_cache
    from app.services.geo_service import invalidate_geo_cache

    invalidate_forecast_cache()
    invalidate_geo_cache()
    return _to_response(updated)


async def delete_inventory_item(
    db: AsyncDatabase, inventory_id: str
) -> DeleteResponse:
    """Delete an inventory item by public ID."""
    try:
        result = await db[INVENTORY_COLLECTION].delete_one({"id": inventory_id})
    except PyMongoError as exc:
        raise_database_exception(exc)

    if result.deleted_count == 0:
        raise AppException(
            detail=f"Inventory item '{inventory_id}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="inventory_not_found",
        )
    from app.services.analytics_service import invalidate_forecast_cache
    from app.services.geo_service import invalidate_geo_cache

    invalidate_forecast_cache()
    invalidate_geo_cache()
    return DeleteResponse(deleted=True, id=inventory_id)

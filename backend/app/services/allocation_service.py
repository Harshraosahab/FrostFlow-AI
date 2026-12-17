"""Business logic and MongoDB operations for allocation record storage."""

import uuid
from typing import Any, Optional

from fastapi import status
from pymongo import DESCENDING
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.core.database import (
    ALLOCATIONS_COLLECTION,
    INVENTORY_COLLECTION,
    RELIEF_REQUESTS_COLLECTION,
)
from app.core.exceptions import AppException
from app.schemas.allocation import (
    AllocationCreate,
    AllocationListResponse,
    AllocationResponse,
    AllocationStatus,
)
from app.services.db_helpers import clean_document, raise_database_exception, utc_now


def _to_response(document: dict[str, Any]) -> AllocationResponse:
    return AllocationResponse(**clean_document(document))


async def create_allocation(
    db: AsyncDatabase, payload: AllocationCreate
) -> AllocationResponse:
    """Store an allocation record after verifying referenced request and inventory exist.

    Does not deduct inventory stock or execute automated allocation in Part 3.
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
    except PyMongoError as exc:
        raise_database_exception(exc)

    return _to_response(document)


async def list_allocations(
    db: AsyncDatabase,
    request_id: Optional[str] = None,
    allocation_status: Optional[AllocationStatus] = None,
    limit: int = 20,
    offset: int = 0,
) -> AllocationListResponse:
    """Retrieve stored allocation records with optional filtering and pagination."""
    query: dict[str, Any] = {}
    if request_id and request_id.strip():
        query["request_id"] = request_id.strip()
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

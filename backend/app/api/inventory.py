"""REST API endpoints for winter relief inventory."""

from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from pymongo.asynchronous.database import AsyncDatabase

from app.core.database import get_database
from app.schemas.common import DeleteResponse
from app.schemas.error import ErrorResponse
from app.schemas.inventory import (
    InventoryCreate,
    InventoryListResponse,
    InventoryResponse,
    InventoryUpdate,
)
from app.schemas.relief_request import ReliefCategory
from app.services import inventory_service

router = APIRouter(prefix="/inventory", tags=["inventory"])


@router.post(
    "",
    response_model=InventoryResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Create an inventory item",
    description="Validate and persist a new winter relief supply record in MongoDB.",
)
async def create_inventory_item(
    payload: InventoryCreate,
    db: AsyncDatabase = Depends(get_database),
) -> InventoryResponse:
    return await inventory_service.create_inventory_item(db, payload)


@router.get(
    "",
    response_model=InventoryListResponse,
    status_code=status.HTTP_200_OK,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse}},
    summary="List inventory items",
    description="Retrieve inventory items with optional search by item name, category filter, location filter, and pagination.",
)
async def list_inventory_items(
    search: Optional[str] = Query(default=None, max_length=140),
    category: Optional[ReliefCategory] = Query(default=None),
    location: Optional[str] = Query(default=None, max_length=160),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncDatabase = Depends(get_database),
) -> InventoryListResponse:
    return await inventory_service.list_inventory_items(
        db=db,
        search=search,
        category=category,
        location=location,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{inventory_id}",
    response_model=InventoryResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Get an inventory item",
    description="Retrieve a single inventory record by its public ID.",
)
async def get_inventory_item(
    inventory_id: str,
    db: AsyncDatabase = Depends(get_database),
) -> InventoryResponse:
    return await inventory_service.get_inventory_item(db, inventory_id)


@router.patch(
    "/{inventory_id}",
    response_model=InventoryResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Update an inventory item",
    description="Update inventory fields or stock quantities while enforcing non-negative and reserved <= available rules.",
)
async def update_inventory_item(
    inventory_id: str,
    payload: InventoryUpdate,
    db: AsyncDatabase = Depends(get_database),
) -> InventoryResponse:
    return await inventory_service.update_inventory_item(db, inventory_id, payload)


@router.delete(
    "/{inventory_id}",
    response_model=DeleteResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Delete an inventory item",
    description="Delete an inventory record by its public ID.",
)
async def delete_inventory_item(
    inventory_id: str,
    db: AsyncDatabase = Depends(get_database),
) -> DeleteResponse:
    return await inventory_service.delete_inventory_item(db, inventory_id)

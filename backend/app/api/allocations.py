"""REST API endpoints for basic allocation record storage and retrieval."""

from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from pymongo.asynchronous.database import AsyncDatabase

from app.core.database import get_database
from app.schemas.allocation import (
    AllocationCreate,
    AllocationListResponse,
    AllocationResponse,
    AllocationStatus,
)
from app.schemas.error import ErrorResponse
from app.services import allocation_service

router = APIRouter(prefix="/allocations", tags=["allocations"])


@router.post(
    "",
    response_model=AllocationResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Create an allocation record",
    description="Store an allocation record referencing an existing relief request and inventory item. Does not deduct stock in Part 3.",
)
async def create_allocation(
    payload: AllocationCreate,
    db: AsyncDatabase = Depends(get_database),
) -> AllocationResponse:
    return await allocation_service.create_allocation(db, payload)


@router.get(
    "",
    response_model=AllocationListResponse,
    status_code=status.HTTP_200_OK,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse}},
    summary="List allocation records",
    description="Retrieve stored allocation records with optional request_id and status filtering.",
)
async def list_allocations(
    request_id: Optional[str] = Query(default=None, max_length=64),
    allocation_status: Optional[AllocationStatus] = Query(
        default=None, alias="status"
    ),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncDatabase = Depends(get_database),
) -> AllocationListResponse:
    return await allocation_service.list_allocations(
        db=db,
        request_id=request_id,
        allocation_status=allocation_status,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{allocation_id}",
    response_model=AllocationResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Get an allocation record",
    description="Retrieve a single stored allocation record by its public ID.",
)
async def get_allocation(
    allocation_id: str,
    db: AsyncDatabase = Depends(get_database),
) -> AllocationResponse:
    return await allocation_service.get_allocation(db, allocation_id)

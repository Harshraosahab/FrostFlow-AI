"""REST API endpoints for intelligent allocation recommendations, commit, release, and history."""

from typing import Optional

from fastapi import APIRouter, Body, Depends, Header, Query, Response, status
from pymongo.asynchronous.database import AsyncDatabase

from app.core.database import get_database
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
)
from app.schemas.error import ErrorResponse
from app.services import allocation_service

router = APIRouter(prefix="/allocations", tags=["allocations"])


@router.post(
    "/recommend",
    response_model=AllocationRecommendResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Generate read-only allocation recommendations",
    description=(
        "Evaluate eligible relief requests against unreserved inventory using "
        "priority, waiting time, and stock coverage scoring. Never modifies stock or requests."
    ),
)
async def recommend_allocations(
    payload: Optional[AllocationRecommendRequest] = Body(default=None),
    db: AsyncDatabase = Depends(get_database),
) -> AllocationRecommendResponse:
    return await allocation_service.recommend_allocations(db, payload)


@router.post(
    "/commit",
    response_model=AllocationCommitResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_200_OK: {
            "model": AllocationCommitResponse,
            "description": "Idempotent replay returned existing reserved allocation.",
        },
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Confirm and atomically reserve an allocation",
    description=(
        "Explicitly confirm an allocation with an idempotency key. Atomically reserves "
        "unreserved inventory stock and prevents duplicate active allocations."
    ),
)
async def commit_allocation(
    payload: AllocationCommitRequest,
    response: Response,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: AsyncDatabase = Depends(get_database),
) -> AllocationCommitResponse:
    result, is_replay = await allocation_service.commit_allocation(
        db=db,
        payload=payload,
        header_idempotency_key=idempotency_key,
    )
    if is_replay:
        response.status_code = status.HTTP_200_OK
    return result


@router.post(
    "/{allocation_id}/release",
    response_model=AllocationReleaseResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Release a reserved allocation",
    description=(
        "Return reserved stock from a 'reserved' allocation back to unreserved inventory "
        "while preserving an auditable allocation record."
    ),
)
async def release_allocation(
    allocation_id: str,
    db: AsyncDatabase = Depends(get_database),
) -> AllocationReleaseResponse:
    return await allocation_service.release_allocation(db, allocation_id)


@router.post(
    "",
    response_model=AllocationResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Create a basic allocation record",
    description="Store an allocation record referencing an existing relief request and inventory item without reserving stock.",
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
    description="Retrieve stored allocation records with optional request_id, inventory_id, and status filtering.",
)
async def list_allocations(
    request_id: Optional[str] = Query(default=None, max_length=64),
    inventory_id: Optional[str] = Query(default=None, max_length=64),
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
        inventory_id=inventory_id,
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

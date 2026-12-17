"""REST API endpoints for winter relief requests."""

from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from pymongo.asynchronous.database import AsyncDatabase

from app.core.database import get_database
from app.schemas.common import DeleteResponse
from app.schemas.error import ErrorResponse
from app.schemas.relief_request import (
    ReliefCategory,
    ReliefPriority,
    ReliefRequestCreate,
    ReliefRequestListResponse,
    ReliefRequestResponse,
    ReliefRequestUpdate,
    ReliefStatus,
)
from app.services import relief_request_service

router = APIRouter(prefix="/requests", tags=["relief-requests"])


@router.post(
    "",
    response_model=ReliefRequestResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Create a relief request",
    description="Validate and persist a new winter relief request in MongoDB.",
)
async def create_relief_request(
    payload: ReliefRequestCreate,
    db: AsyncDatabase = Depends(get_database),
) -> ReliefRequestResponse:
    return await relief_request_service.create_relief_request(db, payload)


@router.get(
    "",
    response_model=ReliefRequestListResponse,
    status_code=status.HTTP_200_OK,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse}},
    summary="List relief requests",
    description="Retrieve relief requests with optional filtering by priority, status, category, location, or search query.",
)
async def list_relief_requests(
    priority: Optional[ReliefPriority] = Query(default=None),
    request_status: Optional[ReliefStatus] = Query(default=None, alias="status"),
    category: Optional[ReliefCategory] = Query(default=None),
    location: Optional[str] = Query(default=None, max_length=160),
    search: Optional[str] = Query(default=None, max_length=160),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncDatabase = Depends(get_database),
) -> ReliefRequestListResponse:
    return await relief_request_service.list_relief_requests(
        db=db,
        priority=priority,
        request_status=request_status,
        category=category,
        location=location,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{request_id}",
    response_model=ReliefRequestResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Get a relief request",
    description="Retrieve a single relief request by its public ID.",
)
async def get_relief_request(
    request_id: str,
    db: AsyncDatabase = Depends(get_database),
) -> ReliefRequestResponse:
    return await relief_request_service.get_relief_request(db, request_id)


@router.patch(
    "/{request_id}",
    response_model=ReliefRequestResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Update a relief request",
    description="Partially update supported fields on an existing relief request.",
)
async def update_relief_request(
    request_id: str,
    payload: ReliefRequestUpdate,
    db: AsyncDatabase = Depends(get_database),
) -> ReliefRequestResponse:
    return await relief_request_service.update_relief_request(db, request_id, payload)


@router.delete(
    "/{request_id}",
    response_model=DeleteResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Delete a relief request",
    description="Delete an existing relief request by its public ID.",
)
async def delete_relief_request(
    request_id: str,
    db: AsyncDatabase = Depends(get_database),
) -> DeleteResponse:
    return await relief_request_service.delete_relief_request(db, request_id)

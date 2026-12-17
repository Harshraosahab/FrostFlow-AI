"""Geographic intelligence, geocoding, hotspot, and map data API endpoints."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query, status as http_status
from pymongo.asynchronous.database import AsyncDatabase

from app.core.database import get_database
from app.schemas.error import ErrorResponse
from app.schemas.geo import (
    GeocodeRequest,
    GeocodeResponse,
    GeoHotspotsResponse,
    GeoMapDataResponse,
    GeoOverviewResponse,
    GeoShortagesResponse,
    LocationVerificationUpdate,
    RegionalDemandResponse,
)
from app.schemas.relief_request import (
    ReliefCategory,
    ReliefPriority,
    ReliefRequestResponse,
    ReliefStatus,
)
from app.services import geo_service, geocoding_service

router = APIRouter(prefix="/geo", tags=["geographic-intelligence"])


@router.get(
    "/overview",
    response_model=GeoOverviewResponse,
    status_code=http_status.HTTP_200_OK,
    responses={
        http_status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
        http_status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Geographic intelligence summary metrics",
    description=(
        "Return geographic coverage, hotspot counts, unlocated requests, and shortage "
        "counts across matching MongoDB relief requests."
    ),
)
async def read_geo_overview(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    priority: Optional[ReliefPriority] = Query(default=None),
    category: Optional[ReliefCategory] = Query(default=None),
    location: Optional[str] = Query(default=None, max_length=160),
    req_status: Optional[ReliefStatus] = Query(default=None, alias="status"),
    db: AsyncDatabase = Depends(get_database),
) -> GeoOverviewResponse:
    return await geo_service.get_geo_overview(
        db=db,
        start_date=start_date,
        end_date=end_date,
        priority=priority,
        category=category,
        location=location,
        req_status=req_status,
    )


@router.get(
    "/locations",
    response_model=RegionalDemandResponse,
    status_code=http_status.HTTP_200_OK,
    responses={
        http_status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
        http_status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Regional demand aggregated by normalized location",
    description="Aggregate request counts, priority breakdowns, categories, and trends by location.",
)
async def read_regional_locations(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    priority: Optional[ReliefPriority] = Query(default=None),
    category: Optional[ReliefCategory] = Query(default=None),
    location: Optional[str] = Query(default=None, max_length=160),
    req_status: Optional[ReliefStatus] = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncDatabase = Depends(get_database),
) -> RegionalDemandResponse:
    result = await geo_service.get_regional_demand(
        db=db,
        start_date=start_date,
        end_date=end_date,
        priority=priority,
        category=category,
        location=location,
        req_status=req_status,
    )
    if offset > 0 or len(result.locations) > limit:
        return RegionalDemandResponse(
            generated_at=result.generated_at,
            total_locations=result.total_locations,
            locations=result.locations[offset : offset + limit],
        )
    return result


@router.get(
    "/hotspots",
    response_model=GeoHotspotsResponse,
    status_code=http_status.HTTP_200_OK,
    responses={
        http_status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
        http_status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Explainable geographic demand hotspots",
    description=(
        "Evaluate locations using deterministic scoring across volume, requested quantity, "
        "priority severity, and recent trend. Areas with a single request are never labeled hotspots."
    ),
)
async def read_geo_hotspots(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    priority: Optional[ReliefPriority] = Query(default=None),
    category: Optional[ReliefCategory] = Query(default=None),
    location: Optional[str] = Query(default=None, max_length=160),
    req_status: Optional[ReliefStatus] = Query(default=None, alias="status"),
    db: AsyncDatabase = Depends(get_database),
) -> GeoHotspotsResponse:
    return await geo_service.get_geo_hotspots(
        db=db,
        start_date=start_date,
        end_date=end_date,
        priority=priority,
        category=category,
        location=location,
        req_status=req_status,
    )


@router.get(
    "/shortages",
    response_model=GeoShortagesResponse,
    status_code=http_status.HTTP_200_OK,
    responses={
        http_status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
        http_status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Geographic supply shortage comparison",
    description=(
        "Compare regional demand against inventory only where an explicit inventory location "
        "matches the request location."
    ),
)
async def read_geo_shortages(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    priority: Optional[ReliefPriority] = Query(default=None),
    category: Optional[ReliefCategory] = Query(default=None),
    location: Optional[str] = Query(default=None, max_length=160),
    req_status: Optional[ReliefStatus] = Query(default=None, alias="status"),
    db: AsyncDatabase = Depends(get_database),
) -> GeoShortagesResponse:
    return await geo_service.get_geo_shortages(
        db=db,
        start_date=start_date,
        end_date=end_date,
        priority=priority,
        category=category,
        location=location,
        req_status=req_status,
    )


@router.get(
    "/map-data",
    response_model=GeoMapDataResponse,
    status_code=http_status.HTTP_200_OK,
    responses={
        http_status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
        http_status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Map markers and separate unlocated requests",
    description=(
        "Return map-ready coordinates strictly for requests with valid coordinates, alongside "
        "a separate list of requests missing valid coordinates."
    ),
)
async def read_geo_map_data(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    priority: Optional[ReliefPriority] = Query(default=None),
    category: Optional[ReliefCategory] = Query(default=None),
    location: Optional[str] = Query(default=None, max_length=160),
    req_status: Optional[ReliefStatus] = Query(default=None, alias="status"),
    db: AsyncDatabase = Depends(get_database),
) -> GeoMapDataResponse:
    return await geo_service.get_geo_map_data(
        db=db,
        start_date=start_date,
        end_date=end_date,
        priority=priority,
        category=category,
        location=location,
        req_status=req_status,
    )


@router.post(
    "/geocode",
    response_model=GeocodeResponse,
    status_code=http_status.HTTP_200_OK,
    summary="Look up coordinate candidates via OpenStreetMap Nominatim",
    description=(
        "Query OpenStreetMap Nominatim for candidate coordinates with caching and rate limiting. "
        "Does not automatically persist coordinates or modify database records."
    ),
)
async def geocode_location_query(payload: GeocodeRequest) -> GeocodeResponse:
    return await geocoding_service.geocode_location(payload.location_query)


@router.patch(
    "/requests/{request_id}/location",
    response_model=ReliefRequestResponse,
    status_code=http_status.HTTP_200_OK,
    responses={
        http_status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        http_status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Confirm or manually verify request coordinates",
    description=(
        "Save reviewed coordinates and verification provenance for a relief request while "
        "preserving the original user-entered location text."
    ),
)
async def verify_request_coordinates(
    request_id: str,
    payload: LocationVerificationUpdate,
    db: AsyncDatabase = Depends(get_database),
) -> ReliefRequestResponse:
    return await geo_service.verify_request_location(
        db=db,
        request_id=request_id,
        payload=payload,
    )

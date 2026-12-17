"""Demand analytics and 7-day prediction API endpoints."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import Settings, get_settings
from app.core.database import get_database
from app.schemas.analytics import (
    DataSourceMode,
    DemandHistoryResponse,
    ForecastResponse,
    ForecastSummaryResponse,
)
from app.schemas.error import ErrorResponse
from app.schemas.relief_request import ReliefCategory
from app.services import analytics_service

router = APIRouter(prefix="/analytics", tags=["analytics-forecasting"])


@router.get(
    "/demand-history",
    response_model=DemandHistoryResponse,
    status_code=status.HTTP_200_OK,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse}},
    summary="Historical daily demand by category",
    description=(
        "Aggregate historical relief requests by supply category and UTC day, "
        "including zero-demand days. Uses actual MongoDB data by default."
    ),
)
async def read_demand_history(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    category: Optional[ReliefCategory] = Query(default=None),
    source: DataSourceMode = Query(default=DataSourceMode.LIVE_DATABASE),
    db: AsyncDatabase = Depends(get_database),
    settings: Settings = Depends(get_settings),
) -> DemandHistoryResponse:
    return await analytics_service.get_demand_history(
        db=db,
        settings=settings,
        start_date=start_date,
        end_date=end_date,
        category=category,
        source=source,
    )


@router.get(
    "/forecast",
    response_model=ForecastResponse,
    status_code=status.HTTP_200_OK,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse}},
    summary="7-day demand forecast by category",
    description=(
        "Predict the next 7 days of relief demand using chronological validation "
        "between a scikit-learn RandomForestRegressor and a rolling-average baseline, "
        "with explicit insufficient-data detection and read-only inventory comparison."
    ),
)
async def read_demand_forecast(
    category: Optional[ReliefCategory] = Query(default=None),
    history_days: Optional[int] = Query(default=None, ge=7, le=180),
    source: DataSourceMode = Query(default=DataSourceMode.LIVE_DATABASE),
    refresh: bool = Query(default=False),
    db: AsyncDatabase = Depends(get_database),
    settings: Settings = Depends(get_settings),
) -> ForecastResponse:
    return await analytics_service.get_demand_forecast(
        db=db,
        settings=settings,
        category=category,
        history_days=history_days,
        source=source,
        refresh=refresh,
    )


@router.get(
    "/forecast/summary",
    response_model=ForecastSummaryResponse,
    status_code=status.HTTP_200_OK,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse}},
    summary="Forecast executive summary",
    description=(
        "Summarize total historical/predicted demand, trend direction groupings, "
        "insufficient-data categories, and overall reliability."
    ),
)
async def read_forecast_summary(
    history_days: Optional[int] = Query(default=None, ge=7, le=180),
    source: DataSourceMode = Query(default=DataSourceMode.LIVE_DATABASE),
    refresh: bool = Query(default=False),
    db: AsyncDatabase = Depends(get_database),
    settings: Settings = Depends(get_settings),
) -> ForecastSummaryResponse:
    return await analytics_service.get_forecast_summary(
        db=db,
        settings=settings,
        history_days=history_days,
        source=source,
        refresh=refresh,
    )

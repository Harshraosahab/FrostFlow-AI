"""Pydantic schemas for demand history, forecasting, and inventory comparison."""

from datetime import date, datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from app.schemas.relief_request import ReliefCategory


class DataSourceMode(str, Enum):
    """Explicitly identifies whether analytics come from MongoDB or isolated demo data."""

    LIVE_DATABASE = "live"
    DEMONSTRATION_DATASET = "demo"


class TrendDirection(str, Enum):
    """Detected historical demand trend classification."""

    INCREASING = "increasing"
    DECREASING = "decreasing"
    STABLE = "stable"
    INSUFFICIENT_DATA = "insufficient_data"


class DataSufficiencyStatus(str, Enum):
    """Explicit indicator of whether historical data supports forecasting."""

    SUFFICIENT_FOR_ML = "sufficient_ml"
    SUFFICIENT_FOR_BASELINE = "sufficient_baseline"
    INSUFFICIENT_DATA = "insufficient_data"


class ReliabilityLabel(str, Enum):
    """Qualitative forecast reliability tier based on history and validation."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INSUFFICIENT = "insufficient"


class DailyDemandPoint(BaseModel):
    """Single day of aggregated relief demand for one category."""

    date: date
    quantity: int = Field(..., ge=0)
    request_count: int = Field(..., ge=0)


class CategoryDemandHistory(BaseModel):
    """Daily historical demand series and summary stats for a supply category."""

    category: ReliefCategory
    total_demand: int = Field(..., ge=0)
    request_count: int = Field(..., ge=0)
    active_days: int = Field(..., ge=0)
    total_days: int = Field(..., ge=0)
    daily_average: float = Field(..., ge=0.0)
    daily_series: list[DailyDemandPoint]


class DemandHistoryResponse(BaseModel):
    """Response model for GET /api/analytics/demand-history."""

    data_source: str
    is_demonstration_data: bool
    start_date: date
    end_date: date
    included_statuses: list[str]
    excluded_records_count: int = Field(..., ge=0)
    total_historical_demand: int = Field(..., ge=0)
    categories: list[CategoryDemandHistory]


class ModelEvaluationMetrics(BaseModel):
    """Chronological out-of-sample validation metrics comparing ML vs. baseline."""

    validation_days: int = Field(..., ge=0)
    baseline_mae: Optional[float] = None
    baseline_rmse: Optional[float] = None
    ml_mae: Optional[float] = None
    ml_rmse: Optional[float] = None
    selected_model_reason: str


class ForecastDayPoint(BaseModel):
    """Single forecasted future day for a supply category."""

    category: ReliefCategory
    forecast_date: date
    predicted_quantity: int = Field(..., ge=0)
    historical_average: float = Field(..., ge=0.0)
    recent_trend: TrendDirection
    forecasting_method: str
    data_sufficiency: DataSufficiencyStatus
    reliability: ReliabilityLabel
    explanation: str


class InventoryComparisonItem(BaseModel):
    """Read-only comparison of 7-day predicted demand vs. unreserved inventory."""

    category: ReliefCategory
    physical_stock: int = Field(..., ge=0)
    reserved_stock: int = Field(..., ge=0)
    current_available_stock: int = Field(..., ge=0)
    predicted_demand: int = Field(..., ge=0)
    potential_shortage: int = Field(..., ge=0)
    potential_surplus: int = Field(..., ge=0)
    data_sufficiency: DataSufficiencyStatus
    note: str


class CategoryForecastResult(BaseModel):
    """Full 7-day forecast bundle, trend analysis, and inventory comparison for one category."""

    category: ReliefCategory
    historical_total: int = Field(..., ge=0)
    historical_average: float = Field(..., ge=0.0)
    active_days: int = Field(..., ge=0)
    request_count: int = Field(..., ge=0)
    total_predicted_demand: int = Field(..., ge=0)
    recent_trend: TrendDirection
    trend_explanation: str
    forecasting_method: str
    evaluation_metrics: Optional[ModelEvaluationMetrics] = None
    data_sufficiency: DataSufficiencyStatus
    reliability: ReliabilityLabel
    explanation: str
    daily_history: list[DailyDemandPoint]
    forecast_days: list[ForecastDayPoint]
    inventory_comparison: InventoryComparisonItem


class ForecastResponse(BaseModel):
    """Response model for GET /api/analytics/forecast."""

    generated_at: datetime
    data_source: str
    is_demonstration_data: bool
    horizon_days: int
    history_days: int
    min_active_days_required: int
    min_observations_required: int
    min_ml_days_required: int
    forecast_period_start: date
    forecast_period_end: date
    cached: bool = False
    categories: list[CategoryForecastResult]


class ForecastSummaryResponse(BaseModel):
    """High-level executive summary for GET /api/analytics/forecast/summary."""

    generated_at: datetime
    data_source: str
    is_demonstration_data: bool
    horizon_days: int
    forecast_period_start: date
    forecast_period_end: date
    total_historical_demand: int = Field(..., ge=0)
    total_predicted_demand: int = Field(..., ge=0)
    increasing_demand_categories: list[ReliefCategory]
    decreasing_demand_categories: list[ReliefCategory]
    stable_demand_categories: list[ReliefCategory]
    insufficient_data_categories: list[ReliefCategory]
    highest_predicted_demand_categories: list[ReliefCategory]
    overall_reliability: ReliabilityLabel
    data_sufficiency_summary: str

"""Demand forecasting, trend detection, and chronological model validation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, root_mean_squared_error

from app.schemas.analytics import (
    CategoryDemandHistory,
    CategoryForecastResult,
    DataSufficiencyStatus,
    ForecastDayPoint,
    InventoryComparisonItem,
    ModelEvaluationMetrics,
    ReliabilityLabel,
    TrendDirection,
)
from app.schemas.relief_request import ReliefCategory

_LAG_WINDOW = 7
_MIN_VALIDATION_DAYS = 3

_FEATURE_COLUMNS = [
    "day_of_week",
    "day_of_month",
    "month",
    "lag_1",
    "lag_7",
    "rolling_mean_7",
    "rolling_std_7",
    "recent_trend_3d",
]


@dataclass(frozen=True)
class ForecastConfig:
    """Configurable thresholds governing data sufficiency and ML activation."""

    horizon_days: int = 7
    min_active_days: int = 3
    min_observations: int = 3
    min_ml_days: int = 14


def detect_demand_trend(
    history: CategoryDemandHistory,
    config: ForecastConfig,
) -> tuple[TrendDirection, str]:
    """Detect demand trend transparently without reacting to isolated single records."""
    if (
        history.active_days < config.min_active_days
        or history.request_count < config.min_observations
    ):
        return (
            TrendDirection.INSUFFICIENT_DATA,
            (
                f"Only {history.active_days} active day(s) and {history.request_count} request(s) "
                f"recorded; at least {config.min_active_days} active days and "
                f"{config.min_observations} requests are required before detecting a trend."
            ),
        )

    quantities = [point.quantity for point in history.daily_series]
    first_non_zero = next((idx for idx, val in enumerate(quantities) if val > 0), 0)
    effective_series = quantities[first_non_zero:]

    if len(effective_series) < 4:
        return (
            TrendDirection.INSUFFICIENT_DATA,
            "Active span is under 4 days; insufficient history to compare windows.",
        )

    window_size = min(7, len(effective_series) // 2)
    recent_window = effective_series[-window_size:]
    prior_window = effective_series[-(window_size * 2) : -window_size]
    if not prior_window:
        prior_window = effective_series[:-window_size]

    recent_avg = float(np.mean(recent_window))
    prior_avg = float(np.mean(prior_window))
    abs_delta = recent_avg - prior_avg
    rel_delta = abs_delta / max(prior_avg, 1.0)

    if rel_delta >= 0.15 and abs_delta >= 5.0:
        return (
            TrendDirection.INCREASING,
            (
                f"Recent {window_size}-day average ({recent_avg:.1f} units/day) is "
                f"{rel_delta * 100:.0f}% above the prior window ({prior_avg:.1f} units/day)."
            ),
        )

    if rel_delta <= -0.15 and abs_delta <= -5.0:
        return (
            TrendDirection.DECREASING,
            (
                f"Recent {window_size}-day average ({recent_avg:.1f} units/day) is "
                f"{abs(rel_delta) * 100:.0f}% below the prior window ({prior_avg:.1f} units/day)."
            ),
        )

    return (
        TrendDirection.STABLE,
        (
            f"Recent {window_size}-day average ({recent_avg:.1f} units/day) remains within "
            f"±15% of the prior window ({prior_avg:.1f} units/day)."
        ),
    )


def build_lagged_feature_frame(
    dates: list[date], quantities: list[int]
) -> pd.DataFrame:
    """Build strictly causal time-series features (zero future data leakage)."""
    rows: list[dict[str, float | int | date]] = []
    for t in range(_LAG_WINDOW, len(quantities)):
        past_7 = quantities[t - 7 : t]
        past_3 = quantities[t - 3 : t]
        prior_4 = quantities[t - 7 : t - 3]
        target_date = dates[t]

        rows.append(
            {
                "date": target_date,
                "day_of_week": target_date.weekday(),
                "day_of_month": target_date.day,
                "month": target_date.month,
                "lag_1": float(quantities[t - 1]),
                "lag_7": float(quantities[t - 7]),
                "rolling_mean_7": float(np.mean(past_7)),
                "rolling_std_7": float(np.std(past_7)),
                "recent_trend_3d": float(np.mean(past_3) - np.mean(prior_4)),
                "target": float(quantities[t]),
            }
        )
    return pd.DataFrame(rows)


def _features_for_future_day(
    target_date: date, trailing_quantities: list[int]
) -> pd.DataFrame:
    """Compute causal features for one future step from trailing history + prior forecasts."""
    past_7 = trailing_quantities[-7:]
    past_3 = trailing_quantities[-3:]
    prior_4 = trailing_quantities[-7:-3] if len(trailing_quantities) >= 7 else past_7
    return pd.DataFrame(
        [
            {
                "day_of_week": target_date.weekday(),
                "day_of_month": target_date.day,
                "month": target_date.month,
                "lag_1": float(trailing_quantities[-1]),
                "lag_7": float(trailing_quantities[-7]),
                "rolling_mean_7": float(np.mean(past_7)),
                "rolling_std_7": float(np.std(past_7)),
                "recent_trend_3d": float(np.mean(past_3) - np.mean(prior_4)),
            }
        ]
    )


def _compute_baseline_value(quantities: list[int]) -> float:
    """7-day trailing rolling average baseline (non-negative)."""
    window = quantities[-min(7, len(quantities)) :]
    return max(0.0, float(np.mean(window)) if window else 0.0)


def _build_insufficient_result(
    history: CategoryDemandHistory,
    trend: TrendDirection,
    trend_explanation: str,
    config: ForecastConfig,
    inventory_summary: dict[str, int],
) -> CategoryForecastResult:
    last_history_date = history.daily_series[-1].date
    # Only surface a small historical daily average reference if at least 1 record exists;
    # otherwise 0, and always explicitly flag `insufficient_data`.
    reference_daily = (
        max(0, round(history.total_demand / max(1, history.active_days)))
        if history.request_count > 0
        else 0
    )

    explanation = (
        f"Insufficient historical data for {history.category.value}: found "
        f"{history.request_count} request(s) across {history.active_days} active day(s); "
        f"minimum {config.min_observations} requests and {config.min_active_days} active days "
        "are required. "
        + (
            f"Showing historical active-day average ({reference_daily} units/day) as an unvalidated reference only."
            if history.request_count > 0
            else "Predicted demand is 0 until historical requests are recorded."
        )
    )

    forecast_days: list[ForecastDayPoint] = []
    for step in range(1, config.horizon_days + 1):
        forecast_dt = last_history_date + timedelta(days=step)
        forecast_days.append(
            ForecastDayPoint(
                category=history.category,
                forecast_date=forecast_dt,
                predicted_quantity=reference_daily,
                historical_average=history.daily_average,
                recent_trend=trend,
                forecasting_method="insufficient_data",
                data_sufficiency=DataSufficiencyStatus.INSUFFICIENT_DATA,
                reliability=ReliabilityLabel.INSUFFICIENT,
                explanation=explanation,
            )
        )

    total_predicted = sum(day.predicted_quantity for day in forecast_days)
    comparison = _build_inventory_comparison(
        category=history.category,
        predicted_demand=total_predicted,
        data_sufficiency=DataSufficiencyStatus.INSUFFICIENT_DATA,
        inventory_summary=inventory_summary,
    )

    return CategoryForecastResult(
        category=history.category,
        historical_total=history.total_demand,
        historical_average=history.daily_average,
        active_days=history.active_days,
        request_count=history.request_count,
        total_predicted_demand=total_predicted,
        recent_trend=trend,
        trend_explanation=trend_explanation,
        forecasting_method="insufficient_data",
        evaluation_metrics=None,
        data_sufficiency=DataSufficiencyStatus.INSUFFICIENT_DATA,
        reliability=ReliabilityLabel.INSUFFICIENT,
        explanation=explanation,
        daily_history=history.daily_series,
        forecast_days=forecast_days,
        inventory_comparison=comparison,
    )


def _build_inventory_comparison(
    category: ReliefCategory,
    predicted_demand: int,
    data_sufficiency: DataSufficiencyStatus,
    inventory_summary: dict[str, int],
) -> InventoryComparisonItem:
    physical = inventory_summary.get("physical_stock", 0)
    reserved = inventory_summary.get("reserved_stock", 0)
    unreserved = inventory_summary.get("current_available_stock", 0)

    shortage = max(0, predicted_demand - unreserved)
    surplus = max(0, unreserved - predicted_demand)

    note = (
        "Forecast-based comparison against unreserved stock only; no stock is reserved or allocated."
        if data_sufficiency != DataSufficiencyStatus.INSUFFICIENT_DATA
        else "Limited forecast reliability (insufficient historical data); verify stock manually."
    )

    return InventoryComparisonItem(
        category=category,
        physical_stock=physical,
        reserved_stock=reserved,
        current_available_stock=unreserved,
        predicted_demand=predicted_demand,
        potential_shortage=shortage,
        potential_surplus=surplus,
        data_sufficiency=data_sufficiency,
        note=note,
    )


def forecast_category_demand(
    history: CategoryDemandHistory,
    config: ForecastConfig,
    inventory_summary: Optional[dict[str, int]] = None,
) -> CategoryForecastResult:
    """Generate a 7-day forecast for one category using chronological validation and honest model selection."""
    inv = inventory_summary or {
        "physical_stock": 0,
        "reserved_stock": 0,
        "current_available_stock": 0,
    }
    trend, trend_explanation = detect_demand_trend(history, config)

    if (
        history.active_days < config.min_active_days
        or history.request_count < config.min_observations
        or len(history.daily_series) < _LAG_WINDOW
    ):
        return _build_insufficient_result(
            history=history,
            trend=trend,
            trend_explanation=trend_explanation,
            config=config,
            inventory_summary=inv,
        )

    dates = [point.date for point in history.daily_series]
    quantities = [point.quantity for point in history.daily_series]
    last_history_date = dates[-1]

    first_active_idx = next((idx for idx, val in enumerate(quantities) if val > 0), 0)
    active_span_days = len(quantities) - first_active_idx

    selected_method = "rolling_average_baseline"
    data_sufficiency = DataSufficiencyStatus.SUFFICIENT_FOR_BASELINE
    reliability = ReliabilityLabel.MEDIUM if history.active_days >= 5 else ReliabilityLabel.LOW
    evaluation_metrics: Optional[ModelEvaluationMetrics] = None
    trained_rf_model: Optional[RandomForestRegressor] = None

    if active_span_days >= config.min_ml_days and history.active_days >= 7:
        trimmed_dates = dates[first_active_idx:]
        trimmed_quantities = quantities[first_active_idx:]
        feature_df = build_lagged_feature_frame(trimmed_dates, trimmed_quantities)

        if len(feature_df) >= (_MIN_VALIDATION_DAYS + 4):
            val_size = max(_MIN_VALIDATION_DAYS, int(round(len(feature_df) * 0.25)))
            split_idx = len(feature_df) - val_size

            train_df = feature_df.iloc[:split_idx]
            test_df = feature_df.iloc[split_idx:]

            X_train = train_df[_FEATURE_COLUMNS]
            y_train = train_df["target"]
            X_test = test_df[_FEATURE_COLUMNS]
            y_test = test_df["target"]

            rf = RandomForestRegressor(
                n_estimators=100,
                max_depth=6,
                min_samples_leaf=2,
                random_state=42,
            )
            rf.fit(X_train, y_train)
            ml_preds = np.clip(rf.predict(X_test), 0.0, None)
            baseline_preds = np.clip(test_df["rolling_mean_7"].to_numpy(), 0.0, None)

            ml_mae = round(float(mean_absolute_error(y_test, ml_preds)), 2)
            ml_rmse = round(float(root_mean_squared_error(y_test, ml_preds)), 2)
            base_mae = round(float(mean_absolute_error(y_test, baseline_preds)), 2)
            base_rmse = round(float(root_mean_squared_error(y_test, baseline_preds)), 2)

            if ml_mae <= base_mae:
                selected_method = "random_forest_regressor"
                data_sufficiency = DataSufficiencyStatus.SUFFICIENT_FOR_ML
                # Refit selected ML model on all lagged historical rows before forecasting future days.
                trained_rf_model = RandomForestRegressor(
                    n_estimators=100,
                    max_depth=6,
                    min_samples_leaf=2,
                    random_state=42,
                )
                trained_rf_model.fit(feature_df[_FEATURE_COLUMNS], feature_df["target"])
                selection_reason = (
                    f"Random Forest outperformed or matched rolling-average baseline on "
                    f"{val_size}-day chronological holdout (MAE {ml_mae} vs {base_mae})."
                )
                mean_target = max(float(np.mean(y_test)), 1.0)
                reliability = (
                    ReliabilityLabel.HIGH
                    if history.active_days >= 14 and (ml_mae / mean_target) <= 0.35
                    else ReliabilityLabel.MEDIUM
                )
            else:
                selected_method = "rolling_average_baseline"
                data_sufficiency = DataSufficiencyStatus.SUFFICIENT_FOR_BASELINE
                selection_reason = (
                    f"Rolling-average baseline outperformed Random Forest on "
                    f"{val_size}-day chronological holdout (MAE {base_mae} vs {ml_mae}); "
                    "selected simpler baseline."
                )
                reliability = ReliabilityLabel.MEDIUM

            evaluation_metrics = ModelEvaluationMetrics(
                validation_days=val_size,
                baseline_mae=base_mae,
                baseline_rmse=base_rmse,
                ml_mae=ml_mae,
                ml_rmse=ml_rmse,
                selected_model_reason=selection_reason,
            )

    # Generate 7-day forecast recursively without future leakage.
    rolling_series = list(quantities)
    forecast_days: list[ForecastDayPoint] = []

    if selected_method == "random_forest_regressor" and trained_rf_model is not None:
        explanation = (
            f"Forecast generated with scikit-learn RandomForestRegressor using causal lag, "
            f"rolling-mean, trend, and calendar features across {history.active_days} active days. "
            f"{evaluation_metrics.selected_model_reason if evaluation_metrics else ''}"
        ).strip()
    else:
        baseline_daily = round(_compute_baseline_value(quantities), 1)
        if evaluation_metrics:
            explanation = (
                f"Forecast uses 7-day rolling average baseline ({baseline_daily} units/day) "
                f"across {history.active_days} active days. {evaluation_metrics.selected_model_reason}"
            )
        else:
            explanation = (
                f"Forecast uses 7-day rolling average baseline ({baseline_daily} units/day) "
                f"across {history.active_days} active days (minimum {config.min_ml_days} active-span days "
                "required for ML training)."
            )

    for step in range(1, config.horizon_days + 1):
        forecast_dt = last_history_date + timedelta(days=step)
        if selected_method == "random_forest_regressor" and trained_rf_model is not None:
            feat_row = _features_for_future_day(forecast_dt, rolling_series)
            raw_pred = float(trained_rf_model.predict(feat_row)[0])
        else:
            raw_pred = _compute_baseline_value(rolling_series)

        predicted_qty = max(0, int(round(raw_pred)))
        rolling_series.append(predicted_qty)

        forecast_days.append(
            ForecastDayPoint(
                category=history.category,
                forecast_date=forecast_dt,
                predicted_quantity=predicted_qty,
                historical_average=history.daily_average,
                recent_trend=trend,
                forecasting_method=selected_method,
                data_sufficiency=data_sufficiency,
                reliability=reliability,
                explanation=explanation,
            )
        )

    total_predicted = sum(day.predicted_quantity for day in forecast_days)
    comparison = _build_inventory_comparison(
        category=history.category,
        predicted_demand=total_predicted,
        data_sufficiency=data_sufficiency,
        inventory_summary=inv,
    )

    return CategoryForecastResult(
        category=history.category,
        historical_total=history.total_demand,
        historical_average=history.daily_average,
        active_days=history.active_days,
        request_count=history.request_count,
        total_predicted_demand=total_predicted,
        recent_trend=trend,
        trend_explanation=trend_explanation,
        forecasting_method=selected_method,
        evaluation_metrics=evaluation_metrics,
        data_sufficiency=data_sufficiency,
        reliability=reliability,
        explanation=explanation,
        daily_history=history.daily_series,
        forecast_days=forecast_days,
        inventory_comparison=comparison,
    )

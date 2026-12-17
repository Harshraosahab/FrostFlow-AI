"""Comprehensive tests for historical demand aggregation, ML forecasting, and analytics APIs."""

from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.database import DatabaseManager, get_db_manager
from app.main import create_app
from app.ml.aggregator import aggregate_daily_demand
from app.ml.demo_dataset import build_demo_relief_records
from app.ml.forecaster import (
    ForecastConfig,
    build_lagged_feature_frame,
    detect_demand_trend,
    forecast_category_demand,
)
from app.schemas.analytics import (
    DataSufficiencyStatus,
    ReliabilityLabel,
    TrendDirection,
)
from app.schemas.relief_request import ReliefCategory


def _make_history(quantities: list[int], category: ReliefCategory = ReliefCategory.BLANKETS):
    end_day = date(2026, 12, 17)
    start_day = end_day - timedelta(days=len(quantities) - 1)
    records = []
    for offset, qty in enumerate(quantities):
        if qty <= 0:
            continue
        day = start_day + timedelta(days=offset)
        records.append(
            {
                "id": f"hist-{offset}",
                "category": category.value,
                "quantity": qty,
                "status": "approved",
                "created_at": datetime(day.year, day.month, day.day, 12, 0, tzinfo=timezone.utc),
            }
        )
    agg = aggregate_daily_demand(records, start_day, end_day, category_filter=category)
    return agg.categories[0]


def test_daily_aggregation_with_zero_days_dedup_and_invalid_filtering() -> None:
    start_day = date(2026, 12, 10)
    end_day = date(2026, 12, 14)

    records = [
        {
            "id": "r1",
            "category": "blankets",
            "quantity": 40,
            "status": "pending",
            "created_at": "2026-12-10T09:00:00Z",
        },
        # Duplicate id must not be counted twice.
        {
            "id": "r1",
            "category": "blankets",
            "quantity": 40,
            "status": "pending",
            "created_at": "2026-12-10T09:00:00Z",
        },
        # Rejected, soft-deleted, invalid quantity, invalid date must be excluded.
        {
            "id": "r2",
            "category": "blankets",
            "quantity": 100,
            "status": "rejected",
            "created_at": "2026-12-11T09:00:00Z",
        },
        {
            "id": "r3",
            "category": "blankets",
            "quantity": 50,
            "status": "approved",
            "deleted": True,
            "created_at": "2026-12-11T09:00:00Z",
        },
        {
            "id": "r4",
            "category": "blankets",
            "quantity": -10,
            "status": "approved",
            "created_at": "2026-12-12T09:00:00Z",
        },
        {
            "id": "r5",
            "category": "blankets",
            "quantity": 25,
            "status": "fulfilled",
            "created_at": "not-a-date",
        },
        {
            "id": "r6",
            "category": "blankets",
            "quantity": 60,
            "status": "fulfilled",
            "created_at": "2026-12-14T15:00:00Z",
        },
    ]

    result = aggregate_daily_demand(
        records, start_day, end_day, category_filter=ReliefCategory.BLANKETS
    )

    assert len(result.categories) == 1
    cat = result.categories[0]
    assert cat.total_demand == 100
    assert cat.request_count == 2
    assert cat.active_days == 2
    assert cat.total_days == 5
    assert [p.quantity for p in cat.daily_series] == [40, 0, 0, 0, 60]
    assert result.excluded_records_count == 4


def test_insufficient_data_handling() -> None:
    # Single isolated request must NOT produce increasing/decreasing trend or confident forecast.
    hist = _make_history([0, 0, 0, 0, 0, 0, 50], category=ReliefCategory.MEDICAL_KITS)
    config = ForecastConfig(horizon_days=7, min_active_days=3, min_observations=3, min_ml_days=14)

    result = forecast_category_demand(hist, config)
    assert result.data_sufficiency == DataSufficiencyStatus.INSUFFICIENT_DATA
    assert result.reliability == ReliabilityLabel.INSUFFICIENT
    assert result.recent_trend == TrendDirection.INSUFFICIENT_DATA
    assert result.forecasting_method == "insufficient_data"
    assert len(result.forecast_days) == 7
    assert all(day.predicted_quantity >= 0 for day in result.forecast_days)


def test_baseline_forecast_when_below_ml_threshold() -> None:
    # 5 active days over 10-day span -> sufficient for baseline, below 14-day ML minimum.
    hist = _make_history([0, 30, 0, 40, 50, 0, 45, 55, 40, 50])
    config = ForecastConfig(horizon_days=7, min_active_days=3, min_observations=3, min_ml_days=14)

    result = forecast_category_demand(hist, config)
    assert result.data_sufficiency == DataSufficiencyStatus.SUFFICIENT_FOR_BASELINE
    assert result.forecasting_method == "rolling_average_baseline"
    assert len(result.forecast_days) == 7
    assert all(day.predicted_quantity >= 0 for day in result.forecast_days)


def test_ml_training_chronological_validation_and_non_negativity() -> None:
    # 28-day growing demand series from isolated demo dataset.
    demo_records = build_demo_relief_records(days=28, reference_date=date(2026, 12, 17))
    agg = aggregate_daily_demand(
        demo_records,
        date(2026, 11, 20),
        date(2026, 12, 17),
        category_filter=ReliefCategory.BLANKETS,
    )
    hist = agg.categories[0]
    config = ForecastConfig(horizon_days=7, min_active_days=3, min_observations=3, min_ml_days=14)

    result = forecast_category_demand(hist, config)
    assert result.evaluation_metrics is not None
    assert result.evaluation_metrics.validation_days >= 3
    assert result.evaluation_metrics.ml_mae is not None
    assert result.evaluation_metrics.baseline_mae is not None
    assert result.forecasting_method in {
        "random_forest_regressor",
        "rolling_average_baseline",
    }
    assert result.recent_trend == TrendDirection.INCREASING
    assert all(day.predicted_quantity >= 0 for day in result.forecast_days)


def test_no_data_leakage_in_lagged_features() -> None:
    dates = [date(2026, 12, 1) + timedelta(days=i) for i in range(20)]
    original_y = [10 + i * 2 for i in range(20)]
    mutated_future_y = original_y[:12] + [99999 for _ in range(8)]

    df_orig = build_lagged_feature_frame(dates, original_y)
    df_mut = build_lagged_feature_frame(dates, mutated_future_y)

    # Row for t=12 (index 12 - 7 = 5 in feature_df) must have identical causal features
    # even though target[12..19] were drastically mutated.
    feature_cols = [
        "day_of_week",
        "day_of_month",
        "month",
        "lag_1",
        "lag_7",
        "rolling_mean_7",
        "rolling_std_7",
        "recent_trend_3d",
    ]
    row_idx = 12 - 7
    assert df_orig.iloc[row_idx][feature_cols].equals(df_mut.iloc[row_idx][feature_cols])


def test_trend_detection_decreasing_and_stable() -> None:
    config = ForecastConfig(horizon_days=7, min_active_days=3, min_observations=3, min_ml_days=14)

    dec_hist = _make_history([140, 130, 120, 110, 100, 90, 60, 50, 45, 40])
    dec_trend, _ = detect_demand_trend(dec_hist, config)
    assert dec_trend == TrendDirection.DECREASING

    stable_hist = _make_history([100, 102, 98, 101, 99, 100, 103, 97, 100, 101])
    stable_trend, _ = detect_demand_trend(stable_hist, config)
    assert stable_trend == TrendDirection.STABLE


def test_analytics_endpoints_inventory_comparison_and_caching(
    client: TestClient,
) -> None:
    # Seed 4 requests on distinct historical dates via MongoDB API + 1 inventory item.
    inv_resp = client.post(
        "/api/inventory",
        json={
            "item_name": "Thermal Blankets",
            "category": "blankets",
            "available_quantity": 120,
            "reserved_quantity": 20,
            "unit": "units",
            "location": "Chandigarh Hub",
        },
    )
    assert inv_resp.status_code == 201

    for idx, qty in enumerate((30, 40, 50, 60)):
        r = client.post(
            "/api/requests",
            json={
                "requester_name": f"Shelter {idx}",
                "location": "Ludhiana",
                "category": "blankets",
                "quantity": qty,
                "unit": "units",
                "priority": "high",
                "description": "Winter relief blankets request.",
            },
        )
        assert r.status_code == 201

    # Inspect live demand history with category filter.
    hist_resp = client.get("/api/analytics/demand-history?category=blankets")
    assert hist_resp.status_code == 200
    hist_body = hist_resp.json()
    assert hist_body["is_demonstration_data"] is False
    assert hist_body["total_historical_demand"] == 180
    assert len(hist_body["categories"]) == 1

    # Forecast endpoint on live DB + inventory comparison.
    fc_resp = client.get("/api/analytics/forecast?refresh=true")
    assert fc_resp.status_code == 200
    fc_body = fc_resp.json()
    assert fc_body["cached"] is False
    assert fc_body["is_demonstration_data"] is False
    blankets_fc = next(
        item for item in fc_body["categories"] if item["category"] == "blankets"
    )
    # 1 active day with 4 requests -> still < 3 active days, so honestly insufficient_data.
    assert blankets_fc["data_sufficiency"] == "insufficient_data"
    comp = blankets_fc["inventory_comparison"]
    assert comp["physical_stock"] == 120
    assert comp["reserved_stock"] == 20
    assert comp["current_available_stock"] == 100
    assert comp["potential_shortage"] + comp["potential_surplus"] >= 0

    # Inventory quantities must remain untouched by forecast comparison.
    inv_after = client.get("/api/inventory").json()["items"][0]
    assert inv_after["available_quantity"] == 120
    assert inv_after["reserved_quantity"] == 20

    # Subsequent forecast call hits cache; summary endpoint also succeeds.
    cached_resp = client.get("/api/analytics/forecast")
    assert cached_resp.status_code == 200
    assert cached_resp.json()["cached"] is True

    summary_resp = client.get("/api/analytics/forecast/summary")
    assert summary_resp.status_code == 200
    assert summary_resp.json()["total_historical_demand"] == 180

    # Demo dataset source produces full ML evaluation without touching MongoDB.
    demo_fc = client.get("/api/analytics/forecast?source=demo&refresh=true")
    assert demo_fc.status_code == 200
    demo_body = demo_fc.json()
    assert demo_body["is_demonstration_data"] is True
    demo_blankets = next(
        item for item in demo_body["categories"] if item["category"] == "blankets"
    )
    assert demo_blankets["evaluation_metrics"] is not None
    assert demo_blankets["recent_trend"] == "increasing"


def test_analytics_returns_503_when_database_unavailable() -> None:
    unreachable_settings = Settings(
        app_name="FrostFlow AI",
        app_env="test",
        cors_origins=("http://localhost:5173",),
        mongodb_uri="mongodb://127.0.0.1:27999",
        database_name="frostflow_ai_test",
        mongodb_connect_timeout_ms=500,
        forecast_horizon_days=7,
        forecast_history_default_days=30,
        forecast_min_active_days=3,
        forecast_min_observations=3,
        forecast_min_ml_days=14,
        forecast_cache_ttl_seconds=0,
    )
    app = create_app()
    unreachable_manager = DatabaseManager(unreachable_settings)
    app.dependency_overrides[get_db_manager] = lambda: unreachable_manager

    with TestClient(app) as local_client:
        hist_resp = local_client.get("/api/analytics/demand-history")
        assert hist_resp.status_code == 503
        assert hist_resp.json()["error_code"] == "database_unavailable"

        fc_resp = local_client.get("/api/analytics/forecast")
        assert fc_resp.status_code == 503
        assert fc_resp.json()["error_code"] == "database_unavailable"

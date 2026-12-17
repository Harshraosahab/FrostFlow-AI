"""Automated tests for AI relief request classification and classify-and-create APIs."""

from fastapi.testclient import TestClient

from app.ai.classifier import classify_relief_message
from app.core.config import Settings
from app.core.database import DatabaseManager, get_db_manager
from app.main import create_app


def test_classify_multiple_items_and_preserve_original_message() -> None:
    msg = (
        "We urgently need 50 blankets and 100 food packets for families "
        "staying at a shelter in Ludhiana."
    )
    result = classify_relief_message(msg)

    assert result.original_message == msg
    assert result.category == "Blankets and Food"
    assert result.location == "Ludhiana"
    assert result.priority == "High"
    assert result.needs_review is False
    assert result.review_reasons == []
    assert result.confidence >= 0.85

    quantities = {item.category: item.quantity for item in result.items}
    assert quantities["Blankets"] == 50
    assert quantities["Food"] == 100


def test_classify_simple_request_and_liquid_units() -> None:
    result = classify_relief_message(
        "Please send 20 litres of drinking water to Leh District soon."
    )

    assert result.category == "Drinking Water"
    assert result.location == "Leh District"
    assert result.priority == "Medium"
    assert len(result.items) == 1
    assert result.items[0].quantity == 20
    assert result.items[0].unit == "litres"


def test_missing_quantity_flags_review_without_inventing_numbers() -> None:
    result = classify_relief_message(
        "We urgently need blankets and drinking water in Shimla."
    )

    assert result.location == "Shimla"
    assert result.needs_review is True
    assert all(item.quantity is None for item in result.items)
    assert any("quantity" in reason.lower() for reason in result.review_reasons)


def test_missing_location_returns_null_and_flags_review() -> None:
    result = classify_relief_message(
        "Urgently need 40 blankets and 25 medical kits."
    )

    assert result.location is None
    assert result.needs_review is True
    assert any("location" in reason.lower() for reason in result.review_reasons)


def test_critical_and_low_priority_classification() -> None:
    critical = classify_relief_message(
        "Life-threatening hypothermia emergency in Spiti Valley, need 30 medical kits immediately."
    )
    assert critical.priority == "Critical"
    assert critical.location == "Spiti Valley"

    low = classify_relief_message(
        "Routine monthly reserve of 100 blankets for Chandigarh Hub."
    )
    assert low.priority == "Low"
    assert low.location == "Chandigarh Hub"


def test_ambiguous_message_flags_review() -> None:
    result = classify_relief_message("Please send help to the shelter soon.")

    assert result.category == "Other"
    assert result.location is None
    assert result.needs_review is True
    assert result.confidence < 0.75
    assert len(result.review_reasons) >= 2


def test_conflicting_signals_flag_review() -> None:
    result = classify_relief_message(
        "Routine non-urgent request for 20 blankets in Shimla, life-threatening emergency."
    )

    assert result.needs_review is True
    assert any("conflicting" in reason.lower() for reason in result.review_reasons)


def test_classify_api_endpoint_and_invalid_input(client: TestClient) -> None:
    ok_resp = client.post(
        "/api/ai/classify",
        json={
            "message": "We urgently need 50 blankets and 100 food packets for families staying at a shelter in Ludhiana."
        },
    )
    assert ok_resp.status_code == 200
    body = ok_resp.json()
    for required_key in (
        "original_message",
        "category",
        "items",
        "location",
        "priority",
        "confidence",
        "needs_review",
        "review_reasons",
        "classification_method",
    ):
        assert required_key in body

    empty_resp = client.post("/api/ai/classify", json={"message": "   "})
    assert empty_resp.status_code == 422
    assert empty_resp.json()["error_code"] == "validation_error"

    short_resp = client.post("/api/ai/classify", json={"message": "hi"})
    assert short_resp.status_code == 422


def test_classify_and_create_persists_and_honors_idempotency(
    client: TestClient,
) -> None:
    payload = {
        "message": "We urgently need 50 blankets and 100 food packets for families staying at a shelter in Ludhiana.",
        "requester_name": "Ludhiana Relief Desk",
        "idempotency_key": "test-idem-key-001",
    }

    first_resp = client.post("/api/ai/classify-and-create", json=payload)
    assert first_resp.status_code == 201
    first_data = first_resp.json()
    assert first_data["idempotent_replay"] is False
    assert first_data["request"]["location"] == "Ludhiana"
    assert first_data["request"]["priority"] == "high"
    assert first_data["request"]["quantity"] == 150
    assert first_data["classification"]["category"] == "Blankets and Food"

    created_id = first_data["request"]["id"]
    fetched = client.get(f"/api/requests/{created_id}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == created_id

    # Replay with the same idempotency key must not create a duplicate record.
    replay_resp = client.post("/api/ai/classify-and-create", json=payload)
    assert replay_resp.status_code == 200
    replay_data = replay_resp.json()
    assert replay_data["idempotent_replay"] is True
    assert replay_data["request"]["id"] == created_id

    list_resp = client.get("/api/requests")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1


def test_classify_and_create_rejects_incomplete_extraction_unless_reviewed(
    client: TestClient,
) -> None:
    missing_loc = client.post(
        "/api/ai/classify-and-create",
        json={"message": "Urgently need 40 blankets right away."},
    )
    assert missing_loc.status_code == 422
    assert missing_loc.json()["error_code"] == "insufficient_extracted_data"

    missing_qty = client.post(
        "/api/ai/classify-and-create",
        json={"message": "Urgently need blankets in Shimla right away."},
    )
    assert missing_qty.status_code == 422
    assert missing_qty.json()["error_code"] == "insufficient_extracted_data"

    reviewed = client.post(
        "/api/ai/classify-and-create",
        json={
            "message": "Urgently need blankets in Shimla right away.",
            "quantity": 60,
            "requester_name": "Shimla Coordinator",
        },
    )
    assert reviewed.status_code == 201
    assert reviewed.json()["request"]["quantity"] == 60
    assert reviewed.json()["request"]["location"] == "Shimla"


def test_classify_and_create_returns_503_when_database_unavailable() -> None:
    unreachable_settings = Settings(
        app_name="FrostFlow AI",
        app_env="test",
        cors_origins=("http://localhost:5173",),
        mongodb_uri="mongodb://127.0.0.1:27999",
        database_name="frostflow_ai_test",
        mongodb_connect_timeout_ms=500,
    )
    app = create_app()
    unreachable_manager = DatabaseManager(unreachable_settings)
    app.dependency_overrides[get_db_manager] = lambda: unreachable_manager

    with TestClient(app) as local_client:
        response = local_client.post(
            "/api/ai/classify-and-create",
            json={
                "message": "We urgently need 50 blankets in Ludhiana.",
            },
        )
        assert response.status_code == 503
        assert response.json()["error_code"] == "database_unavailable"

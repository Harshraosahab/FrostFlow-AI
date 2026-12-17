"""Tests for Relief Request CRUD endpoints, validation, and filtering."""

from fastapi.testclient import TestClient


def _sample_request_payload(**overrides) -> dict:
    payload = {
        "requester_name": "North Ridge Shelter",
        "location": "Leh District, Sector 4",
        "category": "blankets",
        "quantity": 250,
        "unit": "units",
        "priority": "critical",
        "description": "Emergency blankets needed for overnight cold wave.",
    }
    payload.update(overrides)
    return payload


def test_create_and_retrieve_relief_request(client: TestClient) -> None:
    create_resp = client.post("/api/requests", json=_sample_request_payload())
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["id"]
    assert created["status"] == "pending"
    assert created["requester_name"] == "North Ridge Shelter"
    assert "_id" not in created

    get_resp = client.get(f"/api/requests/{created['id']}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == created["id"]


def test_invalid_relief_request_returns_422(client: TestClient) -> None:
    bad_payload = _sample_request_payload(quantity=0, category="unknown_cat")
    response = client.post("/api/requests", json=bad_payload)

    assert response.status_code == 422
    assert response.json()["error_code"] == "validation_error"


def test_filter_and_paginate_relief_requests(client: TestClient) -> None:
    client.post(
        "/api/requests",
        json=_sample_request_payload(
            location="Leh Sector 4", category="blankets", priority="critical"
        ),
    )
    client.post(
        "/api/requests",
        json=_sample_request_payload(
            requester_name="Spiti Clinic",
            location="Spiti Valley",
            category="medical_kits",
            priority="high",
        ),
    )
    client.post(
        "/api/requests",
        json=_sample_request_payload(
            requester_name="Shimla Aid",
            location="Shimla Zone B",
            category="food",
            priority="medium",
        ),
    )

    filtered = client.get("/api/requests?priority=critical&category=blankets")
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["location"] == "Leh Sector 4"

    paginated = client.get("/api/requests?limit=2&offset=1")
    assert paginated.status_code == 200
    assert paginated.json()["total"] == 3
    assert len(paginated.json()["items"]) == 2


def test_update_and_delete_relief_request(client: TestClient) -> None:
    created = client.post("/api/requests", json=_sample_request_payload()).json()
    request_id = created["id"]

    patch_resp = client.patch(
        f"/api/requests/{request_id}",
        json={"status": "approved", "quantity": 300},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "approved"
    assert patch_resp.json()["quantity"] == 300

    empty_patch = client.patch(f"/api/requests/{request_id}", json={})
    assert empty_patch.status_code == 422

    delete_resp = client.delete(f"/api/requests/{request_id}")
    assert delete_resp.status_code == 200
    assert delete_resp.json() == {"deleted": True, "id": request_id}

    missing_resp = client.get(f"/api/requests/{request_id}")
    assert missing_resp.status_code == 404
    assert missing_resp.json()["error_code"] == "request_not_found"

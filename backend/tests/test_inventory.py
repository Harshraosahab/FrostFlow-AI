"""Tests for Inventory CRUD endpoints and stock quantity validation."""

from fastapi.testclient import TestClient


def _sample_inventory_payload(**overrides) -> dict:
    payload = {
        "item_name": "Thermal Wool Blankets",
        "category": "blankets",
        "available_quantity": 500,
        "reserved_quantity": 120,
        "unit": "units",
        "location": "Central Hub - Chandigarh",
    }
    payload.update(overrides)
    return payload


def test_create_and_retrieve_inventory_item(client: TestClient) -> None:
    create_resp = client.post("/api/inventory", json=_sample_inventory_payload())
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["unreserved_quantity"] == 380
    assert created["stock_status"] == "in_stock"

    list_resp = client.get("/api/inventory?search=Thermal&category=blankets")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    get_resp = client.get(f"/api/inventory/{created['id']}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == created["id"]


def test_prevent_invalid_stock_quantities(client: TestClient) -> None:
    negative_resp = client.post(
        "/api/inventory",
        json=_sample_inventory_payload(available_quantity=-5),
    )
    assert negative_resp.status_code == 422

    over_reserved_resp = client.post(
        "/api/inventory",
        json=_sample_inventory_payload(available_quantity=50, reserved_quantity=60),
    )
    assert over_reserved_resp.status_code == 422

    created = client.post(
        "/api/inventory",
        json=_sample_inventory_payload(available_quantity=150, reserved_quantity=100),
    ).json()

    invalid_patch = client.patch(
        f"/api/inventory/{created['id']}",
        json={"available_quantity": 80},
    )
    assert invalid_patch.status_code == 422
    assert invalid_patch.json()["error_code"] == "invalid_stock_quantity"


def test_update_and_delete_inventory_item(client: TestClient) -> None:
    created = client.post(
        "/api/inventory",
        json=_sample_inventory_payload(available_quantity=180, reserved_quantity=100),
    ).json()
    inventory_id = created["id"]
    assert created["stock_status"] == "low_stock"

    updated = client.patch(
        f"/api/inventory/{inventory_id}",
        json={"reserved_quantity": 180},
    )
    assert updated.status_code == 200
    assert updated.json()["unreserved_quantity"] == 0
    assert updated.json()["stock_status"] == "out_of_stock"

    deleted = client.delete(f"/api/inventory/{inventory_id}")
    assert deleted.status_code == 200
    assert client.get(f"/api/inventory/{inventory_id}").status_code == 404


def test_missing_inventory_returns_404(client: TestClient) -> None:
    response = client.get("/api/inventory/non-existent-id")
    assert response.status_code == 404
    assert response.json()["error_code"] == "inventory_not_found"

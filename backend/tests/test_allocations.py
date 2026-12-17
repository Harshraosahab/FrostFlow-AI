"""Tests for basic allocation record endpoints and foreign-record validation."""

from fastapi.testclient import TestClient


def test_create_and_retrieve_allocation_without_stock_deduction(
    client: TestClient,
) -> None:
    request_doc = client.post(
        "/api/requests",
        json={
            "requester_name": "Kargil Center",
            "location": "Kargil Ward 2",
            "category": "blankets",
            "quantity": 100,
            "unit": "units",
            "priority": "high",
            "description": "Winter blankets for warming hall.",
        },
    ).json()

    inventory_doc = client.post(
        "/api/inventory",
        json={
            "item_name": "Wool Blankets",
            "category": "blankets",
            "available_quantity": 300,
            "reserved_quantity": 0,
            "unit": "units",
            "location": "Jammu Depot",
        },
    ).json()

    alloc_resp = client.post(
        "/api/allocations",
        json={
            "request_id": request_doc["id"],
            "inventory_id": inventory_doc["id"],
            "allocated_quantity": 100,
            "status": "pending",
        },
    )
    assert alloc_resp.status_code == 201
    created_alloc = alloc_resp.json()
    assert created_alloc["request_id"] == request_doc["id"]
    assert created_alloc["inventory_id"] == inventory_doc["id"]

    # Part 3 must not deduct or modify inventory stock automatically.
    refreshed_inventory = client.get(f"/api/inventory/{inventory_doc['id']}").json()
    assert refreshed_inventory["available_quantity"] == 300
    assert refreshed_inventory["reserved_quantity"] == 0

    list_resp = client.get(f"/api/allocations?request_id={request_doc['id']}")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    get_resp = client.get(f"/api/allocations/{created_alloc['id']}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == created_alloc["id"]


def test_allocation_rejects_missing_request_or_inventory(client: TestClient) -> None:
    missing_req = client.post(
        "/api/allocations",
        json={
            "request_id": "missing-request-id",
            "inventory_id": "missing-inventory-id",
            "allocated_quantity": 20,
        },
    )
    assert missing_req.status_code == 404
    assert missing_req.json()["error_code"] == "request_not_found"

    request_doc = client.post(
        "/api/requests",
        json={
            "requester_name": "Spiti Clinic",
            "location": "Spiti East",
            "category": "medical_kits",
            "quantity": 25,
            "unit": "kits",
            "priority": "critical",
            "description": "Cold injury first aid kits.",
        },
    ).json()

    missing_inv = client.post(
        "/api/allocations",
        json={
            "request_id": request_doc["id"],
            "inventory_id": "missing-inventory-id",
            "allocated_quantity": 25,
        },
    )
    assert missing_inv.status_code == 404
    assert missing_inv.json()["error_code"] == "inventory_not_found"

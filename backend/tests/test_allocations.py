"""Tests for allocation storage, intelligent recommendations, concurrency, and release."""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient

import app.main as main_module
from app.core.config import get_settings
from app.core.database import ALLOCATIONS_COLLECTION, DatabaseManager, INVENTORY_COLLECTION
from app.main import create_app
from app.services.allocation_service import recover_incomplete_allocations
from tests.conftest import _clear_test_collections, get_test_settings


def _create_request(client: TestClient, **overrides) -> dict:
    payload = {
        "requester_name": "Kargil Center",
        "location": "Kargil Ward 2",
        "category": "blankets",
        "quantity": 100,
        "unit": "units",
        "priority": "high",
        "description": "Winter blankets for warming hall.",
    }
    payload.update(overrides)
    resp = client.post("/api/requests", json=payload)
    assert resp.status_code == 201
    return resp.json()


def _create_inventory(client: TestClient, **overrides) -> dict:
    payload = {
        "item_name": "Wool Blankets",
        "category": "blankets",
        "available_quantity": 300,
        "reserved_quantity": 0,
        "unit": "units",
        "location": "Jammu Depot",
    }
    payload.update(overrides)
    resp = client.post("/api/inventory", json=payload)
    assert resp.status_code == 201
    return resp.json()


def test_create_and_retrieve_allocation_without_stock_deduction(
    client: TestClient,
) -> None:
    request_doc = _create_request(client)
    inventory_doc = _create_inventory(client)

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

    # Basic allocation record creation must not reserve inventory stock automatically.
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

    request_doc = _create_request(client, category="medical_kits", quantity=25)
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


def test_priority_category_and_insufficient_stock_recommendations(
    client: TestClient,
) -> None:
    inv_blankets = _create_inventory(
        client, item_name="Blankets Hub", category="blankets", available_quantity=150
    )
    _create_inventory(
        client, item_name="Food Hub", category="food", available_quantity=50
    )

    req_low = _create_request(client, category="blankets", quantity=50, priority="low")
    req_med = _create_request(client, category="blankets", quantity=50, priority="medium")
    req_high = _create_request(client, category="blankets", quantity=50, priority="high")
    req_crit = _create_request(client, category="blankets", quantity=50, priority="critical")
    req_short = _create_request(client, category="food", quantity=120, priority="high")
    req_rejected = _create_request(client, category="blankets", quantity=20, priority="high")
    client.patch(f"/api/requests/{req_rejected['id']}", json={"status": "rejected"})

    rec_resp = client.post("/api/allocations/recommend", json={})
    assert rec_resp.status_code == 200
    body = rec_resp.json()
    assert body["recommended_count"] == 4
    assert body["insufficient_stock_count"] == 1
    assert body["not_eligible_count"] == 1

    # Critical > High > Medium > Low among recommended blanket matches.
    recommended_ids = [
        item["request_id"]
        for item in body["recommendations"]
        if item["allocation_status"] == "recommended"
    ]
    assert recommended_ids == [
        req_crit["id"],
        req_high["id"],
        req_med["id"],
        req_low["id"],
    ]

    # Insufficient stock must recommend 0 and report exact shortage.
    short_item = next(
        item
        for item in body["recommendations"]
        if item["request_id"] == req_short["id"]
    )
    assert short_item["allocation_status"] == "insufficient_stock"
    assert short_item["recommended_quantity"] == 0
    assert short_item["shortage_quantity"] == 70

    # Recommendation generation must remain strictly read-only.
    inv_after = client.get(f"/api/inventory/{inv_blankets['id']}").json()
    assert inv_after["reserved_quantity"] == 0
    assert inv_after["unreserved_quantity"] == 150


def test_commit_validation_idempotency_release_and_history(
    client: TestClient,
) -> None:
    req = _create_request(client, category="blankets", quantity=80, priority="critical")
    inv = _create_inventory(
        client, category="blankets", available_quantity=200, reserved_quantity=20
    )

    # Zero / negative quantity and missing confirm must fail with 422.
    bad_qty = client.post(
        "/api/allocations/commit",
        json={
            "request_id": req["id"],
            "inventory_id": inv["id"],
            "allocated_quantity": 0,
            "confirm": True,
            "idempotency_key": "k-bad-qty",
        },
    )
    assert bad_qty.status_code == 422

    unconfirmed = client.post(
        "/api/allocations/commit",
        json={
            "request_id": req["id"],
            "inventory_id": inv["id"],
            "allocated_quantity": 80,
            "confirm": False,
            "idempotency_key": "k-unconfirmed",
        },
    )
    assert unconfirmed.status_code == 422
    assert unconfirmed.json()["error_code"] == "confirmation_required"

    # Missing request / inventory return 404.
    assert (
        client.post(
            "/api/allocations/commit",
            json={
                "request_id": "invalid-req",
                "inventory_id": inv["id"],
                "allocated_quantity": 10,
                "confirm": True,
                "idempotency_key": "k-missing-req",
            },
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/allocations/commit",
            json={
                "request_id": req["id"],
                "inventory_id": "invalid-inv",
                "allocated_quantity": 10,
                "confirm": True,
                "idempotency_key": "k-missing-inv",
            },
        ).status_code
        == 404
    )

    # Successful commit increases reserved and decreases unreserved.
    commit_payload = {
        "request_id": req["id"],
        "inventory_id": inv["id"],
        "allocated_quantity": 80,
        "confirm": True,
        "idempotency_key": "commit-key-001",
    }
    first = client.post("/api/allocations/commit", json=commit_payload)
    assert first.status_code == 201
    first_body = first.json()
    assert first_body["idempotent_replay"] is False
    assert first_body["allocation"]["status"] == "reserved"
    assert first_body["inventory_reserved_quantity"] == 100
    assert first_body["inventory_unreserved_quantity"] == 100

    alloc_id = first_body["allocation"]["id"]

    # Repeated confirmation with same idempotency key returns existing allocation.
    replay = client.post("/api/allocations/commit", json=commit_payload)
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["allocation"]["id"] == alloc_id

    # Same request with a NEW idempotency key must be blocked as already allocated.
    dup_req = client.post(
        "/api/allocations/commit",
        json={
            "request_id": req["id"],
            "inventory_id": inv["id"],
            "allocated_quantity": 80,
            "confirm": True,
            "idempotency_key": "commit-key-002",
        },
    )
    assert dup_req.status_code == 409
    assert dup_req.json()["error_code"] == "request_already_allocated"

    # Recommend now reports already_allocated for this request.
    rec_after = client.post(
        "/api/allocations/recommend", json={"request_id": req["id"]}
    ).json()
    assert rec_after["recommendations"][0]["allocation_status"] == "already_allocated"

    # History filters by status and inventory_id.
    hist = client.get(
        f"/api/allocations?status=reserved&inventory_id={inv['id']}"
    ).json()
    assert hist["total"] == 1

    # Release restores exact reserved quantity and keeps historical record.
    rel = client.post(f"/api/allocations/{alloc_id}/release")
    assert rel.status_code == 200
    rel_body = rel.json()
    assert rel_body["allocation"]["status"] == "released"
    assert rel_body["released_quantity"] == 80
    assert rel_body["inventory_reserved_quantity"] == 20
    assert rel_body["inventory_unreserved_quantity"] == 180

    # Relief request is NOT automatically marked fulfilled.
    assert client.get(f"/api/requests/{req['id']}").json()["status"] == "pending"

    # Repeated release must fail with 409 without touching inventory.
    rel_again = client.post(f"/api/allocations/{alloc_id}/release")
    assert rel_again.status_code == 409
    assert rel_again.json()["error_code"] == "invalid_allocation_state"
    assert client.get(f"/api/inventory/{inv['id']}").json()["reserved_quantity"] == 20


def test_failed_reservation_leaves_inventory_unchanged(client: TestClient) -> None:
    req = _create_request(client, category="blankets", quantity=150)
    inv = _create_inventory(
        client, category="blankets", available_quantity=100, reserved_quantity=20
    )

    resp = client.post(
        "/api/allocations/commit",
        json={
            "request_id": req["id"],
            "inventory_id": inv["id"],
            "allocated_quantity": 150,
            "confirm": True,
            "idempotency_key": "fail-insufficient-001",
        },
    )
    assert resp.status_code == 409
    assert resp.json()["error_code"] == "insufficient_stock"

    # Stock must remain untouched and failed allocation record preserved.
    inv_after = client.get(f"/api/inventory/{inv['id']}").json()
    assert inv_after["reserved_quantity"] == 20
    assert inv_after["unreserved_quantity"] == 80

    failed_list = client.get("/api/allocations?status=failed").json()
    assert failed_list["total"] == 1


def test_concurrent_inventory_and_request_allocations() -> None:
    """Execute genuine concurrent commits via asyncio.gather against MongoDB."""
    test_settings = get_test_settings()
    _clear_test_collections(test_settings)

    async def _run_concurrency_checks() -> None:
        original_get_settings = main_module.get_settings
        main_module.get_settings = lambda: test_settings
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: test_settings
        db_manager = DatabaseManager(test_settings)
        app.state.db_manager = db_manager
        await db_manager.connect()

        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as ac:
                # 1) Five distinct requests competing concurrently for 1 inventory item (100 units; each wants 60).
                inv_resp = await ac.post(
                    "/api/inventory",
                    json={
                        "item_name": "Shared Blankets",
                        "category": "blankets",
                        "available_quantity": 100,
                        "reserved_quantity": 0,
                        "unit": "units",
                        "location": "Central Hub",
                    },
                )
                assert inv_resp.status_code == 201
                inv_id = inv_resp.json()["id"]

                req_ids = []
                for idx in range(5):
                    r = await ac.post(
                        "/api/requests",
                        json={
                            "requester_name": f"Concurrent Shelter {idx}",
                            "location": f"Sector {idx}",
                            "category": "blankets",
                            "quantity": 60,
                            "unit": "units",
                            "priority": "high",
                            "description": "Concurrent stock competition test.",
                        },
                    )
                    assert r.status_code == 201
                    req_ids.append(r.json()["id"])

                results = await asyncio.gather(
                    *[
                        ac.post(
                            "/api/allocations/commit",
                            json={
                                "request_id": rid,
                                "inventory_id": inv_id,
                                "allocated_quantity": 60,
                                "confirm": True,
                                "idempotency_key": f"race-inv-{idx}-{uuid.uuid4()}",
                            },
                        )
                        for idx, rid in enumerate(req_ids)
                    ]
                )
                statuses = [r.status_code for r in results]
                assert statuses.count(201) == 1
                assert statuses.count(409) == 4

                inv_check = (await ac.get(f"/api/inventory/{inv_id}")).json()
                assert inv_check["reserved_quantity"] == 60
                assert inv_check["unreserved_quantity"] == 40

                # 2) Five concurrent commits with distinct idempotency keys for the SAME request.
                inv2 = (
                    await ac.post(
                        "/api/inventory",
                        json={
                            "item_name": "Backup Blankets",
                            "category": "blankets",
                            "available_quantity": 500,
                            "reserved_quantity": 0,
                            "unit": "units",
                            "location": "North Depot",
                        },
                    )
                ).json()
                single_req = (
                    await ac.post(
                        "/api/requests",
                        json={
                            "requester_name": "Single Shelter",
                            "location": "Leh Zone",
                            "category": "blankets",
                            "quantity": 50,
                            "unit": "units",
                            "priority": "critical",
                            "description": "Single request concurrency guard test.",
                        },
                    )
                ).json()

                same_req_results = await asyncio.gather(
                    *[
                        ac.post(
                            "/api/allocations/commit",
                            json={
                                "request_id": single_req["id"],
                                "inventory_id": inv2["id"],
                                "allocated_quantity": 50,
                                "confirm": True,
                                "idempotency_key": f"race-req-{i}-{uuid.uuid4()}",
                            },
                        )
                        for i in range(5)
                    ]
                )
                same_req_statuses = [r.status_code for r in same_req_results]
                assert same_req_statuses.count(201) == 1
                assert same_req_statuses.count(409) == 4

                inv2_check = (await ac.get(f"/api/inventory/{inv2['id']}")).json()
                assert inv2_check["reserved_quantity"] == 50
        finally:
            main_module.get_settings = original_get_settings
            await db_manager.close()
            _clear_test_collections(test_settings)

    asyncio.run(_run_concurrency_checks())


def test_recover_incomplete_allocation_intent() -> None:
    """Verify recovery releases held reservation token for stale `reserving` intents."""
    test_settings = get_test_settings()
    _clear_test_collections(test_settings)

    async def _run_recovery() -> None:
        db_manager = DatabaseManager(test_settings)
        await db_manager.connect()
        try:
            db = db_manager.database
            assert db is not None
            inv_id = str(uuid.uuid4())
            alloc_id = str(uuid.uuid4())
            token = str(uuid.uuid4())
            old_ts = datetime.now(timezone.utc) - timedelta(minutes=5)

            await db[INVENTORY_COLLECTION].insert_one(
                {
                    "id": inv_id,
                    "item_name": "Recovery Blankets",
                    "category": "blankets",
                    "available_quantity": 100,
                    "reserved_quantity": 40,
                    "unit": "units",
                    "location": "Recovery Hub",
                    "active_reservations": {
                        token: {
                            "allocation_id": alloc_id,
                            "quantity": 40,
                            "created_at": old_ts,
                        }
                    },
                    "created_at": old_ts,
                    "updated_at": old_ts,
                }
            )
            await db[ALLOCATIONS_COLLECTION].insert_one(
                {
                    "id": alloc_id,
                    "request_id": str(uuid.uuid4()),
                    "inventory_id": inv_id,
                    "allocated_quantity": 40,
                    "status": "reserving",
                    "reservation_token": token,
                    "idempotency_key": f"stale-{alloc_id}",
                    "created_at": old_ts,
                    "updated_at": old_ts,
                }
            )

            recovered = await recover_incomplete_allocations(db, stale_after_seconds=30)
            assert recovered == 1

            inv_after = await db[INVENTORY_COLLECTION].find_one({"id": inv_id}, {"_id": 0})
            assert inv_after is not None
            assert inv_after["reserved_quantity"] == 0
            assert token not in inv_after.get("active_reservations", {})

            alloc_after = await db[ALLOCATIONS_COLLECTION].find_one(
                {"id": alloc_id}, {"_id": 0}
            )
            assert alloc_after is not None
            assert alloc_after["status"] == "failed"
        finally:
            await db_manager.close()
            _clear_test_collections(test_settings)

    asyncio.run(_run_recovery())

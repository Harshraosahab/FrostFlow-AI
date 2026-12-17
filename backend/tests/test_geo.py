"""Automated tests for Part 7 geographic intelligence, hotspot scoring, and geocoding."""

from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient

from app.core.database import RELIEF_REQUESTS_COLLECTION
from app.services.geo_service import invalidate_geo_cache
from app.services.geocoding_service import (
    clear_geocode_cache,
    reset_rate_limiter_for_tests,
)
from tests.conftest import get_test_settings


@pytest.fixture(autouse=True)
def _reset_geo_caches() -> None:
    invalidate_geo_cache()
    clear_geocode_cache()
    reset_rate_limiter_for_tests()
    yield
    invalidate_geo_cache()
    clear_geocode_cache()


def _create_request(client: TestClient, **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "requester_name": "North Relief Hub",
        "location": "Ludhiana",
        "category": "blankets",
        "quantity": 150,
        "unit": "pieces",
        "priority": "high",
        "description": "Winter emergency blankets needed for shelter families.",
    }
    payload.update(overrides)
    resp = client.post("/api/requests", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _create_inventory(client: TestClient, **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "item_name": "Thermal Blankets Stock",
        "category": "blankets",
        "available_quantity": 200,
        "reserved_quantity": 0,
        "unit": "pieces",
        "location": "Ludhiana",
    }
    payload.update(overrides)
    resp = client.post("/api/inventory", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_empty_database_geo_endpoints(client: TestClient) -> None:
    overview = client.get("/api/geo/overview")
    assert overview.status_code == 200
    assert overview.json()["total_matching_requests"] == 0
    assert overview.json()["hotspot_count"] == 0

    locations = client.get("/api/geo/locations")
    assert locations.status_code == 200
    assert locations.json()["total_locations"] == 0
    assert locations.json()["locations"] == []

    hotspots = client.get("/api/geo/hotspots")
    assert hotspots.status_code == 200
    assert hotspots.json()["hotspot_count"] == 0

    shortages = client.get("/api/geo/shortages")
    assert shortages.status_code == 200
    assert shortages.json()["items"] == []

    map_data = client.get("/api/geo/map-data")
    assert map_data.status_code == 200
    assert map_data.json()["marker_count"] == 0
    assert map_data.json()["unlocated_count"] == 0


def test_overview_regional_aggregation_and_missing_coordinates(
    client: TestClient,
) -> None:
    _create_request(
        client,
        location="Ludhiana, Punjab",
        category="blankets",
        quantity=120,
        priority="critical",
        latitude=30.901,
        longitude=75.8573,
        location_precision="city",
        location_source="manual_verified",
        location_verified=True,
    )
    _create_request(
        client,
        location="  ludhiana, punjab ",
        category="food",
        quantity=80,
        priority="high",
    )
    _create_request(
        client,
        location="Unlocated Mountain Camp",
        category="winter_clothing",
        quantity=40,
        priority="medium",
    )

    overview = client.get("/api/geo/overview").json()
    assert overview["total_matching_requests"] == 3
    assert overview["located_requests_count"] == 1
    assert overview["unlocated_requests_count"] == 2
    assert overview["awaiting_verification_count"] == 2
    assert overview["critical_located_count"] == 1

    locations_resp = client.get("/api/geo/locations").json()
    assert locations_resp["total_locations"] == 2
    ludhiana = next(
        item
        for item in locations_resp["locations"]
        if item["location_key"] == "ludhiana, punjab"
    )
    assert ludhiana["request_count"] == 2
    assert ludhiana["total_demand"] == 200
    assert ludhiana["priority_breakdown"]["critical"] == 1
    assert ludhiana["priority_breakdown"]["high"] == 1
    assert ludhiana["has_coordinates"] is True

    map_data = client.get("/api/geo/map-data").json()
    assert map_data["marker_count"] == 1
    assert map_data["markers"][0]["location_key"] == "ludhiana, punjab"
    assert map_data["unlocated_count"] == 2
    unlocated_locs = {item["location_text"] for item in map_data["unlocated_requests"]}
    assert "Unlocated Mountain Camp" in unlocated_locs


def test_hotspot_scoring_excludes_single_request_and_flags_multi_critical(
    client: TestClient,
) -> None:
    # Single critical request must NEVER be flagged as a hotspot
    _create_request(
        client,
        location="Solo Peak Shelter",
        priority="critical",
        quantity=900,
        latitude=32.2432,
        longitude=77.1892,
    )
    # Multi-request high/critical location should meet hotspot threshold
    _create_request(
        client,
        location="Shimla",
        priority="critical",
        quantity=250,
        latitude=31.1048,
        longitude=77.1734,
    )
    _create_request(
        client,
        location="Shimla",
        priority="critical",
        quantity=300,
        latitude=31.1048,
        longitude=77.1734,
    )

    hotspots = client.get("/api/geo/hotspots").json()
    solo = next(
        h for h in hotspots["hotspots"] if h["location_key"] == "solo peak shelter"
    )
    shimla = next(h for h in hotspots["hotspots"] if h["location_key"] == "shimla")

    assert solo["is_hotspot"] is False
    assert "minimum" in solo["explanation"].lower()
    assert shimla["is_hotspot"] is True
    assert shimla["hotspot_score"] >= hotspots["score_threshold"]
    assert shimla["score_breakdown"]["severity_score"] == 35.0


def test_geo_filters_priority_category_location_and_date(client: TestClient) -> None:
    _create_request(
        client,
        location="Amritsar",
        category="blankets",
        priority="critical",
        quantity=100,
        latitude=31.634,
        longitude=74.8723,
    )
    old_req = _create_request(
        client,
        location="Dehradun",
        category="food",
        priority="low",
        quantity=50,
        latitude=30.3165,
        longitude=78.0322,
    )

    # Backdate Dehradun request in isolated test DB to verify date-range filtering
    old_dt = datetime.now(timezone.utc) - timedelta(days=20)
    test_settings = get_test_settings()
    with MongoClient(
        test_settings.mongodb_uri,
        serverSelectionTimeoutMS=test_settings.mongodb_connect_timeout_ms,
    ) as sync_client:
        sync_client[test_settings.database_name][RELIEF_REQUESTS_COLLECTION].update_one(
            {"id": old_req["id"]},
            {"$set": {"created_at": old_dt}},
        )
    invalidate_geo_cache()

    prio_filtered = client.get("/api/geo/locations?priority=critical").json()
    assert prio_filtered["total_locations"] == 1
    assert prio_filtered["locations"][0]["location_key"] == "amritsar"

    cat_filtered = client.get("/api/geo/locations?category=food").json()
    assert cat_filtered["total_locations"] == 1
    assert cat_filtered["locations"][0]["location_key"] == "dehradun"

    today_str = datetime.now(timezone.utc).date().isoformat()
    date_filtered = client.get(
        f"/api/geo/overview?start_date={today_str}&end_date={today_str}"
    ).json()
    assert date_filtered["total_matching_requests"] == 1

    bad_range = client.get("/api/geo/overview?start_date=2026-12-20&end_date=2026-12-01")
    assert bad_range.status_code == 400


def test_invalid_coordinates_rejected(client: TestClient) -> None:
    bad_lat = client.post(
        "/api/requests",
        json={
            "requester_name": "Tester",
            "location": "Leh",
            "category": "blankets",
            "quantity": 10,
            "priority": "high",
            "description": "Invalid latitude coordinate test case.",
            "latitude": 120.0,
            "longitude": 77.5,
        },
    )
    assert bad_lat.status_code == 422

    unpaired = client.post(
        "/api/requests",
        json={
            "requester_name": "Tester",
            "location": "Leh",
            "category": "blankets",
            "quantity": 10,
            "priority": "high",
            "description": "Single coordinate without pair test case.",
            "latitude": 34.15,
        },
    )
    assert unpaired.status_code == 422

    valid_req = _create_request(client, location="Leh")
    bad_verify = client.patch(
        f"/api/geo/requests/{valid_req['id']}/location",
        json={
            "latitude": 34.15,
            "longitude": 250.0,
            "location_precision": "city",
            "location_source": "manual_verified",
            "location_verified": True,
        },
    )
    assert bad_verify.status_code == 422


def test_geocoding_success_ambiguous_failure_and_cache(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    call_counter = {"count": 0}

    class FakeResponse:
        def __init__(self, json_data: Any, status_code: int = 200) -> None:
            self._json = json_data
            self.status_code = status_code

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise httpx.HTTPStatusError(
                    "HTTP Error",
                    request=httpx.Request("GET", "https://nominatim.example/search"),
                    response=httpx.Response(self.status_code),
                )

        def json(self) -> Any:
            return self._json

    class FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "FakeAsyncClient":
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str, params: dict[str, Any], headers: dict[str, str]) -> FakeResponse:
            call_counter["count"] += 1
            assert "User-Agent" in headers
            q = params["q"].lower()
            if "manali" in q:
                return FakeResponse(
                    [
                        {
                            "display_name": "Manali, Kullu, Himachal Pradesh, India",
                            "lat": "32.2432",
                            "lon": "77.1892",
                            "addresstype": "town",
                            "osm_type": "node",
                            "importance": 0.62,
                        }
                    ]
                )
            if "springfield" in q:
                return FakeResponse(
                    [
                        {
                            "display_name": "Springfield, Illinois, USA",
                            "lat": "39.7817",
                            "lon": "-89.6501",
                            "addresstype": "city",
                            "osm_type": "relation",
                            "importance": 0.75,
                        },
                        {
                            "display_name": "Springfield, Massachusetts, USA",
                            "lat": "42.1015",
                            "lon": "-72.5898",
                            "addresstype": "city",
                            "osm_type": "relation",
                            "importance": 0.71,
                        },
                    ]
                )
            if "offline-zone" in q:
                raise httpx.ConnectError("Simulated timeout")
            return FakeResponse([])

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    # 1. Single-match success + cache hit on repeat
    first = client.post("/api/geo/geocode", json={"location_query": "Manali, India"})
    assert first.status_code == 200
    body1 = first.json()
    assert body1["status"] == "resolved"
    assert body1["ambiguous"] is False
    assert body1["cached"] is False
    assert len(body1["candidates"]) == 1
    assert body1["candidates"][0]["source"] == "geocoding_provider"
    assert body1["candidates"][0]["precision"] == "locality"

    second = client.post("/api/geo/geocode", json={"location_query": "  manali, india "})
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert call_counter["count"] == 1

    # 2. Ambiguous multi-candidate match
    ambig = client.post("/api/geo/geocode", json={"location_query": "Springfield"})
    assert ambig.status_code == 200
    ambig_body = ambig.json()
    assert ambig_body["status"] == "ambiguous"
    assert ambig_body["ambiguous"] is True
    assert len(ambig_body["candidates"]) == 2

    # 3. Provider failure handled gracefully without 500
    failed = client.post("/api/geo/geocode", json={"location_query": "offline-zone"})
    assert failed.status_code == 200
    failed_body = failed.json()
    assert failed_body["status"] == "provider_unavailable"
    assert failed_body["provider_available"] is False
    assert failed_body["candidates"] == []

    # 4. Empty result
    missing = client.post("/api/geo/geocode", json={"location_query": "Nonexistent Place"})
    assert missing.status_code == 200
    assert missing.json()["status"] == "not_found"


def test_location_verification_preserves_text_and_provenance(
    client: TestClient,
) -> None:
    created = _create_request(
        client,
        location="Sector 17 Relief Shelter, Chandigarh",
        priority="high",
        quantity=60,
    )
    assert created["latitude"] is None
    assert created["location_verified"] is False

    verified = client.patch(
        f"/api/geo/requests/{created['id']}/location",
        json={
            "latitude": 30.7415,
            "longitude": 76.7844,
            "location_precision": "locality",
            "location_source": "geocoding_provider",
            "location_verified": True,
        },
    )
    assert verified.status_code == 200
    body = verified.json()
    assert body["location"] == "Sector 17 Relief Shelter, Chandigarh"
    assert body["location_text"] == "Sector 17 Relief Shelter, Chandigarh"
    assert body["location_source"] == "geocoding_provider"
    assert body["location_verified"] is True
    assert body["geocoded_at"] is not None

    map_data = client.get("/api/geo/map-data").json()
    assert map_data["marker_count"] == 1
    assert map_data["unlocated_count"] == 0


def test_inventory_shortage_comparison_is_defensible(client: TestClient) -> None:
    _create_request(
        client,
        location="Srinagar",
        category="blankets",
        quantity=300,
        priority="critical",
        latitude=34.0837,
        longitude=74.7973,
    )
    _create_request(
        client,
        location="Kullu",
        category="blankets",
        quantity=90,
        priority="medium",
        latitude=31.9579,
        longitude=77.1095,
    )
    # Inventory explicitly in Srinagar: 200 physical, 50 reserved -> 150 unreserved -> 150 shortfall
    _create_inventory(
        client,
        item_name="Srinagar Depot Blankets",
        category="blankets",
        available_quantity=200,
        reserved_quantity=50,
        location="Srinagar",
    )
    # Inventory elsewhere must NEVER be matched to Kullu
    _create_inventory(
        client,
        item_name="Delhi Central Warehouse",
        category="blankets",
        available_quantity=5000,
        reserved_quantity=0,
        location="New Delhi",
    )

    shortages = client.get("/api/geo/shortages").json()
    assert shortages["shortage_locations_count"] == 1
    assert shortages["unavailable_locations_count"] == 1

    srinagar_row = next(
        item for item in shortages["items"] if item["location_key"] == "srinagar"
    )
    kullu_row = next(
        item for item in shortages["items"] if item["location_key"] == "kullu"
    )

    assert srinagar_row["supply_status"] == "potential_shortage"
    assert srinagar_row["available_unreserved_quantity"] == 150
    assert srinagar_row["potential_shortage"] == 150

    assert kullu_row["inventory_available"] is False
    assert kullu_row["supply_status"] == "supply_info_unavailable"

"""Tests for FrostFlow AI health checks, CORS, and MongoDB error handling."""

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.database import DatabaseManager, get_db_manager
from app.main import create_app


def test_health_endpoint_reports_connected_database(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "application": "FrostFlow AI",
        "database": "connected",
    }


def test_health_db_endpoint_returns_connected(client: TestClient) -> None:
    response = client.get("/api/health/db")

    assert response.status_code == 200
    assert response.json() == {
        "status": "connected",
        "database": "frostflow_ai_test",
    }


def test_health_reports_disconnected_when_mongodb_unreachable() -> None:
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
        health_resp = local_client.get("/api/health")
        assert health_resp.status_code == 200
        assert health_resp.json() == {
            "status": "degraded",
            "application": "FrostFlow AI",
            "database": "disconnected",
        }

        db_resp = local_client.get("/api/health/db")
        assert db_resp.status_code == 503
        assert db_resp.json()["error_code"] == "database_unavailable"


def test_unknown_route_returns_structured_error(client: TestClient) -> None:
    response = client.get("/api/non-existent-endpoint")

    assert response.status_code == 404
    body = response.json()
    assert body["error_code"] == "http_404"
    assert isinstance(body["detail"], str)


def test_cors_allows_local_frontend_origin(client: TestClient) -> None:
    response = client.get(
        "/api/health",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"

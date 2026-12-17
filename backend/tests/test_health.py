"""Tests for the FrostFlow AI health endpoint and core middleware."""

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.services.health_service import get_health_status

client = TestClient(app)


def test_health_endpoint_returns_healthy_payload() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "application": "FrostFlow AI",
    }


def test_unknown_route_returns_structured_error() -> None:
    response = client.get("/api/non-existent-endpoint")

    assert response.status_code == 404
    body = response.json()
    assert body["error_code"] == "http_404"
    assert isinstance(body["detail"], str)


def test_cors_allows_local_frontend_origin() -> None:
    response = client.get(
        "/api/health",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_get_health_status_uses_settings_app_name() -> None:
    settings = Settings(
        app_name="FrostFlow AI",
        app_env="test",
        cors_origins=("http://localhost:5173",),
    )
    result = get_health_status(settings)

    assert result.status == "healthy"
    assert result.application == "FrostFlow AI"

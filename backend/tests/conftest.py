"""Shared Pytest fixtures providing an isolated MongoDB test database."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient
from pymongo.errors import PyMongoError

import app.main as main_module
from app.core.config import Settings, get_settings
from app.core.database import (
    ALLOCATIONS_COLLECTION,
    INVENTORY_COLLECTION,
    RELIEF_REQUESTS_COLLECTION,
)
from app.main import create_app


def get_test_settings() -> Settings:
    """Return isolated test settings targeting a dedicated test database."""
    base = get_settings()
    return Settings(
        app_name=base.app_name,
        app_env="test",
        cors_origins=base.cors_origins,
        mongodb_uri=base.mongodb_uri,
        database_name="frostflow_ai_test",
        mongodb_connect_timeout_ms=2500,
    )


def _clear_test_collections(settings: Settings) -> None:
    """Clear isolated test collections using a short-lived sync MongoClient."""
    sync_client = MongoClient(
        settings.mongodb_uri,
        serverSelectionTimeoutMS=settings.mongodb_connect_timeout_ms,
    )
    try:
        sync_client.admin.command("ping")
        db = sync_client[settings.database_name]
        db[RELIEF_REQUESTS_COLLECTION].delete_many({})
        db[INVENTORY_COLLECTION].delete_many({})
        db[ALLOCATIONS_COLLECTION].delete_many({})
    except PyMongoError:
        pass
    finally:
        sync_client.close()


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient backed by an isolated clean MongoDB test DB."""
    test_settings = get_test_settings()
    _clear_test_collections(test_settings)

    original_get_settings = main_module.get_settings
    main_module.get_settings = lambda: test_settings
    application = create_app()
    application.dependency_overrides[get_settings] = lambda: test_settings

    try:
        with TestClient(application) as test_client:
            yield test_client
    finally:
        main_module.get_settings = original_get_settings
        _clear_test_collections(test_settings)

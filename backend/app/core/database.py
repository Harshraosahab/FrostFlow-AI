"""Centralized MongoDB async connection and lifecycle management."""

import logging
from typing import Optional

from fastapi import Depends, Request, status
from pymongo import ASCENDING, AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.core.config import Settings, get_settings
from app.core.exceptions import AppException

logger = logging.getLogger(__name__)

RELIEF_REQUESTS_COLLECTION = "relief_requests"
INVENTORY_COLLECTION = "inventory"
ALLOCATIONS_COLLECTION = "allocations"


class DatabaseManager:
    """Manages a reusable PyMongo AsyncMongoClient and database indexes."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: Optional[AsyncMongoClient] = None
        self._indexes_ready = False

    @property
    def database_name(self) -> str:
        return self._settings.database_name

    @property
    def database(self) -> Optional[AsyncDatabase]:
        if self._client is None:
            return None
        return self._client[self._settings.database_name]

    async def connect(self) -> None:
        """Initialize the reusable AsyncMongoClient and attempt index setup."""
        if self._client is not None:
            return

        self._client = AsyncMongoClient(
            self._settings.mongodb_uri,
            serverSelectionTimeoutMS=self._settings.mongodb_connect_timeout_ms,
        )
        try:
            await self._client.admin.command("ping")
            await self.ensure_indexes()
            logger.info(
                "Connected to MongoDB database '%s'.",
                self._settings.database_name,
            )
        except PyMongoError as exc:
            logger.warning(
                "MongoDB is not reachable at startup; index setup deferred: %s",
                exc.__class__.__name__,
            )

    async def ensure_indexes(self) -> None:
        """Create required indexes once per connection lifecycle."""
        if self._indexes_ready or self._client is None:
            return

        db = self._client[self._settings.database_name]

        requests_col = db[RELIEF_REQUESTS_COLLECTION]
        await requests_col.create_index([("id", ASCENDING)], unique=True)
        await requests_col.create_index([("status", ASCENDING)])
        await requests_col.create_index([("priority", ASCENDING)])
        await requests_col.create_index([("category", ASCENDING)])
        await requests_col.create_index([("normalized_location", ASCENDING)])
        await requests_col.create_index([("location_verified", ASCENDING)])
        await requests_col.create_index(
            [("idempotency_key", ASCENDING)],
            unique=True,
            partialFilterExpression={"idempotency_key": {"$type": "string"}},
        )

        inventory_col = db[INVENTORY_COLLECTION]
        await inventory_col.create_index([("id", ASCENDING)], unique=True)
        await inventory_col.create_index([("category", ASCENDING)])

        allocations_col = db[ALLOCATIONS_COLLECTION]
        await allocations_col.create_index([("id", ASCENDING)], unique=True)
        await allocations_col.create_index([("request_id", ASCENDING)])
        await allocations_col.create_index([("inventory_id", ASCENDING)])
        await allocations_col.create_index([("status", ASCENDING)])
        await allocations_col.create_index(
            [("idempotency_key", ASCENDING)],
            unique=True,
            partialFilterExpression={"idempotency_key": {"$type": "string"}},
        )
        await allocations_col.create_index(
            [("request_id", ASCENDING)],
            unique=True,
            name="uniq_active_request_allocation",
            partialFilterExpression={
                "status": {"$in": ["reserving", "reserved", "approved"]}
            },
        )

        self._indexes_ready = True

    async def ping(self) -> bool:
        """Verify active connectivity to the configured MongoDB server."""
        if self._client is None:
            return False
        try:
            await self._client.admin.command("ping")
            if not self._indexes_ready:
                await self.ensure_indexes()
            return True
        except PyMongoError as exc:
            logger.warning("MongoDB health ping failed: %s", exc.__class__.__name__)
            return False

    async def close(self) -> None:
        """Close the MongoDB client cleanly on application shutdown."""
        if self._client is not None:
            await self._client.close()
            self._client = None
            self._indexes_ready = False


def get_db_manager(request: Request) -> DatabaseManager:
    """Retrieve the application-scoped DatabaseManager from app state."""
    manager: Optional[DatabaseManager] = getattr(request.app.state, "db_manager", None)
    if manager is None:
        raise AppException(
            detail="Database manager is not initialized.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="database_unavailable",
        )
    return manager


async def get_database(
    manager: DatabaseManager = Depends(get_db_manager),
    _settings: Settings = Depends(get_settings),
) -> AsyncDatabase:
    """Provide an active AsyncDatabase handle or raise a structured 503 error."""
    db = manager.database
    if db is None:
        raise AppException(
            detail="Database service is currently unavailable.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="database_unavailable",
        )
    return db

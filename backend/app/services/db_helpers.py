"""Shared MongoDB helper utilities for service modules."""

import re
from datetime import datetime, timezone
from typing import Any, NoReturn

from fastapi import status
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.exceptions import AppException


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def clean_document(document: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a MongoDB document without internal `_id`."""
    cleaned = dict(document)
    cleaned.pop("_id", None)
    return cleaned


def contains_regex(value: str) -> dict[str, str]:
    """Build a safe case-insensitive substring regex filter for MongoDB."""
    return {"$regex": re.escape(value.strip()), "$options": "i"}


def raise_database_exception(exc: PyMongoError) -> NoReturn:
    """Translate PyMongo exceptions into structured API exceptions."""
    if isinstance(exc, DuplicateKeyError):
        raise AppException(
            detail="A record with the provided identifier already exists.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="duplicate_resource",
        ) from exc

    raise AppException(
        detail="Database operation failed because MongoDB is unavailable.",
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        error_code="database_unavailable",
    ) from exc

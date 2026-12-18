"""Validation helpers for S3 events, object keys, and FrostFlow snapshot schema v1.0."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import unquote_plus

SUPPORTED_SCHEMA_VERSIONS = frozenset({"1.0"})
RAW_PREFIX = "snapshots/raw/"
PROCESSED_PREFIX = "snapshots/processed/"
VALID_DATA_SOURCES = frozenset({"live_database", "demonstration_dataset"})

_SNAPSHOT_ID_PATTERN = re.compile(
    r"^snap-(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z-[0-9a-f]{12}$"
)
_RAW_KEY_PATTERN = re.compile(
    r"^snapshots/raw/(\d{4})/(\d{2})/(\d{2})/(snap-\d{8}T\d{6}Z-[0-9a-f]{12})\.json$"
)

_REQUIRED_RAW_FIELDS = (
    "snapshot_id",
    "created_at",
    "schema_version",
    "data_source",
    "is_demonstration_data",
    "date_range",
    "total_request_count",
    "total_demand",
    "demand_by_category",
    "daily_historical_demand",
    "unavailable_sections",
    "privacy",
)


class SnapshotValidationError(ValueError):
    """Raised when an S3 event key or snapshot document fails validation."""

    def __init__(self, message: str, error_code: str = "invalid_snapshot") -> None:
        self.error_code = error_code
        super().__init__(message)


class UnsupportedSchemaVersionError(SnapshotValidationError):
    """Raised when a snapshot uses an unsupported schema_version."""

    def __init__(self, schema_version: Any) -> None:
        super().__init__(
            f"Unsupported snapshot schema_version: {schema_version!r}. "
            f"Supported versions: {sorted(SUPPORTED_SCHEMA_VERSIONS)}.",
            error_code="unsupported_schema_version",
        )


def decode_s3_object_key(raw_key: str) -> str:
    """Decode URL-encoded S3 event notification object keys (including '+' -> space)."""
    if not isinstance(raw_key, str) or not raw_key:
        raise SnapshotValidationError("S3 event record is missing a valid object key.", "invalid_event_key")
    return unquote_plus(raw_key)


def validate_raw_object_key(object_key: str) -> str:
    """Ensure object_key is a canonical raw FrostFlow snapshot and never processed/."""
    if not isinstance(object_key, str) or not object_key:
        raise SnapshotValidationError("Source object key is empty.", "invalid_object_key")
    if ".." in object_key or "\\" in object_key:
        raise SnapshotValidationError("Source object key contains forbidden path characters.", "invalid_object_key")
    if object_key.startswith(PROCESSED_PREFIX):
        raise SnapshotValidationError(
            "Refusing to process objects under snapshots/processed/ to prevent recursion.",
            "recursive_prefix_blocked",
        )
    if not object_key.startswith(RAW_PREFIX):
        raise SnapshotValidationError(
            "Source object key must be under snapshots/raw/.",
            "invalid_prefix",
        )
    if not object_key.endswith(".json"):
        raise SnapshotValidationError(
            "Source object key must end with .json.",
            "invalid_suffix",
        )

    match = _RAW_KEY_PATTERN.match(object_key)
    if not match:
        raise SnapshotValidationError(
            "Source object key does not match canonical raw snapshot layout.",
            "invalid_object_key",
        )
    snapshot_id = match.group(4)
    validate_snapshot_id(snapshot_id)
    return snapshot_id


def validate_snapshot_id(snapshot_id: str) -> str:
    """Validate snapshot ID format and embedded UTC timestamp."""
    if not isinstance(snapshot_id, str):
        raise SnapshotValidationError("snapshot_id must be a string.", "invalid_snapshot_id")
    match = _SNAPSHOT_ID_PATTERN.match(snapshot_id)
    if not match:
        raise SnapshotValidationError("snapshot_id does not match expected format.", "invalid_snapshot_id")
    year, month, day, hour, minute, second = (int(g) for g in match.groups())
    try:
        datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
    except ValueError as exc:
        raise SnapshotValidationError("snapshot_id contains an invalid UTC timestamp.", "invalid_snapshot_id") from exc
    return snapshot_id


def build_processed_object_key(snapshot_id: str) -> str:
    """Return the canonical processed output key: snapshots/processed/<snapshot-id>.json."""
    validated = validate_snapshot_id(snapshot_id)
    return f"{PROCESSED_PREFIX}{validated}.json"


def _is_non_negative_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def validate_raw_snapshot(payload: Any, expected_snapshot_id: str) -> dict[str, Any]:
    """Validate a decoded JSON object as a legitimate FrostFlow analytics snapshot v1.0."""
    if not isinstance(payload, dict):
        raise SnapshotValidationError("Snapshot payload must be a JSON object.", "invalid_payload_type")

    missing = [field for field in _REQUIRED_RAW_FIELDS if field not in payload]
    if missing:
        raise SnapshotValidationError(
            f"Snapshot is missing required field(s): {', '.join(missing)}.",
            "missing_required_fields",
        )

    schema_version = payload.get("schema_version")
    if schema_version not in SUPPORTED_SCHEMA_VERSIONS:
        raise UnsupportedSchemaVersionError(schema_version)

    doc_snapshot_id = payload.get("snapshot_id")
    if doc_snapshot_id != expected_snapshot_id:
        raise SnapshotValidationError(
            "Snapshot document snapshot_id does not match source object key.",
            "snapshot_id_mismatch",
        )

    data_source = payload.get("data_source")
    if data_source not in VALID_DATA_SOURCES:
        raise SnapshotValidationError(
            f"Invalid data_source value: {data_source!r}.",
            "invalid_data_source",
        )

    is_demo = payload.get("is_demonstration_data")
    if not isinstance(is_demo, bool):
        raise SnapshotValidationError(
            "is_demonstration_data must be a boolean.",
            "invalid_data_source_flag",
        )
    expected_demo = data_source == "demonstration_dataset"
    if is_demo != expected_demo:
        raise SnapshotValidationError(
            "is_demonstration_data flag does not match data_source.",
            "data_source_flag_mismatch",
        )

    date_range = payload.get("date_range")
    if (
        not isinstance(date_range, dict)
        or not isinstance(date_range.get("start_date"), str)
        or not isinstance(date_range.get("end_date"), str)
    ):
        raise SnapshotValidationError(
            "date_range must be an object with start_date and end_date strings.",
            "invalid_date_range",
        )

    if not _is_non_negative_int(payload.get("total_request_count")):
        raise SnapshotValidationError("total_request_count must be a non-negative integer.", "invalid_totals")
    if not _is_non_negative_int(payload.get("total_demand")):
        raise SnapshotValidationError("total_demand must be a non-negative integer.", "invalid_totals")

    if not isinstance(payload.get("demand_by_category"), list):
        raise SnapshotValidationError("demand_by_category must be a list.", "invalid_demand_by_category")
    if not isinstance(payload.get("daily_historical_demand"), list):
        raise SnapshotValidationError("daily_historical_demand must be a list.", "invalid_daily_demand")
    if not isinstance(payload.get("unavailable_sections"), list):
        raise SnapshotValidationError("unavailable_sections must be a list.", "invalid_unavailable_sections")

    privacy = payload.get("privacy")
    if not isinstance(privacy, dict) or privacy.get("anonymized") is not True or privacy.get("pii_excluded") is not True:
        raise SnapshotValidationError(
            "Snapshot privacy metadata must confirm anonymized=true and pii_excluded=true.",
            "invalid_privacy_metadata",
        )

    return {
        "valid": True,
        "schema_version": schema_version,
        "checks_passed": [
            "object_key_valid",
            "required_fields_present",
            "schema_version_supported",
            "snapshot_id_matches_key",
            "data_source_consistent",
            "privacy_metadata_confirmed",
        ],
        "warnings": (
            ["Geographic sections are explicitly marked unavailable for this snapshot."]
            if payload.get("geographic_aggregates") is None
            or "geographic_aggregates" in payload.get("unavailable_sections", [])
            else []
        ),
    }


def validate_existing_processed_result(
    existing: Any,
    *,
    expected_snapshot_id: str,
    expected_source_key: str,
) -> bool:
    """Return True strictly if an existing processed object belongs to the expected snapshot."""
    if not isinstance(existing, dict):
        return False
    return (
        existing.get("snapshot_id") == expected_snapshot_id
        and existing.get("source_object_key") == expected_source_key
        and existing.get("schema_version") in SUPPORTED_SCHEMA_VERSIONS
        and existing.get("processing_status") == "completed"
        and isinstance(existing.get("analytics"), dict)
        and isinstance(existing.get("validation_summary"), dict)
    )

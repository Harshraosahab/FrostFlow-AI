"""AWS Lambda entry point for processing FrostFlow AI raw S3 snapshots."""

from __future__ import annotations

import logging
import os
from typing import Any, Optional

from processor import process_raw_snapshot
from storage import (
    MalformedSnapshotJsonError,
    SnapshotStorageError,
    SourceObjectNotFoundError,
    get_s3_client,
    read_json_object,
    try_read_existing_processed,
    write_processed_json,
)
from validator import (
    SnapshotValidationError,
    build_processed_object_key,
    decode_s3_object_key,
    validate_existing_processed_result,
    validate_raw_object_key,
    validate_raw_snapshot,
)

logger = logging.getLogger(__name__)
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())


def _process_single_record(
    record: dict[str, Any],
    *,
    s3_client: Any,
    configured_bucket: Optional[str],
) -> dict[str, Any]:
    event_name = str(record.get("eventName", ""))
    if event_name and not event_name.startswith("ObjectCreated:"):
        return {
            "status": "skipped",
            "reason": "unsupported_event_type",
            "event_name": event_name,
        }

    s3_info = record.get("s3")
    if not isinstance(s3_info, dict):
        return {
            "status": "failed",
            "error_code": "invalid_event_record",
            "message": "Record is missing s3 event payload.",
        }

    bucket_info = s3_info.get("bucket") or {}
    object_info = s3_info.get("object") or {}
    bucket_name = bucket_info.get("name")
    raw_event_key = object_info.get("key")

    if not isinstance(bucket_name, str) or not bucket_name:
        return {
            "status": "failed",
            "error_code": "missing_bucket",
            "message": "Record is missing S3 bucket name.",
        }

    if configured_bucket and bucket_name != configured_bucket:
        return {
            "status": "failed",
            "error_code": "unexpected_bucket",
            "message": "Event bucket does not match configured SNAPSHOT_BUCKET.",
        }

    try:
        object_key = decode_s3_object_key(raw_event_key)
        snapshot_id = validate_raw_object_key(object_key)
    except SnapshotValidationError as exc:
        logger.warning("Rejected S3 event key (%s).", exc.error_code)
        return {
            "status": "failed",
            "error_code": exc.error_code,
            "message": str(exc),
        }

    processed_key = build_processed_object_key(snapshot_id)

    # Strict idempotency: if a valid processed result already exists for this exact
    # snapshot and source key, skip rewriting. If a corrupt/mismatched object exists,
    # fail explicitly instead of silently treating it as processed.
    try:
        existing = try_read_existing_processed(s3_client, bucket_name, processed_key)
    except (MalformedSnapshotJsonError, SnapshotStorageError) as exc:
        logger.error("Failed checking existing processed object for %s (%s).", snapshot_id, exc.error_code)
        return {
            "status": "failed",
            "snapshot_id": snapshot_id,
            "source_object_key": object_key,
            "error_code": exc.error_code,
            "message": str(exc),
        }

    if existing is not None:
        if validate_existing_processed_result(
            existing,
            expected_snapshot_id=snapshot_id,
            expected_source_key=object_key,
        ):
            logger.info("Skipping already processed snapshot %s.", snapshot_id)
            return {
                "status": "skipped",
                "reason": "already_processed",
                "snapshot_id": snapshot_id,
                "source_object_key": object_key,
                "processed_object_key": processed_key,
            }
        logger.error("Existing processed object failed ownership validation for %s.", snapshot_id)
        return {
            "status": "failed",
            "snapshot_id": snapshot_id,
            "source_object_key": object_key,
            "error_code": "existing_result_mismatch",
            "message": "Existing processed object does not match the expected snapshot.",
        }

    try:
        raw_snapshot = read_json_object(s3_client, bucket_name, object_key)
        validation_summary = validate_raw_snapshot(raw_snapshot, expected_snapshot_id=snapshot_id)
        processed_payload = process_raw_snapshot(
            raw_snapshot,
            source_object_key=object_key,
            validation_summary=validation_summary,
        )
        write_processed_json(s3_client, bucket_name, processed_key, processed_payload)
    except SourceObjectNotFoundError as exc:
        logger.warning("Source object not found for %s.", snapshot_id)
        return {
            "status": "failed",
            "snapshot_id": snapshot_id,
            "source_object_key": object_key,
            "error_code": exc.error_code,
            "message": str(exc),
        }
    except (MalformedSnapshotJsonError, SnapshotValidationError, SnapshotStorageError) as exc:
        logger.error("Processing failed for %s (%s).", snapshot_id, exc.error_code)
        return {
            "status": "failed",
            "snapshot_id": snapshot_id,
            "source_object_key": object_key,
            "error_code": exc.error_code,
            "message": str(exc),
        }

    logger.info("Processed snapshot %s -> %s.", snapshot_id, processed_key)
    return {
        "status": "completed",
        "snapshot_id": snapshot_id,
        "source_object_key": object_key,
        "processed_object_key": processed_key,
        "data_source": processed_payload["data_source"],
        "is_demonstration_data": processed_payload["is_demonstration_data"],
    }


def lambda_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    s3_client: Any = None,
    configured_bucket: Optional[str] = None,
) -> dict[str, Any]:
    """AWS Lambda entry point handling S3 ObjectCreated events for raw snapshots."""
    records = event.get("Records") if isinstance(event, dict) else None
    if not isinstance(records, list):
        return {
            "processed_count": 0,
            "skipped_count": 0,
            "failed_count": 1,
            "results": [
                {
                    "status": "failed",
                    "error_code": "invalid_event",
                    "message": "Event payload must contain a Records list.",
                }
            ],
        }

    eff_bucket = configured_bucket if configured_bucket is not None else (os.environ.get("SNAPSHOT_BUCKET") or None)
    client = s3_client if s3_client is not None else get_s3_client()

    results: list[dict[str, Any]] = []
    processed_count = 0
    skipped_count = 0
    failed_count = 0

    for record in records:
        if not isinstance(record, dict):
            failed_count += 1
            results.append(
                {
                    "status": "failed",
                    "error_code": "invalid_event_record",
                    "message": "Event record must be an object.",
                }
            )
            continue

        outcome = _process_single_record(
            record,
            s3_client=client,
            configured_bucket=eff_bucket,
        )
        results.append(outcome)
        status = outcome.get("status")
        if status == "completed":
            processed_count += 1
        elif status == "skipped":
            skipped_count += 1
        else:
            failed_count += 1

    return {
        "processed_count": processed_count,
        "skipped_count": skipped_count,
        "failed_count": failed_count,
        "results": results,
    }

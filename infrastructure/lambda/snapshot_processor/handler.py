"""AWS Lambda entry point for processing FrostFlow AI raw S3 snapshots."""

from __future__ import annotations

import logging
import os
from typing import Any, Optional

from notifier import notify_processing_failure, notify_processing_success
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


def _fail_record(
    *,
    error_code: str,
    message: str,
    failure_stage: str,
    snapshot_id: Optional[str] = None,
    source_object_key: Optional[str] = None,
    sns_client: Any = None,
    sns_enabled: Optional[bool] = None,
    sns_topic_arn: Optional[str] = None,
) -> dict[str, Any]:
    """Build a failure record result and attempt a safe SNS failure notification."""
    notification = notify_processing_failure(
        snapshot_id=snapshot_id,
        failure_stage=failure_stage,
        error_code=error_code,
        sns_client=sns_client,
        sns_enabled=sns_enabled,
        topic_arn=sns_topic_arn,
    )
    result: dict[str, Any] = {
        "status": "failed",
        "error_code": error_code,
        "failure_stage": failure_stage,
        "message": message,
        "notification": notification,
    }
    if snapshot_id:
        result["snapshot_id"] = snapshot_id
    if source_object_key:
        result["source_object_key"] = source_object_key
    return result


def _process_single_record(
    record: dict[str, Any],
    *,
    s3_client: Any,
    configured_bucket: Optional[str],
    sns_client: Any = None,
    sns_enabled: Optional[bool] = None,
    sns_topic_arn: Optional[str] = None,
) -> dict[str, Any]:
    event_name = str(record.get("eventName", ""))
    if event_name and not event_name.startswith("ObjectCreated:"):
        return {
            "status": "skipped",
            "reason": "unsupported_event_type",
            "event_name": event_name,
            "notification": {"status": "skipped", "published": False},
        }

    s3_info = record.get("s3")
    if not isinstance(s3_info, dict):
        return _fail_record(
            error_code="invalid_event_record",
            message="Record is missing s3 event payload.",
            failure_stage="Event Validation",
            sns_client=sns_client,
            sns_enabled=sns_enabled,
            sns_topic_arn=sns_topic_arn,
        )

    bucket_info = s3_info.get("bucket") or {}
    object_info = s3_info.get("object") or {}
    bucket_name = bucket_info.get("name")
    raw_event_key = object_info.get("key")

    if not isinstance(bucket_name, str) or not bucket_name:
        return _fail_record(
            error_code="missing_bucket",
            message="Record is missing S3 bucket name.",
            failure_stage="Event Validation",
            sns_client=sns_client,
            sns_enabled=sns_enabled,
            sns_topic_arn=sns_topic_arn,
        )

    if configured_bucket and bucket_name != configured_bucket:
        return _fail_record(
            error_code="unexpected_bucket",
            message="Event bucket does not match configured SNAPSHOT_BUCKET.",
            failure_stage="Event Validation",
            sns_client=sns_client,
            sns_enabled=sns_enabled,
            sns_topic_arn=sns_topic_arn,
        )

    try:
        object_key = decode_s3_object_key(raw_event_key)
        snapshot_id = validate_raw_object_key(object_key)
    except SnapshotValidationError as exc:
        logger.warning("Rejected S3 event key (%s).", exc.error_code)
        return _fail_record(
            error_code=exc.error_code,
            message=str(exc),
            failure_stage="Event Validation",
            sns_client=sns_client,
            sns_enabled=sns_enabled,
            sns_topic_arn=sns_topic_arn,
        )

    processed_key = build_processed_object_key(snapshot_id)

    # Strict idempotency: skip duplicate valid results without sending duplicate notifications.
    try:
        existing = try_read_existing_processed(s3_client, bucket_name, processed_key)
    except (MalformedSnapshotJsonError, SnapshotStorageError) as exc:
        logger.error("Failed checking existing processed object for %s (%s).", snapshot_id, exc.error_code)
        return _fail_record(
            error_code=exc.error_code,
            message=str(exc),
            failure_stage="Idempotency Check",
            snapshot_id=snapshot_id,
            source_object_key=object_key,
            sns_client=sns_client,
            sns_enabled=sns_enabled,
            sns_topic_arn=sns_topic_arn,
        )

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
                "notification": {
                    "status": "skipped",
                    "published": False,
                    "reason": "already_processed",
                },
            }
        logger.error("Existing processed object failed ownership validation for %s.", snapshot_id)
        return _fail_record(
            error_code="existing_result_mismatch",
            message="Existing processed object does not match the expected snapshot.",
            failure_stage="Idempotency Check",
            snapshot_id=snapshot_id,
            source_object_key=object_key,
            sns_client=sns_client,
            sns_enabled=sns_enabled,
            sns_topic_arn=sns_topic_arn,
        )

    # Stage 1: Read raw snapshot from S3
    try:
        raw_snapshot = read_json_object(s3_client, bucket_name, object_key)
    except SourceObjectNotFoundError as exc:
        logger.warning("Source object not found for %s.", snapshot_id)
        return _fail_record(
            error_code=exc.error_code,
            message=str(exc),
            failure_stage="S3 Read",
            snapshot_id=snapshot_id,
            source_object_key=object_key,
            sns_client=sns_client,
            sns_enabled=sns_enabled,
            sns_topic_arn=sns_topic_arn,
        )
    except MalformedSnapshotJsonError as exc:
        logger.error("Malformed JSON for %s (%s).", snapshot_id, exc.error_code)
        return _fail_record(
            error_code=exc.error_code,
            message=str(exc),
            failure_stage="JSON Parsing",
            snapshot_id=snapshot_id,
            source_object_key=object_key,
            sns_client=sns_client,
            sns_enabled=sns_enabled,
            sns_topic_arn=sns_topic_arn,
        )
    except SnapshotStorageError as exc:
        logger.error("S3 read failed for %s (%s).", snapshot_id, exc.error_code)
        return _fail_record(
            error_code=exc.error_code,
            message=str(exc),
            failure_stage="S3 Read",
            snapshot_id=snapshot_id,
            source_object_key=object_key,
            sns_client=sns_client,
            sns_enabled=sns_enabled,
            sns_topic_arn=sns_topic_arn,
        )

    # Stage 2: Validate snapshot schema v1.0
    try:
        validation_summary = validate_raw_snapshot(raw_snapshot, expected_snapshot_id=snapshot_id)
    except SnapshotValidationError as exc:
        logger.error("Snapshot validation failed for %s (%s).", snapshot_id, exc.error_code)
        return _fail_record(
            error_code=exc.error_code,
            message=str(exc),
            failure_stage="Snapshot Validation",
            snapshot_id=snapshot_id,
            source_object_key=object_key,
            sns_client=sns_client,
            sns_enabled=sns_enabled,
            sns_topic_arn=sns_topic_arn,
        )

    # Stage 3: Compute analytics
    try:
        processed_payload = process_raw_snapshot(
            raw_snapshot,
            source_object_key=object_key,
            validation_summary=validation_summary,
        )
    except Exception:
        logger.exception("Analytics processing failed for %s.", snapshot_id)
        return _fail_record(
            error_code="analytics_processing_failed",
            message="Failed to process snapshot analytics.",
            failure_stage="Analytics Processing",
            snapshot_id=snapshot_id,
            source_object_key=object_key,
            sns_client=sns_client,
            sns_enabled=sns_enabled,
            sns_topic_arn=sns_topic_arn,
        )

    # Stage 4: Write processed output to S3
    try:
        write_processed_json(s3_client, bucket_name, processed_key, processed_payload)
    except SnapshotStorageError as exc:
        logger.error("S3 write failed for %s (%s).", snapshot_id, exc.error_code)
        return _fail_record(
            error_code=exc.error_code,
            message=str(exc),
            failure_stage="S3 Write",
            snapshot_id=snapshot_id,
            source_object_key=object_key,
            sns_client=sns_client,
            sns_enabled=sns_enabled,
            sns_topic_arn=sns_topic_arn,
        )

    # Stage 5: Publish SNS success notification (must NEVER fail processing if SNS fails)
    notification = notify_processing_success(
        snapshot_id=snapshot_id,
        processed_at=processed_payload["processed_at"],
        data_source=processed_payload["data_source"],
        processed_object_key=processed_key,
        schema_version=processed_payload["schema_version"],
        sns_client=sns_client,
        sns_enabled=sns_enabled,
        topic_arn=sns_topic_arn,
    )

    logger.info("Processed snapshot %s -> %s.", snapshot_id, processed_key)
    return {
        "status": "completed",
        "snapshot_id": snapshot_id,
        "source_object_key": object_key,
        "processed_object_key": processed_key,
        "data_source": processed_payload["data_source"],
        "is_demonstration_data": processed_payload["is_demonstration_data"],
        "notification": notification,
    }


def lambda_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    s3_client: Any = None,
    configured_bucket: Optional[str] = None,
    sns_client: Any = None,
    sns_enabled: Optional[bool] = None,
    sns_topic_arn: Optional[str] = None,
) -> dict[str, Any]:
    """AWS Lambda entry point handling S3 ObjectCreated events for raw snapshots."""
    records = event.get("Records") if isinstance(event, dict) else None
    if not isinstance(records, list):
        return {
            "processed_count": 0,
            "skipped_count": 0,
            "failed_count": 1,
            "results": [
                _fail_record(
                    error_code="invalid_event",
                    message="Event payload must contain a Records list.",
                    failure_stage="Event Validation",
                    sns_client=sns_client,
                    sns_enabled=sns_enabled,
                    sns_topic_arn=sns_topic_arn,
                )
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
                _fail_record(
                    error_code="invalid_event_record",
                    message="Event record must be an object.",
                    failure_stage="Event Validation",
                    sns_client=sns_client,
                    sns_enabled=sns_enabled,
                    sns_topic_arn=sns_topic_arn,
                )
            )
            continue

        outcome = _process_single_record(
            record,
            s3_client=client,
            configured_bucket=eff_bucket,
            sns_client=sns_client,
            sns_enabled=sns_enabled,
            sns_topic_arn=sns_topic_arn,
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

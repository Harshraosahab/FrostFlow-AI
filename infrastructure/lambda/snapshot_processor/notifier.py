"""Amazon SNS email notification publisher for the FrostFlow AI Lambda processor.

Uses Python standard library plus lazy boto3 (pre-installed in AWS Lambda Python 3.13).
Never hardcodes credentials, topic ARNs, or recipient email addresses, and never
includes raw snapshot payloads, PII, or full stack traces in notifications.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timezone
from typing import Any, Optional

logger = logging.getLogger(__name__)

APP_NAME = "FrostFlow AI"
SUCCESS_SUBJECT = f"{APP_NAME} | Snapshot Processing Completed"
FAILURE_SUBJECT = f"{APP_NAME} | Snapshot Processing Failed"

_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSE_VALUES = frozenset({"0", "false", "no", "off"})
_SNS_TOPIC_ARN_PATTERN = re.compile(
    r"^arn:aws[a-z0-9-]*:sns:[a-z0-9-]+:\d{12}:[a-zA-Z0-9._-]+$"
)

_DATA_SOURCE_LABELS = {
    "live_database": "Live Database",
    "demonstration_dataset": "Demonstration Dataset",
}

_STAGE_GUIDANCE = {
    "Event Validation": "Verify the S3 event notification filter uses prefix snapshots/raw/ and suffix .json.",
    "Idempotency Check": "Inspect the existing object under snapshots/processed/ and CloudWatch Logs.",
    "S3 Read": "Inspect the Lambda execution logs and verify s3:GetObject permission on snapshots/raw/*.",
    "JSON Parsing": "Verify the raw snapshot uploaded to S3 is valid UTF-8 JSON.",
    "Snapshot Validation": "Verify the raw snapshot conforms to FrostFlow snapshot schema version 1.0.",
    "Analytics Processing": "Inspect the Lambda execution logs for details on the aggregation error.",
    "S3 Write": "Inspect the Lambda execution logs and verify s3:PutObject permission on snapshots/processed/*.",
}


def parse_bool_env(name: str, default: bool = False) -> bool:
    """Safely parse a boolean environment variable without raising."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False
    return default


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_error_code(exc: Exception) -> Optional[str]:
    response = getattr(exc, "response", None)
    if not isinstance(response, dict):
        return None
    error = response.get("Error")
    if not isinstance(error, dict):
        return None
    code = error.get("Code")
    return code if isinstance(code, str) else None


def get_sns_client(region: Optional[str] = None) -> Any:
    """Lazily initialize a boto3 SNS client using the Lambda execution role."""
    import boto3  # type: ignore[import-untyped]

    eff_region = region or os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "ap-south-1"
    return boto3.client("sns", region_name=eff_region)


def format_success_message(
    *,
    snapshot_id: str,
    processed_at: str,
    data_source: str,
    processed_object_key: str,
    schema_version: str,
) -> str:
    """Format a concise, PII-free snapshot processing completion notification."""
    source_label = _DATA_SOURCE_LABELS.get(data_source, "Unknown")
    return (
        "A snapshot has been successfully processed.\n\n"
        f"Application: {APP_NAME}\n"
        "Event Type: Snapshot Processing Completed\n"
        f"Snapshot ID: {snapshot_id}\n"
        "Status: Completed\n"
        f"Data Source: {source_label}\n"
        f"Schema Version: {schema_version}\n"
        f"Processed At (UTC): {processed_at}\n"
        f"Processed Object: {processed_object_key}\n\n"
        f"This is an automated notification from {APP_NAME}."
    )


def format_failure_message(
    *,
    snapshot_id: Optional[str],
    failure_stage: str,
    error_code: str,
    occurred_at: str,
) -> str:
    """Format a sanitized, credential-free snapshot processing failure notification."""
    safe_snapshot_id = snapshot_id if snapshot_id else "Unavailable"
    safe_stage = failure_stage or "Processing"
    safe_error_code = error_code or "processing_failed"
    guidance = _STAGE_GUIDANCE.get(
        safe_stage,
        "Please inspect the Lambda execution logs and verify the relevant AWS permissions.",
    )
    return (
        "Snapshot processing failed.\n\n"
        f"Application: {APP_NAME}\n"
        "Event Type: Snapshot Processing Failed\n"
        f"Snapshot ID: {safe_snapshot_id}\n"
        "Status: Failed\n"
        f"Failure Stage: {safe_stage}\n"
        f"Error Classification: {safe_error_code}\n"
        f"Timestamp (UTC): {occurred_at}\n\n"
        f"{guidance}\n\n"
        f"This is an automated notification from {APP_NAME}."
    )


def _publish_safely(
    *,
    subject: str,
    message: str,
    sns_client: Any = None,
    sns_enabled: Optional[bool] = None,
    topic_arn: Optional[str] = None,
) -> dict[str, Any]:
    """Publish to SNS safely without ever raising or leaking sensitive values."""
    enabled = (
        sns_enabled
        if sns_enabled is not None
        else parse_bool_env("AWS_SNS_ENABLED", default=False)
    )
    if not enabled:
        return {
            "status": "disabled",
            "published": False,
        }

    eff_topic_arn = (
        topic_arn.strip()
        if isinstance(topic_arn, str)
        else (os.environ.get("AWS_SNS_TOPIC_ARN") or "").strip()
    )
    if not eff_topic_arn:
        logger.warning("SNS notifications are enabled but AWS_SNS_TOPIC_ARN is not configured.")
        return {
            "status": "not_configured",
            "published": False,
            "error_code": "sns_topic_missing",
        }

    if not _SNS_TOPIC_ARN_PATTERN.match(eff_topic_arn):
        logger.warning("SNS notifications are enabled but AWS_SNS_TOPIC_ARN format is invalid.")
        return {
            "status": "not_configured",
            "published": False,
            "error_code": "sns_topic_invalid",
        }

    try:
        client = sns_client if sns_client is not None else get_sns_client()
        response = client.publish(
            TopicArn=eff_topic_arn,
            Subject=subject[:100],
            Message=message,
        )
    except Exception as exc:
        aws_code = _extract_error_code(exc)
        safe_code = (
            "sns_permission_denied"
            if aws_code in {"AuthorizationError", "AuthorizationErrorException", "AccessDenied"}
            else "sns_publish_failed"
        )
        # Never log raw exception messages, ARNs, or credentials.
        logger.warning("Failed to publish SNS notification (%s).", safe_code)
        return {
            "status": "failed",
            "published": False,
            "error_code": safe_code,
        }

    message_id = (
        response.get("MessageId")
        if isinstance(response, dict) and isinstance(response.get("MessageId"), str)
        else None
    )
    return {
        "status": "published",
        "published": True,
        "message_id": message_id,
    }


def notify_processing_success(
    *,
    snapshot_id: str,
    processed_at: str,
    data_source: str,
    processed_object_key: str,
    schema_version: str,
    sns_client: Any = None,
    sns_enabled: Optional[bool] = None,
    topic_arn: Optional[str] = None,
) -> dict[str, Any]:
    """Publish a success notification after processed S3 output is stored."""
    message = format_success_message(
        snapshot_id=snapshot_id,
        processed_at=processed_at,
        data_source=data_source,
        processed_object_key=processed_object_key,
        schema_version=schema_version,
    )
    return _publish_safely(
        subject=SUCCESS_SUBJECT,
        message=message,
        sns_client=sns_client,
        sns_enabled=sns_enabled,
        topic_arn=topic_arn,
    )


def notify_processing_failure(
    *,
    snapshot_id: Optional[str],
    failure_stage: str,
    error_code: str,
    occurred_at: Optional[str] = None,
    sns_client: Any = None,
    sns_enabled: Optional[bool] = None,
    topic_arn: Optional[str] = None,
) -> dict[str, Any]:
    """Publish a safe failure notification without masking the original error."""
    message = format_failure_message(
        snapshot_id=snapshot_id,
        failure_stage=failure_stage,
        error_code=error_code,
        occurred_at=occurred_at or _utc_now_iso(),
    )
    return _publish_safely(
        subject=FAILURE_SUBJECT,
        message=message,
        sns_client=sns_client,
        sns_enabled=sns_enabled,
        topic_arn=topic_arn,
    )

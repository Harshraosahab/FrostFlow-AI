"""S3 storage adapter for the FrostFlow AI Lambda snapshot processor."""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Optional

logger = logging.getLogger(__name__)

MAX_OBJECT_BYTES = 10 * 1024 * 1024  # 10 MiB


class SnapshotStorageError(RuntimeError):
    """Base error for S3 storage operations inside the Lambda processor."""

    def __init__(self, message: str, error_code: str = "storage_error") -> None:
        self.error_code = error_code
        super().__init__(message)


class SourceObjectNotFoundError(SnapshotStorageError):
    """Raised when the raw snapshot referenced by an S3 event does not exist."""

    def __init__(self, key: str) -> None:
        super().__init__(f"Raw snapshot object not found: {key}", error_code="source_object_not_found")


class MalformedSnapshotJsonError(SnapshotStorageError):
    """Raised when a stored S3 object cannot be decoded as a JSON object."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="malformed_json")


def _extract_error_code(exc: Exception) -> Optional[str]:
    response = getattr(exc, "response", None)
    if not isinstance(response, dict):
        return None
    error = response.get("Error")
    if not isinstance(error, dict):
        return None
    code = error.get("Code")
    return code if isinstance(code, str) else None


def get_s3_client(region: Optional[str] = None) -> Any:
    """Lazily create a boto3 S3 client using the Lambda execution role."""
    import boto3  # type: ignore[import-untyped]

    eff_region = region or os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
    if eff_region:
        return boto3.client("s3", region_name=eff_region)
    return boto3.client("s3")


def read_json_object(s3_client: Any, bucket: str, key: str) -> dict[str, Any]:
    """Read and parse a JSON object from S3."""
    try:
        response = s3_client.get_object(Bucket=bucket, Key=key)
    except Exception as exc:
        code = _extract_error_code(exc)
        if code in {"NoSuchKey", "NotFound", "404"}:
            raise SourceObjectNotFoundError(key) from exc
        raise SnapshotStorageError(
            "Failed to read snapshot object from S3.",
            error_code="s3_read_failed",
        ) from exc

    body = response.get("Body") if isinstance(response, dict) else None
    if body is None or not hasattr(body, "read"):
        raise SnapshotStorageError("S3 response body is unreadable.", error_code="s3_read_failed")

    try:
        raw_bytes = body.read(MAX_OBJECT_BYTES + 1)
    except Exception as exc:
        raise SnapshotStorageError(
            "Failed to read snapshot body stream from S3.",
            error_code="s3_read_failed",
        ) from exc
    finally:
        if hasattr(body, "close"):
            try:
                body.close()
            except Exception:
                pass

    if len(raw_bytes) > MAX_OBJECT_BYTES:
        raise SnapshotStorageError("Snapshot exceeds maximum supported size.", error_code="snapshot_too_large")

    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MalformedSnapshotJsonError("Snapshot object is not valid UTF-8 JSON.") from exc

    if not isinstance(parsed, dict):
        raise MalformedSnapshotJsonError("Snapshot JSON payload must be an object.")
    return parsed


def try_read_existing_processed(
    s3_client: Any,
    bucket: str,
    processed_key: str,
) -> Optional[dict[str, Any]]:
    """Attempt to read an existing processed object for strict idempotency checks.

    Returns:
        - Parsed dict if the object exists and is readable.
        - None if the object does not exist, OR if the execution role intentionally
          omits s3:GetObject on snapshots/processed/* (idempotent PutObject still writes
          the canonical key without creating duplicates).
    """
    try:
        return read_json_object(s3_client, bucket, processed_key)
    except SourceObjectNotFoundError:
        return None
    except SnapshotStorageError as exc:
        if exc.error_code == "s3_read_failed":
            cause_code = _extract_error_code(exc.__cause__) if exc.__cause__ else None
            if cause_code in {"AccessDenied", "AccessDeniedException"}:
                logger.info(
                    "Existing processed check skipped (no s3:GetObject permission on processed prefix); "
                    "proceeding with deterministic idempotent write."
                )
                return None
        raise


def write_processed_json(
    s3_client: Any,
    bucket: str,
    processed_key: str,
    result_payload: dict[str, Any],
) -> None:
    """Write the processed analytics JSON to snapshots/processed/<snapshot-id>.json."""
    if not processed_key.startswith("snapshots/processed/") or not processed_key.endswith(".json"):
        raise SnapshotStorageError(
            "Refusing to write outside snapshots/processed/*.json.",
            error_code="invalid_output_key",
        )

    body_bytes = json.dumps(result_payload, separators=(",", ":"), sort_keys=False).encode("utf-8")
    try:
        # Uses bucket default server-side encryption; never sets public ACLs.
        s3_client.put_object(
            Bucket=bucket,
            Key=processed_key,
            Body=body_bytes,
            ContentType="application/json",
            Metadata={
                "snapshot-id": str(result_payload.get("snapshot_id", "")),
                "schema-version": str(result_payload.get("schema_version", "")),
                "processing-status": str(result_payload.get("processing_status", "")),
                "data-source": str(result_payload.get("data_source", "")),
            },
        )
    except Exception as exc:
        raise SnapshotStorageError(
            "Failed to write processed snapshot result to S3.",
            error_code="s3_write_failed",
        ) from exc

"""Amazon S3 service for anonymized FrostFlow AI analytics snapshots."""

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import uuid4

from app.integrations.aws.aws_session import AWSSessionManager
from app.integrations.aws.exceptions import (
    AWSConfigurationError,
    AWSInvalidSnapshotIdError,
    AWSOperationError,
    AWSS3ObjectNotFoundError,
    translate_aws_error,
)

logger = logging.getLogger(__name__)

SNAPSHOT_RAW_PREFIX = "snapshots/raw/"
SNAPSHOT_PROCESSED_PREFIX = "snapshots/processed/"
SNAPSHOT_SCHEMA_VERSION = "1.0"
DEFAULT_SNAPSHOT_LIST_LIMIT = 20
MAX_SNAPSHOT_LIST_LIMIT = 100
MAX_SNAPSHOT_BYTES = 10 * 1024 * 1024  # 10 MiB safety limit

_SNAPSHOT_ID_PATTERN = re.compile(r"^snap-(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z-[0-9a-f]{12}$")
_RAW_SNAPSHOT_KEY_PATTERN = re.compile(
    r"^snapshots/raw/(\d{4})/(\d{2})/(\d{2})/(snap-\d{8}T\d{6}Z-[0-9a-f]{12})\.json$"
)
_PROCESSED_SNAPSHOT_KEY_PATTERN = re.compile(
    r"^snapshots/processed/(snap-\d{8}T\d{6}Z-[0-9a-f]{12})\.json$"
)


def _ensure_utc(dt: datetime) -> datetime:
    """Normalize a datetime to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def generate_snapshot_id(created_at: Optional[datetime] = None) -> str:
    """Generate a unique, sortable, UTC-based snapshot identifier."""
    ts = _ensure_utc(created_at or datetime.now(timezone.utc))
    return f"snap-{ts.strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:12]}"


def validate_snapshot_id(snapshot_id: str) -> str:
    """Validate snapshot_id format and reject path traversal or arbitrary keys."""
    if not isinstance(snapshot_id, str):
        raise AWSInvalidSnapshotIdError()
    candidate = snapshot_id.strip()
    if not _SNAPSHOT_ID_PATTERN.match(candidate):
        raise AWSInvalidSnapshotIdError(
            detail="Snapshot ID must match the expected format (snap-YYYYMMDDTHHMMSSZ-<hex>)."
        )
    return candidate


def parse_snapshot_utc_parts(snapshot_id: str) -> tuple[str, str, str, datetime]:
    """Extract (YYYY, MM, DD, utc_datetime) from a validated snapshot_id."""
    validated = validate_snapshot_id(snapshot_id)
    match = _SNAPSHOT_ID_PATTERN.match(validated)
    assert match is not None
    year, month, day, hour, minute, second = match.groups()
    try:
        dt = datetime(
            int(year), int(month), int(day), int(hour), int(minute), int(second), tzinfo=timezone.utc
        )
    except ValueError as exc:
        raise AWSInvalidSnapshotIdError(
            detail="Snapshot ID contains an invalid UTC timestamp."
        ) from exc
    return year, month, day, dt


def build_snapshot_object_key(snapshot_id: str, created_at: Optional[datetime] = None) -> str:
    """Build a canonical UTC S3 object key: snapshots/raw/YYYY/MM/DD/<snapshot-id>.json."""
    validated = validate_snapshot_id(snapshot_id)
    if created_at is not None:
        ts = _ensure_utc(created_at)
        year, month, day = ts.strftime("%Y"), ts.strftime("%m"), ts.strftime("%d")
    else:
        year, month, day, _ = parse_snapshot_utc_parts(validated)
    return f"{SNAPSHOT_RAW_PREFIX}{year}/{month}/{day}/{validated}.json"


def is_valid_raw_snapshot_key(object_key: str) -> bool:
    """Return True strictly for canonical raw analytics snapshot object keys."""
    if not isinstance(object_key, str) or ".." in object_key or "\\" in object_key:
        return False
    return _RAW_SNAPSHOT_KEY_PATTERN.match(object_key) is not None


def build_processed_snapshot_key(snapshot_id: str) -> str:
    """Build the canonical processed result key: snapshots/processed/<snapshot-id>.json."""
    validated = validate_snapshot_id(snapshot_id)
    return f"{SNAPSHOT_PROCESSED_PREFIX}{validated}.json"


def is_valid_processed_snapshot_key(object_key: str) -> bool:
    """Return True strictly for canonical processed snapshot result object keys."""
    if not isinstance(object_key, str) or ".." in object_key or "\\" in object_key:
        return False
    return _PROCESSED_SNAPSHOT_KEY_PATTERN.match(object_key) is not None


@dataclass(frozen=True)
class S3UploadResult:
    """Metadata returned after a confirmed S3 snapshot upload."""

    snapshot_id: str
    object_key: str
    uploaded_at: datetime
    content_type: str
    size_bytes: int
    etag: Optional[str]
    server_side_encryption: str


@dataclass(frozen=True)
class S3SnapshotObjectSummary:
    """Listing metadata for a single snapshot stored in S3 (no object download)."""

    snapshot_id: str
    object_key: str
    created_at: Optional[datetime]
    last_modified: Optional[datetime]
    size_bytes: int
    etag: Optional[str]


@dataclass(frozen=True)
class S3SnapshotListResult:
    """Paginated listing of S3 raw analytics snapshot metadata."""

    items: list[S3SnapshotObjectSummary]
    next_token: Optional[str]
    truncated: bool


class S3Service:
    """Typed Amazon S3 operations built on the shared lazy AWSSessionManager.

    Security invariants:
    - Never creates public objects or public URLs.
    - Relies on the bucket's configured default server-side encryption.
    - Never accepts arbitrary bucket names or unvalidated paths from API callers.
    - Never exposes raw botocore errors or bucket names in exception messages.
    """

    def __init__(self, session_manager: AWSSessionManager) -> None:
        self._session_manager = session_manager

    @property
    def session_manager(self) -> AWSSessionManager:
        return self._session_manager

    def ensure_configured(self) -> None:
        """Verify AWS integration is enabled and AWS_S3_BUCKET is configured."""
        self._require_bucket()

    def _require_bucket(self) -> str:
        config = self._session_manager.config
        config.validate(require_enabled=True)
        if not config.s3_bucket:
            raise AWSConfigurationError(
                detail="AWS_S3_BUCKET must be configured before using S3 snapshot storage.",
                error_code="aws_s3_bucket_missing",
            )
        return config.s3_bucket

    def _get_client(self) -> Any:
        self._require_bucket()
        return self._session_manager.get_client("s3")

    def upload_json_snapshot(
        self,
        *,
        snapshot_id: str,
        payload_json: str,
        created_at: datetime,
        schema_version: str = SNAPSHOT_SCHEMA_VERSION,
        data_source: str = "live_database",
    ) -> S3UploadResult:
        """Upload a validated JSON snapshot under snapshots/raw/YYYY/MM/DD/<id>.json."""
        bucket = self._require_bucket()
        ts_utc = _ensure_utc(created_at)
        object_key = build_snapshot_object_key(snapshot_id, ts_utc)
        body_bytes = payload_json.encode("utf-8")

        if len(body_bytes) > MAX_SNAPSHOT_BYTES:
            raise AWSOperationError(
                detail="Generated snapshot exceeds the maximum allowed upload size.",
                error_code="aws_snapshot_too_large",
            )

        client = self._session_manager.get_client("s3")
        metadata = {
            "snapshot-id": snapshot_id,
            "schema-version": schema_version,
            "data-source": data_source,
            "created-at": ts_utc.isoformat(),
        }

        try:
            # Uses the bucket's configured default server-side encryption (no ACLs / no public access).
            response = client.put_object(
                Bucket=bucket,
                Key=object_key,
                Body=body_bytes,
                ContentType="application/json",
                Metadata=metadata,
            )
        except Exception as exc:
            logger.warning("S3 snapshot upload failed (%s).", exc.__class__.__name__)
            raise translate_aws_error(exc, operation="S3 snapshot upload") from exc

        etag_raw = response.get("ETag") if isinstance(response, dict) else None
        etag = etag_raw.strip('"') if isinstance(etag_raw, str) else None
        sse = (
            response.get("ServerSideEncryption")
            if isinstance(response, dict) and isinstance(response.get("ServerSideEncryption"), str)
            else "bucket_default"
        )

        return S3UploadResult(
            snapshot_id=snapshot_id,
            object_key=object_key,
            uploaded_at=datetime.now(timezone.utc),
            content_type="application/json",
            size_bytes=len(body_bytes),
            etag=etag,
            server_side_encryption=sse,
        )

    def _head_object_exists(self, bucket: str, object_key: str) -> bool:
        client = self._session_manager.get_client("s3")
        try:
            client.head_object(Bucket=bucket, Key=object_key)
            return True
        except Exception as exc:
            mapped = translate_aws_error(exc, operation="S3 snapshot existence check")
            if isinstance(mapped, AWSS3ObjectNotFoundError):
                return False
            raise mapped from exc

    def object_exists(self, object_key: str) -> bool:
        """Check whether a canonical raw snapshot object exists in the configured bucket."""
        bucket = self._require_bucket()
        if not is_valid_raw_snapshot_key(object_key):
            raise AWSInvalidSnapshotIdError(detail="Object key is outside the allowed snapshot prefix.")
        return self._head_object_exists(bucket, object_key)

    def raw_snapshot_exists(self, snapshot_id: str) -> bool:
        """Check whether the canonical raw snapshot exists for snapshot_id."""
        bucket = self._require_bucket()
        object_key = build_snapshot_object_key(snapshot_id)
        return self._head_object_exists(bucket, object_key)

    def processed_snapshot_exists(self, snapshot_id: str) -> bool:
        """Check whether a processed analytics result exists for snapshot_id."""
        bucket = self._require_bucket()
        object_key = build_processed_snapshot_key(snapshot_id)
        return self._head_object_exists(bucket, object_key)

    def _read_json_object(self, bucket: str, object_key: str, operation: str) -> dict[str, Any]:
        client = self._session_manager.get_client("s3")
        try:
            response = client.get_object(Bucket=bucket, Key=object_key)
        except Exception as exc:
            raise translate_aws_error(exc, operation=operation) from exc

        body = response.get("Body") if isinstance(response, dict) else None
        if body is None or not hasattr(body, "read"):
            raise AWSOperationError(detail="S3 returned an unreadable snapshot payload.")

        try:
            raw_bytes = body.read(MAX_SNAPSHOT_BYTES + 1)
        except Exception as exc:
            raise translate_aws_error(exc, operation=f"{operation} body read") from exc
        finally:
            if hasattr(body, "close"):
                try:
                    body.close()
                except Exception:
                    pass

        if len(raw_bytes) > MAX_SNAPSHOT_BYTES:
            raise AWSOperationError(
                detail="Retrieved snapshot exceeds the maximum supported size.",
                error_code="aws_snapshot_too_large",
            )

        try:
            parsed = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AWSOperationError(
                detail="Stored snapshot could not be parsed as valid JSON.",
                error_code="aws_snapshot_invalid_json",
            ) from exc

        if not isinstance(parsed, dict):
            raise AWSOperationError(
                detail="Stored snapshot payload must be a JSON object.",
                error_code="aws_snapshot_invalid_json",
            )
        return parsed

    def get_json_snapshot(self, object_key: str) -> dict[str, Any]:
        """Retrieve and parse a canonical raw JSON snapshot object from S3."""
        bucket = self._require_bucket()
        if not is_valid_raw_snapshot_key(object_key):
            raise AWSInvalidSnapshotIdError(detail="Object key is outside the allowed snapshot prefix.")
        return self._read_json_object(bucket, object_key, operation="S3 snapshot retrieval")

    def get_snapshot_by_id(self, snapshot_id: str) -> dict[str, Any]:
        """Validate snapshot_id and retrieve it from its expected UTC raw snapshot key."""
        object_key = build_snapshot_object_key(snapshot_id)
        return self.get_json_snapshot(object_key)

    def get_processed_json_snapshot(self, object_key: str) -> dict[str, Any]:
        """Retrieve and parse a canonical processed snapshot result JSON object from S3."""
        bucket = self._require_bucket()
        if not is_valid_processed_snapshot_key(object_key):
            raise AWSInvalidSnapshotIdError(
                detail="Object key is outside the allowed processed snapshot prefix."
            )
        return self._read_json_object(
            bucket, object_key, operation="S3 processed snapshot retrieval"
        )

    def get_processed_snapshot_by_id(self, snapshot_id: str) -> dict[str, Any]:
        """Validate snapshot_id and retrieve snapshots/processed/<snapshot-id>.json."""
        object_key = build_processed_snapshot_key(snapshot_id)
        return self.get_processed_json_snapshot(object_key)

    def list_recent_snapshots(
        self,
        *,
        limit: int = DEFAULT_SNAPSHOT_LIST_LIMIT,
        continuation_token: Optional[str] = None,
    ) -> S3SnapshotListResult:
        """List recent raw snapshot metadata using S3 pagination without downloading objects."""
        bucket = self._require_bucket()
        bounded_limit = max(1, min(limit, MAX_SNAPSHOT_LIST_LIMIT))
        client = self._session_manager.get_client("s3")

        list_kwargs: dict[str, Any] = {
            "Bucket": bucket,
            "Prefix": SNAPSHOT_RAW_PREFIX,
            "MaxKeys": bounded_limit,
        }
        if continuation_token:
            list_kwargs["ContinuationToken"] = continuation_token

        try:
            response = client.list_objects_v2(**list_kwargs)
        except Exception as exc:
            raise translate_aws_error(exc, operation="S3 snapshot listing") from exc

        contents = response.get("Contents", []) if isinstance(response, dict) else []
        summaries: list[S3SnapshotObjectSummary] = []

        for obj in contents:
            if not isinstance(obj, dict):
                continue
            key = obj.get("Key")
            if not isinstance(key, str) or not is_valid_raw_snapshot_key(key):
                continue
            match = _RAW_SNAPSHOT_KEY_PATTERN.match(key)
            if not match:
                continue
            snap_id = match.group(4)
            try:
                _, _, _, created_dt = parse_snapshot_utc_parts(snap_id)
            except AWSInvalidSnapshotIdError:
                created_dt = None

            raw_last_mod = obj.get("LastModified")
            last_mod = _ensure_utc(raw_last_mod) if isinstance(raw_last_mod, datetime) else None
            etag_raw = obj.get("ETag")
            etag = etag_raw.strip('"') if isinstance(etag_raw, str) else None

            summaries.append(
                S3SnapshotObjectSummary(
                    snapshot_id=snap_id,
                    object_key=key,
                    created_at=created_dt,
                    last_modified=last_mod,
                    size_bytes=max(0, int(obj.get("Size") or 0)),
                    etag=etag,
                )
            )

        summaries.sort(
            key=lambda item: (
                item.last_modified or item.created_at or datetime.min.replace(tzinfo=timezone.utc),
                item.snapshot_id,
            ),
            reverse=True,
        )

        is_truncated = bool(response.get("IsTruncated", False)) if isinstance(response, dict) else False
        next_token = (
            response.get("NextContinuationToken")
            if is_truncated and isinstance(response, dict) and isinstance(response.get("NextContinuationToken"), str)
            else None
        )

        return S3SnapshotListResult(
            items=summaries,
            next_token=next_token,
            truncated=is_truncated,
        )

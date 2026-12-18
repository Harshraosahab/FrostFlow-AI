"""Cloud integration status and S3 analytics snapshot API endpoints."""

from typing import Optional

from fastapi import APIRouter, Body, Depends, Query, status

from app.core.config import Settings, get_settings
from app.core.database import DatabaseManager, get_db_manager
from app.core.exceptions import AppException
from app.integrations.aws import (
    DEFAULT_SNAPSHOT_LIST_LIMIT,
    MAX_SNAPSHOT_LIST_LIMIT,
    AWSSessionManager,
    S3Service,
    get_aws_config,
    get_aws_health_status,
    get_sns_notification_status,
)
from app.schemas.cloud import (
    AnalyticsSnapshot,
    CloudNotificationStatusResponse,
    CloudSnapshotCreateRequest,
    CloudSnapshotListResponse,
    CloudSnapshotUploadResponse,
    CloudStatusResponse,
    ProcessedSnapshotResult,
    SnapshotProcessingStatusResponse,
)
from app.schemas.error import ErrorResponse
from app.services import cloud_snapshot_service

router = APIRouter(prefix="/cloud", tags=["cloud"])


def get_aws_session_manager() -> Optional[AWSSessionManager]:
    """Dependency hook allowing tests to inject a mock AWSSessionManager.

    Returns None by default so no boto3 session or client is created eagerly
    (especially when AWS_INTEGRATION_ENABLED=false).
    """
    return None


def get_s3_service(
    settings: Settings = Depends(get_settings),
    session_manager: Optional[AWSSessionManager] = Depends(get_aws_session_manager),
) -> S3Service:
    """Build a lazy S3Service reusing the shared AWSSessionManager."""
    manager = (
        session_manager
        if session_manager is not None
        else AWSSessionManager(get_aws_config(settings))
    )
    return S3Service(manager)


@router.get(
    "/status",
    response_model=CloudStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="AWS integration readiness and configuration status",
    description=(
        "Return non-sensitive AWS integration status, configuration completeness, "
        "credential availability, and per-service configuration state. Does not "
        "expose credentials or perform expensive cloud operations."
    ),
)
async def read_cloud_status(
    settings: Settings = Depends(get_settings),
    session_manager: Optional[AWSSessionManager] = Depends(get_aws_session_manager),
) -> CloudStatusResponse:
    """Report current AWS integration readiness without exposing secrets."""
    aws_config = get_aws_config(settings)
    return get_aws_health_status(
        aws_config,
        session_manager=session_manager,
        verify_connectivity=False,
    )


@router.get(
    "/notifications/status",
    response_model=CloudNotificationStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Amazon SNS email notification configuration status",
    description=(
        "Report whether SNS notifications are enabled, whether a valid topic ARN "
        "is configured, and current notification capability without exposing the "
        "topic ARN, credentials, or account identifiers."
    ),
)
async def read_notification_status(
    settings: Settings = Depends(get_settings),
) -> CloudNotificationStatusResponse:
    """Report non-sensitive SNS email notification configuration status."""
    return get_sns_notification_status(get_aws_config(settings))


@router.post(
    "/snapshots",
    response_model=CloudSnapshotUploadResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"model": ErrorResponse},
        status.HTTP_502_BAD_GATEWAY: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Generate and upload an anonymized analytics snapshot to S3",
    description=(
        "Build a validated, PII-free analytics snapshot from existing demand, forecast, "
        "and geographic aggregations and upload it privately to Amazon S3 under "
        "snapshots/raw/YYYY/MM/DD/<snapshot-id>.json."
    ),
)
async def create_cloud_snapshot(
    payload: CloudSnapshotCreateRequest = Body(default_factory=CloudSnapshotCreateRequest),
    settings: Settings = Depends(get_settings),
    s3_service: S3Service = Depends(get_s3_service),
    db_manager: DatabaseManager = Depends(get_db_manager),
) -> CloudSnapshotUploadResponse:
    """Generate, validate, and upload an anonymized analytics snapshot."""
    # Check AWS/S3 configuration before touching MongoDB so disabled mode responds clearly.
    s3_service.ensure_configured()

    db = db_manager.database
    if db is None:
        raise AppException(
            detail="Database service is currently unavailable.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="database_unavailable",
        )

    return await cloud_snapshot_service.create_and_upload_snapshot(
        db=db,
        settings=settings,
        s3_service=s3_service,
        source=payload.source,
        history_days=payload.history_days,
    )


@router.get(
    "/snapshots",
    response_model=CloudSnapshotListResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"model": ErrorResponse},
        status.HTTP_502_BAD_GATEWAY: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="List recent anonymized analytics snapshots in S3",
    description=(
        "Return paginated metadata for snapshots stored under snapshots/raw/ "
        "without downloading individual snapshot objects."
    ),
)
async def list_cloud_snapshots(
    limit: int = Query(default=DEFAULT_SNAPSHOT_LIST_LIMIT, ge=1, le=MAX_SNAPSHOT_LIST_LIMIT),
    continuation_token: Optional[str] = Query(default=None, max_length=2048),
    s3_service: S3Service = Depends(get_s3_service),
) -> CloudSnapshotListResponse:
    """List recent cloud snapshot metadata from Amazon S3."""
    return cloud_snapshot_service.list_cloud_snapshots(
        s3_service=s3_service,
        limit=limit,
        continuation_token=continuation_token,
    )


@router.get(
    "/snapshots/{snapshot_id}",
    response_model=AnalyticsSnapshot,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"model": ErrorResponse},
        status.HTTP_502_BAD_GATEWAY: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Retrieve an anonymized analytics snapshot from S3",
    description=(
        "Validate the snapshot ID and retrieve the corresponding JSON object from "
        "its canonical snapshots/raw/YYYY/MM/DD/<snapshot-id>.json path."
    ),
)
async def get_cloud_snapshot(
    snapshot_id: str,
    s3_service: S3Service = Depends(get_s3_service),
) -> AnalyticsSnapshot:
    """Retrieve and validate a single anonymized analytics snapshot by ID."""
    return cloud_snapshot_service.retrieve_cloud_snapshot(
        s3_service=s3_service,
        snapshot_id=snapshot_id,
    )


@router.get(
    "/snapshots/{snapshot_id}/processed",
    response_model=ProcessedSnapshotResult,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"model": ErrorResponse},
        status.HTTP_502_BAD_GATEWAY: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Retrieve the Lambda-processed analytics result for a snapshot",
    description=(
        "Validate the snapshot ID and retrieve the processed analytics JSON from "
        "snapshots/processed/<snapshot-id>.json. Returns 404 when processing has "
        "not produced a result yet."
    ),
)
async def get_processed_cloud_snapshot(
    snapshot_id: str,
    s3_service: S3Service = Depends(get_s3_service),
) -> ProcessedSnapshotResult:
    """Retrieve and validate the processed analytics document for snapshot_id."""
    return cloud_snapshot_service.retrieve_processed_snapshot(
        s3_service=s3_service,
        snapshot_id=snapshot_id,
    )


@router.get(
    "/snapshots/{snapshot_id}/processing-status",
    response_model=SnapshotProcessingStatusResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"model": ErrorResponse},
        status.HTTP_502_BAD_GATEWAY: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Check whether Lambda processing has completed for a snapshot",
    description=(
        "Check S3 for snapshots/processed/<snapshot-id>.json. Returns a clear "
        "pending state when the raw snapshot exists without a processed result, "
        "404 when the raw snapshot itself is missing, and completed only when a "
        "valid processed output exists."
    ),
)
async def get_cloud_snapshot_processing_status(
    snapshot_id: str,
    s3_service: S3Service = Depends(get_s3_service),
) -> SnapshotProcessingStatusResponse:
    """Return current Lambda processing status for snapshot_id."""
    return cloud_snapshot_service.get_snapshot_processing_status(
        s3_service=s3_service,
        snapshot_id=snapshot_id,
    )

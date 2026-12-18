"""AWS integration health and status reporting abstraction."""

import logging
from typing import Optional

from app.integrations.aws.aws_config import AWSConfig
from app.integrations.aws.aws_session import AWSSessionManager
from app.integrations.aws.exceptions import (
    AWSCredentialsError,
    AWSIntegrationError,
    translate_aws_error,
)
from app.schemas.cloud import (
    CloudNotificationStatusResponse,
    CloudServicesStatus,
    CloudServiceStatus,
    CloudStatusResponse,
)

logger = logging.getLogger(__name__)


def _build_service_statuses(config: AWSConfig) -> CloudServicesStatus:
    """Build per-service configuration status without asserting unverified connectivity."""
    if not config.enabled:
        disabled = CloudServiceStatus(
            configured=False,
            status="disabled",
            checked=False,
            message="AWS integration is disabled.",
        )
        return CloudServicesStatus(
            s3=CloudServiceStatus(
                configured=config.is_s3_configured,
                status="disabled",
                checked=False,
                message="AWS integration is disabled.",
            ),
            sns=CloudServiceStatus(
                configured=config.is_sns_configured,
                status="disabled",
                checked=False,
                message="AWS integration is disabled.",
            ),
            lambda_function=disabled,
        )

    s3_status = (
        CloudServiceStatus(
            configured=True,
            status="configured_unverified",
            checked=False,
            message="S3 bucket is configured; live connectivity check has not been performed.",
        )
        if config.is_s3_configured
        else CloudServiceStatus(
            configured=False,
            status="not_configured",
            checked=False,
            message="AWS_S3_BUCKET is not configured.",
        )
    )

    sns_status = (
        CloudServiceStatus(
            configured=True,
            status="configured_unverified",
            checked=False,
            message=(
                "SNS topic ARN is configured; live publish check has not been performed."
                if config.sns_enabled
                else "SNS topic ARN is configured, but AWS_SNS_ENABLED is false."
            ),
        )
        if config.is_sns_configured
        else CloudServiceStatus(
            configured=False,
            status="not_configured",
            checked=False,
            message=(
                "AWS_SNS_ENABLED is true, but AWS_SNS_TOPIC_ARN is not configured."
                if config.sns_enabled
                else "AWS_SNS_TOPIC_ARN is not configured."
            ),
        )
    )

    lambda_status = CloudServiceStatus(
        configured=False,
        status="not_checked",
        checked=False,
        message="Live Lambda deployment status check is not performed by this endpoint.",
    )

    return CloudServicesStatus(
        s3=s3_status,
        sns=sns_status,
        lambda_function=lambda_status,
    )


def get_aws_health_status(
    config: AWSConfig,
    session_manager: Optional[AWSSessionManager] = None,
    *,
    verify_connectivity: bool = False,
) -> CloudStatusResponse:
    """Return non-sensitive AWS integration readiness and configuration status.

    - When disabled: never initializes boto3 sessions or clients.
    - When enabled with verify_connectivity=False (default for status API):
      inspects configuration and optional local credential resolution without
      making network calls to AWS.
    - Only reports status="connected" after an actual successful STS check.
    """
    services = _build_service_statuses(config)

    if not config.enabled:
        return CloudStatusResponse(
            enabled=False,
            status="disabled",
            region=config.region,
            profile_configured=config.is_profile_configured,
            configuration_complete=config.is_configuration_complete,
            configuration_issues=config.validation_errors(),
            credentials_available=None,
            credentials_check="not_performed",
            connectivity_verified=False,
            services=services,
            checks_not_performed=[
                "credentials",
                "sts_identity",
                "s3_connectivity",
                "sns_connectivity",
                "lambda_deployment",
            ],
            message="AWS integration is disabled. Local development runs without AWS credentials.",
        )

    issues = config.validation_errors()
    if issues:
        return CloudStatusResponse(
            enabled=True,
            status="misconfigured",
            region=config.region,
            profile_configured=config.is_profile_configured,
            configuration_complete=False,
            configuration_issues=issues,
            credentials_available=None,
            credentials_check="not_performed",
            connectivity_verified=False,
            services=services,
            checks_not_performed=[
                "credentials",
                "sts_identity",
                "s3_connectivity",
                "sns_connectivity",
                "lambda_deployment",
            ],
            message="AWS integration is enabled, but configuration is incomplete or invalid.",
        )

    manager = session_manager if session_manager is not None else AWSSessionManager(config)
    checks_not_performed = [
        "s3_connectivity",
        "sns_connectivity",
        "lambda_deployment",
    ]

    try:
        creds_available = manager.has_credentials()
    except AWSIntegrationError as exc:
        logger.warning("AWS credential check failed: %s", exc.error_code)
        return CloudStatusResponse(
            enabled=True,
            status="credentials_missing",
            region=config.region,
            profile_configured=config.is_profile_configured,
            configuration_complete=True,
            configuration_issues=[],
            credentials_available=False,
            credentials_check="error",
            connectivity_verified=False,
            services=services,
            checks_not_performed=["sts_identity", *checks_not_performed],
            message=exc.detail,
        )

    if not creds_available:
        return CloudStatusResponse(
            enabled=True,
            status="credentials_missing",
            region=config.region,
            profile_configured=config.is_profile_configured,
            configuration_complete=True,
            configuration_issues=[],
            credentials_available=False,
            credentials_check="missing",
            connectivity_verified=False,
            services=services,
            checks_not_performed=["sts_identity", *checks_not_performed],
            message="AWS integration is enabled and configured, but no AWS credentials were found.",
        )

    if not verify_connectivity:
        return CloudStatusResponse(
            enabled=True,
            status="configured_unverified",
            region=config.region,
            profile_configured=config.is_profile_configured,
            configuration_complete=True,
            configuration_issues=[],
            credentials_available=True,
            credentials_check="available",
            connectivity_verified=False,
            services=services,
            checks_not_performed=["sts_identity", *checks_not_performed],
            message=(
                "AWS configuration and credentials are available. Live AWS connectivity "
                "has not been verified."
            ),
        )

    try:
        sts_client = manager.get_client("sts")
        sts_client.get_caller_identity()
    except Exception as exc:
        mapped = translate_aws_error(exc, operation="STS identity check")
        logger.warning("AWS STS connectivity check failed: %s", mapped.error_code)
        is_creds_error = isinstance(mapped, AWSCredentialsError)
        return CloudStatusResponse(
            enabled=True,
            status="credentials_missing" if is_creds_error else "unavailable",
            region=config.region,
            profile_configured=config.is_profile_configured,
            configuration_complete=True,
            configuration_issues=[],
            credentials_available=False if is_creds_error else True,
            credentials_check="missing" if is_creds_error else "available",
            connectivity_verified=False,
            services=services,
            checks_not_performed=checks_not_performed,
            message=mapped.detail,
        )

    return CloudStatusResponse(
        enabled=True,
        status="connected",
        region=config.region,
        profile_configured=config.is_profile_configured,
        configuration_complete=True,
        configuration_issues=[],
        credentials_available=True,
        credentials_check="available",
        connectivity_verified=True,
        services=services,
        checks_not_performed=checks_not_performed,
        message="AWS STS identity check succeeded. Service-specific checks have not been performed.",
    )


def get_sns_notification_status(config: AWSConfig) -> CloudNotificationStatusResponse:
    """Return non-sensitive Amazon SNS email notification configuration status.

    Never exposes topic ARNs, credentials, account IDs, or email addresses, and
    never claims email subscriptions are confirmed or live delivery is verified.
    """
    issues: list[str] = []

    if not config.enabled:
        return CloudNotificationStatusResponse(
            aws_enabled=False,
            sns_enabled=config.sns_enabled,
            topic_configured=config.is_sns_configured,
            topic_arn_valid=config.is_sns_topic_arn_valid,
            notification_capability="disabled",
            region=config.region,
            configuration_issues=[],
            message="AWS integration is disabled. SNS email notifications are inactive.",
        )

    if not config.sns_enabled:
        return CloudNotificationStatusResponse(
            aws_enabled=True,
            sns_enabled=False,
            topic_configured=config.is_sns_configured,
            topic_arn_valid=config.is_sns_topic_arn_valid,
            notification_capability="disabled",
            region=config.region,
            configuration_issues=[],
            message=(
                "SNS email notifications are disabled (AWS_SNS_ENABLED=false). "
                "Snapshot processing continues without sending alerts."
            ),
        )

    if config.region is None:
        issues.append("AWS_REGION is required when AWS integration is enabled.")
    if not config.is_sns_configured:
        issues.append("AWS_SNS_TOPIC_ARN is required when AWS_SNS_ENABLED is true.")
    elif not config.is_sns_topic_arn_valid:
        issues.append("AWS_SNS_TOPIC_ARN does not match a valid SNS topic ARN.")

    if issues:
        return CloudNotificationStatusResponse(
            aws_enabled=True,
            sns_enabled=True,
            topic_configured=config.is_sns_configured,
            topic_arn_valid=config.is_sns_topic_arn_valid,
            notification_capability="misconfigured",
            region=config.region,
            configuration_issues=issues,
            message="SNS notifications are enabled, but topic configuration is incomplete or invalid.",
        )

    return CloudNotificationStatusResponse(
        aws_enabled=True,
        sns_enabled=True,
        topic_configured=True,
        topic_arn_valid=True,
        notification_capability="configured_unverified",
        region=config.region,
        configuration_issues=[],
        message=(
            "SNS notifications are configured. Email delivery requires confirmed "
            "topic subscriptions and has not been verified from this status check."
        ),
    )

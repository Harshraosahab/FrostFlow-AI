"""Amazon SNS service built on the shared lazy AWSSessionManager."""

import logging
from dataclasses import dataclass
from typing import Any, Literal, Optional

from app.integrations.aws.aws_session import AWSSessionManager
from app.integrations.aws.exceptions import (
    AWSConfigurationError,
    AWSIntegrationDisabledError,
    AWSIntegrationError,
    translate_aws_error,
)

logger = logging.getLogger(__name__)

MAX_SNS_SUBJECT_LENGTH = 100


def sanitize_sns_subject(subject: str) -> str:
    """Ensure SNS subject is single-line ASCII and within SNS's 100-character limit."""
    cleaned = " ".join(subject.splitlines()).strip()
    if len(cleaned) > MAX_SNS_SUBJECT_LENGTH:
        return cleaned[: MAX_SNS_SUBJECT_LENGTH - 3] + "..."
    return cleaned or "FrostFlow AI Notification"


@dataclass(frozen=True)
class SNSNotificationResult:
    """Outcome returned by safe SNS notification publishing."""

    published: bool
    status: Literal["published", "disabled", "not_configured", "failed"]
    message_id: Optional[str] = None
    error_code: Optional[str] = None
    detail: str = ""


class SNSService:
    """Typed Amazon SNS publishing client reusing the shared AWSSessionManager.

    Security invariants:
    - Never hardcodes credentials, topic ARNs, or recipient email addresses.
    - Never exposes raw botocore errors or topic ARNs in exception details or logs.
    - Never initializes boto3 clients when AWS or SNS is disabled.
    """

    def __init__(self, session_manager: AWSSessionManager) -> None:
        self._session_manager = session_manager

    @property
    def session_manager(self) -> AWSSessionManager:
        return self._session_manager

    def _require_topic_arn(self) -> str:
        config = self._session_manager.config
        if not config.enabled:
            raise AWSIntegrationDisabledError(
                detail="AWS integration is disabled. Set AWS_INTEGRATION_ENABLED=true to enable it."
            )
        if not config.sns_enabled:
            raise AWSIntegrationDisabledError(
                detail="AWS SNS notifications are disabled. Set AWS_SNS_ENABLED=true to enable them.",
                error_code="aws_sns_disabled",
            )
        if not config.sns_topic_arn:
            raise AWSConfigurationError(
                detail="AWS_SNS_TOPIC_ARN must be configured when AWS_SNS_ENABLED is true.",
                error_code="aws_sns_topic_missing",
            )
        config.validate(require_enabled=True)
        return config.sns_topic_arn

    def get_client(self) -> Any:
        """Return a lazy boto3 SNS client after validating AWS/SNS configuration."""
        self._require_topic_arn()
        return self._session_manager.get_client("sns")

    def publish(
        self,
        *,
        subject: str,
        message: str,
        message_attributes: Optional[dict[str, Any]] = None,
    ) -> SNSNotificationResult:
        """Publish a notification to the configured SNS topic, raising sanitized errors on failure."""
        topic_arn = self._require_topic_arn()
        client = self._session_manager.get_client("sns")

        publish_kwargs: dict[str, Any] = {
            "TopicArn": topic_arn,
            "Subject": sanitize_sns_subject(subject),
            "Message": message,
        }
        if message_attributes:
            publish_kwargs["MessageAttributes"] = message_attributes

        try:
            response = client.publish(**publish_kwargs)
        except Exception as exc:
            logger.warning("SNS publish failed (%s).", exc.__class__.__name__)
            raise translate_aws_error(exc, operation="SNS notification publish") from exc

        message_id = (
            response.get("MessageId")
            if isinstance(response, dict) and isinstance(response.get("MessageId"), str)
            else None
        )
        return SNSNotificationResult(
            published=True,
            status="published",
            message_id=message_id,
            detail="Notification published to Amazon SNS.",
        )

    def safe_publish(
        self,
        *,
        subject: str,
        message: str,
        message_attributes: Optional[dict[str, Any]] = None,
    ) -> SNSNotificationResult:
        """Publish a notification without raising if SNS is disabled, missing, or fails."""
        config = self._session_manager.config
        if not config.enabled or not config.sns_enabled:
            return SNSNotificationResult(
                published=False,
                status="disabled",
                error_code="aws_sns_disabled",
                detail="SNS notifications are disabled.",
            )
        if not config.sns_topic_arn:
            return SNSNotificationResult(
                published=False,
                status="not_configured",
                error_code="aws_sns_topic_missing",
                detail="AWS_SNS_TOPIC_ARN is not configured.",
            )

        try:
            return self.publish(
                subject=subject,
                message=message,
                message_attributes=message_attributes,
            )
        except AWSIntegrationError as exc:
            logger.warning("Safe SNS publish failed (%s).", exc.error_code)
            return SNSNotificationResult(
                published=False,
                status="failed",
                error_code=exc.error_code,
                detail=exc.detail,
            )

"""Typed configuration and validation for the FrostFlow AI AWS integration."""

import os
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

from app.integrations.aws.exceptions import (
    AWSConfigurationError,
    AWSIntegrationDisabledError,
)

if TYPE_CHECKING:
    from app.core.config import Settings

DEFAULT_AWS_REGION = "ap-south-1"

_AWS_REGION_PATTERN = re.compile(r"^[a-z]{2}(?:-[a-z]+)+-\d+$")
_S3_BUCKET_PATTERN = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
_SNS_TOPIC_ARN_PATTERN = re.compile(
    r"^arn:aws[a-z0-9-]*:sns:[a-z0-9-]+:\d{12}:[a-zA-Z0-9._-]+$"
)

_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSE_VALUES = frozenset({"0", "false", "no", "off"})


def _normalize_optional(value: Optional[str]) -> Optional[str]:
    """Strip whitespace and convert empty strings to None."""
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def parse_bool_env(name: str, default: bool = False) -> bool:
    """Parse a boolean environment variable safely without raising on bad input."""
    raw = os.getenv(name)
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False
    return default


@dataclass(frozen=True)
class AWSConfig:
    """Immutable, validated AWS integration settings.

    Credentials (access keys, secret keys, session tokens) are intentionally
    excluded; boto3 must always resolve them via the standard AWS credential
    provider chain.
    """

    enabled: bool = False
    region: Optional[str] = None
    profile: Optional[str] = None
    s3_bucket: Optional[str] = None
    sns_enabled: bool = False
    sns_topic_arn: Optional[str] = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "region", _normalize_optional(self.region))
        object.__setattr__(self, "profile", _normalize_optional(self.profile))
        object.__setattr__(self, "s3_bucket", _normalize_optional(self.s3_bucket))
        object.__setattr__(self, "sns_topic_arn", _normalize_optional(self.sns_topic_arn))

    @property
    def is_profile_configured(self) -> bool:
        """Return True if an optional local AWS CLI profile is configured."""
        return self.profile is not None

    @property
    def is_s3_configured(self) -> bool:
        """Return True if an S3 bucket name is configured (does not imply connectivity)."""
        return self.s3_bucket is not None

    @property
    def is_sns_configured(self) -> bool:
        """Return True if an SNS topic ARN is configured (does not imply connectivity)."""
        return self.sns_topic_arn is not None

    @property
    def is_sns_topic_arn_valid(self) -> bool:
        """Return True if AWS_SNS_TOPIC_ARN is set and matches the expected ARN pattern."""
        return self.sns_topic_arn is not None and bool(
            _SNS_TOPIC_ARN_PATTERN.match(self.sns_topic_arn)
        )

    @property
    def is_sns_ready(self) -> bool:
        """Return True when AWS, SNS, region, and valid topic ARN are all configured."""
        return (
            self.enabled
            and self.sns_enabled
            and self.region is not None
            and bool(_AWS_REGION_PATTERN.match(self.region))
            and self.is_sns_topic_arn_valid
        )

    def missing_required_fields(self) -> list[str]:
        """Return required environment variable names that are missing."""
        if not self.enabled:
            return []
        missing: list[str] = []
        if self.region is None:
            missing.append("AWS_REGION")
        return missing

    def validation_errors(self) -> list[str]:
        """Validate configured AWS fields and return non-sensitive error messages."""
        errors: list[str] = []

        if self.enabled and self.region is None:
            errors.append("AWS_REGION is required when AWS integration is enabled.")
        elif self.region is not None and not _AWS_REGION_PATTERN.match(self.region):
            errors.append("AWS_REGION does not match a valid AWS region identifier.")

        if self.s3_bucket is not None:
            if not _S3_BUCKET_PATTERN.match(self.s3_bucket) or ".." in self.s3_bucket:
                errors.append("AWS_S3_BUCKET does not match a valid S3 bucket name.")

        if self.enabled and self.sns_enabled and self.sns_topic_arn is None:
            errors.append("AWS_SNS_TOPIC_ARN is required when AWS_SNS_ENABLED is true.")
        elif self.sns_topic_arn is not None and not _SNS_TOPIC_ARN_PATTERN.match(
            self.sns_topic_arn
        ):
            errors.append("AWS_SNS_TOPIC_ARN does not match a valid SNS topic ARN.")

        return errors

    @property
    def is_configuration_complete(self) -> bool:
        """Return True when configuration has no missing required or invalid fields."""
        return len(self.validation_errors()) == 0

    def validate(self, require_enabled: bool = True) -> None:
        """Raise typed exceptions if integration is disabled or misconfigured."""
        if require_enabled and not self.enabled:
            raise AWSIntegrationDisabledError(
                detail="AWS integration is disabled. Set AWS_INTEGRATION_ENABLED=true to enable it."
            )
        errors = self.validation_errors()
        if errors:
            raise AWSConfigurationError(detail="; ".join(errors))

    def to_safe_dict(self) -> dict[str, Any]:
        """Return non-sensitive configuration metadata safe for logs and responses."""
        return {
            "enabled": self.enabled,
            "region": self.region,
            "profile_configured": self.is_profile_configured,
            "s3_configured": self.is_s3_configured,
            "sns_enabled": self.sns_enabled,
            "sns_configured": self.is_sns_configured,
            "configuration_complete": self.is_configuration_complete,
        }


def get_aws_config(settings: Optional["Settings"] = None) -> AWSConfig:
    """Build an AWSConfig instance from application Settings."""
    if settings is None:
        from app.core.config import get_settings

        settings = get_settings()

    return AWSConfig(
        enabled=settings.aws_integration_enabled,
        region=settings.aws_region,
        profile=settings.aws_profile,
        s3_bucket=settings.aws_s3_bucket,
        sns_enabled=settings.aws_sns_enabled,
        sns_topic_arn=settings.aws_sns_topic_arn,
    )


def load_aws_config_from_env() -> AWSConfig:
    """Build an AWSConfig directly from current environment variables."""
    return AWSConfig(
        enabled=parse_bool_env("AWS_INTEGRATION_ENABLED", default=False),
        region=os.getenv("AWS_REGION"),
        profile=os.getenv("AWS_PROFILE"),
        s3_bucket=os.getenv("AWS_S3_BUCKET"),
        sns_enabled=parse_bool_env("AWS_SNS_ENABLED", default=False),
        sns_topic_arn=os.getenv("AWS_SNS_TOPIC_ARN"),
    )

"""AWS-specific exceptions integrated with the FastAPI error-handling layer."""

from typing import Optional

from fastapi import status

from app.core.exceptions import AppException

_PERMISSION_ERROR_CODES = frozenset(
    {
        "AccessDenied",
        "AccessDeniedException",
        "UnauthorizedOperation",
        "InvalidAccessKeyId",
        "SignatureDoesNotMatch",
        "ExpiredToken",
        "ExpiredTokenException",
        "UnrecognizedClientException",
        "AuthFailure",
    }
)

_UNAVAILABLE_ERROR_CODES = frozenset(
    {
        "ServiceUnavailable",
        "InternalError",
        "InternalFailure",
        "Throttling",
        "ThrottlingException",
        "RequestTimeout",
        "SlowDown",
    }
)


class AWSIntegrationError(AppException):
    """Base exception for AWS integration failures."""

    def __init__(
        self,
        detail: str = "An AWS integration error occurred.",
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        error_code: str = "aws_integration_error",
    ) -> None:
        super().__init__(
            detail=detail,
            status_code=status_code,
            error_code=error_code,
        )


class AWSIntegrationDisabledError(AWSIntegrationError):
    """Raised when an AWS operation is attempted while integration is disabled."""

    def __init__(
        self,
        detail: str = "AWS integration is disabled.",
        error_code: str = "aws_integration_disabled",
    ) -> None:
        super().__init__(
            detail=detail,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code=error_code,
        )


class AWSConfigurationError(AWSIntegrationError):
    """Raised when AWS integration configuration is missing or invalid."""

    def __init__(
        self,
        detail: str = "AWS integration configuration is incomplete or invalid.",
        error_code: str = "aws_configuration_error",
    ) -> None:
        super().__init__(
            detail=detail,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=error_code,
        )


class AWSCredentialsError(AWSIntegrationError):
    """Raised when AWS credentials cannot be resolved from the provider chain."""

    def __init__(
        self,
        detail: str = "AWS credentials are not available.",
        error_code: str = "aws_credentials_unavailable",
    ) -> None:
        super().__init__(
            detail=detail,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code=error_code,
        )


class AWSPermissionDeniedError(AWSIntegrationError):
    """Raised when AWS rejects an operation due to insufficient permissions."""

    def __init__(
        self,
        detail: str = "AWS permission was denied for the requested operation.",
        error_code: str = "aws_permission_denied",
    ) -> None:
        super().__init__(
            detail=detail,
            status_code=status.HTTP_403_FORBIDDEN,
            error_code=error_code,
        )


class AWSServiceUnavailableError(AWSIntegrationError):
    """Raised when an AWS SDK or service endpoint is unavailable."""

    def __init__(
        self,
        detail: str = "AWS service is currently unavailable.",
        error_code: str = "aws_service_unavailable",
    ) -> None:
        super().__init__(
            detail=detail,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code=error_code,
        )


class AWSS3ObjectNotFoundError(AWSIntegrationError):
    """Raised when a requested S3 snapshot object does not exist."""

    def __init__(
        self,
        detail: str = "The requested cloud snapshot was not found.",
        error_code: str = "aws_s3_object_not_found",
    ) -> None:
        super().__init__(
            detail=detail,
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=error_code,
        )


class AWSInvalidSnapshotIdError(AWSIntegrationError):
    """Raised when a supplied snapshot identifier fails validation."""

    def __init__(
        self,
        detail: str = "Invalid snapshot identifier format.",
        error_code: str = "aws_invalid_snapshot_id",
    ) -> None:
        super().__init__(
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=error_code,
        )


class AWSOperationError(AWSIntegrationError):
    """Raised for unexpected failures during an AWS operation."""

    def __init__(
        self,
        detail: str = "An unexpected AWS operation failure occurred.",
        error_code: str = "aws_operation_failed",
    ) -> None:
        super().__init__(
            detail=detail,
            status_code=status.HTTP_502_BAD_GATEWAY,
            error_code=error_code,
        )


def _extract_client_error_code(exc: Exception) -> Optional[str]:
    """Safely extract the AWS error code from a botocore ClientError-like exception."""
    response = getattr(exc, "response", None)
    if not isinstance(response, dict):
        return None
    error = response.get("Error")
    if not isinstance(error, dict):
        return None
    code = error.get("Code")
    return code if isinstance(code, str) else None


def translate_aws_error(
    exc: Exception,
    operation: str = "AWS operation",
) -> AWSIntegrationError:
    """Map botocore/boto3 exceptions to sanitized AWSIntegrationError instances.

    Never includes raw exception messages that could contain credentials, tokens,
    account IDs, or profile paths.
    """
    if isinstance(exc, AWSIntegrationError):
        return exc

    exc_name = exc.__class__.__name__

    if exc_name in {"NoCredentialsError", "PartialCredentialsError", "UnauthorizedSSOTokenError"}:
        return AWSCredentialsError(
            detail=f"AWS credentials are unavailable for {operation}."
        )

    if exc_name == "ProfileNotFound":
        return AWSConfigurationError(
            detail="Configured AWS_PROFILE was not found in the local AWS configuration.",
            error_code="aws_profile_not_found",
        )

    if exc_name in {"NoRegionError"}:
        return AWSConfigurationError(
            detail="AWS_REGION is required when AWS integration is enabled.",
            error_code="aws_region_missing",
        )

    if exc_name in {
        "EndpointConnectionError",
        "ConnectionClosedError",
        "ConnectTimeoutError",
        "ReadTimeoutError",
        "ProxyConnectionError",
    }:
        return AWSServiceUnavailableError(
            detail=f"AWS endpoint could not be reached for {operation}."
        )

    client_code = _extract_client_error_code(exc)
    if client_code in {"NoSuchKey", "NotFound", "404"}:
        return AWSS3ObjectNotFoundError(
            detail="The requested cloud snapshot was not found."
        )
    if client_code == "NoSuchBucket":
        return AWSConfigurationError(
            detail="The configured S3 bucket does not exist or is not accessible.",
            error_code="aws_s3_bucket_not_found",
        )
    if client_code in _PERMISSION_ERROR_CODES:
        return AWSPermissionDeniedError(
            detail=f"Permission was denied while performing {operation}."
        )
    if client_code in _UNAVAILABLE_ERROR_CODES:
        return AWSServiceUnavailableError(
            detail=f"AWS service was temporarily unavailable during {operation}."
        )

    if exc_name == "ClientError":
        return AWSOperationError(
            detail=f"The {operation} failed with an AWS service error."
        )

    return AWSOperationError(
        detail=f"An unexpected error occurred during {operation}."
    )

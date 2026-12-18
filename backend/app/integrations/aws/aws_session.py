"""Centralized, lazy boto3 session and client management."""

import logging
from collections.abc import Callable
from typing import Any, Optional

from app.integrations.aws.aws_config import AWSConfig
from app.integrations.aws.exceptions import (
    AWSServiceUnavailableError,
    translate_aws_error,
)

logger = logging.getLogger(__name__)


def _import_boto3() -> Any:
    """Lazily import boto3 so local environments stay functional if it is missing."""
    try:
        import boto3  # type: ignore[import-untyped]
    except ImportError as exc:
        raise AWSServiceUnavailableError(
            detail="The boto3 AWS SDK is not installed in the backend environment.",
            error_code="aws_sdk_unavailable",
        ) from exc
    return boto3


class AWSSessionManager:
    """Manages a reusable boto3 Session and service clients via the standard chain.

    Design invariants:
    - Never hardcodes or reads raw access keys / secret keys directly.
    - Supports an optional named AWS CLI profile for local Windows development.
    - Never initializes boto3 sessions or clients when AWS integration is disabled.
    - Supports dependency injection of session factories and mock clients for tests.
    """

    def __init__(
        self,
        config: AWSConfig,
        *,
        session_factory: Optional[Callable[..., Any]] = None,
        clients: Optional[dict[str, Any]] = None,
    ) -> None:
        self._config = config
        self._session_factory = session_factory
        self._injected_clients: dict[str, Any] = dict(clients) if clients else {}
        self._session: Optional[Any] = None
        self._clients: dict[str, Any] = {}

    @property
    def config(self) -> AWSConfig:
        """Return the immutable AWSConfig bound to this manager."""
        return self._config

    @property
    def is_session_initialized(self) -> bool:
        """Return True if a boto3 Session has already been created."""
        return self._session is not None

    def get_session(self) -> Any:
        """Return a reusable boto3 Session using the standard credential provider chain."""
        self._config.validate(require_enabled=True)

        if self._session is not None:
            return self._session

        session_kwargs: dict[str, Any] = {}
        if self._config.region is not None:
            session_kwargs["region_name"] = self._config.region
        if self._config.profile is not None:
            session_kwargs["profile_name"] = self._config.profile

        try:
            if self._session_factory is not None:
                self._session = self._session_factory(**session_kwargs)
            else:
                boto3_module = _import_boto3()
                self._session = boto3_module.Session(**session_kwargs)
        except Exception as exc:
            raise translate_aws_error(exc, operation="AWS session initialization") from exc

        logger.debug(
            "Initialized AWS session (region=%s, profile_configured=%s).",
            self._config.region,
            self._config.is_profile_configured,
        )
        return self._session

    def get_client(self, service_name: str, **client_kwargs: Any) -> Any:
        """Return a reusable boto3 client for the given AWS service."""
        self._config.validate(require_enabled=True)

        normalized_service = service_name.strip().lower()
        if not normalized_service:
            raise ValueError("service_name must be a non-empty AWS service identifier.")

        if normalized_service in self._injected_clients:
            return self._injected_clients[normalized_service]

        if not client_kwargs and normalized_service in self._clients:
            return self._clients[normalized_service]

        session = self.get_session()
        if self._config.region is not None and "region_name" not in client_kwargs:
            client_kwargs["region_name"] = self._config.region

        try:
            client = session.client(normalized_service, **client_kwargs)
        except Exception as exc:
            raise translate_aws_error(
                exc, operation=f"AWS client initialization ({normalized_service})"
            ) from exc

        if not client_kwargs or list(client_kwargs.keys()) == ["region_name"]:
            self._clients[normalized_service] = client
        return client

    def has_credentials(self) -> bool:
        """Check whether the standard AWS credential chain resolves credentials.

        Performs local provider-chain inspection only; never returns or logs key
        material, tokens, or account identifiers.
        """
        session = self.get_session()
        try:
            credentials = session.get_credentials()
            if credentials is None:
                return False
            if hasattr(credentials, "get_frozen_credentials"):
                frozen = credentials.get_frozen_credentials()
                return frozen is not None and bool(getattr(frozen, "access_key", None))
            return bool(getattr(credentials, "access_key", None))
        except Exception as exc:
            exc_name = exc.__class__.__name__
            if exc_name in {
                "NoCredentialsError",
                "PartialCredentialsError",
                "UnauthorizedSSOTokenError",
            }:
                return False
            raise translate_aws_error(exc, operation="AWS credential resolution") from exc

    def reset(self) -> None:
        """Discard cached session and client instances."""
        self._session = None
        self._clients.clear()

"""Tests for the FrostFlow AI Part 8.1 AWS integration foundation."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

import app.integrations.aws.aws_session as aws_session_module
from app.api.cloud import get_aws_session_manager
from app.core.config import Settings, get_settings
from app.integrations.aws import (
    AWSConfig,
    AWSConfigurationError,
    AWSCredentialsError,
    AWSIntegrationDisabledError,
    AWSIntegrationError,
    AWSOperationError,
    AWSPermissionDeniedError,
    AWSServiceUnavailableError,
    AWSSessionManager,
    get_aws_config,
    get_aws_health_status,
    load_aws_config_from_env,
    parse_bool_env,
    translate_aws_error,
)
from app.main import create_app


def _make_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "app_name": "FrostFlow AI",
        "app_env": "test",
        "cors_origins": ("http://localhost:5173",),
        "mongodb_uri": "mongodb://localhost:27017",
        "database_name": "frostflow_ai_test",
        "mongodb_connect_timeout_ms": 1000,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _make_mock_botocore_exc(class_name: str, message: str = "sensitive-token-value") -> Exception:
    exc_cls = type(class_name, (Exception,), {})
    return exc_cls(message)


def _make_mock_client_error(code: str, message: str = "AKIAFAKEKEYSECRET") -> Exception:
    exc_cls = type("ClientError", (Exception,), {})
    exc = exc_cls(message)
    exc.response = {"Error": {"Code": code, "Message": message}}  # type: ignore[attr-defined]
    return exc


# 1. AWS integration disabled by default
def test_aws_integration_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "AWS_INTEGRATION_ENABLED",
        "AWS_REGION",
        "AWS_PROFILE",
        "AWS_S3_BUCKET",
        "AWS_SNS_TOPIC_ARN",
    ):
        monkeypatch.delenv(var, raising=False)

    get_settings.cache_clear()
    try:
        settings = get_settings()
        config = get_aws_config(settings)
        assert settings.aws_integration_enabled is False
        assert config.enabled is False
        assert config.region is None
        assert config.profile is None
        assert config.s3_bucket is None
        assert config.sns_topic_arn is None
        assert config.is_configuration_complete is True
    finally:
        get_settings.cache_clear()


# 2. AWS configuration parsing
def test_aws_config_parsing_and_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_INTEGRATION_ENABLED", "true")
    monkeypatch.setenv("AWS_REGION", "  ap-south-1  ")
    monkeypatch.setenv("AWS_PROFILE", "  frostflow-dev  ")
    monkeypatch.setenv("AWS_S3_BUCKET", "  frostflow-relief-data  ")
    monkeypatch.setenv(
        "AWS_SNS_TOPIC_ARN",
        "  arn:aws:sns:ap-south-1:123456789012:frostflow-alerts  ",
    )

    config = load_aws_config_from_env()
    assert config.enabled is True
    assert config.region == "ap-south-1"
    assert config.profile == "frostflow-dev"
    assert config.s3_bucket == "frostflow-relief-data"
    assert config.sns_topic_arn == "arn:aws:sns:ap-south-1:123456789012:frostflow-alerts"
    assert config.is_profile_configured is True
    assert config.is_s3_configured is True
    assert config.is_sns_configured is True
    assert config.is_configuration_complete is True

    safe = config.to_safe_dict()
    assert "profile" not in safe
    assert "sns_topic_arn" not in safe
    assert "s3_bucket" not in safe
    assert safe["profile_configured"] is True
    assert safe["s3_configured"] is True
    assert safe["sns_configured"] is True

    # Invalid boolean safely defaults to False
    monkeypatch.setenv("AWS_INTEGRATION_ENABLED", "maybe")
    assert parse_bool_env("AWS_INTEGRATION_ENABLED", default=False) is False
    monkeypatch.setenv("AWS_INTEGRATION_ENABLED", "0")
    assert parse_bool_env("AWS_INTEGRATION_ENABLED", default=True) is False


# 3. Missing region / invalid configuration
def test_missing_region_and_invalid_configuration() -> None:
    missing_region = AWSConfig(enabled=True, region="   ")
    assert missing_region.region is None
    assert missing_region.missing_required_fields() == ["AWS_REGION"]
    assert missing_region.is_configuration_complete is False
    with pytest.raises(AWSConfigurationError) as exc_info:
        missing_region.validate()
    assert "AWS_REGION" in exc_info.value.detail

    invalid_fields = AWSConfig(
        enabled=True,
        region="invalid region!",
        s3_bucket="INVALID..BUCKET",
        sns_topic_arn="not-an-arn",
    )
    errors = invalid_fields.validation_errors()
    assert len(errors) == 3
    assert invalid_fields.is_configuration_complete is False
    with pytest.raises(AWSConfigurationError):
        invalid_fields.validate()


# 4. Missing credentials
def test_missing_credentials_returns_false_and_never_leaks() -> None:
    config = AWSConfig(enabled=True, region="ap-south-1")

    no_creds_session = MagicMock()
    no_creds_session.get_credentials.return_value = None
    manager = AWSSessionManager(config, session_factory=lambda **_kw: no_creds_session)
    assert manager.has_credentials() is False

    partial_creds = MagicMock()
    partial_creds.get_frozen_credentials.side_effect = _make_mock_botocore_exc(
        "PartialCredentialsError", "missing secret key"
    )
    partial_session = MagicMock()
    partial_session.get_credentials.return_value = partial_creds
    partial_manager = AWSSessionManager(
        config, session_factory=lambda **_kw: partial_session
    )
    assert partial_manager.has_credentials() is False

    status = get_aws_health_status(config, session_manager=manager)
    assert status.status == "credentials_missing"
    assert status.credentials_available is False
    assert status.credentials_check == "missing"
    assert status.connectivity_verified is False


# 5. Optional AWS profile behavior
def test_optional_aws_profile_passed_only_when_configured() -> None:
    captured_kwargs: list[dict[str, Any]] = []

    def fake_factory(**kwargs: Any) -> Any:
        captured_kwargs.append(kwargs)
        session = MagicMock()
        session.get_credentials.return_value = SimpleNamespace(access_key="FAKE")
        return session

    # Without profile
    cfg_no_profile = AWSConfig(enabled=True, region="ap-south-1", profile=None)
    mgr_no_profile = AWSSessionManager(cfg_no_profile, session_factory=fake_factory)
    assert mgr_no_profile.has_credentials() is True
    assert captured_kwargs[-1] == {"region_name": "ap-south-1"}

    # With profile
    cfg_with_profile = AWSConfig(
        enabled=True, region="ap-south-1", profile="frostflow-local"
    )
    mgr_with_profile = AWSSessionManager(cfg_with_profile, session_factory=fake_factory)
    assert mgr_with_profile.has_credentials() is True
    assert captured_kwargs[-1] == {
        "region_name": "ap-south-1",
        "profile_name": "frostflow-local",
    }

    # Missing profile name raises sanitized AWSConfigurationError
    def missing_profile_factory(**_kwargs: Any) -> Any:
        raise _make_mock_botocore_exc("ProfileNotFound", "C:/Users/secret/.aws/config")

    mgr_missing = AWSSessionManager(
        cfg_with_profile, session_factory=missing_profile_factory
    )
    with pytest.raises(AWSConfigurationError) as exc_info:
        mgr_missing.get_session()
    assert exc_info.value.error_code == "aws_profile_not_found"
    assert "secret" not in exc_info.value.detail


# 6. No AWS client initialization when disabled
def test_no_aws_client_initialization_when_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory_called = False

    def spy_factory(**_kwargs: Any) -> Any:
        nonlocal factory_called
        factory_called = True
        return MagicMock()

    def spy_import() -> Any:
        nonlocal factory_called
        factory_called = True
        raise AssertionError("boto3 must not be imported when integration is disabled")

    monkeypatch.setattr(aws_session_module, "_import_boto3", spy_import)

    config = AWSConfig(enabled=False, region="ap-south-1")
    manager = AWSSessionManager(config, session_factory=spy_factory)

    status = get_aws_health_status(config, session_manager=manager)
    assert status.enabled is False
    assert status.status == "disabled"
    assert manager.is_session_initialized is False
    assert factory_called is False

    with pytest.raises(AWSIntegrationDisabledError):
        manager.get_session()
    with pytest.raises(AWSIntegrationDisabledError):
        manager.get_client("s3")
    with pytest.raises(AWSIntegrationDisabledError):
        manager.has_credentials()
    assert factory_called is False


def test_missing_boto3_handled_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing_boto3() -> Any:
        raise AWSServiceUnavailableError(
            detail="The boto3 AWS SDK is not installed in the backend environment.",
            error_code="aws_sdk_unavailable",
        )

    monkeypatch.setattr(aws_session_module, "_import_boto3", missing_boto3)
    config = AWSConfig(enabled=True, region="ap-south-1")
    manager = AWSSessionManager(config)

    with pytest.raises(AWSServiceUnavailableError) as exc_info:
        manager.get_session()
    assert exc_info.value.error_code == "aws_sdk_unavailable"


# 7. Cloud status API when AWS is disabled
def test_cloud_status_api_when_disabled() -> None:
    settings = _make_settings(aws_integration_enabled=False, aws_region="ap-south-1")
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    with TestClient(app) as local_client:
        resp = local_client.get("/api/cloud/status")

    assert resp.status_code == 200
    body = resp.json()
    assert body["enabled"] is False
    assert body["status"] == "disabled"
    assert body["region"] == "ap-south-1"
    assert body["profile_configured"] is False
    assert body["configuration_complete"] is True
    assert body["credentials_available"] is None
    assert body["credentials_check"] == "not_performed"
    assert body["connectivity_verified"] is False
    assert body["services"]["s3"]["status"] == "disabled"
    assert body["services"]["sns"]["status"] == "disabled"
    assert body["services"]["lambda"]["status"] == "disabled"
    assert "credentials" in body["checks_not_performed"]
    assert "s3_connectivity" in body["checks_not_performed"]
    assert "sns_connectivity" in body["checks_not_performed"]
    assert "lambda_deployment" in body["checks_not_performed"]


# 8. Cloud status API with incomplete configuration
def test_cloud_status_api_with_incomplete_configuration() -> None:
    settings = _make_settings(
        aws_integration_enabled=True,
        aws_region=None,
        aws_s3_bucket="frostflow-bucket",
        aws_sns_topic_arn=None,
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    with TestClient(app) as local_client:
        resp = local_client.get("/api/cloud/status")

    assert resp.status_code == 200
    body = resp.json()
    assert body["enabled"] is True
    assert body["status"] == "misconfigured"
    assert body["configuration_complete"] is False
    assert len(body["configuration_issues"]) >= 1
    assert body["credentials_available"] is None
    assert body["credentials_check"] == "not_performed"
    assert body["connectivity_verified"] is False
    # S3 is configured, but must NOT be reported as connected
    assert body["services"]["s3"]["configured"] is True
    assert body["services"]["s3"]["status"] == "configured_unverified"
    assert body["services"]["s3"]["checked"] is False
    assert body["services"]["sns"]["configured"] is False
    assert body["services"]["sns"]["status"] == "not_configured"
    assert body["services"]["lambda"]["status"] == "not_checked"


# 9. Mocked successful credential/configuration checks
def test_cloud_status_api_with_mocked_credentials_unverified() -> None:
    settings = _make_settings(
        aws_integration_enabled=True,
        aws_region="ap-south-1",
        aws_profile="frostflow-dev",
        aws_s3_bucket="frostflow-relief-artifacts",
        aws_sns_topic_arn="arn:aws:sns:ap-south-1:123456789012:frostflow-alerts",
    )
    fake_creds = MagicMock()
    fake_creds.get_frozen_credentials.return_value = SimpleNamespace(
        access_key="FAKE_KEY_SHOULD_NOT_APPEAR"
    )
    fake_session = MagicMock()
    fake_session.get_credentials.return_value = fake_creds
    mock_manager = AWSSessionManager(
        get_aws_config(settings),
        session_factory=lambda **_kw: fake_session,
    )

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_aws_session_manager] = lambda: mock_manager

    with TestClient(app) as local_client:
        resp = local_client.get("/api/cloud/status")

    assert resp.status_code == 200
    raw_text = resp.text
    assert "FAKE_KEY_SHOULD_NOT_APPEAR" not in raw_text
    assert "frostflow-dev" not in raw_text
    assert "123456789012" not in raw_text

    body = resp.json()
    assert body["enabled"] is True
    assert body["status"] == "configured_unverified"
    assert body["profile_configured"] is True
    assert body["configuration_complete"] is True
    assert body["credentials_available"] is True
    assert body["credentials_check"] == "available"
    assert body["connectivity_verified"] is False
    assert body["services"]["s3"]["status"] == "configured_unverified"
    assert body["services"]["sns"]["status"] == "configured_unverified"
    assert "sts_identity" in body["checks_not_performed"]


def test_health_status_mocked_sts_connectivity_verified_and_failure() -> None:
    config = AWSConfig(enabled=True, region="ap-south-1")
    fake_creds = SimpleNamespace(access_key="FAKE_ACCESS")
    fake_session = MagicMock()
    fake_session.get_credentials.return_value = fake_creds

    fake_sts = MagicMock()
    fake_sts.get_caller_identity.return_value = {
        "Account": "999999999999",
        "Arn": "arn:aws:iam::999999999999:user/secret-user",
    }
    manager = AWSSessionManager(
        config,
        session_factory=lambda **_kw: fake_session,
        clients={"sts": fake_sts},
    )

    status = get_aws_health_status(
        config, session_manager=manager, verify_connectivity=True
    )
    assert status.status == "connected"
    assert status.connectivity_verified is True
    assert status.credentials_available is True
    assert "999999999999" not in status.model_dump_json()
    assert "secret-user" not in status.model_dump_json()
    # S3/SNS/Lambda remain unverified
    assert status.services.s3.checked is False
    assert status.services.sns.checked is False
    assert status.services.lambda_function.checked is False

    # Simulated network failure during STS check
    failing_sts = MagicMock()
    failing_sts.get_caller_identity.side_effect = _make_mock_botocore_exc(
        "EndpointConnectionError", "network down"
    )
    failing_manager = AWSSessionManager(
        config,
        session_factory=lambda **_kw: fake_session,
        clients={"sts": failing_sts},
    )
    fail_status = get_aws_health_status(
        config, session_manager=failing_manager, verify_connectivity=True
    )
    assert fail_status.status == "unavailable"
    assert fail_status.connectivity_verified is False
    assert fail_status.credentials_available is True


# 10. AWS-specific exception handling
def test_aws_exception_translation_and_sanitization() -> None:
    cases = [
        (
            _make_mock_botocore_exc("NoCredentialsError", "secret"),
            AWSCredentialsError,
            503,
            "aws_credentials_unavailable",
        ),
        (
            _make_mock_botocore_exc("ProfileNotFound", "C:/secret/.aws"),
            AWSConfigurationError,
            500,
            "aws_profile_not_found",
        ),
        (
            _make_mock_botocore_exc("NoRegionError", "secret"),
            AWSConfigurationError,
            500,
            "aws_region_missing",
        ),
        (
            _make_mock_client_error("AccessDenied", "AKIASECRET"),
            AWSPermissionDeniedError,
            403,
            "aws_permission_denied",
        ),
        (
            _make_mock_botocore_exc("EndpointConnectionError", "secret"),
            AWSServiceUnavailableError,
            503,
            "aws_service_unavailable",
        ),
        (
            _make_mock_client_error("ServiceUnavailable", "secret"),
            AWSServiceUnavailableError,
            503,
            "aws_service_unavailable",
        ),
        (
            _make_mock_client_error("SomeUnknownCode", "AKIASECRET"),
            AWSOperationError,
            502,
            "aws_operation_failed",
        ),
        (
            RuntimeError("AKIASECRET"),
            AWSOperationError,
            502,
            "aws_operation_failed",
        ),
    ]

    for raw_exc, expected_cls, expected_status, expected_code in cases:
        mapped = translate_aws_error(raw_exc, operation="test operation")
        assert isinstance(mapped, expected_cls)
        assert isinstance(mapped, AWSIntegrationError)
        assert mapped.status_code == expected_status
        assert mapped.error_code == expected_code
        assert "AKIASECRET" not in mapped.detail
        assert "secret" not in mapped.detail.lower()

    # Existing AWSIntegrationError is returned unchanged
    disabled = AWSIntegrationDisabledError()
    assert translate_aws_error(disabled) is disabled
    assert disabled.status_code == 503
    assert disabled.error_code == "aws_integration_disabled"

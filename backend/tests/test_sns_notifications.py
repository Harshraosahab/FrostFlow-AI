"""Tests for FrostFlow AI Part 8.4 Amazon SNS integration and notification status API."""

from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.integrations.aws import (
    AWSConfig,
    AWSConfigurationError,
    AWSIntegrationDisabledError,
    AWSPermissionDeniedError,
    AWSServiceUnavailableError,
    AWSSessionManager,
    SNSService,
    load_aws_config_from_env,
    sanitize_sns_subject,
)
from app.main import create_app

TEST_TOPIC_ARN = "arn:aws:sns:ap-south-1:123456789012:frostflow-alerts"


def _make_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "app_name": "FrostFlow AI",
        "app_env": "test",
        "cors_origins": ("http://localhost:5173",),
        "mongodb_uri": "mongodb://localhost:27017",
        "database_name": "frostflow_ai_test",
        "mongodb_connect_timeout_ms": 2500,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _mock_client_error(code: str, message: str = "AKIA_SECRET_LEAK") -> Exception:
    exc_cls = type("ClientError", (Exception,), {})
    exc = exc_cls(message)
    exc.response = {"Error": {"Code": code, "Message": message}}  # type: ignore[attr-defined]
    return exc


def test_sns_disabled_by_default_in_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AWS_SNS_ENABLED", raising=False)
    monkeypatch.delenv("AWS_SNS_TOPIC_ARN", raising=False)
    cfg = load_aws_config_from_env()
    assert cfg.sns_enabled is False
    assert cfg.sns_topic_arn is None
    assert cfg.is_sns_ready is False


def test_sns_subject_sanitization() -> None:
    assert sanitize_sns_subject("Line1\nLine2\r\nLine3") == "Line1 Line2 Line3"
    long_subject = "A" * 130
    sanitized = sanitize_sns_subject(long_subject)
    assert len(sanitized) == 100
    assert sanitized.endswith("...")


def test_sns_service_client_creation_and_publish_success() -> None:
    fake_sns = MagicMock()
    fake_sns.publish.return_value = {"MessageId": "msg-12345"}

    session = MagicMock()
    session.client.return_value = fake_sns
    config = AWSConfig(
        enabled=True,
        region="ap-south-1",
        sns_enabled=True,
        sns_topic_arn=TEST_TOPIC_ARN,
    )
    manager = AWSSessionManager(config, session_factory=lambda **_kw: session)
    sns_service = SNSService(manager)

    client = sns_service.get_client()
    assert client is fake_sns
    session.client.assert_called_once_with("sns", region_name="ap-south-1")

    result = sns_service.publish(
        subject="FrostFlow AI | Snapshot Processing Completed",
        message="Snapshot completed.",
    )
    assert result.published is True
    assert result.status == "published"
    assert result.message_id == "msg-12345"
    fake_sns.publish.assert_called_once_with(
        TopicArn=TEST_TOPIC_ARN,
        Subject="FrostFlow AI | Snapshot Processing Completed",
        Message="Snapshot completed.",
    )


def test_sns_service_disabled_and_missing_topic_arn() -> None:
    session_factory = MagicMock()

    disabled_cfg = AWSConfig(
        enabled=True,
        region="ap-south-1",
        sns_enabled=False,
        sns_topic_arn=TEST_TOPIC_ARN,
    )
    disabled_service = SNSService(
        AWSSessionManager(disabled_cfg, session_factory=session_factory)
    )
    with pytest.raises(AWSIntegrationDisabledError) as exc_info:
        disabled_service.publish(subject="Test", message="Body")
    assert exc_info.value.error_code == "aws_sns_disabled"
    safe_disabled = disabled_service.safe_publish(subject="Test", message="Body")
    assert safe_disabled.published is False
    assert safe_disabled.status == "disabled"
    session_factory.assert_not_called()

    missing_arn_cfg = AWSConfig(
        enabled=True,
        region="ap-south-1",
        sns_enabled=True,
        sns_topic_arn=None,
    )
    missing_service = SNSService(
        AWSSessionManager(missing_arn_cfg, session_factory=session_factory)
    )
    with pytest.raises(AWSConfigurationError) as arn_exc:
        missing_service.publish(subject="Test", message="Body")
    assert arn_exc.value.error_code == "aws_sns_topic_missing"
    safe_missing = missing_service.safe_publish(subject="Test", message="Body")
    assert safe_missing.published is False
    assert safe_missing.status == "not_configured"
    session_factory.assert_not_called()


def test_sns_service_publish_failure_and_permission_error_sanitized() -> None:
    config = AWSConfig(
        enabled=True,
        region="ap-south-1",
        sns_enabled=True,
        sns_topic_arn=TEST_TOPIC_ARN,
    )

    perm_client = MagicMock()
    perm_client.publish.side_effect = _mock_client_error("AccessDenied", "AKIA_SECRET_LEAK")
    perm_service = SNSService(AWSSessionManager(config, clients={"sns": perm_client}))

    with pytest.raises(AWSPermissionDeniedError) as perm_exc:
        perm_service.publish(subject="Test", message="Body")
    assert "AKIA_SECRET_LEAK" not in perm_exc.value.detail
    assert TEST_TOPIC_ARN not in perm_exc.value.detail

    safe_perm = perm_service.safe_publish(subject="Test", message="Body")
    assert safe_perm.published is False
    assert safe_perm.status == "failed"
    assert safe_perm.error_code == "aws_permission_denied"

    svc_client = MagicMock()
    svc_client.publish.side_effect = _mock_client_error("ServiceUnavailable", "internal")
    svc_service = SNSService(AWSSessionManager(config, clients={"sns": svc_client}))
    with pytest.raises(AWSServiceUnavailableError):
        svc_service.publish(subject="Test", message="Body")


def test_notification_status_api_states() -> None:
    cases = [
        (
            _make_settings(
                aws_integration_enabled=False,
                aws_region="ap-south-1",
                aws_sns_enabled=False,
            ),
            "disabled",
            False,
            False,
        ),
        (
            _make_settings(
                aws_integration_enabled=True,
                aws_region="ap-south-1",
                aws_sns_enabled=False,
                aws_sns_topic_arn=None,
            ),
            "disabled",
            False,
            False,
        ),
        (
            _make_settings(
                aws_integration_enabled=True,
                aws_region="ap-south-1",
                aws_sns_enabled=True,
                aws_sns_topic_arn=None,
            ),
            "misconfigured",
            True,
            False,
        ),
        (
            _make_settings(
                aws_integration_enabled=True,
                aws_region="ap-south-1",
                aws_sns_enabled=True,
                aws_sns_topic_arn="not-a-valid-arn",
            ),
            "misconfigured",
            True,
            True,
        ),
        (
            _make_settings(
                aws_integration_enabled=True,
                aws_region="ap-south-1",
                aws_sns_enabled=True,
                aws_sns_topic_arn=TEST_TOPIC_ARN,
            ),
            "configured_unverified",
            True,
            True,
        ),
    ]

    for settings, expected_cap, expected_enabled, expected_configured in cases:
        app = create_app()
        app.dependency_overrides[get_settings] = lambda s=settings: s
        with TestClient(app) as client:
            resp = client.get("/api/cloud/notifications/status")
        assert resp.status_code == 200
        assert TEST_TOPIC_ARN not in resp.text
        assert "123456789012" not in resp.text
        body = resp.json()
        assert body["notification_capability"] == expected_cap
        assert body["sns_enabled"] is expected_enabled
        assert body["topic_configured"] is expected_configured

"""Backend API tests for Part 8.3 Lambda processed snapshot retrieval & status."""

from __future__ import annotations

import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

import app.main as main_module
from app.api.cloud import get_aws_session_manager
from app.core.config import Settings, get_settings
from app.integrations.aws import (
    AWSSessionManager,
    build_processed_snapshot_key,
    build_snapshot_object_key,
    generate_snapshot_id,
    get_aws_config,
)
from app.main import create_app

LAMBDA_DIR = Path(__file__).resolve().parents[2] / "infrastructure" / "lambda" / "snapshot_processor"
if str(LAMBDA_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA_DIR))

from handler import lambda_handler  # noqa: E402


def _make_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "app_name": "FrostFlow AI",
        "app_env": "test",
        "cors_origins": ("http://localhost:5173",),
        "mongodb_uri": "mongodb://localhost:27017",
        "database_name": "frostflow_ai_test",
        "mongodb_connect_timeout_ms": 2500,
        "aws_integration_enabled": True,
        "aws_region": "ap-south-1",
        "aws_s3_bucket": "frostflow-test-private-bucket",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _mock_client_error(code: str, message: str = "secret") -> Exception:
    exc_cls = type("ClientError", (Exception,), {})
    exc = exc_cls(message)
    exc.response = {"Error": {"Code": code, "Message": message}}  # type: ignore[attr-defined]
    return exc


class _FakeS3Client:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put_object(self, **kwargs: Any) -> dict[str, Any]:
        body = kwargs["Body"]
        self.objects[kwargs["Key"]] = body if isinstance(body, bytes) else body.encode("utf-8")
        return {"ETag": '"etag-test"'}

    def head_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        if Key not in self.objects:
            raise _mock_client_error("NoSuchKey", "Missing")
        return {"ContentLength": len(self.objects[Key])}

    def get_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        if Key not in self.objects:
            raise _mock_client_error("NoSuchKey", "Missing")
        return {"Body": io.BytesIO(self.objects[Key])}


def test_end_to_end_backend_upload_lambda_process_and_retrieve(client: TestClient) -> None:
    fake_s3 = _FakeS3Client()
    settings = _make_settings()
    manager = AWSSessionManager(
        get_aws_config(settings),
        session_factory=lambda **_kw: MagicMock(),
        clients={"s3": fake_s3},
    )
    client.app.dependency_overrides[get_settings] = lambda: settings
    client.app.dependency_overrides[get_aws_session_manager] = lambda: manager

    # 1. Create live raw snapshot via backend
    upload_resp = client.post(
        "/api/cloud/snapshots", json={"source": "demo", "history_days": 30}
    )
    assert upload_resp.status_code == 201
    snap_id = upload_resp.json()["snapshot_id"]
    raw_key = upload_resp.json()["object_key"]

    # 2. Before Lambda runs: processing-status MUST honestly report pending (not completed!)
    status_pending = client.get(f"/api/cloud/snapshots/{snap_id}/processing-status")
    assert status_pending.status_code == 200
    assert status_pending.json()["processing_status"] == "pending"
    assert status_pending.json()["raw_exists"] is True
    assert status_pending.json()["processed_exists"] is False

    # And /processed MUST return 404
    proc_missing = client.get(f"/api/cloud/snapshots/{snap_id}/processed")
    assert proc_missing.status_code == 404
    assert proc_missing.json()["error_code"] == "aws_processed_snapshot_not_found"

    # 3. Trigger local Lambda handler against the exact same fake S3 store
    event = {
        "Records": [
            {
                "eventName": "ObjectCreated:Put",
                "s3": {
                    "bucket": {"name": "frostflow-test-private-bucket"},
                    "object": {"key": raw_key},
                },
            }
        ]
    }
    lambda_res = lambda_handler(
        event, s3_client=fake_s3, configured_bucket="frostflow-test-private-bucket"
    )
    assert lambda_res["processed_count"] == 1

    # 4. After Lambda completes: processing-status reports completed and /processed returns analytics
    status_done = client.get(f"/api/cloud/snapshots/{snap_id}/processing-status")
    assert status_done.status_code == 200
    done_body = status_done.json()
    assert done_body["processing_status"] == "completed"
    assert done_body["processed_exists"] is True
    assert done_body["is_demonstration_data"] is True

    proc_resp = client.get(f"/api/cloud/snapshots/{snap_id}/processed")
    assert proc_resp.status_code == 200
    proc_body = proc_resp.json()
    assert proc_body["snapshot_id"] == snap_id
    assert proc_body["source_object_key"] == raw_key
    assert proc_body["analytics"]["geographic_availability"]["available"] is False
    assert proc_body["analytics"]["geographic_availability"]["locations_count"] is None


def test_processing_endpoints_error_handling_and_disabled_mode() -> None:
    fake_s3 = _FakeS3Client()
    settings = _make_settings()
    dt = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
    missing_id = generate_snapshot_id(dt)
    corrupt_id = generate_snapshot_id(datetime(2026, 12, 18, 13, 0, 0, tzinfo=timezone.utc))
    fake_s3.put_object(
        Bucket="frostflow-test-private-bucket",
        Key=build_snapshot_object_key(corrupt_id, datetime(2026, 12, 18, 13, 0, 0, tzinfo=timezone.utc)),
        Body=b"{}",
    )
    fake_s3.put_object(
        Bucket="frostflow-test-private-bucket",
        Key=build_processed_snapshot_key(corrupt_id),
        Body=json.dumps({"unexpected": "bad-processed-schema"}).encode("utf-8"),
    )

    manager = AWSSessionManager(
        get_aws_config(settings),
        session_factory=lambda **_kw: MagicMock(),
        clients={"s3": fake_s3},
    )
    app = create_app()
    original = main_module.get_settings
    main_module.get_settings = lambda: settings
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_aws_session_manager] = lambda: manager

    try:
        with TestClient(app) as local_client:
            # Invalid ID -> 400
            assert local_client.get("/api/cloud/snapshots/bad-id/processed").status_code == 400
            assert local_client.get("/api/cloud/snapshots/bad-id/processing-status").status_code == 400

            # Missing raw and processed -> 404
            missing_status = local_client.get(f"/api/cloud/snapshots/{missing_id}/processing-status")
            assert missing_status.status_code == 404
            assert missing_status.json()["error_code"] == "aws_s3_object_not_found"

            # Corrupt processed object -> /processed returns 502, /processing-status returns failed
            assert local_client.get(f"/api/cloud/snapshots/{corrupt_id}/processed").status_code == 502
            corrupt_status = local_client.get(f"/api/cloud/snapshots/{corrupt_id}/processing-status")
            assert corrupt_status.status_code == 200
            assert corrupt_status.json()["processing_status"] == "failed"

        # Disabled mode -> 503 aws_integration_disabled
        disabled_settings = _make_settings(aws_integration_enabled=False, aws_s3_bucket=None)
        disabled_app = create_app()
        main_module.get_settings = lambda: disabled_settings
        disabled_app.dependency_overrides[get_settings] = lambda: disabled_settings
        with TestClient(disabled_app) as disabled_client:
            r1 = disabled_client.get(f"/api/cloud/snapshots/{missing_id}/processed")
            r2 = disabled_client.get(f"/api/cloud/snapshots/{missing_id}/processing-status")
            assert r1.status_code == 503
            assert r1.json()["error_code"] == "aws_integration_disabled"
            assert r2.status_code == 503
            assert r2.json()["error_code"] == "aws_integration_disabled"
    finally:
        main_module.get_settings = original

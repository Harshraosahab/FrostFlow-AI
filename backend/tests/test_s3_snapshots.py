"""Tests for FrostFlow AI Amazon S3 cloud snapshot storage."""

import io
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.api.cloud import get_aws_session_manager
from app.core.config import Settings, get_settings
from app.integrations.aws import (
    AWSConfig,
    AWSConfigurationError,
    AWSIntegrationDisabledError,
    AWSInvalidSnapshotIdError,
    AWSOperationError,
    AWSPermissionDeniedError,
    AWSS3ObjectNotFoundError,
    AWSSessionManager,
    S3Service,
    build_snapshot_object_key,
    generate_snapshot_id,
    get_aws_config,
    is_valid_raw_snapshot_key,
    validate_snapshot_id,
)
from app.main import create_app
from app.services.cloud_snapshot_service import validate_snapshot_privacy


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


def _mock_client_error(code: str, message: str = "secret-detail") -> Exception:
    exc_cls = type("ClientError", (Exception,), {})
    exc = exc_cls(message)
    exc.response = {"Error": {"Code": code, "Message": message}}  # type: ignore[attr-defined]
    return exc


class _InMemoryS3Client:
    """Minimal in-memory fake mimicking boto3 S3 client methods used by S3Service."""

    def __init__(self) -> None:
        self.objects: dict[str, dict[str, Any]] = {}
        self.put_calls: list[dict[str, Any]] = []
        self.get_calls: list[dict[str, Any]] = []
        self.list_calls: list[dict[str, Any]] = []

    def put_object(self, **kwargs: Any) -> dict[str, Any]:
        self.put_calls.append(kwargs)
        key = kwargs["Key"]
        body = kwargs["Body"]
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.objects[key] = {
            "Body": body,
            "ContentType": kwargs.get("ContentType"),
            "Metadata": kwargs.get("Metadata", {}),
            "LastModified": datetime.now(timezone.utc),
            "ETag": '"abc123etag"',
            "Size": len(body),
        }
        return {"ETag": '"abc123etag"'}

    def head_object(self, **kwargs: Any) -> dict[str, Any]:
        key = kwargs["Key"]
        if key not in self.objects:
            raise _mock_client_error("NoSuchKey", "Missing key")
        obj = self.objects[key]
        return {
            "ContentLength": obj["Size"],
            "ContentType": obj["ContentType"],
            "ETag": obj["ETag"],
            "LastModified": obj["LastModified"],
        }

    def get_object(self, **kwargs: Any) -> dict[str, Any]:
        self.get_calls.append(kwargs)
        key = kwargs["Key"]
        if key not in self.objects:
            raise _mock_client_error("NoSuchKey", "Missing key")
        obj = self.objects[key]
        return {
            "Body": io.BytesIO(obj["Body"]),
            "ContentType": obj["ContentType"],
            "Metadata": obj["Metadata"],
            "ETag": obj["ETag"],
        }

    def list_objects_v2(self, **kwargs: Any) -> dict[str, Any]:
        self.list_calls.append(kwargs)
        prefix = kwargs.get("Prefix", "")
        max_keys = int(kwargs.get("MaxKeys", 1000))
        token = kwargs.get("ContinuationToken")
        start_idx = int(token) if token is not None else 0

        matching_keys = sorted(k for k in self.objects.keys() if k.startswith(prefix))
        page_keys = matching_keys[start_idx : start_idx + max_keys]
        next_idx = start_idx + len(page_keys)
        is_truncated = next_idx < len(matching_keys)

        response: dict[str, Any] = {
            "Contents": [
                {
                    "Key": k,
                    "LastModified": self.objects[k]["LastModified"],
                    "Size": self.objects[k]["Size"],
                    "ETag": self.objects[k]["ETag"],
                }
                for k in page_keys
            ],
            "IsTruncated": is_truncated,
        }
        if is_truncated:
            response["NextContinuationToken"] = str(next_idx)
        return response


def _build_test_app_with_s3(
    settings: Settings,
    s3_client: Any,
) -> tuple[Any, AWSSessionManager]:
    manager = AWSSessionManager(
        get_aws_config(settings),
        session_factory=lambda **_kw: MagicMock(),
        clients={"s3": s3_client},
    )
    app = create_app()
    main_module.get_settings = lambda: settings
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_aws_session_manager] = lambda: manager
    return app, manager


# 11. UTC key generation
def test_utc_snapshot_key_generation_and_validation() -> None:
    ist = timezone(timedelta(hours=5, minutes=30))
    # 2026-12-19 02:00+05:30 is 2026-12-18 20:30 UTC
    dt_ist = datetime(2026, 12, 19, 2, 0, 0, tzinfo=ist)
    snap_id = generate_snapshot_id(dt_ist)
    assert snap_id.startswith("snap-20261218T203000Z-")

    key = build_snapshot_object_key(snap_id, dt_ist)
    assert key == f"snapshots/raw/2026/12/18/{snap_id}.json"
    assert is_valid_raw_snapshot_key(key) is True

    # Key derived solely from validated snapshot_id matches UTC date
    assert build_snapshot_object_key(snap_id) == key


# 9. Invalid snapshot ID rejection
@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "../secret.json",
        "snapshots/raw/2026/12/18/snap-20261218T120000Z-abcdef012345.json",
        "snap-20261218T120000Z-NOTHEX123456",
        "snap-20261399T999999Z-abcdef012345",
        "arbitrary-user-string",
        "snap-20261218T120000Z-abcdef012345/../../etc/passwd",
    ],
)
def test_invalid_snapshot_id_rejected(bad_id: str) -> None:
    with pytest.raises(AWSInvalidSnapshotIdError):
        build_snapshot_object_key(bad_id)


def test_is_valid_raw_snapshot_key_rejects_traversal() -> None:
    assert is_valid_raw_snapshot_key("snapshots/raw/2026/12/18/../secret.json") is False
    assert is_valid_raw_snapshot_key("other/prefix/2026/12/18/snap-20261218T120000Z-abcdef012345.json") is False
    assert is_valid_raw_snapshot_key("snapshots\\raw\\2026\\12\\18\\snap-20261218T120000Z-abcdef012345.json") is False


# 1, 5, 6, 8. S3Service upload, exists, retrieval, missing object, pagination
def test_s3_service_upload_exists_retrieve_and_paginate() -> None:
    fake_s3 = _InMemoryS3Client()
    config = AWSConfig(
        enabled=True,
        region="ap-south-1",
        s3_bucket="frostflow-private-bucket",
    )
    manager = AWSSessionManager(config, clients={"s3": fake_s3})
    service = S3Service(manager)

    ids = []
    for hour in (10, 11, 12):
        dt = datetime(2026, 12, 18, hour, 0, 0, tzinfo=timezone.utc)
        sid = generate_snapshot_id(dt)
        ids.append(sid)
        res = service.upload_json_snapshot(
            snapshot_id=sid,
            payload_json=json.dumps({"snapshot_id": sid, "value": hour}),
            created_at=dt,
            schema_version="1.0",
            data_source="live_database",
        )
        assert res.object_key == f"snapshots/raw/2026/12/18/{sid}.json"
        assert res.server_side_encryption == "bucket_default"

    # Verify private upload (no ACL / no public access)
    put_call = fake_s3.put_calls[0]
    assert "ACL" not in put_call
    assert put_call["ContentType"] == "application/json"
    assert put_call["Metadata"]["schema-version"] == "1.0"
    assert put_call["Metadata"]["snapshot-id"] == ids[0]

    # Object existence
    assert service.object_exists(build_snapshot_object_key(ids[0])) is True
    missing_id = generate_snapshot_id(datetime(2026, 12, 17, 0, 0, 0, tzinfo=timezone.utc))
    assert service.object_exists(build_snapshot_object_key(missing_id)) is False

    # Retrieval
    loaded = service.get_snapshot_by_id(ids[1])
    assert loaded["snapshot_id"] == ids[1]
    assert loaded["value"] == 11

    with pytest.raises(AWSS3ObjectNotFoundError):
        service.get_snapshot_by_id(missing_id)

    # Paginated listing without downloading objects
    get_count_before = len(fake_s3.get_calls)
    page1 = service.list_recent_snapshots(limit=2)
    assert len(page1.items) == 2
    assert page1.truncated is True
    assert page1.next_token is not None

    page2 = service.list_recent_snapshots(limit=2, continuation_token=page1.next_token)
    assert len(page2.items) == 1
    assert page2.truncated is False
    assert page2.next_token is None
    assert len(fake_s3.get_calls) == get_count_before  # zero object downloads during list


# 2. Failed upload & 7. Permission denied
def test_s3_service_failed_upload_and_permission_denied() -> None:
    failing_s3 = MagicMock()
    failing_s3.put_object.side_effect = _mock_client_error("ServiceUnavailable", "internal")
    failing_s3.get_object.side_effect = _mock_client_error("AccessDenied", "AKIA_SECRET_LEAK")
    failing_s3.list_objects_v2.side_effect = _mock_client_error("AccessDenied", "AKIA_SECRET_LEAK")

    config = AWSConfig(enabled=True, region="ap-south-1", s3_bucket="my-bucket")
    service = S3Service(AWSSessionManager(config, clients={"s3": failing_s3}))
    dt = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
    sid = generate_snapshot_id(dt)

    with pytest.raises(Exception) as upload_exc:
        service.upload_json_snapshot(
            snapshot_id=sid,
            payload_json="{}",
            created_at=dt,
        )
    assert getattr(upload_exc.value, "error_code", None) == "aws_service_unavailable"

    with pytest.raises(AWSPermissionDeniedError) as get_exc:
        service.get_snapshot_by_id(sid)
    assert "AKIA_SECRET_LEAK" not in get_exc.value.detail

    with pytest.raises(AWSPermissionDeniedError) as list_exc:
        service.list_recent_snapshots()
    assert "AKIA_SECRET_LEAK" not in list_exc.value.detail


# 3. Missing S3 bucket configuration
def test_missing_s3_bucket_configuration_rejected() -> None:
    settings = _make_settings(aws_integration_enabled=True, aws_s3_bucket=None)
    config = get_aws_config(settings)
    service = S3Service(AWSSessionManager(config))

    with pytest.raises(AWSConfigurationError) as exc_info:
        service.list_recent_snapshots()
    assert exc_info.value.error_code == "aws_s3_bucket_missing"

    app, _ = _build_test_app_with_s3(settings, _InMemoryS3Client())
    original = main_module.get_settings
    try:
        with TestClient(app) as client:
            resp = client.post("/api/cloud/snapshots", json={"source": "live"})
        assert resp.status_code == 500
        assert resp.json()["error_code"] == "aws_s3_bucket_missing"
    finally:
        main_module.get_settings = original


# 4. AWS integration disabled
def test_cloud_snapshot_endpoints_when_aws_disabled() -> None:
    settings = _make_settings(aws_integration_enabled=False, aws_s3_bucket=None)
    app = create_app()
    original = main_module.get_settings
    main_module.get_settings = lambda: settings
    app.dependency_overrides[get_settings] = lambda: settings

    sid = generate_snapshot_id(datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc))
    try:
        with TestClient(app) as client:
            post_resp = client.post("/api/cloud/snapshots", json={"source": "live"})
            list_resp = client.get("/api/cloud/snapshots")
            get_resp = client.get(f"/api/cloud/snapshots/{sid}")

        for resp in (post_resp, list_resp, get_resp):
            assert resp.status_code == 503
            assert resp.json()["error_code"] == "aws_integration_disabled"
    finally:
        main_module.get_settings = original


# 10. Privacy validator & live anonymized end-to-end API (with MongoDB test DB)
def test_privacy_validator_blocks_forbidden_fields() -> None:
    for forbidden_payload in (
        {"requester_name": "Alice"},
        {"nested": [{"phone_number": "99999"}]},
        {"geo": {"latitude": 30.9, "longitude": 75.8}},
        {"_id": "mongo-oid"},
        {"description": "raw message"},
    ):
        with pytest.raises(AWSOperationError) as exc_info:
            validate_snapshot_privacy(forbidden_payload)
        assert exc_info.value.error_code == "aws_snapshot_privacy_violation"


def test_end_to_end_live_snapshot_anonymization_and_retrieval(client: TestClient) -> None:
    # Seed a relief request containing PII and exact coordinates in the isolated test DB
    create_resp = client.post(
        "/api/requests",
        json={
            "requester_name": "Private Citizen Jane Doe",
            "location": "Ludhiana Relief Camp",
            "category": "blankets",
            "quantity": 40,
            "unit": "units",
            "priority": "critical",
            "description": "Private description with phone 9876543210 and email jane@example.com",
            "latitude": 30.901012,
            "longitude": 75.857276,
            "location_source": "manual_verified",
            "location_precision": "exact",
            "location_verified": True,
        },
    )
    assert create_resp.status_code == 201
    created_req_id = create_resp.json()["id"]

    fake_s3 = _InMemoryS3Client()
    settings = _make_settings()
    manager = AWSSessionManager(
        get_aws_config(settings),
        session_factory=lambda **_kw: MagicMock(),
        clients={"s3": fake_s3},
    )

    client.app.dependency_overrides[get_settings] = lambda: settings
    client.app.dependency_overrides[get_aws_session_manager] = lambda: manager

    # Upload live snapshot
    upload_resp = client.post(
        "/api/cloud/snapshots", json={"source": "live", "history_days": 30}
    )
    assert upload_resp.status_code == 201
    upload_body = upload_resp.json()
    assert upload_body["status"] == "uploaded"
    assert upload_body["data_source"] == "live_database"
    assert upload_body["is_demonstration_data"] is False
    assert upload_body["object_key"].startswith("snapshots/raw/")
    assert "frostflow-test-private-bucket" not in upload_resp.text

    snap_id = upload_body["snapshot_id"]
    assert validate_snapshot_id(snap_id) == snap_id

    # List metadata
    list_resp = client.get("/api/cloud/snapshots?limit=10")
    assert list_resp.status_code == 200
    list_body = list_resp.json()
    assert list_body["count"] == 1
    assert list_body["items"][0]["snapshot_id"] == snap_id

    # Retrieve snapshot & verify privacy + aggregates
    get_resp = client.get(f"/api/cloud/snapshots/{snap_id}")
    assert get_resp.status_code == 200
    snap_body = get_resp.json()
    raw_json = get_resp.text
    for forbidden_value in (
        "Private Citizen Jane Doe",
        "9876543210",
        "jane@example.com",
        "Private description",
        created_req_id,
        "30.901012",
        "75.857276",
    ):
        assert forbidden_value not in raw_json

    data_without_privacy_manifest = json.dumps(
        {k: v for k, v in snap_body.items() if k != "privacy"}
    )
    for forbidden_key in (
        "latitude",
        "longitude",
        "sample_request_ids",
        "unlocated_requests",
        "requester_name",
    ):
        assert forbidden_key not in data_without_privacy_manifest

    assert snap_body["total_request_count"] == 1
    assert snap_body["total_demand"] == 40
    assert snap_body["priority_counts"]["critical"] == 1
    assert snap_body["data_source"] == "live_database"
    assert len(snap_body["geographic_aggregates"]) == 1
    assert snap_body["geographic_aggregates"][0]["request_count"] == 1
    assert snap_body["privacy"]["pii_excluded"] is True
    assert snap_body["privacy"]["exact_coordinates_excluded"] is True


# 12. Demonstration dataset snapshot labeling & isolation
def test_demo_snapshot_is_explicitly_labeled_and_excludes_live_geo(
    client: TestClient,
) -> None:
    fake_s3 = _InMemoryS3Client()
    settings = _make_settings()
    manager = AWSSessionManager(
        get_aws_config(settings),
        session_factory=lambda **_kw: MagicMock(),
        clients={"s3": fake_s3},
    )
    client.app.dependency_overrides[get_settings] = lambda: settings
    client.app.dependency_overrides[get_aws_session_manager] = lambda: manager

    upload_resp = client.post(
        "/api/cloud/snapshots", json={"source": "demo", "history_days": 30}
    )
    assert upload_resp.status_code == 201
    upload_body = upload_resp.json()
    assert upload_body["data_source"] == "demonstration_dataset"
    assert upload_body["is_demonstration_data"] is True

    snap_resp = client.get(f"/api/cloud/snapshots/{upload_body['snapshot_id']}")
    assert snap_resp.status_code == 200
    snap = snap_resp.json()
    assert snap["is_demonstration_data"] is True
    assert snap["geographic_aggregates"] is None
    assert snap["regional_hotspots"] is None
    assert snap["regional_shortages"] is None
    assert "geographic_aggregates" in snap["unavailable_sections"]
    # Live inventory shortage must not bleed into demo forecasts
    for cat in snap["forecast_summary"]["categories"]:
        assert cat["potential_shortage"] is None
        assert cat["potential_surplus"] is None


# 13. Schema validation on retrieval & 14. API error responses
def test_cloud_api_rejects_arbitrary_params_and_invalid_stored_schema() -> None:
    fake_s3 = _InMemoryS3Client()
    settings = _make_settings()
    dt = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
    bad_snap_id = generate_snapshot_id(dt)
    fake_s3.put_object(
        Bucket="frostflow-test-private-bucket",
        Key=build_snapshot_object_key(bad_snap_id, dt),
        Body=b'{"unexpected": "invalid-schema"}',
        ContentType="application/json",
    )

    app, _ = _build_test_app_with_s3(settings, fake_s3)
    original = main_module.get_settings
    try:
        with TestClient(app) as client:
            # Extra bucket/key fields forbidden
            extra_resp = client.post(
                "/api/cloud/snapshots",
                json={"bucket": "evil-bucket", "object_key": "evil/key.json"},
            )
            assert extra_resp.status_code == 422

            # Invalid snapshot ID format -> 400
            bad_id_resp = client.get("/api/cloud/snapshots/not-a-valid-id")
            assert bad_id_resp.status_code == 400
            assert bad_id_resp.json()["error_code"] == "aws_invalid_snapshot_id"

            # Missing snapshot -> 404
            missing_id = generate_snapshot_id(datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc))
            not_found_resp = client.get(f"/api/cloud/snapshots/{missing_id}")
            assert not_found_resp.status_code == 404
            assert not_found_resp.json()["error_code"] == "aws_s3_object_not_found"

            # Stored object fails AnalyticsSnapshot schema -> 502
            bad_schema_resp = client.get(f"/api/cloud/snapshots/{bad_snap_id}")
            assert bad_schema_resp.status_code == 502
            assert bad_schema_resp.json()["error_code"] == "aws_snapshot_schema_invalid"
    finally:
        main_module.get_settings = original


# 15. Cloud status endpoint behavior stays intact with S3 configured
def test_cloud_status_endpoint_unchanged_with_s3_configured() -> None:
    settings = _make_settings(
        aws_integration_enabled=True,
        aws_region="ap-south-1",
        aws_s3_bucket="frostflow-private-bucket",
    )
    app, _ = _build_test_app_with_s3(settings, _InMemoryS3Client())
    original = main_module.get_settings
    try:
        with TestClient(app) as client:
            resp = client.get("/api/cloud/status")
        assert resp.status_code == 200
        assert "frostflow-private-bucket" not in resp.text
        body = resp.json()
        assert body["services"]["s3"]["configured"] is True
        assert body["services"]["s3"]["status"] == "configured_unverified"
        assert body["services"]["s3"]["checked"] is False
    finally:
        main_module.get_settings = original

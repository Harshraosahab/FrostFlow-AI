"""Unit tests for the FrostFlow AI AWS Lambda snapshot processor (mocked S3 only)."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

# Ensure standalone Lambda package imports resolve cleanly when run via pytest from repo root.
LAMBDA_DIR = Path(__file__).resolve().parent
if str(LAMBDA_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA_DIR))

from handler import lambda_handler  # noqa: E402

BUCKET = "frostflow-ai-snapshots-365409"
SNAP_ID_1 = "snap-20261218T120000Z-abcdef012345"
SNAP_KEY_1 = f"snapshots/raw/2026/12/18/{SNAP_ID_1}.json"
SNAP_ID_2 = "snap-20261218T130000Z-1234567890ab"
SNAP_KEY_2 = f"snapshots/raw/2026/12/18/{SNAP_ID_2}.json"


def _client_error(code: str, message: str = "err") -> Exception:
    cls = type("ClientError", (Exception,), {})
    exc = cls(message)
    exc.response = {"Error": {"Code": code, "Message": message}}  # type: ignore[attr-defined]
    return exc


def _make_raw_snapshot(
    snapshot_id: str = SNAP_ID_1,
    *,
    is_demo: bool = False,
    schema_version: str = "1.0",
) -> dict[str, Any]:
    return {
        "snapshot_id": snapshot_id,
        "created_at": "2026-12-18T12:00:00+00:00",
        "schema_version": schema_version,
        "data_source": "demonstration_dataset" if is_demo else "live_database",
        "is_demonstration_data": is_demo,
        "date_range": {"start_date": "2026-11-19", "end_date": "2026-12-18"},
        "total_request_count": 4,
        "total_demand": 200,
        "demand_by_category": [
            {
                "category": "blankets",
                "total_demand": 150,
                "request_count": 3,
                "active_days": 2,
                "daily_average": 5.0,
            },
            {
                "category": "food",
                "total_demand": 50,
                "request_count": 1,
                "active_days": 1,
                "daily_average": 1.67,
            },
        ],
        "priority_counts": {"critical": 2, "high": 1, "medium": 1, "low": 0},
        "daily_historical_demand": [
            {"date": "2026-12-17", "total_quantity": 80, "total_request_count": 2},
            {"date": "2026-12-18", "total_quantity": 120, "total_request_count": 2},
        ],
        "forecast_summary": {
            "horizon_days": 7,
            "forecast_period_start": "2026-12-19",
            "forecast_period_end": "2026-12-25",
            "total_historical_demand": 200,
            "total_predicted_demand": 210,
            "overall_reliability": "medium",
            "data_sufficiency_summary": "Baseline available",
            "increasing_demand_categories": ["blankets"],
            "decreasing_demand_categories": [],
            "stable_demand_categories": ["food"],
            "insufficient_data_categories": [],
            "highest_predicted_demand_categories": ["blankets"],
        },
        "geographic_aggregates": None if is_demo else [{"location_key": "ludhiana"}],
        "regional_hotspots": None if is_demo else {"hotspot_count": 1},
        "regional_shortages": None if is_demo else {"shortage_locations_count": 0},
        "unavailable_sections": (
            ["geographic_aggregates", "regional_hotspots", "regional_shortages"] if is_demo else []
        ),
        "privacy": {
            "anonymized": True,
            "pii_excluded": True,
            "exact_coordinates_excluded": True,
            "excluded_fields": ["requester_name", "latitude", "longitude"],
        },
    }


def _s3_event(keys: list[str], *, bucket: str = BUCKET, event_name: str = "ObjectCreated:Put") -> dict[str, Any]:
    return {
        "Records": [
            {
                "eventName": event_name,
                "s3": {
                    "bucket": {"name": bucket},
                    "object": {"key": key},
                },
            }
            for key in keys
        ]
    }


class _FakeS3:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.put_calls: list[dict[str, Any]] = []
        self.deny_processed_get = False
        self.fail_raw_get_code: str | None = None
        self.fail_put_code: str | None = None

    def put_json(self, key: str, payload: dict[str, Any]) -> None:
        self.objects[key] = json.dumps(payload).encode("utf-8")

    def get_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        if self.deny_processed_get and Key.startswith("snapshots/processed/"):
            raise _client_error("AccessDenied", "No GetObject on processed prefix")
        if self.fail_raw_get_code and Key.startswith("snapshots/raw/"):
            raise _client_error(self.fail_raw_get_code, "Read failed")
        if Key not in self.objects:
            raise _client_error("NoSuchKey", "Missing")
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, **kwargs: Any) -> dict[str, Any]:
        if self.fail_put_code:
            raise _client_error(self.fail_put_code, "Write failed")
        self.put_calls.append(kwargs)
        body = kwargs["Body"]
        self.objects[kwargs["Key"]] = body if isinstance(body, bytes) else body.encode("utf-8")
        return {"ETag": '"etag-processed"'}


def test_valid_s3_event_processes_live_snapshot() -> None:
    s3 = _FakeS3()
    s3.put_json(SNAP_KEY_1, _make_raw_snapshot(SNAP_ID_1, is_demo=False))
    raw_before = s3.objects[SNAP_KEY_1]

    res = lambda_handler(_s3_event([SNAP_KEY_1]), s3_client=s3, configured_bucket=BUCKET)
    assert res["processed_count"] == 1
    assert res["failed_count"] == 0
    assert res["skipped_count"] == 0

    out_key = f"snapshots/processed/{SNAP_ID_1}.json"
    assert out_key in s3.objects
    assert s3.objects[SNAP_KEY_1] == raw_before  # raw object untouched
    assert s3.put_calls[0]["ContentType"] == "application/json"

    output = json.loads(s3.objects[out_key].decode("utf-8"))
    assert output["snapshot_id"] == SNAP_ID_1
    assert output["source_object_key"] == SNAP_KEY_1
    assert output["processing_status"] == "completed"
    assert output["schema_version"] == "1.0"
    assert output["data_source"] == "live_database"
    assert output["is_demonstration_data"] is False
    assert output["analytics"]["total_requests"] == 4
    assert output["analytics"]["total_demand"] == 200
    assert output["analytics"]["demand_by_category"][0]["share_of_total_demand_pct"] == 75.0
    assert output["analytics"]["priority_distribution"]["counts"]["critical"] == 2
    assert output["analytics"]["daily_demand_summary"]["peak_day"] == "2026-12-18"
    assert output["analytics"]["forecast_summary"]["available"] is True
    assert output["analytics"]["geographic_availability"]["available"] is True
    assert output["analytics"]["geographic_availability"]["locations_count"] == 1
    assert output["validation_summary"]["valid"] is True


def test_multiple_event_records_handled_independently() -> None:
    s3 = _FakeS3()
    s3.put_json(SNAP_KEY_1, _make_raw_snapshot(SNAP_ID_1))
    s3.objects[SNAP_KEY_2] = b"{bad json"

    res = lambda_handler(
        _s3_event([SNAP_KEY_1, SNAP_KEY_2]),
        s3_client=s3,
        configured_bucket=BUCKET,
    )
    assert res["processed_count"] == 1
    assert res["failed_count"] == 1
    assert f"snapshots/processed/{SNAP_ID_1}.json" in s3.objects
    assert f"snapshots/processed/{SNAP_ID_2}.json" not in s3.objects


def test_url_encoded_s3_object_key_decoded() -> None:
    s3 = _FakeS3()
    s3.put_json(SNAP_KEY_1, _make_raw_snapshot(SNAP_ID_1))
    encoded_key = quote(SNAP_KEY_1, safe="")

    res = lambda_handler(_s3_event([encoded_key]), s3_client=s3, configured_bucket=BUCKET)
    assert res["processed_count"] == 1
    assert res["results"][0]["source_object_key"] == SNAP_KEY_1


def test_recursive_processed_prefix_and_invalid_prefix_blocked() -> None:
    s3 = _FakeS3()
    res = lambda_handler(
        _s3_event([f"snapshots/processed/{SNAP_ID_1}.json", "other/file.json", "snapshots/raw/2026/12/18/bad.txt"]),
        s3_client=s3,
        configured_bucket=BUCKET,
    )
    assert res["processed_count"] == 0
    assert res["failed_count"] == 3
    assert res["results"][0]["error_code"] == "recursive_prefix_blocked"
    assert res["results"][1]["error_code"] == "invalid_prefix"
    assert res["results"][2]["error_code"] == "invalid_suffix"


def test_invalid_json_missing_fields_and_unsupported_schema() -> None:
    s3 = _FakeS3()
    s3.objects[SNAP_KEY_1] = b"not-json{"
    bad_json_res = lambda_handler(_s3_event([SNAP_KEY_1]), s3_client=s3, configured_bucket=BUCKET)
    assert bad_json_res["failed_count"] == 1
    assert bad_json_res["results"][0]["error_code"] == "malformed_json"

    s3.put_json(SNAP_KEY_1, {"snapshot_id": SNAP_ID_1, "schema_version": "1.0"})
    missing_res = lambda_handler(_s3_event([SNAP_KEY_1]), s3_client=s3, configured_bucket=BUCKET)
    assert missing_res["failed_count"] == 1
    assert missing_res["results"][0]["error_code"] == "missing_required_fields"

    s3.put_json(SNAP_KEY_1, _make_raw_snapshot(SNAP_ID_1, schema_version="2.0"))
    schema_res = lambda_handler(_s3_event([SNAP_KEY_1]), s3_client=s3, configured_bucket=BUCKET)
    assert schema_res["failed_count"] == 1
    assert schema_res["results"][0]["error_code"] == "unsupported_schema_version"


def test_missing_source_object() -> None:
    s3 = _FakeS3()
    res = lambda_handler(_s3_event([SNAP_KEY_1]), s3_client=s3, configured_bucket=BUCKET)
    assert res["failed_count"] == 1
    assert res["results"][0]["error_code"] == "source_object_not_found"


def test_idempotent_duplicate_event_and_existing_result_validation() -> None:
    s3 = _FakeS3()
    s3.put_json(SNAP_KEY_1, _make_raw_snapshot(SNAP_ID_1))

    first = lambda_handler(_s3_event([SNAP_KEY_1]), s3_client=s3, configured_bucket=BUCKET)
    assert first["processed_count"] == 1
    assert len(s3.put_calls) == 1

    # Duplicate event skips rewrite cleanly
    second = lambda_handler(_s3_event([SNAP_KEY_1]), s3_client=s3, configured_bucket=BUCKET)
    assert second["processed_count"] == 0
    assert second["skipped_count"] == 1
    assert second["results"][0]["reason"] == "already_processed"
    assert len(s3.put_calls) == 1

    # Corrupt/mismatched existing processed object fails validation instead of skipping
    out_key = f"snapshots/processed/{SNAP_ID_1}.json"
    s3.put_json(
        out_key,
        {
            "snapshot_id": SNAP_ID_2,  # wrong owner!
            "source_object_key": SNAP_KEY_2,
            "schema_version": "1.0",
            "processing_status": "completed",
            "analytics": {},
            "validation_summary": {},
        },
    )
    mismatch = lambda_handler(_s3_event([SNAP_KEY_1]), s3_client=s3, configured_bucket=BUCKET)
    assert mismatch["failed_count"] == 1
    assert mismatch["results"][0]["error_code"] == "existing_result_mismatch"


def test_minimal_iam_without_processed_get_object_still_writes_idempotently() -> None:
    s3 = _FakeS3()
    s3.deny_processed_get = True
    s3.put_json(SNAP_KEY_1, _make_raw_snapshot(SNAP_ID_1))

    first = lambda_handler(_s3_event([SNAP_KEY_1]), s3_client=s3, configured_bucket=BUCKET)
    second = lambda_handler(_s3_event([SNAP_KEY_1]), s3_client=s3, configured_bucket=BUCKET)
    assert first["processed_count"] == 1
    assert second["processed_count"] == 1
    # Canonical single object key, never duplicated
    processed_keys = [k for k in s3.objects if k.startswith("snapshots/processed/")]
    assert processed_keys == [f"snapshots/processed/{SNAP_ID_1}.json"]


def test_s3_read_and_write_failures() -> None:
    s3 = _FakeS3()
    s3.put_json(SNAP_KEY_1, _make_raw_snapshot(SNAP_ID_1))
    s3.fail_raw_get_code = "InternalError"
    read_fail = lambda_handler(_s3_event([SNAP_KEY_1]), s3_client=s3, configured_bucket=BUCKET)
    assert read_fail["failed_count"] == 1
    assert read_fail["results"][0]["error_code"] == "s3_read_failed"

    s3.fail_raw_get_code = None
    s3.fail_put_code = "AccessDenied"
    write_fail = lambda_handler(_s3_event([SNAP_KEY_1]), s3_client=s3, configured_bucket=BUCKET)
    assert write_fail["failed_count"] == 1
    assert write_fail["results"][0]["error_code"] == "s3_write_failed"


def test_demo_snapshot_marks_geographic_unavailable_not_zero() -> None:
    s3 = _FakeS3()
    s3.put_json(SNAP_KEY_1, _make_raw_snapshot(SNAP_ID_1, is_demo=True))

    res = lambda_handler(_s3_event([SNAP_KEY_1]), s3_client=s3, configured_bucket=BUCKET)
    assert res["processed_count"] == 1
    output = json.loads(s3.objects[f"snapshots/processed/{SNAP_ID_1}.json"].decode("utf-8"))
    assert output["data_source"] == "demonstration_dataset"
    assert output["is_demonstration_data"] is True

    geo = output["analytics"]["geographic_availability"]
    assert geo["available"] is False
    assert geo["locations_count"] is None
    assert geo["hotspots_count"] is None
    assert geo["shortage_locations_count"] is None
    assert "geographic_aggregates" in geo["unavailable_sections"]


# --- Part 8.4: SNS Email Notification Integration Tests ---


class _FakeSNS:
    def __init__(self, *, fail_code: str | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail_code = fail_code

    def publish(self, **kwargs: Any) -> dict[str, Any]:
        if self.fail_code:
            raise _client_error(self.fail_code, "AKIA_SECRET_AND_TRACE")
        self.calls.append(kwargs)
        return {"MessageId": f"msg-{len(self.calls)}"}


TEST_SNS_ARN = "arn:aws:sns:ap-south-1:123456789012:frostflow-alerts"


def test_sns_success_notification_on_completed_processing() -> None:
    s3 = _FakeS3()
    sns = _FakeSNS()
    s3.put_json(SNAP_KEY_1, _make_raw_snapshot(SNAP_ID_1, is_demo=True))

    res = lambda_handler(
        _s3_event([SNAP_KEY_1]),
        s3_client=s3,
        configured_bucket=BUCKET,
        sns_client=sns,
        sns_enabled=True,
        sns_topic_arn=TEST_SNS_ARN,
    )
    assert res["processed_count"] == 1
    assert res["results"][0]["notification"]["status"] == "published"
    assert len(sns.calls) == 1

    call = sns.calls[0]
    assert call["TopicArn"] == TEST_SNS_ARN
    assert call["Subject"] == "FrostFlow AI | Snapshot Processing Completed"
    msg = call["Message"]
    assert SNAP_ID_1 in msg
    assert "Demonstration Dataset" in msg
    assert "Schema Version: 1.0" in msg
    assert f"snapshots/processed/{SNAP_ID_1}.json" in msg
    assert "demand_by_category" not in msg  # no raw snapshot payload


def test_sns_failure_notification_preserves_original_error_and_hides_secrets() -> None:
    s3 = _FakeS3()
    sns = _FakeSNS()
    s3.put_json(SNAP_KEY_1, _make_raw_snapshot(SNAP_ID_1))
    s3.fail_raw_get_code = "InternalError"

    res = lambda_handler(
        _s3_event([SNAP_KEY_1]),
        s3_client=s3,
        configured_bucket=BUCKET,
        sns_client=sns,
        sns_enabled=True,
        sns_topic_arn=TEST_SNS_ARN,
    )
    assert res["failed_count"] == 1
    assert res["results"][0]["error_code"] == "s3_read_failed"
    assert res["results"][0]["failure_stage"] == "S3 Read"
    assert res["results"][0]["notification"]["status"] == "published"
    assert len(sns.calls) == 1

    call = sns.calls[0]
    assert call["Subject"] == "FrostFlow AI | Snapshot Processing Failed"
    msg = call["Message"]
    assert SNAP_ID_1 in msg
    assert "Failure Stage: S3 Read" in msg
    assert "Error Classification: s3_read_failed" in msg
    assert "Traceback" not in msg
    assert "AKIA" not in msg


def test_sns_disabled_and_publish_failure_do_not_break_processing() -> None:
    s3 = _FakeS3()
    sns = _FakeSNS()
    s3.put_json(SNAP_KEY_1, _make_raw_snapshot(SNAP_ID_1))

    # Disabled -> zero publishes, processing completes normally
    res_disabled = lambda_handler(
        _s3_event([SNAP_KEY_1]),
        s3_client=s3,
        configured_bucket=BUCKET,
        sns_client=sns,
        sns_enabled=False,
        sns_topic_arn=TEST_SNS_ARN,
    )
    assert res_disabled["processed_count"] == 1
    assert res_disabled["results"][0]["notification"]["status"] == "disabled"
    assert len(sns.calls) == 0

    # Publish permission failure -> processing STILL succeeds
    s3_two = _FakeS3()
    s3_two.put_json(SNAP_KEY_2, _make_raw_snapshot(SNAP_ID_2))
    failing_sns = _FakeSNS(fail_code="AuthorizationError")
    res_fail_sns = lambda_handler(
        _s3_event([SNAP_KEY_2]),
        s3_client=s3_two,
        configured_bucket=BUCKET,
        sns_client=failing_sns,
        sns_enabled=True,
        sns_topic_arn=TEST_SNS_ARN,
    )
    assert res_fail_sns["processed_count"] == 1
    assert res_fail_sns["failed_count"] == 0
    assert res_fail_sns["results"][0]["status"] == "completed"
    assert res_fail_sns["results"][0]["notification"]["status"] == "failed"
    assert res_fail_sns["results"][0]["notification"]["error_code"] == "sns_permission_denied"
    assert f"snapshots/processed/{SNAP_ID_2}.json" in s3_two.objects


def test_duplicate_s3_event_does_not_send_duplicate_sns_notification() -> None:
    s3 = _FakeS3()
    sns = _FakeSNS()
    s3.put_json(SNAP_KEY_1, _make_raw_snapshot(SNAP_ID_1))

    first = lambda_handler(
        _s3_event([SNAP_KEY_1]),
        s3_client=s3,
        configured_bucket=BUCKET,
        sns_client=sns,
        sns_enabled=True,
        sns_topic_arn=TEST_SNS_ARN,
    )
    second = lambda_handler(
        _s3_event([SNAP_KEY_1]),
        s3_client=s3,
        configured_bucket=BUCKET,
        sns_client=sns,
        sns_enabled=True,
        sns_topic_arn=TEST_SNS_ARN,
    )
    assert first["processed_count"] == 1
    assert second["skipped_count"] == 1
    assert second["results"][0]["notification"]["status"] == "skipped"
    assert len(sns.calls) == 1


def test_sns_missing_topic_arn_does_not_break_processing() -> None:
    s3 = _FakeS3()
    sns = _FakeSNS()
    s3.put_json(SNAP_KEY_1, _make_raw_snapshot(SNAP_ID_1))

    res = lambda_handler(
        _s3_event([SNAP_KEY_1]),
        s3_client=s3,
        configured_bucket=BUCKET,
        sns_client=sns,
        sns_enabled=True,
        sns_topic_arn="",
    )
    assert res["processed_count"] == 1
    assert res["results"][0]["notification"]["status"] == "not_configured"
    assert len(sns.calls) == 0

# AWS Cloud Integration: S3 Snapshots, Lambda Processing & SNS Notifications

This document describes the centralized AWS cloud integration, Amazon S3 anonymized snapshot storage, AWS Lambda snapshot processing pipeline, and Amazon SNS email notifications for **FrostFlow AI**.

> **Verification status:** S3 snapshot storage, Lambda snapshot processing, and SNS email notification on **successful** processing have been verified against live AWS resources. **Failure email notifications have not been verified live**, and the FastAPI backend and React frontend are **not deployed to AWS**. Automated repository tests run offline using mocked AWS clients. Keep account IDs, bucket names, topic ARNs, credentials, and personal emails out of public documentation.

---

## 1. Architecture Overview

The AWS integration layer lives under `backend/app/integrations/aws/` and follows the existing FastAPI dependency-injection, configuration, and structured exception-handling patterns:

| Module | Responsibility |
| :--- | :--- |
| `aws_config.py` | Immutable, typed `AWSConfig` dataclass, environment parsing, and validation (never stores raw access keys or secret keys). |
| `aws_session.py` | Centralized `AWSSessionManager` with lazy `boto3` import, reusable session/client creation via the standard AWS credential provider chain, optional named profile support, and mock/client injection for tests. |
| `aws_health.py` | Non-sensitive health reporting (`get_aws_health_status`) that distinguishes disabled, misconfigured, missing credentials, configured-but-unverified, unavailable, and verified STS connectivity states. |
| `exceptions.py` | Domain-specific subclasses of `AppException` (`AWSIntegrationDisabledError`, `AWSConfigurationError`, `AWSCredentialsError`, `AWSPermissionDeniedError`, `AWSServiceUnavailableError`, `AWSOperationError`) and sanitized `translate_aws_error()` mapping. |

### API Surface
- `GET /api/cloud/status` (registered in `backend/app/api/router.py` via `backend/app/api/cloud.py`) returns a `CloudStatusResponse` JSON payload with HTTP `200 OK` even when AWS integration is disabled.
- It performs **no** expensive network calls on each status request and **never** exposes credentials, tokens, profile names, account IDs, or full environment dumps.
- Services (`s3`, `sns`, `lambda`) are never reported as `connected` simply because configuration values exist.

---

## 2. Environment Variables

Safe placeholders are provided in both `.env.example` and `backend/.env.example`:

```env
AWS_INTEGRATION_ENABLED=false
AWS_REGION=ap-south-1
AWS_PROFILE=
AWS_S3_BUCKET=
AWS_SNS_ENABLED=false
AWS_SNS_TOPIC_ARN=
```

| Variable | Default | Required When Enabled | Purpose |
| :--- | :--- | :--- | :--- |
| `AWS_INTEGRATION_ENABLED` | `false` | Optional (defaults to `false`) | Master toggle controlling whether AWS integration is active. |
| `AWS_REGION` | Unset (`None`) | **Yes** | Target AWS region identifier (for example `ap-south-1`). |
| `AWS_PROFILE` | Unset (`None`) | No | Optional named AWS CLI profile for local Windows development. |
| `AWS_S3_BUCKET` | Unset (`None`) | No | Optional private S3 bucket name for anonymized analytics snapshots. |
| `AWS_SNS_ENABLED` | `false` | No | Toggle controlling whether Amazon SNS email notifications are active. |
| `AWS_SNS_TOPIC_ARN` | Unset (`None`) | When `AWS_SNS_ENABLED=true` | Optional SNS topic ARN for processing completion and failure alerts. |

Never place AWS access keys, secret keys, or session tokens in frontend environment files (`frontend/.env`) or commit local `.env` / credential files to Git.

---

## 3. Enabling or Disabling AWS Integration

- **Disable (default, recommended for local dev)**: Leave `AWS_INTEGRATION_ENABLED=false` (or omit it). No `boto3` session or client is ever initialized.
- **Enable**: Copy `backend/.env.example` to `backend/.env` and set:
  ```env
  AWS_INTEGRATION_ENABLED=true
  AWS_REGION=ap-south-1
  ```
  Restart the backend server so `get_settings()` picks up the updated values.

---

## 4. How `boto3` Resolves Credentials

`AWSSessionManager` never hardcodes credentials and never reads `AWS_ACCESS_KEY_ID` or `AWS_SECRET_ACCESS_KEY` directly from application settings. Instead, it delegates to `boto3.Session`, which uses the standard AWS credential provider chain:

1. Environment variables (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`)
2. Shared credential file (`%USERPROFILE%\.aws\credentials`)
3. AWS config file (`%USERPROFILE%\.aws\config`) / named profile (`AWS_PROFILE`)
4. AWS IAM Identity Center (SSO) token cache
5. IAM role credentials (EC2/ECS/Lambda execution role when deployed in AWS)

---

## 5. Configuring an AWS CLI Profile on Windows (PowerShell)

For local development against an AWS sandbox account, configure a named profile using the AWS CLI v2 rather than storing keys inside the repository:

```powershell
# Verify AWS CLI is installed
aws --version

# Create a named profile (stores credentials outside the repo in %USERPROFILE%\.aws\)
aws configure --profile <YOUR_AWS_PROFILE>
# Default region name: ap-south-1
# Default output format: json

# Optional: verify identity manually
aws sts get-caller-identity --profile <YOUR_AWS_PROFILE>
```

Then set only the profile **name** in `backend/.env`:

```env
AWS_INTEGRATION_ENABLED=true
AWS_REGION=ap-south-1
AWS_PROFILE=<YOUR_AWS_PROFILE>
```

If you use AWS IAM Identity Center (SSO), use `aws configure sso --profile <YOUR_AWS_PROFILE>` and `aws sso login --profile <YOUR_AWS_PROFILE>`.

---

## 6. Running Without AWS Credentials

No AWS account, credentials, Docker, or WSL are required to develop or test the local platform:

```powershell
# Backend
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Verify cloud status reports disabled cleanly
Invoke-RestMethod -Uri http://localhost:8000/api/cloud/status

# Run full automated test suite (uses mocked AWS clients; no AWS calls made)
pytest -v
```

---

## 7. Security Protections

- AWS integration defaults to disabled (`false`).
- Zero hardcoded keys, tokens, or secrets in code or `.env.example`.
- `.gitignore` excludes `.env`, `.env.*` (except `.env.example`), `*.pem`, `*.key`, `.aws/`, `aws-credentials*`, and `*_accessKeys.csv`.
- Frontend never reads or receives AWS credentials or secrets.
- `translate_aws_error()` sanitizes botocore/boto3 exception messages so credentials, tokens, account IDs, and local filesystem paths are never leaked in HTTP responses or logs.
- `GET /api/cloud/status` reports `profile_configured`, `s3.configured`, and `sns.configured` booleans without exposing the raw profile name, bucket name, or SNS topic ARN.

---

## 8. Amazon S3 Anonymized Analytics Snapshots

### Module Layout
- `backend/app/integrations/aws/s3_service.py`: Reuses `AWSSessionManager` for lazy `boto3` S3 client access, validating `AWS_S3_BUCKET`, generating UTC snapshot IDs/keys, uploading private JSON snapshots, checking object existence, retrieving snapshots by validated ID, and paginating metadata-only listings (`list_objects_v2`).
- `backend/app/services/cloud_snapshot_service.py`: Builds, validates, and anonymizes demand, forecast, and geographic aggregate snapshots using existing analytics and geo services, with recursive forbidden-field privacy enforcement before upload.

### Object Key Structure
```text
snapshots/raw/YYYY/MM/DD/<snapshot-id>.json
```
- `<snapshot-id>` format: `snap-YYYYMMDDTHHMMSSZ-<12-hex-chars>` (UTC timestamp + random hex suffix).
- `ContentType`: `application/json`.
- Object metadata headers: `snapshot-id`, `schema-version`, `data-source`, `created-at`.
- Encryption: relies on the bucket's configured default server-side encryption (`SSE-S3` or `SSE-KMS`) without hardcoding a conflicting encryption header or setting any public ACL.
- Public access: **never** enabled; public URLs are **never** generated.
- User-supplied bucket names, prefixes, or arbitrary object keys are rejected.

### Anonymized Snapshot Schema (`schema_version: "1.0"`)
Snapshots include aggregated metrics only:
- `snapshot_id`, `created_at` (UTC), `schema_version`, `data_source` (`live_database | demonstration_dataset`), `is_demonstration_data`
- `date_range` (`start_date`, `end_date`)
- `total_request_count`, `total_demand`, `demand_by_category`
- `priority_counts` (`critical`, `high`, `medium`, `low`)
- `daily_historical_demand` (daily totals + per-category aggregates)
- `forecast_summary` (trends, validation metrics, reliability, read-only shortages for `live` mode only)
- `geographic_aggregates`, `regional_hotspots`, `regional_shortages` (included for `live` mode without exact `latitude`/`longitude` or request IDs; explicitly `null` and listed in `unavailable_sections` for `demo` mode)
- `privacy` (`anonymized`, `pii_excluded`, `exact_coordinates_excluded`, `excluded_fields`)

Explicitly excluded fields: `requester_name`, `phone`, `phone_number`, `email`, `email_address`, `address`, `street_address`, `description`, `original_message`, `request_id`, `id`, `_id`, `sample_request_ids`, `unlocated_requests`, `latitude`, `longitude`, `lat`, `lon`, and credential/token fields.

### Snapshot API Endpoints
- `POST /api/cloud/snapshots` — Generates, validates, and uploads a snapshot (`{"source": "live" | "demo", "history_days": 30}`). Returns `503 aws_integration_disabled` when AWS is disabled.
- `GET /api/cloud/snapshots?limit=20&continuation_token=...` — Lists recent snapshot metadata from S3 without downloading object bodies. Because S3 `list_objects_v2` does not return custom metadata headers, `data_source` is populated on upload confirmation and single-snapshot retrieval.
- `GET /api/cloud/snapshots/{snapshot_id}` — Validates the snapshot ID, constructs the expected UTC key, retrieves the JSON snapshot, validates its schema, and returns `404 aws_s3_object_not_found` if missing.

### Recommended Real S3 Bucket Configuration
1. Create a private bucket in your chosen region (e.g. `ap-south-1`).
2. Keep **Block all public access** enabled.
3. Enable default server-side encryption (**SSE-S3** or **SSE-KMS**).
4. Grant the IAM role/user least-privilege access scoped to `snapshots/raw/*`:
   - `s3:PutObject`
   - `s3:GetObject`
   - `s3:ListBucket` (with `s3:prefix` condition `snapshots/raw/*`)
5. Update `backend/.env`:
   ```env
   AWS_INTEGRATION_ENABLED=true
   AWS_REGION=ap-south-1
   AWS_PROFILE=<YOUR_AWS_PROFILE>
   AWS_S3_BUCKET=<YOUR_PRIVATE_S3_BUCKET>
   ```

### Windows PowerShell Examples
```powershell
# Run automated backend tests (uses mocked S3 clients; no real AWS calls)
.\backend\.venv\Scripts\python.exe -m pytest backend/tests -v

# Check status
Invoke-RestMethod -Uri http://localhost:8000/api/cloud/status

# Generate and upload a live anonymized snapshot (requires AWS enabled + S3 bucket configured)
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/cloud/snapshots `
  -ContentType "application/json" `
  -Body '{"source":"live","history_days":30}'

# List recent snapshot metadata
Invoke-RestMethod -Uri "http://localhost:8000/api/cloud/snapshots?limit=20"

# Retrieve a specific snapshot by ID
Invoke-RestMethod -Uri "http://localhost:8000/api/cloud/snapshots/snap-20261218T120000Z-abcdef012345"
```

---

## 9. AWS Lambda Snapshot Processor

An independently deployable Python 3.13 Lambda package lives at [`infrastructure/lambda/snapshot_processor/`](../infrastructure/lambda/snapshot_processor/README.md).

- **Trigger**: S3 `ObjectCreated:*` strictly filtered to prefix `snapshots/raw/` and suffix `.json` (never on `snapshots/processed/`).
- **Output**: `snapshots/processed/<snapshot-id>.json` (`application/json`, bucket default encryption, never overwriting raw objects).
- **Backend Endpoints**:
  - `GET /api/cloud/snapshots/{snapshot_id}/processing-status` — Honest `pending` / `completed` / `failed` status (`404` when raw snapshot itself does not exist).
  - `GET /api/cloud/snapshots/{snapshot_id}/processed` — Retrieves and validates the processed analytics JSON (`404` if not produced yet).
- **Deployment Guide**: See [`infrastructure/lambda/snapshot_processor/README.md`](../infrastructure/lambda/snapshot_processor/README.md) for IAM templates, AWS Console steps, PowerShell CLI commands, verification, troubleshooting, and cleanup.

---

## 10. Amazon SNS Email Notifications

SNS email alerts notify NGO operators when Lambda snapshot processing completes or fails. SNS is **disabled by default** (`AWS_SNS_ENABLED=false`).

### 1. Environment Variables
Add to `.env` / Lambda environment (never hardcode topic ARNs, credentials, or emails):
```env
AWS_SNS_ENABLED=false
AWS_SNS_TOPIC_ARN=
```

### 2. Create the SNS Topic (Mumbai `ap-south-1`)
```powershell
aws sns create-topic `
  --name <TOPIC_NAME> `
  --region ap-south-1 `
  --profile <YOUR_AWS_PROFILE>
```
Save the returned `TopicArn` (`arn:aws:sns:ap-south-1:<ACCOUNT_ID>:frostflow-snapshot-notifications`).
- **Topic type**: Standard (required for email subscriptions).
- **Display name**: `FrostFlow AI` (optional, <= 10 chars recommended for SMS; for email any short label works).
- **Encryption**: Optional SSE with AWS managed KMS key `alias/aws/sns` (note: if KMS is enabled, Lambda also needs `kms:GenerateDataKey` and `kms:Decrypt` on that key).

### 3. Subscribe an Operator Email
```powershell
aws sns subscribe `
  --topic-arn arn:aws:sns:ap-south-1:<ACCOUNT_ID>:<TOPIC_NAME> `
  --protocol email `
  --notification-endpoint operator@example.org `
  --region ap-south-1 `
  --profile <YOUR_AWS_PROFILE>
```

### 4. Confirm the Email Subscription
> **Critical:** An SNS email subscription remains in **`PendingConfirmation`** status until the recipient opens the confirmation email from AWS Notifications and clicks **Confirm subscription**. No alerts will be delivered until confirmation is completed.

Verify subscription state:
```powershell
aws sns list-subscriptions-by-topic `
  --topic-arn arn:aws:sns:ap-south-1:<ACCOUNT_ID>:<TOPIC_NAME> `
  --region ap-south-1 `
  --profile <YOUR_AWS_PROFILE>
```

### 5. Lambda Environment Variables
Update `frostflow-snapshot-processor` (keep existing `SNAPSHOT_BUCKET` and `LOG_LEVEL`):
```powershell
aws lambda update-function-configuration `
  --function-name frostflow-snapshot-processor `
  --environment "Variables={SNAPSHOT_BUCKET=<YOUR_PRIVATE_S3_BUCKET>,LOG_LEVEL=INFO,AWS_SNS_ENABLED=true,AWS_SNS_TOPIC_ARN=arn:aws:sns:ap-south-1:<ACCOUNT_ID>:<TOPIC_NAME>}" `
  --region ap-south-1 `
  --profile <YOUR_AWS_PROFILE>
```
Also include `notifier.py` when zipping the Lambda deployment package!

### 6. Least-Privilege IAM Publishing Policy
Attach [`infrastructure/lambda/snapshot_processor/iam/sns-publish-policy.json`](../infrastructure/lambda/snapshot_processor/iam/sns-publish-policy.json) as an **additional** inline policy on role `<LAMBDA_EXECUTION_ROLE_NAME>` (do **not** modify existing S3 or CloudWatch Logs policies):
```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "PublishSnapshotNotificationsOnly",
      "Effect": "Allow",
      "Action": [
        "sns:Publish"
      ],
      "Resource": "arn:aws:sns:ap-south-1:<ACCOUNT_ID>:frostflow-snapshot-notifications"
    }
  ]
}
```
```powershell
aws iam put-role-policy `
  --role-name <LAMBDA_EXECUTION_ROLE_NAME> `
  --policy-name frostflow-snapshot-sns-publish `
  --policy-document file://infrastructure/lambda/snapshot_processor/iam/sns-publish-policy.json `
  --profile <YOUR_AWS_PROFILE>
```

### 7. Notification Examples
**Success** (`FrostFlow AI | Snapshot Processing Completed`):
```text
A snapshot has been successfully processed.

Application: FrostFlow AI
Event Type: Snapshot Processing Completed
Snapshot ID: snap-20261218T120000Z-abcdef012345
Status: Completed
Data Source: Demonstration Dataset
Schema Version: 1.0
Processed At (UTC): 2026-12-18T12:00:04+00:00
Processed Object: snapshots/processed/snap-20261218T120000Z-abcdef012345.json

This is an automated notification from FrostFlow AI.
```

**Failure** (`FrostFlow AI | Snapshot Processing Failed`):
```text
Snapshot processing failed.

Application: FrostFlow AI
Event Type: Snapshot Processing Failed
Snapshot ID: snap-20261218T120000Z-abcdef012345
Status: Failed
Failure Stage: S3 Read
Error Classification: s3_read_failed
Timestamp (UTC): 2026-12-18T12:00:04+00:00

Inspect the Lambda execution logs and verify s3:GetObject permission on snapshots/raw/*.

This is an automated notification from FrostFlow AI.
```

### 8. Testing & Verification
- **Local automated tests (mocked, no emails sent)**:
  ```powershell
  .\backend\.venv\Scripts\python.exe -m pytest backend/tests infrastructure/lambda/snapshot_processor/test_snapshot_processor.py -v
  ```
- **API notification status check**:
  ```powershell
  Invoke-RestMethod -Uri http://localhost:8000/api/cloud/notifications/status
  ```
- **Live AWS verification (after subscription confirmed)**: publish one test message or upload one test raw snapshot and check inbox + CloudWatch Logs.

### 9. Troubleshooting
- **No email received**: check spam/junk folder and verify subscription is `Confirmed` (not `PendingConfirmation`).
- **`sns_permission_denied` in CloudWatch Logs**: confirm `sns-publish-policy.json` targets the exact topic ARN and is attached to `<LAMBDA_EXECUTION_ROLE_NAME>`.
- **`sns_topic_missing` / `sns_topic_invalid`**: confirm `AWS_SNS_TOPIC_ARN` matches `arn:aws:sns:<region>:<12-digit-account>:<topic-name>`.
- **Duplicate events**: skipped valid `already_processed` events intentionally do **not** send duplicate success emails.

### 10. Cost & Security Considerations
- **Cost**: Amazon SNS email notifications include a free tier of 1,000 emails/month (standard pricing is very low thereafter); keeping `AWS_SNS_ENABLED=false` locally avoids unintended publishes.
- **Security**: Never commit topic ARNs, emails, or credentials; `GET /api/cloud/notifications/status` never returns the full topic ARN or account ID; notifications never include raw snapshots, PII, credentials, or stack traces.

# FrostFlow AI — Lambda Snapshot Processor (`frostflow-snapshot-processor`)

Independently deployable AWS Lambda function that processes newly uploaded anonymized raw snapshots from `snapshots/raw/` and writes aggregated analytics JSON to `snapshots/processed/<snapshot-id>.json`.

> **Status:** S3 snapshot storage, Lambda snapshot processing, and SNS email notification on **successful** processing have been verified live in AWS. **Failure email notifications have not been verified live.** Replace placeholders (`<YOUR_PRIVATE_S3_BUCKET>`, `<YOUR_AWS_PROFILE>`, `<ACCOUNT_ID>`, `<TOPIC_NAME>`) before running commands.

---

## 1. Configuration

| Setting | Value |
| :--- | :--- |
| Function name | `frostflow-snapshot-processor` |
| Runtime | **Python 3.13** (`python3.13`) |
| Handler | `handler.lambda_handler` |
| Architecture | `x86_64` (or `arm64`) |
| Timeout | `30` seconds (recommended) |
| Memory | `256` MB (recommended) |
| Dependencies | Python stdlib only (`boto3` is pre-installed in AWS Lambda Python 3.13) |

### Environment Variables
| Name | Example Value | Purpose |
| :--- | :--- | :--- |
| `SNAPSHOT_BUCKET` | `<YOUR_PRIVATE_S3_BUCKET>` | Expected private S3 bucket name (events from other buckets are rejected) |
| `LOG_LEVEL` | `INFO` | Logging verbosity |
| `AWS_SNS_ENABLED` | `false` | Optional toggle for SNS email notifications |
| `AWS_SNS_TOPIC_ARN` | *(empty)* | Optional SNS topic ARN when `AWS_SNS_ENABLED=true` |

Do **not** set `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, or `AWS_SESSION_TOKEN` in Lambda environment variables. AWS Lambda automatically injects temporary credentials from its execution role. (AWS also sets `AWS_REGION` automatically.)

---

## 2. IAM Execution Role (Least Privilege)

Policy templates are included in [`iam/`](./iam/):
- [`iam/trust-policy.json`](./iam/trust-policy.json) — Allows `lambda.amazonaws.com` to assume the role.
- [`iam/execution-policy.json`](./iam/execution-policy.json) — Restricts permissions strictly to:
  - `s3:GetObject` on `arn:aws:s3:::<YOUR_PRIVATE_S3_BUCKET>/snapshots/raw/*`
  - `s3:PutObject` on `arn:aws:s3:::<YOUR_PRIVATE_S3_BUCKET>/snapshots/processed/*`
  - CloudWatch Logs (`logs:CreateLogGroup`, `logs:CreateLogStream`, `logs:PutLogEvents`) for `/aws/lambda/frostflow-snapshot-processor:*`

> **Note on idempotency:** With the strict minimal policy above (no `s3:GetObject` on `snapshots/processed/*`), Lambda detects `AccessDenied` on the existing-object read check and performs a deterministic idempotent `PutObject` to the single canonical key `snapshots/processed/<snapshot-id>.json` (zero duplicate objects). If you additionally want Lambda to **skip rewriting** when a valid result already exists, explicitly grant `s3:GetObject` on `arn:aws:s3:::<YOUR_PRIVATE_S3_BUCKET>/snapshots/processed/*`.

Never attach `AdministratorAccess`, public S3 policies, wildcard bucket access, or `s3:DeleteObject` permissions.

---

## 3. Packaging & Deployment (Windows PowerShell + AWS CLI)

Run only after approving real AWS deployment.

### Step A: Create the IAM Role & Inline Policy
```powershell
$PROFILE = "<YOUR_AWS_PROFILE>"
$REGION  = "ap-south-1"
$ROLE    = "frostflow-snapshot-processor-role"

aws iam create-role `
  --role-name $ROLE `
  --assume-role-policy-document file://infrastructure/lambda/snapshot_processor/iam/trust-policy.json `
  --profile $PROFILE

aws iam put-role-policy `
  --role-name $ROLE `
  --policy-name frostflow-snapshot-processor-least-priv `
  --policy-document file://infrastructure/lambda/snapshot_processor/iam/execution-policy.json `
  --profile $PROFILE
```

### Step B: Package Lambda Code (excluding tests & IAM templates)
```powershell
$STAGE = Join-Path $env:TEMP "frostflow_lambda_pkg"
if (Test-Path $STAGE) { Remove-Item -Recurse -Force $STAGE }
New-Item -ItemType Directory -Path $STAGE | Out-Null

Copy-Item infrastructure/lambda/snapshot_processor/handler.py $STAGE
Copy-Item infrastructure/lambda/snapshot_processor/notifier.py $STAGE
Copy-Item infrastructure/lambda/snapshot_processor/validator.py $STAGE
Copy-Item infrastructure/lambda/snapshot_processor/processor.py $STAGE
Copy-Item infrastructure/lambda/snapshot_processor/storage.py $STAGE

$ZIP = Join-Path $env:TEMP "frostflow_snapshot_processor.zip"
if (Test-Path $ZIP) { Remove-Item -Force $ZIP }
Compress-Archive -Path "$STAGE/*" -DestinationPath $ZIP
```

### Step C: Create the Lambda Function
```powershell
$ACCOUNT_ID = aws sts get-caller-identity --query Account --output text --profile $PROFILE
$ROLE_ARN   = "arn:aws:iam::${ACCOUNT_ID}:role/$ROLE"

aws lambda create-function `
  --function-name frostflow-snapshot-processor `
  --runtime python3.13 `
  --handler handler.lambda_handler `
  --role $ROLE_ARN `
  --zip-file fileb://$ZIP `
  --timeout 30 `
  --memory-size 256 `
  --environment "Variables={SNAPSHOT_BUCKET=<YOUR_PRIVATE_S3_BUCKET>,LOG_LEVEL=INFO}" `
  --region $REGION `
  --profile $PROFILE
```

### Step D: Grant S3 Permission to Invoke Lambda
```powershell
aws lambda add-permission `
  --function-name frostflow-snapshot-processor `
  --statement-id AllowS3InvokeRawSnapshots `
  --action lambda:InvokeFunction `
  --principal s3.amazonaws.com `
  --source-arn arn:aws:s3:::<YOUR_PRIVATE_S3_BUCKET> `
  --source-account $ACCOUNT_ID `
  --region $REGION `
  --profile $PROFILE
```

### Step E: Configure S3 Event Notification (STRICT Prefix + Suffix Filter)
1. Replace `<ACCOUNT_ID>` in [`iam/s3-notification.json`](./iam/s3-notification.json).
2. Confirm the rules are **strictly**:
   - Event: `s3:ObjectCreated:*`
   - Prefix: `snapshots/raw/`
   - Suffix: `.json`
   - **NEVER** configure the trigger without a prefix filter or on `snapshots/processed/` (that would cause infinite recursion).
3. Apply:
```powershell
aws s3api put-bucket-notification-configuration `
  --bucket <YOUR_PRIVATE_S3_BUCKET> `
  --notification-configuration file://infrastructure/lambda/snapshot_processor/iam/s3-notification.json `
  --region $REGION `
  --profile $PROFILE
```

---

## 4. AWS Console Alternative

1. **IAM → Roles → Create role** → Trusted entity: **AWS service → Lambda** → Attach inline policy from `iam/execution-policy.json` → Name `frostflow-snapshot-processor-role`.
2. **Lambda → Create function** → Author from scratch → Name `frostflow-snapshot-processor` → Runtime **Python 3.13** → Use existing role `frostflow-snapshot-processor-role`.
3. Upload the zip containing `handler.py`, `validator.py`, `processor.py`, `storage.py`.
4. Set Handler to `handler.lambda_handler`, Timeout to `30s`, Memory to `256 MB`.
5. **Configuration → Environment variables**: add `SNAPSHOT_BUCKET=<YOUR_PRIVATE_S3_BUCKET>` and `LOG_LEVEL=INFO`.
6. **S3 → `<YOUR_PRIVATE_S3_BUCKET>` → Properties → Event notifications → Create**:
   - Prefix: `snapshots/raw/`
   - Suffix: `.json`
   - Event types: **All object create events (`s3:ObjectCreated:*`)**
   - Destination: **Lambda function → `frostflow-snapshot-processor`**.

---

## 5. Updating Code
```powershell
# Re-package $ZIP using Step B, then:
aws lambda update-function-code `
  --function-name frostflow-snapshot-processor `
  --zip-file fileb://$ZIP `
  --region ap-south-1 `
  --profile <YOUR_AWS_PROFILE>
```

---

## 6. Verification & Troubleshooting
1. Upload a single test raw snapshot via the **Cloud Snapshots** UI (`/cloud`) or `POST /api/cloud/snapshots`.
2. Check **CloudWatch Logs** → `/aws/lambda/frostflow-snapshot-processor` for `"Processed snapshot <id> -> snapshots/processed/<id>.json."`.
3. Check the backend endpoints:
   ```powershell
   Invoke-RestMethod -Uri "http://localhost:8000/api/cloud/snapshots/<snapshot-id>/processing-status"
   Invoke-RestMethod -Uri "http://localhost:8000/api/cloud/snapshots/<snapshot-id>/processed"
   ```
4. Common issues:
   - `AccessDenied` reading raw snapshot: verify `SNAPSHOT_BUCKET` and raw prefix ARN in `execution-policy.json`.
   - `unsupported_schema_version`: confirm raw snapshot has `schema_version: "1.0"`.
   - Processed status stays `pending`: check S3 event notification prefix/suffix filter and CloudWatch Logs for invocation errors.
   - `existing_result_mismatch`: do not overwrite mismatched processed objects manually; inspect the object contents first.

---

## 7. Cleanup
```powershell
# Remove S3 event notifications
aws s3api put-bucket-notification-configuration `
  --bucket <YOUR_PRIVATE_S3_BUCKET> `
  --notification-configuration '{}' `
  --region ap-south-1 `
  --profile <YOUR_AWS_PROFILE>

# Delete Lambda function
aws lambda delete-function `
  --function-name frostflow-snapshot-processor `
  --region ap-south-1 `
  --profile <YOUR_AWS_PROFILE>

# Delete IAM inline policy & role
aws iam delete-role-policy `
  --role-name frostflow-snapshot-processor-role `
  --policy-name frostflow-snapshot-processor-least-priv `
  --profile <YOUR_AWS_PROFILE>

aws iam delete-role `
  --role-name frostflow-snapshot-processor-role `
  --profile <YOUR_AWS_PROFILE>
```

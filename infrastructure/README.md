# Infrastructure

This directory holds AWS serverless processor code, IAM policy templates, and deployment documentation for FrostFlow AI.

## Current Status

- **AWS integration foundation & S3 snapshot storage** are implemented in `backend/app/integrations/aws/`.
- **AWS Lambda snapshot processor** (`frostflow-snapshot-processor`, Python 3.13) is implemented under [`infrastructure/lambda/snapshot_processor/`](./lambda/snapshot_processor/README.md) with least-privilege IAM policy templates and unit tests. Live S3 snapshot storage, Lambda processing, and SNS email notification on successful processing are verified; failure email notifications have not been verified live.
- See [docs/aws-integration.md](../docs/aws-integration.md) for environment variables, credential provider chain behavior, and local Windows setup.

## Planned AWS Target Architecture (Not Yet Deployed)

- **AWS Lambda & Amazon API Gateway**: Serverless API hosting for the FastAPI backend.
- **Amazon DynamoDB**: Operational storage for relief requests, inventory records, and allocation plans.
- **Amazon S3**: Storage for historical weather/relief datasets and trained forecasting model artifacts.
- **Amazon EventBridge**: Scheduled demand forecasting runs and asynchronous event routing.
- **Amazon SNS**: Urgent dispatch and threshold alert notifications for relief coordinators.
- **Amazon Bedrock**: Emergency request classification and structured triage reasoning.

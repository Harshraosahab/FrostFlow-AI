# Infrastructure

This directory will hold infrastructure-as-code definitions and deployment configuration for later phases of FrostFlow AI.

## Current Status (Part 1)

No AWS resources are provisioned or configured in Part 1. The application runs locally on Windows using Uvicorn and Vite.

## Planned AWS Target Architecture (Future Phases)

- **AWS Lambda & Amazon API Gateway**: Serverless API hosting for the FastAPI backend.
- **Amazon DynamoDB**: Operational storage for relief requests, inventory records, and allocation plans.
- **Amazon S3**: Storage for historical weather/relief datasets and trained forecasting model artifacts.
- **Amazon EventBridge**: Scheduled demand forecasting runs and asynchronous event routing.
- **Amazon SNS**: Urgent dispatch and threshold alert notifications for relief coordinators.
- **Amazon Bedrock**: Emergency request classification and structured triage reasoning.

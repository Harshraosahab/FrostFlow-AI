# FrostFlow AI

**Humanitarian winter-relief demand intelligence and resource allocation platform — built for WINTER HACKS.**

FrostFlow AI helps winter-relief coordinators turn unstructured aid requests into structured records, track warehouse stock without double-counting reserved supplies, prioritize allocations deterministically, inspect regional demand on an interactive map, and optionally archive anonymized analytics snapshots to Amazon S3 for serverless processing and email alerting.

> **Local-first status:** All core relief operations run locally on Windows using React, FastAPI, and MongoDB — no AWS account, Docker, or WSL is required. AWS integration defaults to disabled (`AWS_INTEGRATION_ENABLED=false`, `AWS_SNS_ENABLED=false`).

---

## Table of Contents

1. [Project Overview & Humanitarian Problem](#1-project-overview--humanitarian-problem)
2. [Solution & Key Features](#2-solution--key-features)
3. [Technology Stack](#3-technology-stack)
4. [Architecture Overview](#4-architecture-overview)
5. [AI Request Classification & Demand Forecasting](#5-ai-request-classification--demand-forecasting)
6. [Inventory Management & Intelligent Resource Allocation](#6-inventory-management--intelligent-resource-allocation)
7. [Geospatial Demand Visualization](#7-geospatial-demand-visualization)
8. [AWS Integration (S3, Lambda & SNS)](#8-aws-integration-s3-lambda--sns)
9. [Local Windows Setup](#9-local-windows-setup)
10. [Environment Variable Configuration](#10-environment-variable-configuration)
11. [API & Documentation References](#11-api--documentation-references)
12. [Testing & Verified Results](#12-testing--verified-results)
13. [Screenshots](#13-screenshots)
14. [Privacy, Security & Demonstration-Data Limitations](#14-privacy-security--demonstration-data-limitations)
15. [Future Improvements](#15-future-improvements)

---

## 1. Project Overview & Humanitarian Problem

During severe winter events, relief teams often coordinate urgent requests arriving as free-text messages across fragmented channels. Without a shared operational view, teams face three recurring problems:

- **Slow, error-prone intake:** Urgency, supply category, quantity, and location are buried inside prose messages, making triage inconsistent and risking missed or duplicated records.
- **Poor stock visibility and double allocation:** Physical warehouse stock can be committed to multiple requests when reservations are tracked informally rather than enforced at the database level.
- **Limited foresight and regional clarity:** Coordinators lack short-horizon demand trends, explicit indicators of data scarcity, and a reliable view of which locations face shortages versus unverified coordinates.

FrostFlow AI was built for **WINTER HACKS** to address these workflows in a single, auditable web application that degrades honestly when data, coordinates, or cloud integrations are missing rather than fabricating values.

---

## 2. Solution & Key Features

| Module | Route / Prefix | Capability | Availability |
| :--- | :--- | :--- | :--- |
| **Overview Dashboard** | `/` | Live request/inventory metrics, priority breakdown, recent requests, backend/MongoDB status, and clearly labeled trend preview | Local (runs out of the box) |
| **Relief Requests & AI Intake** | `/requests`, `/api/requests`, `/api/ai` | Full CRUD, search/filter/pagination, plus deterministic NLP extraction assistant with human-review warnings and idempotent creation | Local |
| **Inventory Management** | `/inventory`, `/api/inventory` | Full CRUD with stock invariant enforcement (`0 <= reserved <= available`) and derived stock status | Local |
| **Intelligent Resource Allocation** | `/allocation`, `/api/allocations` | Read-only 100-point priority/wait/coverage scoring, atomic conditional stock reservation, idempotent commit, compensation recovery, and release history | Local |
| **Demand Analytics & Forecasting** | `/analytics`, `/api/analytics` | Daily history aggregation, 7-day forecast (`RandomForestRegressor` vs. rolling-average baseline), chronological validation, read-only inventory comparison, and isolated `?source=demo` preview | Local |
| **Geographic Intelligence** | `/geo`, `/api/geo` | Interactive Leaflet/OpenStreetMap map, cached rate-limited Nominatim geocoding candidates, manual verification, hotspot scoring, and location-matched shortages | Local (Nominatim requires internet) |
| **Cloud Snapshots & Processing** | `/cloud`, `/api/cloud` | Anonymized S3 raw snapshots, Lambda processed analytics package (`python3.13`), processing-status checks, and SNS email notification integration | Local code + mocked tests; live AWS requires configuration & deployment |

---

## 3. Technology Stack

Verified directly against [frontend/package.json](frontend/package.json), [backend/requirements.txt](backend/requirements.txt), and the Lambda processor package:

- **Frontend:** React 19, Vite 6, JavaScript (ES modules), React Router 7, CSS Modules, Fetch API, Leaflet 1.9 (`react-leaflet` 5)
- **Backend:** Python 3.11+ (tested on 3.14.0), FastAPI (`>=0.115.0`), Pydantic v2 (`>=2.10.0`), Uvicorn (`>=0.32.0`), `python-dotenv`, `httpx`
- **Database:** MongoDB via PyMongo official `AsyncMongoClient` (`pymongo>=4.11.0`, `dnspython>=2.7.0`)
- **AI / Analytics:** Custom deterministic hybrid rule-and-lexicon NLP classifier (no paid LLM API required), NumPy (`>=2.1.0`), Pandas (`>=2.2.0`), scikit-learn (`>=1.6.0`)
- **AWS Integration:** `boto3` (`>=1.35.0`), Amazon S3 (private encrypted snapshots), AWS Lambda (Python 3.13 stdlib + managed runtime `boto3`), Amazon SNS (standard topic email alerts)
- **Testing:** Pytest (`>=8.3.0`) with isolated MongoDB test database (`frostflow_ai_test`) and mocked AWS clients

---

## 4. Architecture Overview

```mermaid
flowchart TD
    User["Relief Coordinator (Browser)"] --> SPA["React + Vite SPA (frontend/)"]
    SPA -->|"Fetch API /api/*"| API["FastAPI + Uvicorn (backend/app/)"]

    subgraph Core["Local Core Operations"]
        API --> AI["Hybrid NLP Classifier (app/ai/)"]
        API --> ML["Demand Forecaster (app/ml/)"]
        API --> Alloc["Allocation Engine (app/services/)"]
        API --> Geo["Geo & Hotspot Service (app/services/)"]
        API --> DB["MongoDB (frostflow_ai)"]
    end

    Geo -->|"Rate-limited lookup (1.05s)"| Nom["OpenStreetMap Nominatim"]

    subgraph Cloud["Optional AWS Pipeline"]
        API -->|"boto3 (when enabled)"| S3Raw["Amazon S3 (snapshots/raw/YYYY/MM/DD/)"]
        S3Raw -->|"ObjectCreated *.json trigger"| Lambda["AWS Lambda (frostflow-snapshot-processor)"]
        Lambda -->|"Validated analytics"| S3Proc["Amazon S3 (snapshots/processed/)"]
        Lambda -->|"Success / Failure alert (when enabled)"| SNS["Amazon SNS (Email Topic)"]
        API -->|"Read status & results"| S3Proc
    end
```

### Repository Structure

```text
FrostFlow AI/
├── frontend/
│   ├── public/                          # favicon.svg
│   └── src/
│       ├── assets/                      # frostflow-mark.svg
│       ├── components/                  # Tables, modals, badges, charts, ReliefMap, AiRequestAssistant
│       ├── data/                        # Constants & isolated sample display helpers
│       ├── hooks/                       # useBackendHealth
│       ├── layouts/                     # Responsive DashboardLayout
│       ├── pages/                       # 7 pages: Overview, ReliefRequests, Inventory,
│       │                                # ResourceAllocation, DemandAnalytics,
│       │                                # GeographicIntelligence, CloudSnapshots
│       ├── services/                    # apiClient.js + domain service modules
│       └── styles/                      # tokens.css, global.css, Workspace.module.css
├── backend/
│   ├── app/
│   │   ├── ai/classifier.py             # hybrid_rule_lexicon_v1 NLP extractor
│   │   ├── api/                         # Routers: health, requests, inventory, allocations,
│   │   │                                # ai, analytics, geo, cloud
│   │   ├── core/                        # config.py, database.py, exceptions.py
│   │   ├── integrations/aws/            # aws_config, aws_session, aws_health,
│   │   │                                # s3_service, sns_service, exceptions
│   │   ├── ml/                          # aggregator.py, forecaster.py, demo_dataset.py
│   │   ├── schemas/                     # Pydantic v2 models & validation rules
│   │   ├── services/                    # Business logic, allocation, geo, geocoding, snapshots
│   │   └── main.py                      # FastAPI factory, CORS, MongoDB lifespan
│   ├── tests/                           # 85 Pytest tests (isolated DB + mocked AWS)
│   ├── .env.example
│   └── requirements.txt
├── infrastructure/
│   ├── README.md
│   └── lambda/snapshot_processor/       # Standalone Python 3.13 Lambda package
│       ├── handler.py                   # S3 ObjectCreated entry point
│       ├── validator.py                 # Key, recursion & schema v1.0 validation
│       ├── processor.py                 # Pure-stdlib analytics aggregation
│       ├── storage.py                   # Lazy boto3 S3 read/write & idempotency
│       ├── notifier.py                  # Optional SNS success/failure publisher
│       ├── test_snapshot_processor.py   # 15 standalone mocked Lambda unit tests
│       ├── iam/                         # Least-privilege IAM & S3 notification JSON templates
│       └── README.md                    # AWS Console & PowerShell CLI deployment guide
├── docs/
│   ├── architecture.md                  # System, MongoDB & service architecture
│   ├── api-contracts.md                 # Full REST endpoint & error contracts
│   └── aws-integration.md               # AWS foundation, S3, Lambda & SNS guide
├── ml/                                  # Placeholder directory for future offline ML pipelines
├── .env.example
├── .gitignore
└── README.md
```

---

## 5. AI Request Classification & Demand Forecasting

### AI Request Classification (`backend/app/ai/classifier.py`)
- Implements `hybrid_rule_lexicon_v1`, a deterministic, explainable weighted-lexicon and rule-based NLP classifier requiring **no external paid API keys**.
- Extracts structured items, quantities, units, locations, and priority tiers across **8 fine-grained categories** (`Blankets`, `Food`, `Clothing`, `Medical Supplies`, `Drinking Water`, `Shelter`, `Hygiene Kits`, `Other`) mapped to the 5 database categories (`blankets`, `food`, `winter_clothing`, `medical_kits`, `other`).
- Context guards avoid misclassifying phrasing such as `"at a shelter in Ludhiana"` as a shelter-kit request. Non-supply counts (`families`, `days`, `Sector`, `Ward`) are filtered out.
- Never invents missing quantities or locations. Computes weighted confidence (`0.30 × category + 0.25 × quantity + 0.25 × location + 0.20 × priority`) and sets `needs_review: true` when fields are missing, ambiguous, conflicting, categorized as `Other`, or below the `0.75` threshold.
- `POST /api/ai/classify` performs a dry run; `POST /api/ai/classify-and-create` supports `Idempotency-Key` / `idempotency_key` backed by a partial unique index in MongoDB to prevent duplicate records on retries.

### Demand Forecasting (`backend/app/ml/aggregator.py`, `forecaster.py`)
- Aggregates `pending`, `approved`, and `fulfilled` requests into a contiguous daily Pandas grid per category (explicitly preserving zero-demand days and excluding `rejected`, soft-deleted, duplicate, or malformed records).
- Engineers causal features strictly from past observations (`day_of_week`, `day_of_month`, `month`, `lag_1`, `lag_7`, `rolling_mean_7`, `rolling_std_7`, `recent_trend_3d`) with no future data leakage.
- Enforces configurable minimum data guards (`FORECAST_MIN_ACTIVE_DAYS=3`, `FORECAST_MIN_OBSERVATIONS=3`, `FORECAST_MIN_ML_DAYS=14`). Sparse categories explicitly return `insufficient_data` rather than fabricated projections.
- Evaluates a scikit-learn `RandomForestRegressor` against a 7-day rolling-average baseline using chronological out-of-sample MAE and RMSE, selecting the ML model only when `ml_mae <= baseline_mae`. Predictions are clamped `>= 0`.
- Compares 7-day predicted demand against unreserved stock in read-only mode. Cached in memory for `FORECAST_CACHE_TTL_SECONDS` (default `60s`), invalidated on mutations, and bypassable with `?refresh=true`.
- `?source=demo` activates an isolated 28-day synthetic demonstration dataset (`demo_dataset.py`) that is never inserted into MongoDB.

---

## 6. Inventory Management & Intelligent Resource Allocation

### Stock Accounting (`backend/app/schemas/inventory.py`)
- Every inventory item tracks:
  - `available_quantity`: Total physical units on hand (`>= 0`).
  - `reserved_quantity`: Units committed to active allocations (`0 <= reserved_quantity <= available_quantity`).
  - `unreserved_quantity`: Computed `available_quantity - reserved_quantity` so reserved stock is never counted twice.
  - `stock_status`: Derived from unreserved stock (`out_of_stock` at `0`, `low_stock` at `<= 100`, `in_stock` above `100`).

### Allocation Engine (`backend/app/services/allocation_engine.py`, `allocation_service.py`)
- **Read-only scoring (`POST /api/allocations/recommend`):** Deterministic 100-point score combining:
  - Priority weight (`0–60`): `critical = 60`, `high = 40`, `medium = 24`, `low = 10`.
  - Waiting time bonus (`0–15`): `min(15.0, waiting_hours × 0.25)`.
  - Stock coverage bonus (`0–25`): `25.0` when matching category unreserved stock covers the full request; proportional partial score (`<= 15.0`) when stock is short; `0.0` when ineligible or already allocated.
  - Outcomes: `recommended`, `insufficient_stock`, `already_allocated`, `not_eligible`. Does not fabricate GPS distances.
- **Standalone MongoDB concurrency safety (`POST /api/allocations/commit`):** Works without replica-set multi-document transactions by combining:
  - Partial unique indexes on `idempotency_key` and active `request_id` (`reserving`, `reserved`, `approved`).
  - Atomic conditional `inventory.find_one_and_update` using `$expr` to verify `available_quantity - reserved_quantity >= allocated_quantity`, incrementing `reserved_quantity`, and recording a per-allocation `active_reservations.<token>`.
  - Token-scoped compensation (`_compensate_inventory_reservation`) and stale-intent recovery (`recover_incomplete_allocations`).
- **Release (`POST /api/allocations/{id}/release`):** Transitions `reserved` → `releasing` → `released`, restores exact reserved stock, prevents double-release, and retains the audit record without mutating `relief_requests.status`.

---

## 7. Geospatial Demand Visualization

- **Data model & provenance:** Extends `relief_requests` with optional `location_text`, `normalized_location`, `latitude`, `longitude`, `location_source` (`manual_verified | geocoding_provider | imported_verified | not_geocoded`), `location_precision` (`exact | locality | city | district | unknown`), `location_verified`, and `geocoded_at`. Invalid, non-finite, or unpaired coordinates are rejected with `422`.
- **Rate-limited geocoding (`POST /api/geo/geocode`):** Queries OpenStreetMap Nominatim with an identifying `User-Agent`, enforces a `>= 1.05s` interval between outbound calls, caches outcomes in memory (`1h` for lookups, `60s` for failures), and flags multiple matches as `ambiguous: true` for human review rather than assigning silently.
- **Deterministic hotspot scoring (`GET /api/geo/hotspots`):** `0–100` score across volume (`0–30`), quantity (`0–25`), severity (`0–35`), and growth trend (`0–10`). Areas with fewer than `GEO_HOTSPOT_MIN_REQUESTS` (default `2`) are never flagged as hotspots; default score threshold is `45.0`.
- **Defensible shortage comparisons (`GET /api/geo/shortages`):** Compares regional demand only against inventory items whose `location` explicitly matches the request's `normalized_location`; unmatched locations honestly report `supply_info_unavailable`.
- **Interactive Relief Map (`/geo`):** Built with Leaflet and OpenStreetMap tiles. `/api/geo/map-data` separates plottable finite-coordinate `markers` from `unlocated_requests` so requests lacking coordinates are never assigned invented map positions.

---

## 8. AWS Integration (S3, Lambda & SNS)

AWS modules are optional, centralized under [backend/app/integrations/aws/](backend/app/integrations/aws/), and **disabled by default**.

| Component | What Is Implemented in This Repo | Configuration / Deployment Requirement |
| :--- | :--- | :--- |
| **AWS Cloud Foundation** | Typed `AWSConfig`, lazy `AWSSessionManager` (standard boto3 credential chain + optional Windows profile), sanitized `AppException` subclasses, and `GET /api/cloud/status` | Disabled locally by default; never imports `boto3` when `AWS_INTEGRATION_ENABLED=false` |
| **Amazon S3 Snapshots** | `S3Service`, anonymized `AnalyticsSnapshot` (schema v1.0), recursive PII/coordinate blocker, UTC keys `snapshots/raw/YYYY/MM/DD/<snapshot-id>.json`, paginated metadata-only listing, and `/api/cloud/snapshots` API + `/cloud` UI | Verified live against private S3 storage with default encryption & least-privilege IAM (requires local AWS config) |
| **AWS Lambda Processor** | Standalone Python 3.13 package in [infrastructure/lambda/snapshot_processor/](infrastructure/lambda/snapshot_processor/) (`handler.py`, `validator.py`, `processor.py`, `storage.py`, `notifier.py`), IAM & S3 filter templates, and `/processed` + `/processing-status` API routes | Verified live with `s3:ObjectCreated:*` trigger restricted to prefix `snapshots/raw/` and suffix `.json` (never `snapshots/processed/`). Writes `snapshots/processed/<snapshot-id>.json` |
| **Amazon SNS Email Alerts** | Backend `SNSService`, `GET /api/cloud/notifications/status`, Lambda `notifier.py` (success/failure formatting, safe failure handling, no duplicate notifications on skipped events), IAM policy template, and status panel on `/cloud` | Disabled locally by default (`AWS_SNS_ENABLED=false`). Success email notification verified live via a confirmed subscription; **failure email notifications have not been verified live** |

> **AWS verification scope:** Live AWS execution has been verified for private S3 snapshot storage, Lambda snapshot processing, and SNS email notification on **successful** processing. Failure email notifications have **not** been verified live, and the FastAPI backend and React frontend are **not** deployed to AWS. All automated repository tests run offline using mocked AWS clients. See [docs/aws-integration.md](docs/aws-integration.md) and [infrastructure/lambda/snapshot_processor/README.md](infrastructure/lambda/snapshot_processor/README.md).

---

## 9. Local Windows Setup

### Prerequisites
- Python 3.11+
- Node.js 20+
- MongoDB Community Server running locally on `localhost:27017` (or a MongoDB Atlas connection string in `backend/.env`)
- No Docker, WSL, or AWS account required for local operation

### 1. Backend Setup (PowerShell)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

### 2. Frontend Setup (PowerShell)

```powershell
cd frontend
npm install
Copy-Item .env.example .env
```

### 3. Run the Backend

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- API base URL: `http://localhost:8000`
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

### 4. Run the Frontend (separate terminal)

```powershell
cd frontend
npm run dev
```

Open `http://localhost:5173`.

### 5. Quick Health Verification

```powershell
Invoke-RestMethod -Uri http://localhost:8000/api/health
Invoke-RestMethod -Uri http://localhost:8000/api/health/db
Invoke-RestMethod -Uri http://localhost:8000/api/cloud/status
Invoke-RestMethod -Uri http://localhost:8000/api/cloud/notifications/status
```

---

## 10. Environment Variable Configuration

Copy the tracked example templates rather than committing secrets:
- Root reference: [`.env.example`](.env.example)
- Backend: [`backend/.env.example`](backend/.env.example) → `backend/.env`
- Frontend: [`frontend/.env.example`](frontend/.env.example) → `frontend/.env`

### Frontend (`frontend/.env`)

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `VITE_API_BASE_URL` | `http://localhost:8000` | FastAPI backend base URL (never put AWS credentials in frontend env files) |

### Backend (`backend/.env`)

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `APP_NAME` | `FrostFlow AI` | Application display name |
| `APP_ENV` | `development` | Environment label (`development`, `test`, etc.) |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend origins (comma-separated) |
| `MONGODB_URI` | `mongodb://localhost:27017` | Local MongoDB or Atlas URI |
| `DATABASE_NAME` | `frostflow_ai` | MongoDB database name |
| `MONGODB_CONNECT_TIMEOUT_MS` | `3000` | MongoDB server selection timeout (min `500`) |
| `AWS_INTEGRATION_ENABLED` | `false` | Master toggle for AWS SDK usage |
| `AWS_REGION` | *(empty; example `ap-south-1`)* | Required when `AWS_INTEGRATION_ENABLED=true` |
| `AWS_PROFILE` | *(empty)* | Optional named AWS CLI profile stored outside the repo (`%USERPROFILE%\.aws\`) |
| `AWS_S3_BUCKET` | *(empty)* | Optional private S3 bucket name for snapshots |
| `AWS_SNS_ENABLED` | `false` | Toggle for SNS email notifications |
| `AWS_SNS_TOPIC_ARN` | *(empty)* | Required when `AWS_SNS_ENABLED=true` and `AWS_INTEGRATION_ENABLED=true` |

Additional optional tuning variables supported in [backend/app/core/config.py](backend/app/core/config.py): `FORECAST_HORIZON_DAYS` (`7`), `FORECAST_HISTORY_DEFAULT_DAYS` (`30`), `FORECAST_MIN_ACTIVE_DAYS` (`3`), `FORECAST_MIN_OBSERVATIONS` (`3`), `FORECAST_MIN_ML_DAYS` (`14`), `FORECAST_CACHE_TTL_SECONDS` (`60`), `NOMINATIM_BASE_URL`, `NOMINATIM_USER_AGENT`, `GEO_HOTSPOT_MIN_REQUESTS` (`2`), and `GEO_HOTSPOT_SCORE_THRESHOLD` (`45.0`).

---

## 11. API & Documentation References

Interactive OpenAPI schemas are served automatically at `http://localhost:8000/docs` while FastAPI is running.

### Core Endpoint Groups

| Group | Endpoints |
| :--- | :--- |
| **Health** | `GET /api/health`, `GET /api/health/db` |
| **Relief Requests** | `POST/GET /api/requests`, `GET/PATCH/DELETE /api/requests/{request_id}` |
| **Inventory** | `POST/GET /api/inventory`, `GET/PATCH/DELETE /api/inventory/{inventory_id}` |
| **Allocations** | `POST /api/allocations/recommend`, `POST /api/allocations/commit`, `POST /api/allocations/{allocation_id}/release`, `POST/GET /api/allocations`, `GET /api/allocations/{allocation_id}` |
| **AI Intake** | `POST /api/ai/classify`, `POST /api/ai/classify-and-create` |
| **Analytics & Forecasting** | `GET /api/analytics/demand-history`, `GET /api/analytics/forecast`, `GET /api/analytics/forecast/summary` |
| **Geographic Intelligence** | `GET /api/geo/overview`, `GET /api/geo/locations`, `GET /api/geo/hotspots`, `GET /api/geo/shortages`, `GET /api/geo/map-data`, `POST /api/geo/geocode`, `PATCH /api/geo/requests/{request_id}/location` |
| **Cloud & Notifications** | `GET /api/cloud/status`, `GET /api/cloud/notifications/status`, `POST/GET /api/cloud/snapshots`, `GET /api/cloud/snapshots/{snapshot_id}`, `GET /api/cloud/snapshots/{snapshot_id}/processed`, `GET /api/cloud/snapshots/{snapshot_id}/processing-status` |

### Detailed Documentation
- [docs/architecture.md](docs/architecture.md) — System design, MongoDB collections, indexes, AI/ML, allocation, geographic, and AWS cloud internals
- [docs/api-contracts.md](docs/api-contracts.md) — Request/response shapes, query parameters, and error codes
- [docs/aws-integration.md](docs/aws-integration.md) — Credential provider chain, S3 snapshot schema, Lambda overview, and SNS setup/troubleshooting
- [infrastructure/lambda/snapshot_processor/README.md](infrastructure/lambda/snapshot_processor/README.md) — Lambda packaging, least-privilege IAM, S3 trigger filters, and cleanup commands

---

## 12. Testing & Verified Results

### Run Automated Tests (Backend + Lambda)
analytics
Backend tests use an isolated `frostflow_ai_test` database (never touching `frostflow_ai`) and mocked AWS S3/SNS clients (no live AWS calls or emails):

```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend/tests infrastructure/lambda/snapshot_processor/test_snapshot_processor.py -v
```

### Run Frontend Production Build

```powershell
npm --prefix frontend run build
```

### Verified Local Results

- **Backend + Lambda Pytest suite:** `100 passed, 1 warning` (exit code `0`)
  - **85** backend tests across health, requests, inventory, AI classification, forecasting, allocations, geo, AWS foundation, S3 snapshots, Lambda API integration, and SNS notifications
  - **15** standalone Lambda unit tests covering event parsing, URL-encoded keys, recursion blocking, invalid JSON, unsupported schemas, idempotency, minimal-IAM behavior, S3 errors, demo geo handling, and SNS success/failure notifications
  - Non-blocking warning: `StarletteDeprecationWarning` regarding `httpx` with `starlette.testclient`
- **Frontend production build (`vite build`):** Succeeded (`152 modules transformed`)
  - Non-blocking warning: main JS bundle (`578.77 kB` minified / `170.93 kB` gzip) exceeds Vite's default 500 kB chunk warning threshold
- **Frontend unit tests:** No automated frontend test framework (e.g., Vitest/RTL) is currently configured in `frontend/package.json`.

---

## 13. Screenshots

The following screenshots showcase the FrostFlow AI dashboard and its key capabilities.

### Overview Dashboard
[Overview Dashboard](docs/screenshots/overview.png)

### Relief Requests & AI Assistant
![Relief Requests and AI Assistant](docs/screenshots/requests-ai.png)

### Resource Allocation
![Resource Allocation](docs/screenshots/allocation.png)

### Demand Analytics & Forecasting
![Demand Analytics and Forecasting](docs/screenshots/analytics.png)

### Geographic Intelligence Map
![Geographic Intelligence](docs/screenshots/geo-map.png)

### Cloud Snapshots & Notification Status
![Cloud Snapshots](docs/screenshots/cloud-snapshots.png)
---

## 14. Privacy, Security & Demonstration-Data Limitations

- **Demonstration data is synthetic:** Records returned with `?source=demo` (or uploaded with `source: "demo"`) come from an isolated in-memory generator (`backend/app/ml/demo_dataset.py`) and **do not represent real humanitarian emergencies or beneficiary records**. Demo snapshots explicitly omit geographic aggregates and live warehouse comparisons so synthetic and live data are never mixed.
- **No PII or exact coordinates in S3 snapshots:** `cloud_snapshot_service.py` applies a recursive privacy validator before upload that rejects `requester_name`, `phone`, `phone_number`, `email`, `email_address`, `address`, `street_address`, `description`, `original_message`, `request_id`, `id`, `_id`, `sample_request_ids`, `unlocated_requests`, `latitude`, `longitude`, `lat`, `lon`, and credential/token keys.
- **Private cloud storage & least-privilege IAM:** S3 uploads never set public ACLs or generate public URLs and rely on bucket default encryption. IAM templates scope access strictly to `snapshots/raw/*`, `snapshots/processed/*`, CloudWatch Logs for the processor, and `sns:Publish` on the configured topic ARN.
- **Sanitized errors & API responses:** Raw `botocore` errors, stack traces, topic ARNs, bucket names, profile names, and account identifiers are stripped from public status responses and SNS failure emails.
- **Secret hygiene:** `.gitignore` excludes `.env`, `.env.*` (keeping `!.env.example`), `*.pem`, `*.key`, `.aws/`, `aws-credentials*`, and `*_accessKeys.csv`. No credentials belong in source code or `frontend/.env`.
- **Operational limitations to know:**
  - User authentication and role-based access control (RBAC) are **not** implemented yet — run locally or behind appropriate network/auth controls before multi-user use.
  - Cloud status endpoints inspect configuration only and do not verify live SNS subscription confirmation or send test emails.
  - Full-stack hosting of the FastAPI backend and React SPA on AWS is **not** deployed.

---

## 15. Future Improvements

- Add authentication and role-based access control (coordinator, warehouse manager, read-only observer).
- Verify SNS failure email notifications in live AWS (success notifications are verified live).
- Add automated frontend unit/integration tests (Vitest + React Testing Library) and route-level code-splitting to bring the Vite bundle below 500 kB.
- Extend demand forecasting in `ml/` with offline evaluation pipelines and optional weather/temperature data sources.
- Add containerized or IaC-managed deployment (for example AWS SAM/CDK, API Gateway, and managed MongoDB/DocumentDB) for production hosting.
- Add optional bulk/batch status checks for processed snapshots to reduce manual per-row checks while avoiding N+1 S3 requests.

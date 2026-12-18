# FrostFlow AI Architecture

This document describes the architecture of **FrostFlow AI**, integrating a React operations dashboard, FastAPI backend, persistent MongoDB database, AI/ML analytics modules, geographic intelligence, and optional AWS cloud services.

---

## 1. System Overview

FrostFlow AI consists of:

- **Frontend (`frontend/`)**: React + Vite single-page application using React Router, CSS Modules, and a centralized Fetch API client connected to FastAPI endpoints.
- **Backend (`backend/`)**: Python + FastAPI async REST service using Pydantic v2 schemas, PyMongo's official `AsyncMongoClient`, centralized exception handlers, and Uvicorn.
- **Database (`MongoDB`)**: Persistent storage in database `frostflow_ai` (configurable via `DATABASE_NAME`) with collections `relief_requests`, `inventory`, and `allocations`.
- **ML Workspace (`ml/`)**: Reserved for future offline Pandas, NumPy, and scikit-learn training pipelines and serialized datasets (live request-time forecasting runs inside `backend/app/ml/`).
- **Infrastructure (`infrastructure/`)**: Reserved for future AWS serverless deployment configuration.

---

## 2. Backend & MongoDB Architecture (`backend/`)

### Application Lifecycle & Connection Management
- `app/main.py`: Uses FastAPI's async `lifespan` context manager to create a single application-scoped `DatabaseManager`, initialize the reusable `AsyncMongoClient`, verify/create collection indexes, and close the client cleanly on shutdown.
- `app/core/config.py`: Loads `APP_NAME`, `APP_ENV`, `CORS_ORIGINS`, `MONGODB_URI`, `DATABASE_NAME`, and `MONGODB_CONNECT_TIMEOUT_MS` from environment variables or `backend/.env`. Supports both local MongoDB (`mongodb://localhost:27017`) and MongoDB Atlas (`mongodb+srv://...`).
- `app/core/database.py`: Encapsulates `DatabaseManager`, `ping()` health checks, index creation (`ensure_indexes`), and the `get_database` FastAPI dependency. If MongoDB is unreachable, errors surface as structured HTTP `503 Service Unavailable` (`database_unavailable`) responses rather than failing silently.
- `app/core/exceptions.py`: Centralized exception handling mapping `AppException`, HTTP errors, Pydantic validation errors, and unexpected exceptions to `ErrorResponse` JSON without exposing stack traces.

### Collections & Indexes

| Collection | Purpose | Indexes |
| :--- | :--- | :--- |
| `relief_requests` | Winter relief requests | `id` (unique), `status`, `priority`, `category`, `idempotency_key` (partial unique) |
| `inventory` | Warehouse supply stock | `id` (unique), `category` |
| `allocations` | Allocation tracking & reservations | `id` (unique), `request_id`, `inventory_id`, `status`, `idempotency_key` (partial unique), `uniq_active_request_allocation` (partial unique on `reserving`/`reserved`/`approved`) |

Public identifiers use UUID v4 strings (`id`) rather than exposing internal MongoDB `_id` ObjectIds.

### Stock Availability Accounting
Inventory records store:
- `available_quantity`: Total physical stock currently on hand.
- `reserved_quantity`: Subset of physical stock earmarked for allocations (`0 <= reserved_quantity <= available_quantity`).
- `unreserved_quantity`: Computed as `available_quantity - reserved_quantity` so reserved stock is never counted twice.
- `stock_status`: Derived from `unreserved_quantity` (`out_of_stock` at `0`, `low_stock` at `<= 100`, `in_stock` above `100`).

---

## 3. Frontend Architecture (`frontend/`)

- `src/services/apiClient.js`: Centralized Fetch API client reading `VITE_API_BASE_URL`, supporting query serialization, JSON requests/responses, timeouts, and normalized `ApiError` objects.
- `src/services/`: Domain API modules (`healthService.js`, `requestsService.js`, `inventoryService.js`, `allocationsService.js`).
- `src/hooks/useBackendHealth.js`: Polls `GET /api/health` and tracks both API availability and MongoDB status (`connected` / `disconnected`).
- `src/pages/`:
  - `OverviewPage.jsx`: Displays live database metrics, priority breakdown, recent requests, and inventory summary, paired with a clearly labeled sample demand trend preview.
  - `ReliefRequestsPage.jsx`: Full CRUD (`GET`, `POST`, `PATCH`, `DELETE`) against `/api/requests` with server-side search, filters, and pagination.
  - `InventoryPage.jsx`: Full CRUD against `/api/inventory` with search, location/category filtering, pagination, and stock validation.
  - `ResourceAllocationPage.jsx`: Displays deterministic allocation recommendations, commits atomic stock reservations, releases reserved stock, and manages allocation records via `/api/allocations`.
  - `DemandAnalyticsPage.jsx`: Displays daily historical demand, 7-day forecasts, trend indicators, validation metrics, and read-only inventory comparisons via `/api/analytics`.
  - `GeographicIntelligencePage.jsx`: Renders the interactive Leaflet relief map, regional demand table, hotspot scores, shortage comparisons, and coordinate verification workflow via `/api/geo`.
  - `CloudSnapshotsPage.jsx`: Displays AWS cloud integration status, SNS notification configuration status, anonymized S3 snapshot uploads/history, and Lambda processed analytics via `/api/cloud`.

---

## 4. Core Data Flow

```text
React SPA (http://localhost:5173)
  │
  ├── src/services/*Service.js -> Fetch API -> ${VITE_API_BASE_URL}/api/*
  ▼
FastAPI + Uvicorn (http://localhost:8000)
  │
  ├── Pydantic Schemas (input validation & response serialization)
  ├── Service Layer (business rules, stock invariants, error mapping)
  └── DatabaseManager (PyMongo AsyncMongoClient)
  ▼
MongoDB (frostflow_ai)
  ├── relief_requests
  ├── inventory
  └── allocations
```

---

## 5. AI Request Classification Architecture

- **Classifier Module (`backend/app/ai/classifier.py`)**: Implements `hybrid_rule_lexicon_v1`, a deterministic, explainable hybrid rule and weighted-lexicon NLP engine requiring no external paid API keys.
  - **Category Detection**: Scores weighted phrases across 8 categories (`Food`, `Drinking Water`, `Medical Supplies`, `Blankets`, `Clothing`, `Shelter`, `Hygiene Kits`, `Other`) with context guards (e.g., `"at a shelter in Ludhiana"` is treated as location context rather than a Shelter kit request).
  - **Quantity & Item Extraction**: Extracts numeric quantities (`50 blankets`, `100 food packets`, `20 litres of water`) while filtering non-supply counts (`families`, `days`, `Sector`, `Ward`) and never inventing missing quantities.
  - **Location Extraction**: Extracts explicitly named cities, districts, localities, or named shelters; returns `null` when missing or generic.
  - **Priority Scoring**: Weighted indicators classify `Critical`, `High`, `Medium`, or `Low`, flagging conflicting urgency signals.
  - **Confidence & Human Review**: Computes weighted confidence (`0.30*category + 0.25*quantity + 0.25*location + 0.20*priority`). Sets `needs_review = true` whenever location is missing/ambiguous, quantity is missing/conflicting, category is `Other`, urgency signals conflict, or confidence is below `0.75`.
- **Idempotency**: `relief_requests` maintains a partial unique index on `idempotency_key` (`{"idempotency_key": {"$type": "string"}}`) so `POST /api/ai/classify-and-create` safely replays without creating duplicate MongoDB records.
- **Frontend Assistant (`frontend/src/components/AiRequestAssistant.jsx`)**: Integrated into the Relief Requests page; lets coordinators analyze unstructured messages, inspect confidence and review warnings, edit extracted fields, and explicitly save via `POST /api/ai/classify-and-create`.

---

## 6. Demand Forecasting Engine Architecture

- **Historical Aggregation (`backend/app/ml/aggregator.py`)**:
  - Reads MongoDB `relief_requests` using existing fields (`id`, `category`, `quantity`, `status`, `created_at`).
  - Includes `pending`, `approved`, and `fulfilled` requests; excludes `rejected`, soft-deleted (`deleted: true`), duplicate `id`s, and malformed dates/quantities.
  - Builds a contiguous Pandas daily grid per `ReliefCategory`, explicitly including zero-demand days.
- **Forecasting & Feature Engineering (`backend/app/ml/forecaster.py`)**:
  - **Minimum Data Guard**: Configurable via `FORECAST_MIN_ACTIVE_DAYS` (default `3`), `FORECAST_MIN_OBSERVATIONS` (default `3`), and `FORECAST_MIN_ML_DAYS` (default `14`). Categories below minimum thresholds explicitly return `data_sufficiency: "insufficient_data"` and `reliability: "insufficient"`.
  - **Causal Feature Engineering**: Builds `day_of_week`, `day_of_month`, `month`, `lag_1`, `lag_7`, `rolling_mean_7`, `rolling_std_7`, and `recent_trend_3d` strictly from past observations (`t - 7 .. t - 1`) with zero future leakage.
  - **Chronological Validation & Model Selection**: Splits lagged feature rows chronologically (never randomly), compares scikit-learn `RandomForestRegressor` against a 7-day rolling-average baseline using out-of-sample MAE and RMSE, and selects ML only when `ml_mae <= baseline_mae`. Predictions are clamped `>= 0` and rounded cleanly.
  - **Trend Detection**: Compares recent vs. prior trailing windows (`>= +15%` and `+5` units = `increasing`, `<= -15%` and `-5` units = `decreasing`, else `stable`); isolated records remain `insufficient_data`.
- **Caching & Read-Only Inventory Comparison (`backend/app/services/analytics_service.py`)**:
  - Caches computed forecasts in memory for `FORECAST_CACHE_TTL_SECONDS` (default `60s`), invalidates automatically on request/inventory mutations, and supports `?refresh=true`.
  - Compares 7-day predicted demand against unreserved MongoDB `inventory` (`available_quantity - reserved_quantity`) without reserving or deducting stock.
- **Isolated Demonstration Dataset (`backend/app/ml/demo_dataset.py`)**:
  - Activated only when `?source=demo` is passed explicitly; never inserted into MongoDB.

---

## 7. Intelligent Resource Allocation Architecture

- **Scoring & Matching Engine (`backend/app/services/allocation_engine.py`)**:
  - Read-only, deterministic scoring out of `100` points:
    - **Priority weight (`0–60`)**: `critical = 60`, `high = 40`, `medium = 24`, `low = 10` (ensuring `critical` outscores all lower tiers).
    - **Waiting time bonus (`0–15`)**: `min(15.0, waiting_hours * 0.25)` based on request `created_at`.
    - **Stock coverage bonus (`0–25`)**: `25.0` when matching category inventory has `unreserved >= requested_quantity`; proportional partial score (`<= 15.0`) when stock is insufficient; `0.0` when ineligible or already allocated.
  - Outcomes: `recommended`, `insufficient_stock`, `already_allocated`, `not_eligible`.
  - No geographical distances or GPS coordinates are fabricated.
- **Standalone MongoDB Concurrency, Idempotency & Compensation (`backend/app/services/allocation_service.py`)**:
  - Does not rely on replica-set multi-document transactions.
  - Enforces uniqueness at the database level with partial unique indexes on `idempotency_key` and active `request_id` (`reserving`, `reserved`, `approved`).
  - Commit lifecycle (`reserving` → atomic conditional `inventory.find_one_and_update` checking `available_quantity - reserved_quantity >= allocated_quantity` via `$expr`, incrementing `reserved_quantity` and recording `active_reservations.<reservation_token>` → `reserved`).
  - If confirmation fails after reserving, `_compensate_inventory_reservation` atomically decrements only that token's reservation. `recover_incomplete_allocations` recovers stale `reserving` intents.
  - Release (`POST /api/allocations/{id}/release`) atomically transitions `reserved` → `releasing` → `released`, restores exact reserved stock, prevents double-release, and retains the full audit record without mutating `relief_requests.status`.

---

## 8. Geographic Intelligence & Relief Map Architecture

- **Geographic Data Model (`backend/app/schemas/relief_request.py`)**:
  - Extends `relief_requests` with optional spatial and provenance fields: `location_text` (preserving exact user input), `normalized_location` (lowercase grouping key indexed in MongoDB), `latitude`, `longitude`, `location_source` (`manual_verified | geocoding_provider | imported_verified | not_geocoded`), `location_precision` (`exact | locality | city | district | unknown`), `location_verified` (indexed boolean), and `geocoded_at`.
  - Coordinates are strictly optional; invalid/non-finite/unpaired coordinates are rejected (`422`), and unlocated requests are never assigned fabricated points.
- **Rate-Limited Geocoding Service (`backend/app/services/geocoding_service.py`)**:
  - Queries OpenStreetMap Nominatim (`https://nominatim.openstreetmap.org/search`) with an identifying `User-Agent`, enforcing `>= 1.05s` between outbound calls and caching lookup outcomes (`resolved`, `ambiguous`, `not_found`, `provider_unavailable`) in memory.
  - Multiple matches are always surfaced as `ambiguous: true` for human review rather than silently assigned.
- **Geographic Analytics, Hotspots & Shortages (`backend/app/services/geo_service.py`)**:
  - **Regional Demand**: Aggregates matching requests by `normalized_location`, computing priority breakdowns, dominant categories, demand trend (`detect_demand_trend`), and coordinate status with 30-second TTL caching invalidated automatically on request, inventory, or allocation changes.
  - **Deterministic Hotspot Scoring (`0–100`)**: `volume_score (0–30) + quantity_score (0–25) + severity_score (0–35) + growth_score (0–10)`. Areas with fewer than `GEO_HOTSPOT_MIN_REQUESTS` (default `2`) are never labeled hotspots.
  - **Defensible Shortage Comparison**: Compares regional demand only against inventory items whose `location` explicitly matches the request's `normalized_location`; locations without matching warehouse records honestly report `supply_info_unavailable`.
  - **Map Payload Split**: `/api/geo/map-data` includes only finite valid coordinate groups in `markers` and isolates all requests lacking coordinates in `unlocated_requests`.
- **Frontend Relief Map (`frontend/src/components/ReliefMap.jsx` & `GeographicIntelligencePage.jsx`)**:
  - Renders interactive Leaflet + OpenStreetMap markers (priority-colored, hotspot dashed outer rings, tooltips/popups, responsive bounds), location detail breakdown, searchable regional table, and interactive geocoding/manual coordinate verification workflow.

---

## 9. AWS Cloud Integration, S3 Snapshots, Lambda & SNS

- **Centralized Integration Module (`backend/app/integrations/aws/`)**:
  - `aws_config.py`: Typed `AWSConfig` dataclass reading `AWS_INTEGRATION_ENABLED` (default `false`), `AWS_REGION`, `AWS_PROFILE`, `AWS_S3_BUCKET`, and `AWS_SNS_TOPIC_ARN` via `app.core.config.Settings`. Validates formats without exposing secret values.
  - `aws_session.py`: Lazy `AWSSessionManager` using `boto3.Session` and the standard AWS credential provider chain with optional named profile support and test injection. Never imports or initializes `boto3` when disabled.
  - `aws_health.py`: Reports non-sensitive integration readiness without asserting unverified S3/SNS/Lambda connectivity or performing expensive network calls on every status check.
  - `s3_service.py`: Reuses `AWSSessionManager` to upload private, default-encrypted JSON snapshots under `snapshots/raw/YYYY/MM/DD/<snapshot-id>.json`, check object existence, retrieve validated snapshots by ID, and paginate metadata-only listings without downloading objects.
  - `exceptions.py`: Typed `AppException` subclasses and sanitized `translate_aws_error()` helper integrated with existing FastAPI error handling.
- **Anonymized Snapshot Service (`backend/app/services/cloud_snapshot_service.py`)**:
  - Aggregates existing demand, forecasting, priority, and geographic intelligence outputs while enforcing recursive privacy validation that blocks PII, request IDs, MongoDB `_id`, descriptions, tokens, and exact coordinates.
  - Preserves explicit live vs. demonstration separation (demo snapshots omit geographic aggregates and live warehouse comparisons).
- **Lambda Snapshot Processor (`infrastructure/lambda/snapshot_processor/`)**: Standalone Python 3.13 package that validates raw snapshots, computes processed analytics under `snapshots/processed/<snapshot-id>.json`, enforces idempotency, and optionally publishes sanitized SNS success/failure email notifications via `notifier.py`. Live S3 snapshot storage, Lambda processing, and SNS email notification on **successful** processing are verified; failure email notifications have not been verified live.
- **Cloud API & Frontend**: `GET /api/cloud/status`, `GET /api/cloud/notifications/status`, `POST /api/cloud/snapshots`, `GET /api/cloud/snapshots`, `GET /api/cloud/snapshots/{snapshot_id}`, `GET /api/cloud/snapshots/{snapshot_id}/processed`, and `GET /api/cloud/snapshots/{snapshot_id}/processing-status` paired with the `/cloud` **Cloud Snapshots** page (`frontend/src/pages/CloudSnapshotsPage.jsx`).
- See [aws-integration.md](aws-integration.md) for S3 bucket setup, snapshot schema, Lambda & SNS configuration, Windows AWS CLI setup, and security details.

---

## 10. Planned Capabilities (Not Yet Implemented)

- **Full-Stack Deployment & Extended Cloud Services**: Amazon API Gateway hosting for FastAPI, managed MongoDB/DocumentDB or DynamoDB storage, EventBridge scheduling, Amazon Bedrock reasoning, and user authentication/RBAC. The FastAPI backend and React SPA are not yet deployed to AWS.

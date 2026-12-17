# FrostFlow AI Architecture

This document describes the **Part 3** architecture of **FrostFlow AI**, integrating a persistent MongoDB database with the FastAPI backend and React dashboard, while outlining future AI/ML and AWS modules.

---

## 1. System Overview

FrostFlow AI consists of:

- **Frontend (`frontend/`)**: React + Vite single-page application using React Router, CSS Modules, and a centralized Fetch API client connected to FastAPI endpoints.
- **Backend (`backend/`)**: Python + FastAPI async REST service using Pydantic v2 schemas, PyMongo's official `AsyncMongoClient`, centralized exception handlers, and Uvicorn.
- **Database (`MongoDB`)**: Persistent storage in database `frostflow_ai` (configurable via `DATABASE_NAME`) with collections `relief_requests`, `inventory`, and `allocations`.
- **ML Workspace (`ml/`)**: Reserved for future Pandas, NumPy, and scikit-learn demand forecasting pipelines (Part 5).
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
| `relief_requests` | Winter relief requests | `id` (unique), `status`, `priority`, `category` |
| `inventory` | Warehouse supply stock | `id` (unique), `category` |
| `allocations` | Allocation tracking links | `id` (unique), `request_id` |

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
  - `ResourceAllocationPage.jsx`: Displays and stores allocation link records via `/api/allocations`, explicitly marked as awaiting Part 6 allocation optimization.
  - `DemandAnalyticsPage.jsx`: Displays live request category/priority distributions alongside clearly labeled sample trend and regional summaries.

---

## 4. Data Flow (Part 3)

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

## 5. Planned Future Phases (Not Yet Implemented)

- **AI/ML (Parts 4–5)**: Automated emergency request classification (Amazon Bedrock) and winter demand forecasting (Pandas, NumPy, scikit-learn).
- **Intelligent Allocation (Part 6)**: Transactional multi-depot stock matching and automated stock reservation/deduction.
- **AWS Deployment (Later Phases)**: AWS Lambda, Amazon API Gateway, Amazon DynamoDB / DocumentDB / S3, EventBridge, and SNS.

# FrostFlow AI

**AI-Powered Winter Relief Demand Forecasting and Intelligent Resource Allocation Platform**

---

## 1. Project Overview

FrostFlow AI is a full-stack web platform built to help winter relief organizations intake regional aid requests, manage relief inventory, track allocation records, and prepare for demand forecasting and intelligent dispatch.

This repository currently contains **Part 6 (Intelligent Resource Allocation Engine)** of a ten-part development roadmap.

---

## 2. Problem Statement

During severe winter events, relief organizations face fragmented request intake, unpredictable regional demand spikes, and limited visibility into warehouse stock—leading to delayed dispatches and misallocated supplies such as blankets, heating fuel, shelter kits, and winter clothing.

---

## 3. Technology Stack

### Implemented in Parts 1–5
- **Frontend**: React, Vite, JavaScript, React Router, CSS Modules, Fetch API
- **Backend**: Python, FastAPI, Pydantic, Uvicorn, PyMongo (`AsyncMongoClient`), Pandas, NumPy, scikit-learn, python-dotenv, Pytest
- **Database**: MongoDB (`frostflow_ai` database with `relief_requests`, `inventory`, and `allocations` collections)

### Planned for Future Phases
- **AI / ML Expansion**: Amazon Bedrock integration
- **AWS Infrastructure**: AWS Lambda, Amazon API Gateway, Amazon DynamoDB, Amazon S3, Amazon EventBridge, Amazon SNS

---

## 4. Folder Structure

```text
FrostFlow AI/
├── frontend/
│   ├── public/              # Static assets (favicon)
│   ├── src/
│   │   ├── assets/          # Brand mark SVG
│   │   ├── components/      # Reusable UI components, tables, modals, SVG charts
│   │   ├── data/            # Domain constants & sample analytics baseline series
│   │   ├── hooks/           # Custom hooks (useBackendHealth)
│   │   ├── layouts/         # Responsive DashboardLayout
│   │   ├── pages/           # Overview, ReliefRequests, Inventory, Allocation, Analytics
│   │   ├── services/        # Centralized Fetch API client & domain API services
│   │   ├── styles/          # Design tokens, global styles, workspace module CSS
│   │   ├── App.jsx          # Router wiring
│   │   └── main.jsx         # React entry point
│   ├── .env.example
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
├── backend/
│   ├── app/
│   │   ├── api/             # FastAPI routers (health, requests, inventory, allocations)
│   │   ├── core/            # Config, MongoDB AsyncMongoClient lifecycle, error handlers
│   │   ├── schemas/         # Pydantic v2 request/response models & stock validation
│   │   ├── services/        # MongoDB service layer & error translation
│   │   └── main.py          # FastAPI app factory, lifespan, CORS
│   ├── tests/               # Pytest automated API & isolated DB test suite
│   ├── .env.example
│   └── requirements.txt
├── ml/                      # Reserved for future ML pipelines and datasets
├── infrastructure/          # Reserved for future AWS infrastructure definitions
├── docs/
│   ├── architecture.md      # System & MongoDB architecture
│   └── api-contracts.md     # Endpoint specifications & error conventions
├── .env.example
├── .gitignore
└── README.md
```

---

## 5. Environment Configuration

Copy the example environment files before starting the services (or rely on local defaults during development):

- **Frontend** (`frontend/.env`):
  ```env
  VITE_API_BASE_URL=http://localhost:8000
  ```
- **Backend** (`backend/.env`):
  ```env
  APP_NAME=FrostFlow AI
  APP_ENV=development
  CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
  MONGODB_URI=mongodb://localhost:27017
  DATABASE_NAME=frostflow_ai
  ```

Supports both local MongoDB (`mongodb://localhost:27017`) and MongoDB Atlas (`mongodb+srv://...`). Never commit `.env` files, database URIs with credentials, or API keys.

---

## 6. Installation & Startup Instructions (Windows PowerShell)

### Prerequisites
- Python 3.11+
- Node.js 20+
- MongoDB Community Server running locally on `localhost:27017` (or a MongoDB Atlas URI in `backend/.env`)

### Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Frontend Setup

```powershell
cd frontend
npm install
```

### Start the Backend

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Interactive Swagger documentation is available at `http://localhost:8000/docs`.

### Start the Frontend

In a separate terminal:

```powershell
cd frontend
npm run dev
```

Open `http://localhost:5173`.

---

## 7. Testing & Verification

### Automated Backend Tests

Tests run against an isolated `frostflow_ai_test` database and do not modify `frostflow_ai`:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest -v
```

### Manual Health Verification

```powershell
Invoke-RestMethod -Uri http://localhost:8000/api/health
Invoke-RestMethod -Uri http://localhost:8000/api/health/db
```

---

## 8. Current Development Status

**Parts 1–8.2 — Complete**
- React + Vite 7-page operations dashboard connected to FastAPI + MongoDB for Overview metrics, Relief Requests, Inventory, Intelligent Resource Allocation, Demand Analytics & Forecasting, Geographic Intelligence, and Cloud Snapshots.
- PyMongo `AsyncMongoClient` lifecycle management, collection indexes, stock invariant validation, and automated Pytest suite.
- Hybrid rule- and weighted-lexicon NLP classifier (`POST /api/ai/classify` and idempotent `POST /api/ai/classify-and-create`) integrated with the **AI Relief Request Assistant** on the Relief Requests page.
- Demand prediction engine (`GET /api/analytics/demand-history`, `/api/analytics/forecast`, `/api/analytics/forecast/summary`) using Pandas/NumPy/scikit-learn `RandomForestRegressor` with chronological train/test validation, rolling-average baseline fallback, explicit `insufficient_data` reporting, read-only inventory comparison, and an isolated 28-day demonstration dataset preview (`?source=demo`).
- Intelligent Resource Allocation Engine (`POST /api/allocations/recommend`, atomic idempotent `POST /api/allocations/commit`, and `POST /api/allocations/{id}/release`) with deterministic scoring, concurrency-safe standalone MongoDB reservations, compensation recovery, and full UI lifecycle management.
- Geographic Intelligence & Interactive Relief Map (`/geo`, `/api/geo/*`) using Leaflet + OpenStreetMap tiles, rate-limited cached Nominatim geocoding candidate review, deterministic hotspot scoring (`>= 2` requests), defensible location-matched supply shortages, and explicit isolation of unlocated requests for manual or geocoded coordinate verification.
- AWS Integration Foundation & S3 Cloud Snapshots (`backend/app/integrations/aws/`, `backend/app/services/cloud_snapshot_service.py`, `/api/cloud/status`, `/api/cloud/snapshots`, `/cloud` UI) with typed config, lazy `boto3` session/client management, default-disabled local compatibility, private UTC-keyed JSON uploads, and recursive PII/coordinate privacy enforcement. See [docs/aws-integration.md](docs/aws-integration.md).

**Upcoming Phases (Parts 8.3–10) — Planned (Not Yet Implemented)**
- Amazon SNS notifications, AWS Lambda/API Gateway deployment, and NGO operations extensions. FrostFlow AI is not yet deployed to AWS.

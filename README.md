# FrostFlow AI

**AI-Powered Winter Relief Demand Forecasting and Intelligent Resource Allocation Platform**

---

## 1. Project Overview

FrostFlow AI is a full-stack web platform built to help winter relief organizations intake regional aid requests, manage relief inventory, track allocation records, and prepare for demand forecasting and intelligent dispatch.

This repository currently contains **Part 4 (AI-Powered Relief Request Classification)** of a ten-part development roadmap.

---

## 2. Problem Statement

During severe winter events, relief organizations face fragmented request intake, unpredictable regional demand spikes, and limited visibility into warehouse stock—leading to delayed dispatches and misallocated supplies such as blankets, heating fuel, shelter kits, and winter clothing.

---

## 3. Technology Stack

### Implemented in Parts 1–3
- **Frontend**: React, Vite, JavaScript, React Router, CSS Modules, Fetch API
- **Backend**: Python, FastAPI, Pydantic, Uvicorn, PyMongo (`AsyncMongoClient`), python-dotenv, Pytest
- **Database**: MongoDB (`frostflow_ai` database with `relief_requests`, `inventory`, and `allocations` collections)

### Planned for Future Phases
- **AI / ML**: Pandas, NumPy, scikit-learn, Amazon Bedrock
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

**Parts 1–4 — Complete**
- React + Vite 5-page operations dashboard connected to FastAPI + MongoDB for Relief Requests, Inventory, Overview metrics, and Allocation record storage.
- PyMongo `AsyncMongoClient` lifecycle management, collection indexes, stock invariant validation, and automated Pytest suite.
- Hybrid rule- and weighted-lexicon NLP classifier (`POST /api/ai/classify` and idempotent `POST /api/ai/classify-and-create`) integrated with the **AI Relief Request Assistant** on the Relief Requests page.

**Upcoming Phases (Parts 5–10) — Planned (Not Yet Implemented)**
- ML winter demand forecasting (trend chart and regional demand summary currently display clearly labeled sample data), intelligent transactional resource allocation, hotspot maps, and AWS deployment.

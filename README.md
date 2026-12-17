# FrostFlow AI

**AI-Powered Winter Relief Demand Forecasting and Intelligent Resource Allocation Platform**

---

## 1. Project Overview

FrostFlow AI is a full-stack web platform built to help winter relief organizations intake regional aid requests, forecast seasonal supply demand, manage relief inventory, and coordinate equitable resource allocation.

This repository currently contains **Part 1 (Foundation)** of a ten-part development roadmap.

---

## 2. Problem Statement

During severe winter events, relief organizations face fragmented request intake, unpredictable regional demand spikes, and limited visibility into warehouse stock—leading to delayed dispatches and misallocated supplies such as blankets, heating fuel, shelter kits, and winter clothing.

---

## 3. Project Objectives

1. Establish a clean, modular React + FastAPI architecture ready for iterative feature delivery.
2. Provide reliable intake, classification, forecasting, inventory, and allocation workflows in upcoming phases.
3. Integrate scikit-learn demand forecasting, Amazon Bedrock classification, and AWS serverless infrastructure in later development phases.

---

## 4. Technology Stack

### Implemented in Part 1
- **Frontend**: React, Vite, JavaScript, React Router, CSS Modules, Fetch API
- **Backend**: Python, FastAPI, Pydantic, Uvicorn, python-dotenv, Pytest

### Planned for Future Phases
- **AI / ML**: Pandas, NumPy, scikit-learn, Amazon Bedrock
- **AWS Infrastructure**: AWS Lambda, Amazon API Gateway, Amazon DynamoDB, Amazon S3, Amazon EventBridge, Amazon SNS

---

## 5. Folder Structure

```text
FrostFlow AI/
├── frontend/
│   ├── public/              # Static assets (favicon)
│   ├── src/
│   │   ├── assets/          # Brand mark SVG
│   │   ├── components/      # Reusable UI components (Icons, StatusBadge)
│   │   ├── hooks/           # Custom hooks (useBackendHealth)
│   │   ├── layouts/         # Application shell layout
│   │   ├── pages/           # Route views (HomePage, NotFoundPage)
│   │   ├── services/        # Centralized Fetch API client & health service
│   │   ├── styles/          # Design tokens and global styles
│   │   ├── App.jsx          # Router and root state wiring
│   │   └── main.jsx         # React entry point
│   ├── .env.example
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
├── backend/
│   ├── app/
│   │   ├── api/             # FastAPI routers and health endpoint
│   │   ├── core/            # Environment settings and exception handlers
│   │   ├── schemas/         # Pydantic response schemas
│   │   ├── services/        # Service-layer business logic
│   │   └── main.py          # FastAPI app factory & CORS setup
│   ├── tests/               # Pytest automated API tests
│   ├── .env.example
│   └── requirements.txt
├── ml/                      # Reserved for future ML pipelines and datasets
├── infrastructure/          # Reserved for future AWS infrastructure definitions
├── docs/
│   ├── architecture.md      # System architecture & planned AWS/ML design
│   └── api-contracts.md     # API conventions, /api/health, and planned routes
├── .env.example
├── .gitignore
└── README.md
```

---

## 6. Environment Configuration

Copy the example environment files before starting the services (optional in local development, as sensible defaults are provided):

- **Frontend** (`frontend/.env`):
  ```env
  VITE_API_BASE_URL=http://localhost:8000
  ```
- **Backend** (`backend/.env`):
  ```env
  APP_NAME=FrostFlow AI
  APP_ENV=development
  CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
  ```

Never commit `.env` files, API keys, or AWS credentials.

---

## 7. Installation Instructions (Windows PowerShell)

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

---

## 8. Running the Application (Windows PowerShell)

### Start the Backend

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The backend API will be available at `http://localhost:8000` (interactive OpenAPI docs at `http://localhost:8000/docs`).

### Start the Frontend

In a separate terminal:

```powershell
cd frontend
npm run dev
```

The frontend will be available at `http://localhost:5173`.

---

## 9. Testing & Verification

### Automated Backend Tests

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest
```

### Manual Health Endpoint Check

```powershell
Invoke-RestMethod -Uri http://localhost:8000/api/health
```

Expected response:

```json
{
  "status": "healthy",
  "application": "FrostFlow AI"
}
```

---

## 10. Current Development Status

**Part 1 (Foundation) — Complete**
- React + Vite frontend with React Router, centralized Fetch API client, and live backend health status UI.
- FastAPI backend with modular structure, CORS configuration, structured exception handling, `GET /api/health`, and automated Pytest coverage.
- Environment templates and architecture/API documentation.


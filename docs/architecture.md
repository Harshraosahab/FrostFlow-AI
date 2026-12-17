# FrostFlow AI Architecture

This document describes the Part 1 foundation architecture of **FrostFlow AI** and outlines how future AI/ML and AWS modules fit into the design.

---

## 1. System Overview

FrostFlow AI is organized as a decoupled web application:

- **Frontend**: React + Vite single-page application using React Router, CSS Modules, and the Fetch API.
- **Backend**: Python + FastAPI REST service using Pydantic schemas, modular routing, and Uvicorn.
- **ML Workspace (`ml/`)**: Reserved for future Pandas, NumPy, and scikit-learn demand forecasting pipelines.
- **Infrastructure (`infrastructure/`)**: Reserved for future AWS serverless deployment configuration.

In **Part 1**, only the core frontend shell, FastAPI health service, environment configuration, and automated backend test suite are implemented.

---

## 2. Frontend Architecture (`frontend/`)

The frontend separates UI presentation, routing, state hooks, and API transport:

- `src/main.jsx`: Mounts the React root and loads global design tokens (`src/styles/tokens.css`) and base styles (`src/styles/global.css`).
- `src/App.jsx`: Configures `BrowserRouter` routes (`/` and fallback `*`) and initializes the shared `useBackendHealth` hook.
- `src/layouts/AppShell.jsx`: Provides the sticky application header, live backend connection status badge, responsive content container, and footer.
- `src/pages/HomePage.jsx`: Displays the FrostFlow AI foundation overview, live backend connectivity panel, and planned capability roadmap.
- `src/pages/NotFoundPage.jsx`: Handles unknown routes cleanly.
- `src/hooks/useBackendHealth.js`: Manages asynchronous health polling, cancellation via `AbortController`, timestamps, and loading/connected/unavailable states.
- `src/services/apiClient.js` & `src/services/healthService.js`: Centralized Fetch wrapper reading `VITE_API_BASE_URL` and normalizing HTTP/network errors into `ApiError`.

---

## 3. Backend Architecture (`backend/`)

The backend follows a layered FastAPI structure:

- `app/main.py`: Application factory (`create_app`) configuring CORS middleware, exception handlers, and the `/api` router.
- `app/core/config.py`: Loads `APP_NAME`, `APP_ENV`, and `CORS_ORIGINS` from environment variables (or `backend/.env` via `python-dotenv`).
- `app/core/exceptions.py`: Registers centralized handlers for `AppException`, `StarletteHTTPException`, `RequestValidationError`, and unhandled exceptions so all errors return consistent JSON.
- `app/schemas/`: Pydantic v2 response models (`HealthResponse`, `ErrorResponse`).
- `app/services/health_service.py`: Business logic for constructing health payloads independently of FastAPI request objects.
- `app/api/router.py` & `app/api/health.py`: Mounts `GET /api/health` under the `/api` prefix.

---

## 4. API Communication & Data Flow (Part 1)

```text
Browser (React SPA @ http://localhost:5173)
  │
  ├── useBackendHealth() calls fetchHealthStatus()
  │     └── GET ${VITE_API_BASE_URL}/api/health
  │
  ▼
FastAPI + Uvicorn (@ http://localhost:8000)
  │
  ├── CORSMiddleware validates Origin
  ├── api_router -> /api/health -> health_service.get_health_status()
  └── Returns 200 OK: {"status": "healthy", "application": "FrostFlow AI"}
```

---

## 5. Planned AI/ML Architecture (Future Phases)

*Not implemented in Part 1.*

- **Emergency Request Classification**: Incoming relief requests will be categorized by urgency and supply type using structured inference via Amazon Bedrock alongside rule-based validation.
- **Winter Relief Demand Forecasting**: Historical distribution logs and regional temperature forecasts will be processed with Pandas, NumPy, and scikit-learn to predict 7-day and 14-day demand across regions.
- **Intelligent Resource Allocation**: Optimization logic will match forecasted demand and active requests against regional warehouse stock levels.

---

## 6. Planned AWS Deployment Architecture (Future Phases)

*Not provisioned in Part 1.*

- **API Hosting**: AWS Lambda behind Amazon API Gateway (HTTP API) running the FastAPI application.
- **Operational Data**: Amazon DynamoDB tables for relief requests, inventory items, and dispatch allocations.
- **Model & Dataset Storage**: Amazon S3 buckets for training datasets and serialized forecasting artifacts.
- **Automation & Alerts**: Amazon EventBridge for scheduled forecast recalculations and Amazon SNS for critical shortage or high-urgency dispatch notifications.

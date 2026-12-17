# FrostFlow AI API Contracts

This document defines the HTTP conventions, implemented endpoints, error formats, and planned endpoints for upcoming phases.

---

## 1. HTTP Conventions

- **Base URL (Local Development)**: `http://localhost:8000`
- **API Prefix**: `/api`
- **Content Type**: `application/json`
- **CORS**: Configured via `CORS_ORIGINS` (defaults to `http://localhost:5173,http://127.0.0.1:5173`).

---

## 2. Implemented Endpoints (Part 1)

### `GET /api/health`

Verifies that the FastAPI backend is running and able to serve requests.

- **Authentication**: None
- **Success Response (`200 OK`)**:

```json
{
  "status": "healthy",
  "application": "FrostFlow AI"
}
```

- **Schema (`HealthResponse`)**:
  - `status` (`string`): Service health state (`"healthy"`).
  - `application` (`string`): Application name from `APP_NAME` environment configuration.

---

## 3. Error-Handling Conventions

All API errors handled by FastAPI exception handlers return a structured JSON payload matching `ErrorResponse`:

```json
{
  "detail": "Not Found",
  "error_code": "http_404"
}
```

Standard error codes currently emitted:

| HTTP Status | `error_code` | Cause |
| :--- | :--- | :--- |
| `400` | `application_error` (or domain code) | Raised via `AppException` |
| `404` | `http_404` | Route or resource not found |
| `422` | `validation_error` | Request validation failure (`RequestValidationError`) |
| `500` | `internal_server_error` | Unhandled server exception (stack trace withheld) |

---

## 4. Planned API Structure (Future Phases)

*The endpoints below are planned for Parts 2–10 and are **not** implemented in Part 1.*

- `POST /api/requests` — Submit a winter relief request
- `GET /api/requests` — List and filter relief requests
- `POST /api/requests/{id}/classify` — Run emergency urgency and category classification
- `GET /api/forecasts` — Retrieve regional winter relief demand forecasts
- `GET /api/inventory` & `PATCH /api/inventory/{id}` — Track and update warehouse relief supplies
- `POST /api/allocations/recommend` — Generate resource distribution recommendations
- `GET /api/hotspots` — Retrieve aggregated regional demand hotspot summaries

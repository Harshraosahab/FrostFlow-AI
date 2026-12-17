# FrostFlow AI API Contracts

This document defines the HTTP conventions, implemented endpoints in **Part 3**, error formats, and planned endpoints for upcoming phases.

Interactive OpenAPI / Swagger documentation is served automatically at `/docs`.

---

## 1. HTTP Conventions

- **Base URL (Local Development)**: `http://localhost:8000`
- **API Prefix**: `/api`
- **Content Type**: `application/json`
- **CORS**: Configured via `CORS_ORIGINS` (defaults to `http://localhost:5173,http://127.0.0.1:5173`).

---

## 2. Health Endpoints

### `GET /api/health`
Reports application health and live MongoDB connectivity.
- **`200 OK` (Database reachable)**:
```json
{
  "status": "healthy",
  "application": "FrostFlow AI",
  "database": "connected"
}
```
- **`200 OK` (Database unreachable)**:
```json
{
  "status": "degraded",
  "application": "FrostFlow AI",
  "database": "disconnected"
}
```

### `GET /api/health/db`
Explicitly pings MongoDB.
- **`200 OK`**: `{"status": "connected", "database": "frostflow_ai"}`
- **`503 Service Unavailable`**: `{"detail": "Database connection test failed.", "error_code": "database_unavailable"}`

---

## 3. Relief Request Endpoints (`/api/requests`)

Allowed enums:
- `category`: `"blankets" | "food" | "winter_clothing" | "medical_kits" | "other"`
- `priority`: `"critical" | "high" | "medium" | "low"`
- `status`: `"pending" | "approved" | "rejected" | "fulfilled"`

### `POST /api/requests` (`201 Created`)
Creates a new relief request (defaults `status` to `"pending"` and assigns UUID `id`).
- **Body**: `requester_name` (2–120 chars), `location` (2–160 chars), `category`, `quantity` (> 0), `unit` (default `"units"`), `priority`, `description` (5–2000 chars).

### `GET /api/requests` (`200 OK`)
Lists relief requests sorted newest-first.
- **Query params**: `priority`, `status`, `category`, `location` (substring), `search` (matches `id`, `location`, or `requester_name`), `limit` (1–100, default 20), `offset` (>= 0, default 0).
- **Response**: `{ "items": [...], "total": number, "limit": number, "offset": number }`.

### `GET /api/requests/{request_id}` (`200 OK` | `404 Not Found`)
Retrieves a single relief request by public `id`.

### `PATCH /api/requests/{request_id}` (`200 OK` | `404` | `422`)
Partially updates supported request fields (`requester_name`, `location`, `category`, `quantity`, `unit`, `priority`, `description`, `status`). Requires at least one field.

### `DELETE /api/requests/{request_id}` (`200 OK` | `404`)
Deletes a request and returns `{"deleted": true, "id": "..."}`.

---

## 4. Inventory Endpoints (`/api/inventory`)

Stock accounting convention:
- `available_quantity`: Total physical stock on hand (`>= 0`).
- `reserved_quantity`: Subset reserved (`0 <= reserved_quantity <= available_quantity`).
- `unreserved_quantity`: Computed as `available_quantity - reserved_quantity`.
- `stock_status`: Derived (`"in_stock" | "low_stock" | "out_of_stock"`).

### `POST /api/inventory` (`201 Created` | `422`)
Creates an inventory item (`item_name`, `category`, `available_quantity`, `reserved_quantity`, `unit`, `location`).

### `GET /api/inventory` (`200 OK`)
Lists inventory items sorted by `updated_at` descending.
- **Query params**: `search` (matches `item_name`), `category`, `location` (substring), `limit` (1–100, default 20), `offset` (>= 0, default 0).

### `GET /api/inventory/{inventory_id}` (`200 OK` | `404`)
Retrieves a single inventory item by `id`.

### `PATCH /api/inventory/{inventory_id}` (`200 OK` | `404` | `422`)
Partially updates inventory details/quantities while enforcing `0 <= reserved_quantity <= available_quantity` against stored values.

### `DELETE /api/inventory/{inventory_id}` (`200 OK` | `404`)
Deletes an inventory item and returns `{"deleted": true, "id": "..."}`.

---

## 5. Allocation Endpoints (`/api/allocations`) — Parts 3 & 6

Lifecycle statuses: `"recommended" | "reserving" | "reserved" | "failed" | "releasing" | "released"` (plus Part 3 `"pending" | "approved" | "cancelled"`).

### `POST /api/allocations/recommend` (`200 OK` | `404` | `503`)
Read-only deterministic evaluation of eligible requests against unreserved inventory (`{"request_id": "..."}` optional). Returns `score`, `score_breakdown`, `allocation_status` (`recommended | insufficient_stock | already_allocated | not_eligible`), and `explanation` without reserving stock.

### `POST /api/allocations/commit` (`201 Created` | `200 OK` replay | `404` | `409` | `422` | `503`)
Requires `confirm: true` and `idempotency_key` (body or `Idempotency-Key` header). Atomically reserves unreserved stock and creates a `reserved` allocation. Replaying the same `idempotency_key` returns `200 OK` with `"idempotent_replay": true`; concurrent conflicting requests return `409` (`insufficient_stock` or `request_already_allocated`).

### `POST /api/allocations/{allocation_id}/release` (`200 OK` | `404` | `409` | `503`)
Releases stock from a `reserved` allocation back to unreserved inventory (`status: "released"`), preventing double-release while retaining audit history.

### `POST /api/allocations` (`201 Created` | `404` | `409` | `422`)
Part 3 basic allocation link storage without stock deduction.

### `GET /api/allocations` (`200 OK`)
Lists allocation records with optional `request_id`, `inventory_id`, `status`, `limit`, and `offset`.

### `GET /api/allocations/{allocation_id}` (`200 OK` | `404`)
Retrieves a single allocation record by `id`.

---

## 6. AI Classification Endpoints (`/api/ai`) — Part 4

### `POST /api/ai/classify` (`200 OK` | `422`)
Analyzes an unstructured relief request message without writing to the database.
- **Request**:
```json
{
  "message": "We urgently need 50 blankets and 100 food packets for families staying at a shelter in Ludhiana."
}
```
- **Response**:
```json
{
  "original_message": "We urgently need 50 blankets and 100 food packets for families staying at a shelter in Ludhiana.",
  "category": "Blankets and Food",
  "detected_categories": ["Blankets", "Food"],
  "primary_db_category": "blankets",
  "items": [
    {
      "item_name": "Blankets",
      "category": "Blankets",
      "quantity": 50,
      "unit": "units",
      "raw_text": "50 blankets",
      "confidence": 0.95
    },
    {
      "item_name": "Food packets",
      "category": "Food",
      "quantity": 100,
      "unit": "packets",
      "raw_text": "100 food packets",
      "confidence": 0.95
    }
  ],
  "location": "Ludhiana",
  "priority": "High",
  "priority_level": "high",
  "confidence": 0.94,
  "field_confidence": {
    "category": 0.98,
    "quantity": 0.95,
    "location": 0.92,
    "priority": 0.95
  },
  "needs_review": false,
  "review_reasons": [],
  "classification_method": "hybrid_rule_lexicon_v1"
}
```

### `POST /api/ai/classify-and-create` (`201 Created` | `200 OK` replay | `422` | `503`)
Classifies the message, validates required fields (accepting optional reviewed overrides for `requester_name`, `location`, `category`, `quantity`, `unit`, `priority`, `description`), and persists the relief request to MongoDB.
- Supports `Idempotency-Key` header or `idempotency_key` body field; replays return `200 OK` with `"idempotent_replay": true` without creating duplicate records.
- Returns `422 insufficient_extracted_data` if location or numeric quantity could not be extracted and no reviewed override was provided.

---

## 7. Demand Analytics & Forecasting Endpoints (`/api/analytics`) — Part 5

Query parameter `source` accepts `"live"` (default, reads MongoDB `relief_requests`) or `"demo"` (isolated 28-day in-memory demonstration dataset).

### `GET /api/analytics/demand-history` (`200 OK` | `503`)
Returns daily aggregated historical demand grouped by `ReliefCategory`, including zero-demand days.
- **Query params**: `start_date` (`YYYY-MM-DD`), `end_date` (`YYYY-MM-DD`), `category`, `source` (`live | demo`).

### `GET /api/analytics/forecast` (`200 OK` | `503`)
Returns 7-day category demand forecasts, historical series, trend classification, chronological validation metrics (`ml_mae`, `ml_rmse`, `baseline_mae`, `baseline_rmse`), `data_sufficiency`, `reliability`, explanations, and read-only `inventory_comparison`.
- **Query params**: `category`, `history_days` (7–180, default 30), `source` (`live | demo`), `refresh` (`bool`, default `false`).

### `GET /api/analytics/forecast/summary` (`200 OK` | `503`)
Returns executive forecast summary: `total_historical_demand`, `total_predicted_demand`, `increasing_demand_categories`, `decreasing_demand_categories`, `stable_demand_categories`, `insufficient_data_categories`, `highest_predicted_demand_categories`, `overall_reliability`, and `data_sufficiency_summary`.

---

## 8. Geographic Intelligence & Relief Map Endpoints (`/api/geo`) — Part 7

All five `GET` endpoints support optional query filters: `start_date` (`YYYY-MM-DD`), `end_date` (`YYYY-MM-DD`), `priority`, `category`, `location` (case-insensitive substring), and `status`.

- **`GET /api/geo/overview`** (`200 OK` | `400` | `503`): Returns `total_matching_requests`, `located_requests_count`, `unlocated_requests_count`, `awaiting_verification_count`, `hotspot_count`, `critical_located_count`, and `shortage_locations_count`.
- **`GET /api/geo/locations`** (`200 OK` | `400` | `503`): Aggregates demand by `normalized_location`, priority counts, category breakdown, trend, hotspot score, and coordinate status (`limit`, `offset` pagination supported).
- **`GET /api/geo/hotspots`** (`200 OK` | `400` | `503`): Returns deterministic 100-point hotspot scores (`volume_score`, `quantity_score`, `severity_score`, `growth_score`), boolean `is_hotspot` (requiring `>= 2` requests and score `>= 45.0`), and human-readable explanations.
- **`GET /api/geo/shortages`** (`200 OK` | `400` | `503`): Compares regional demand strictly against explicitly located inventory (`sufficient | potential_shortage | supply_info_unavailable`).
- **`GET /api/geo/map-data`** (`200 OK` | `400` | `503`): Returns plottable `markers` (finite valid coordinates only) separately from `unlocated_requests`.
- **`POST /api/geo/geocode`** (`200 OK`): Accepts `{"location_query": "..."}`. Queries OpenStreetMap Nominatim with caching (`cached: true/false`) and rate limiting (`status: resolved | ambiguous | not_found | provider_unavailable`). Does not modify MongoDB.
- **`PATCH /api/geo/requests/{request_id}/location`** (`200 OK` | `404` | `422` | `503`): Saves reviewed coordinates (`latitude`, `longitude`, `location_precision`, `location_source`, `location_verified`) while preserving original `location_text`.

---

## 9. Error-Handling Conventions

All handled errors return `ErrorResponse`:

```json
{
  "detail": "Relief request '...' was not found.",
  "error_code": "request_not_found"
}
```

| HTTP Status | `error_code` | Cause |
| :--- | :--- | :--- |
| `404` | `request_not_found` / `inventory_not_found` / `allocation_not_found` / `http_404` | Resource or route missing |
| `409` | `duplicate_resource` | Duplicate unique identifier |
| `422` | `validation_error` / `invalid_stock_quantity` / `insufficient_extracted_data` | Validation, stock invariant, or missing extracted fields |
| `503` | `database_unavailable` | MongoDB connection unreachable or failed |
| `500` | `internal_server_error` | Unhandled exception |

---

## 10. Planned Endpoints (Future Phases — Not Implemented)

- Notification, reporting, and AWS event-driven endpoints (Parts 8–10)

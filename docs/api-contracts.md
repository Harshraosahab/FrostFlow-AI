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

## 10. Cloud Status & S3 Snapshot Endpoints (`/api/cloud`) — Parts 8.1 & 8.2

### `GET /api/cloud/status` (`200 OK`)
Reports non-sensitive AWS integration readiness, configuration completeness, credential availability, and per-service configuration state without performing expensive cloud calls or exposing secrets.
- Returns `200 OK` with `"enabled": false` and `"status": "disabled"` when `AWS_INTEGRATION_ENABLED=false` (default).
- Never reports `s3`, `sns`, or `lambda` as `connected` solely because configuration values are present.
- Does not expose credentials, tokens, profile names, bucket names, SNS ARNs, or account IDs.

Example (default local development with AWS integration disabled):
```json
{
  "enabled": false,
  "status": "disabled",
  "region": null,
  "profile_configured": false,
  "configuration_complete": true,
  "configuration_issues": [],
  "credentials_available": null,
  "credentials_check": "not_performed",
  "connectivity_verified": false,
  "services": {
    "s3": { "configured": false, "status": "disabled", "checked": false, "message": "AWS integration is disabled." },
    "sns": { "configured": false, "status": "disabled", "checked": false, "message": "AWS integration is disabled." },
    "lambda": { "configured": false, "status": "disabled", "checked": false, "message": "AWS integration is disabled." }
  },
  "checks_not_performed": [
    "credentials",
    "sts_identity",
    "s3_connectivity",
    "sns_connectivity",
    "lambda_deployment"
  ],
  "message": "AWS integration is disabled. Local development runs without AWS credentials."
}
```

### `POST /api/cloud/snapshots` (`201 Created` | `403` | `422` | `500` | `502` | `503`)
Generates an anonymized, schema- and privacy-validated analytics snapshot and uploads it privately to Amazon S3 under `snapshots/raw/YYYY/MM/DD/<snapshot-id>.json`.
- **Body** (optional; extra fields such as `bucket` or `object_key` are rejected with `422`):
  ```json
  { "source": "live", "history_days": 30 }
  ```
- **Response (`201 Created`)**: `snapshot_id`, `object_key`, `created_at`, `uploaded_at`, `schema_version`, `data_source`, `is_demonstration_data`, `status: "uploaded"`, `size_bytes`, `etag`, `server_side_encryption`, `message`.
- Returns `503 aws_integration_disabled` when AWS integration is disabled, and `500 aws_s3_bucket_missing` when `AWS_S3_BUCKET` is unset.

### `GET /api/cloud/snapshots` (`200 OK` | `403` | `500` | `502` | `503`)
Lists recent raw snapshot metadata from S3 without downloading object bodies.
- **Query params**: `limit` (`1–100`, default `20`), `continuation_token` (optional pagination token).
- **Response**: `{ "items": [{ "snapshot_id", "object_key", "created_at", "last_modified", "size_bytes", "etag", "data_source" }], "count", "next_token", "truncated" }`.

### `GET /api/cloud/snapshots/{snapshot_id}` (`200 OK` | `400` | `403` | `404` | `500` | `502` | `503`)
Validates `snapshot_id` (`snap-YYYYMMDDTHHMMSSZ-<12-hex>`), retrieves the JSON object from its canonical UTC raw snapshot path, and validates it against `AnalyticsSnapshot`.
- Returns `400 aws_invalid_snapshot_id` for invalid IDs / traversal attempts.
- Returns `404 aws_s3_object_not_found` when the snapshot does not exist.

### `GET /api/cloud/snapshots/{snapshot_id}/processed` (`200 OK` | `400` | `403` | `404` | `500` | `502` | `503`)
Validates `snapshot_id` and retrieves the Lambda-processed analytics result from `snapshots/processed/<snapshot-id>.json`.
- Returns `404 aws_processed_snapshot_not_found` when processing has not produced a result yet.
- Returns `502 aws_processed_snapshot_invalid` if the stored JSON fails schema or ownership (`snapshot_id` / `source_object_key`) validation.

### `GET /api/cloud/snapshots/{snapshot_id}/processing-status` (`200 OK` | `400` | `403` | `404` | `500` | `502` | `503`)
Checks whether Lambda processing has completed for `snapshot_id`.
- Returns `200 OK` with `"processing_status": "pending"` when the raw snapshot exists without a processed result.
- Returns `200 OK` with `"processing_status": "completed"` only when a valid processed output exists.
- Returns `200 OK` with `"processing_status": "failed"` when a processed object exists but failed validation or reported failure.
- Returns `404 aws_s3_object_not_found` when neither raw nor processed snapshot exists.

### `GET /api/cloud/notifications/status` (`200 OK`)
Reports non-sensitive Amazon SNS email notification configuration status (never exposes the topic ARN, credentials, or account IDs).
- **Response**: `{ "aws_enabled": bool, "sns_enabled": bool, "topic_configured": bool, "topic_arn_valid": bool, "notification_capability": "disabled" | "misconfigured" | "configured_unverified", "region": string | null, "configuration_issues": string[], "message": string }`.

---

## 11. Planned Endpoints (Future Phases — Not Implemented)

- Advanced alerting, reporting, and AWS deployment extensions (Parts 8.5–10)

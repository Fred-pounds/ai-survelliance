# Backend Code Detailed Explanation

This document explains every backend source file in plain language and traces how they work together.

Project path: `/home/ricky/Documents/Projects/ai_survelliance/backend`

## 1. Backend Architecture in One View
The backend is organized into four layers:

1. API Layer (`app/main.py`)
2. Data/DB Layer (`app/db.py`)
3. Data Contracts (`app/schemas.py`)
4. Realtime Event Layer (`app/realtime.py`)

Supporting files:
- migration runner: `app/migrate.py`
- SQL migrations: `migrations/*.sql`
- package marker: `app/__init__.py`

How requests flow:
1. Client (vision or dashboard) calls endpoint in `main.py`.
2. FastAPI validates request using models from `schemas.py`.
3. Route handler calls database function in `db.py`.
4. `db.py` reads/writes PostgreSQL.
5. Route returns typed response model.
6. For state changes, route publishes realtime event via `realtime.py`.

---

## 2. File-by-File Explanation

## 2.1 `app/__init__.py`
Purpose:
- Marks `app` as a Python package.

Code:
- Only a docstring: `"""Backend application package."""`

Impact:
- No runtime behavior, but required for module imports like `app.main`.

---

## 2.2 `app/migrate.py`
Purpose:
- Manual migration entrypoint.

Functions:
- `main()`:
  - imports and calls `run_migrations()` from `db.py`
  - prints `Migrations applied.` on success

Usage:
```bash
python3 -m app.migrate
```

When to use:
- Before starting backend, or after adding new migration files.

---

## 2.3 `app/schemas.py`
Purpose:
- Defines all API request/response structures.
- Adds validation rules.

### Core type aliases
- `EventType`: `loitering | intrusion`
- `IncidentStatus`: `open | acknowledged | in_progress | resolved | dismissed`
- `IncidentPriority`: `low | medium | high | critical`
- `IncidentActionType`: action verbs for timeline logs

### Alert models
- `AlertIn`
  - incoming alert payload from vision
  - validates `confidence` range `[0.0, 1.0]`
- `AlertOut`
  - `AlertIn` + `id`

### Incident models
- `IncidentOut`: stored incident view
- `IncidentListOut`: list wrapper
- `IncidentCreateIn`: payload for creating incidents
- `IncidentUpdateIn`: payload for patching incidents

### Incident action models
- `IncidentActionIn`: create action payload
- `IncidentActionOut`: action response
- `IncidentActionListOut`: list wrapper

### Incident-alert link models
- `IncidentEventLinkIn`: payload with `alert_id`
- `IncidentAlertListOut`: linked alerts list

### Config models
- `CameraOut`, `CameraListOut`
- `ZoneIn`, `ZoneOut`, `ZoneListOut`
- `RuleIn`, `RuleOut`, `RuleListOut`

### Generic models
- `HealthOut`
- `AlertListOut`
- `ClearAlertsOut`
- `ApiErrorDetail`, `ApiErrorOut`

Why this file matters:
- Every endpoint in `main.py` uses these models to guarantee consistent JSON contracts.

---

## 2.4 `app/realtime.py`
Purpose:
- Implements backend-side SSE event bus.

### `StreamEvent` dataclass
Fields:
- `seq`: increasing integer ID
- `event_type`: event name (`alert.created`, `incident.updated`, etc.)
- `payload`: event metadata

### `EventBus`
State:
- `_events`: deque buffer (`max_events=1000`)
- `_seq`: global sequence counter
- `_lock`: thread lock for safe concurrent access

Methods:
- `publish(event_type, payload)`:
  - increments sequence
  - appends event
  - returns new sequence
- `get_since(after_seq)`:
  - returns events with sequence greater than caller's `after_seq`

Global object:
- `bus = EventBus()` used by routes in `main.py`

### `_to_sse(event)`
- Converts event to Server-Sent Events text format:
  - `id: ...`
  - `event: update`
  - `data: {...}`

### `stream_events(request, since=0)`
- Async generator used by `/stream` endpoint
- Loop behavior:
  - if client disconnected -> stop
  - if new events -> yield each
  - if none -> yield keepalive comment
  - sleep 0.75 seconds

Why this file matters:
- Enables push-style UI updates without polling-only behavior.

---

## 2.5 `app/db.py`
Purpose:
- All database I/O and core backend business logic.

### 2.5.1 Setup and migration functions
- `get_db_dsn()`:
  - reads `BACKEND_DB_DSN`
  - fallback DSN points to local postgres 127.0.0.1:5432
- `init_db()`:
  - calls `run_migrations()`
- `get_incident_correlation_window_seconds()`:
  - reads env `BACKEND_INCIDENT_CORRELATION_WINDOW_S`
  - default: `300` seconds
- `run_migrations()`:
  - creates `schema_migrations` table if missing
  - scans `backend/migrations/*.sql`
  - executes unapplied files in filename order
  - records applied migration versions

### 2.5.2 Alert functions
- `list_alerts()`:
  - returns alerts ordered by newest first
- `create_alert(alert)`:
  - inserts alert row
  - auto-correlates to incident (important behavior)
  - returns created alert
- `clear_alerts()`:
  - delete all alerts

### 2.5.3 Internal helper functions
- `_to_iso(dt)`: converts DB timestamps to ISO strings
- `_priority_for_event_type(event_type)`:
  - intrusion -> high
  - otherwise -> medium
- `_find_matching_active_incident(cur, alert, recent_after_ts)`:
  - finds open/acknowledged/in_progress incident with same camera+zone+event type
  - only if most recent linked alert timestamp is inside correlation window
- `_create_incident_for_alert(cur, alert)`:
  - creates new incident for unmatched alert
- `_link_alert_to_incident_in_tx(cur, incident_id, alert_id, event_type)`:
  - inserts link in `incident_events`
  - updates incident timestamp
  - appends system note into `incident_actions`

### 2.5.4 Incident functions
- `list_incidents()`:
  - returns incidents with `linked_event_count`
- `create_incident(payload)`:
  - manual incident creation
- `update_incident(incident_id, update)`:
  - patch status/priority/assignee
  - updates `resolved_at` logic based on status
  - refreshes linked event count
- `create_incident_action(incident_id, action_payload)`:
  - adds action if incident exists
  - updates incident `updated_at`
- `list_incident_actions(incident_id)`:
  - returns actions by newest first
  - returns `None` if incident missing
- `link_alert_to_incident(incident_id, alert_id)`:
  - manual alert link endpoint support
  - validates incident and alert existence
- `list_incident_alerts(incident_id)`:
  - returns all alerts linked to one incident

### 2.5.5 Configuration functions
- `list_cameras()`:
  - union of camera IDs from alerts and zones
- `list_zones()`
- `upsert_zone(zone_id, payload)`
- `list_rules()`
- `upsert_rule(zone_id, event_type, payload)`:
  - requires zone exists

### 2.5.6 Test helper cleanup functions
- `clear_incidents()`
- `clear_zones()`

Why `db.py` is critical:
- It contains both persistence logic and important system behavior (auto incident correlation).

---

## 2.6 `app/main.py`
Purpose:
- Defines FastAPI app and all public HTTP endpoints.

### App setup
- `app = FastAPI(...)`
- CORS enabled for all origins (development-friendly)
- startup event calls `db.init_db()` unless `BACKEND_SKIP_DB_STARTUP=1`

### Exception handlers
- `http_exception_handler()`:
  - wraps HTTP errors into consistent `{error:{code,message}}`
- `validation_exception_handler()`:
  - wraps 422 validation errors with details

### Health and stream endpoints
- `GET /health`
- `GET /stream` (SSE): wraps `realtime.stream_events`

### Alerts endpoints
- `GET /alerts`
- `POST /alerts`
  - calls `db.create_alert`
  - publishes realtime `alert.created`
- `DELETE /alerts`
  - clears alerts
  - publishes `alerts.cleared`

### Incidents endpoints
- `GET /incidents`
- `POST /incidents` -> publishes `incident.created`
- `PATCH /incidents/{id}` -> publishes `incident.updated`

### Incident actions endpoints
- `POST /incidents/{id}/actions` -> publishes `incident.action_created`
- `GET /incidents/{id}/actions`

### Incident-events endpoints
- `POST /incidents/{id}/events` -> publishes `incident.alert_linked`
- `GET /incidents/{id}/events`

### Config endpoints
- `GET /cameras`
- `GET /zones`
- `PUT /zones/{zone_id}` -> publishes `zone.updated`
- `GET /rules`
- `PUT /rules/{zone_id}/{event_type}` -> publishes `rule.updated`

Why this file matters:
- This is the API contract exposed to frontend and vision pipeline.

---

## 3. SQL Migration Files

## 3.1 `migrations/0001_create_alerts.sql`
Creates `alerts` table:
- id
- timestamp
- camera_id
- track_id
- zone_id
- event_type
- confidence
- snapshot_path
- created_at

## 3.2 `migrations/0002_create_incidents.sql`
Creates:
- `incidents`
- `incident_events` (junction table)
- `incident_actions` (timeline)

Adds indexes for common query paths.

## 3.3 `migrations/0003_create_zones_rules.sql`
Creates:
- `zones`
- `rules`

Uses `(zone_id, event_type)` as rules primary key.

---

## 4. End-to-End Runtime Scenario (Concrete Example)

Example: a new intrusion alert arrives.

1. Vision sends POST `/alerts` with camera/zone/track/event/confidence.
2. FastAPI validates body using `AlertIn`.
3. `db.create_alert` inserts row in `alerts`.
4. DB checks active incidents matching same camera+zone+event in recent window.
5. If found, links alert to existing incident; else creates new incident.
6. DB writes system note in `incident_actions`.
7. API returns created `AlertOut`.
8. Route publishes SSE event `alert.created`.
9. Dashboard receives stream event, refreshes API data, and updates UI.

---

## 5. Backend Test Files (What they Validate)

Unit/API tests:
- `tests/test_alert_api.py`
- `tests/test_incident_api.py`
- `tests/test_config_api.py`

Integration tests (DB-backed):
- `tests/test_alert_api_integration.py`
- `tests/test_incident_api_integration.py`
- `tests/test_config_api_integration.py`

Coverage intent:
- request validation
- CRUD behavior
- 404 behavior
- linking behavior
- auto-correlation behavior
- config endpoints behavior

---

## 6. Supporting Config Files

- `requirements.txt`:
  - fastapi
  - uvicorn
  - psycopg[binary]
  - pydantic

- `requirements-dev.txt`:
  - pytest tooling

- `pytest.ini`:
  - pytest configuration and markers.

---

## 7. Summary
The backend is now a complete operational core with:
- stable API contracts
- persistent PostgreSQL storage
- automatic alert-to-incident correlation
- incident action timeline
- zone/rule management
- SSE realtime update signals

It is structured cleanly enough for thesis explanation and further extension.

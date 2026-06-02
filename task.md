# AI Surveillance Project Task Plan

## Project Goal
Build an end-to-end AI surveillance system that detects loitering and restricted-zone intrusion, stores alerts, and provides operator visibility through a dashboard.

## Current Baseline (Completed)
- [x] FastAPI backend scaffold with `GET /health`, `GET /alerts`, `POST /alerts`
- [x] Added backend `DELETE /alerts` for development reset
- [x] Added mock vision producer to generate alerts without camera/model
- [x] Updated root quick-start so backend + mock pipeline can run end-to-end

## Phase 1: Foundation and Stable Contracts
### 1.1 Backend API hardening
- [x] Add response models for all endpoints
- [x] Add input validation constraints (event type enum, confidence bounds)
- [x] Add error handling and consistent API responses
- [x] Add unit tests for alert endpoints

### 1.2 Persistent storage
- [x] Bring up PostgreSQL via `infra/docker-compose.yml`
- [x] Add DB config and connection lifecycle in backend
- [x] Create alerts table and migration strategy
- [x] Replace in-memory `ALERT_STORE` with DB CRUD
- [x] Add integration tests for DB-backed endpoints

### 1.3 Event contract versioning
- [x] Freeze alert schema fields and naming
- [x] Add contract notes in docs
- [x] Add backward-compatible extension strategy for new event fields

## Phase 2: Vision Pipeline Core
### 2.1 Real detection and tracking path
- [x] Make `vision/src/pipeline.py` configurable by CLI/env
- [x] Replace placeholder zone check with polygon-based geometry check
- [x] Add tracker stability settings and dropped-frame handling

### 2.2 Behavior engine expansion
- [x] Support both loitering and intrusion logic with per-zone rules
- [x] Add cooldown/debounce for repeated alerts
- [x] Add unit tests for temporal behavior transitions

### 2.3 Runtime observability
- [x] Add structured logs (FPS, detections, active tracks, posted alerts)
- [x] Add local run output capture under `evaluation/runs/YYYYMMDD-HHMM/`

## Phase 3: Dashboard MVP
### 3.1 Frontend scaffold
- [x] Initialize React + Vite app in `dashboard/`
- [x] Set up API client and environment config

### 3.2 Alert monitoring UX
- [x] Build live alert list page (polling or websocket-ready polling)
- [x] Build alert details panel (timestamp, camera, track, zone, confidence)
- [x] Add clear/reset action for development workflow

### 3.3 Reliability and usability
- [x] Handle empty/error/loading states
- [x] Add basic filtering (event type, camera, time)
- [x] Add responsive layout for laptop and mobile

## Phase 4: Evaluation and Experiments
### 4.1 Metrics pipeline
- [x] Expand `evaluation/scripts/evaluate_alerts.py` for richer metrics
- [x] Add per-run metadata (model/tracker/thresholds/video source)
- [x] Generate summary report per run

### 4.2 Dataset and scenario management
- [x] Define scenario manifest format for test videos
- [x] Track ground truth and prediction alignment rules
- [x] Add repeatable experiment command workflow

## Milestones and Exit Criteria
- [ ] M1: Backend persistent alerts with tested API
  - Exit: alerts survive restart and tests pass
- [ ] M2: Real vision events generated from video stream with zone logic
  - Exit: loitering/intrusion trigger correctly on controlled sample videos
- [ ] M3: Dashboard displays and filters live alerts
  - Exit: operator can monitor and inspect alerts from running pipeline
- [x] M4: Evaluation reports reproducible metrics over saved runs
  - Exit: can compare at least two experiment configurations quantitatively

## Immediate Next Actions (This Week)
- [x] Implement PostgreSQL-backed alerts in backend
- [x] Add backend tests for create/list/clear flows
- [x] Add enum validation for event types in schema
- [x] Document local dev runbook for backend + mock + DB

## Working Conventions
- Keep API contract changes synchronized between `backend/app/schemas.py` and `vision` producers.
- Save experiment artifacts under `evaluation/runs/` with timestamped folders.
- Do not break quick-start path while adding production features.

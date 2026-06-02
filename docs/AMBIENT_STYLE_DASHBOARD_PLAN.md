# Ambient-Style Dashboard Plan for AI Surveillance

Date: March 24, 2026

## 1. Planning Goal
Create an implementation-ready plan for an AI surveillance operator dashboard inspired by Ambient.ai interaction patterns (AI-curated monitoring, alert triage, incident workflow), aligned with this repository's existing FastAPI + vision + React structure.

This is a planning artifact only; no coding included.

## 2. Product Direction
### 2.1 Core Principle
The dashboard should optimize for operator decisions, not raw camera browsing.

### 2.2 Ambient-Inspired UX Pattern
- Promote relevant cameras dynamically when an event is detected.
- Prioritize verified, contextual alerts over passive feed walls.
- Give operators immediate next actions (`Acknowledge`, `Escalate`, `Dispatch`, `Resolve`).
- Preserve evidence and auditability for post-incident review.

### 2.3 Persona Focus
- Primary: Security operations center (SOC/GSOC) operator.
- Secondary: Security supervisor and incident reviewer.

## 3. Scope Definition
### 3.1 In-Scope for MVP
- Live event monitoring (loitering, intrusion).
- Alert queue with severity and status.
- Incident lifecycle tracking.
- Evidence view (snapshot and clip metadata).
- Historical investigation/search.
- Camera/zone/rule configuration view.
- Health and observability panel.

### 3.2 Out-of-Scope for MVP
- Multi-campus enterprise tenancy.
- Full enterprise IAM and advanced RBAC matrix.
- Advanced cross-camera re-identification.
- Autonomous dispatch integrations.
- GenAI conversational analysis.

## 4. Information Architecture
1. `Overview / Command Center`
2. `Live Alerts`
3. `Incident Queue`
4. `Investigations`
5. `Cameras & Zones`
6. `Rules & Thresholds`
7. `System Health`
8. `Audit Log / Reports`

## 5. Dashboard Layout Blueprint
### 5.1 Top Bar
- Site selector.
- Open incident counters (critical/high/medium).
- System health indicator.
- Operator session identity.

### 5.2 Left Panel: Alert Stream
- Chronological + severity-prioritized queue.
- Quick filters: event type, camera, zone, time, status.
- Real-time count and unread state.

### 5.3 Center: Dynamic Video Wall
- 4-9 adaptive feed tiles.
- Event-linked feeds auto-promoted to prime tiles.
- Tile overlays: camera name, event type, confidence, freshness.

### 5.4 Right Panel: Incident Context
- Selected incident summary.
- Why-triggered context (zone rule + threshold match).
- Track timeline and nearby related events.
- Action controls.

### 5.5 Bottom Timeline Strip
- Event sequence with timestamps.
- Operator actions with actor + time.
- Evidence availability markers.

## 6. End-to-End Workflow
1. Vision pipeline emits event payload.
2. Backend enriches with severity, correlation, and cooldown logic.
3. Event enters live queue and is mapped to incident.
4. Command Center promotes related feed.
5. Operator acknowledges, triages, and resolves.
6. System stores timeline, decision trail, and resolution outcome.
7. Investigation and export are available post-resolution.

## 7. Data Model Plan
### 7.1 Event (Immutable)
- `event_id`
- `event_type`
- `severity`
- `camera_id`
- `zone_id`
- `track_id`
- `timestamp`
- `confidence`
- `snapshot_path`
- `clip_path`
- `reason_tags`
- `metadata_json`

### 7.2 Incident (Mutable)
- `incident_id`
- `status` (`open`, `acknowledged`, `in_progress`, `resolved`, `dismissed`)
- `priority`
- `assignee`
- `opened_at`, `updated_at`, `resolved_at`
- `linked_event_ids`
- `notes`
- `resolution_type`

### 7.3 Rules
- `rule_id`
- `zone_id`
- `event_type`
- `threshold_seconds` or `threshold_frames`
- `cooldown_seconds`
- `active_schedule`
- `enabled`

### 7.4 Health Metrics
- Camera uptime.
- Ingestion lag.
- Pipeline FPS.
- Dropped frame ratio.
- Backend queue lag.
- Dashboard websocket status.

## 8. API Expansion Plan
Existing endpoints remain functional (`/health`, `/alerts`, `DELETE /alerts` for dev workflows).

Planned additions:
- `GET /events`
- `GET /events/{event_id}`
- `GET /incidents`
- `PATCH /incidents/{incident_id}`
- `POST /incidents/{incident_id}/actions`
- `GET /cameras`
- `GET/PUT /zones`
- `GET/PUT /rules`
- `GET /health/metrics`
- `GET /stream` (SSE/WebSocket handshake route)

## 9. Frontend Architecture Plan
### 9.1 App Modules
- Command Center shell.
- Incident workspace.
- Investigation query workspace.
- Configuration screens.

### 9.2 State Layers
- Real-time event store.
- Server-state query cache for history and filters.
- Local UI state for selected incident/feed layout.

### 9.3 Reliability Patterns
- WebSocket primary, polling fallback.
- Reconnect with backoff.
- Deterministic empty/loading/error/offline states.
- Optimistic UI only where safe (operator action state).

## 10. Non-Functional Requirements
- Alert-to-UI promotion latency target: <= 2s on local network.
- Incident action write acknowledgement: <= 500ms p95.
- Dashboard availability target: >= 99% in controlled deployment.
- Accessible keyboard flows for triage actions.
- Full action audit trail for all incident state changes.

## 11. Validation Metrics
- Median time from alert creation to acknowledge.
- Percentage of high-priority incidents acknowledged within SLA.
- False-positive dismissal ratio.
- Incident closure time distribution.
- Feed promotion accuracy (event-linked feed shown correctly).
- Real-time connection recovery success rate.

## 12. Key Risks and Mitigations
- ID switches break loitering continuity.
  - Mitigation: grace windows, correlation heuristics, tracker tuning.
- Alert storms degrade operator performance.
  - Mitigation: event grouping, per-zone cooldown, severity gating.
- Missing evidence lowers trust.
  - Mitigation: enforce snapshot/clip generation policy and fallback handling.
- UI cognitive overload.
  - Mitigation: severity-first hierarchy, progressive disclosure, keyboard shortcuts.

## 13. Planning Output to Execution
This plan is transformed into a sprint backlog in:
- `docs/SPRINT_EXECUTION_BACKLOG_AMBIENT_STYLE.md`

## 14. Reference Inputs
- https://www.ambient.ai/products/ambient-access-intelligence
- https://www.ambient.ai/products/ambient-threat-detection
- https://www.ambient.ai/blog/video-wall-vs-smart-monitoring
- https://www.ambient.ai/

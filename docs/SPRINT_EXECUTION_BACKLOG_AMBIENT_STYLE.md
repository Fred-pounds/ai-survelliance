# Sprint-by-Sprint Execution Backlog (Ambient-Style Dashboard)

Date: March 24, 2026
Planning Horizon: 8 sprints (2 weeks each, 16 weeks total)
Mode: Execution backlog only (implementation starts later)

## 1. Sprint Structure
- Sprint length: 2 weeks.
- Ceremony cadence: planning (Day 1), backlog refinement (mid-sprint), demo + retro (last day).
- Release rhythm: every sprint produces a demoable vertical slice.

## 2. Definition of Ready (DoR)
A story enters sprint only if:
- Acceptance criteria are explicit.
- API/data dependencies are identified.
- UX behavior is specified for loading/error/empty states.
- Test approach is defined.

## 3. Definition of Done (DoD)
A story is done only if:
- Feature behavior matches acceptance criteria.
- Unit/integration tests added and passing.
- Error states handled.
- Docs updated for APIs/config/env.
- Demo path is reproducible from repo instructions.

## 4. Sprint Backlog

## Sprint 1: Product Contracts and UX Baseline
### Goal
Freeze event/incident product contract and command center UX blueprint.

### Stories
1. Finalize event severity taxonomy and incident lifecycle states.
2. Write API contract draft for events/incidents/rules/health metrics.
3. Produce command center wireframe spec (overview, queue, incident panel).
4. Define evidence policy (snapshot/clip requirements and fallback behavior).
5. Define SLA metrics and measurement rules.

### Acceptance Criteria
- Contract doc reviewed and approved by project owner.
- Incident state machine documented with valid transitions.
- Wireframes exist for desktop and mobile breakpoints.
- Metric definitions are measurable from stored telemetry.

### Dependencies
- Existing backend alert schema.
- Existing dashboard routes and component structure.

### Estimation
- 32 story points.

## Sprint 2: Backend Data Model and Incident Core
### Goal
Introduce incident-aware backend foundation while preserving current alert endpoints.

### Stories
1. Add database schema for incidents, incident actions, and event linkage.
2. Implement `GET /incidents` and `PATCH /incidents/{id}`.
3. Add endpoint for incident action log write.
4. Implement server-side event-to-incident correlation rules.
5. Add migrations and integration tests for new tables/endpoints.

### Acceptance Criteria
- Incident records persist and can be filtered by status/priority/time.
- Transition guards prevent invalid state changes.
- Existing `/alerts` flow remains backward compatible.
- Integration tests cover create/update/query paths.

### Dependencies
- Sprint 1 contract finalization.

### Estimation
- 40 story points.

## Sprint 3: Real-Time Transport and Health Signals
### Goal
Establish real-time update channel and observability surface.

### Stories
1. Implement WebSocket or SSE stream for live events/incidents.
2. Add connection heartbeat and reconnect strategy spec.
3. Add health metrics endpoint (`camera uptime`, `ingestion lag`, `pipeline FPS`, `queue lag`).
4. Add backend load-shedding policy for alert storms.
5. Add synthetic event test harness for stream reliability.

### Acceptance Criteria
- Dashboard can receive event updates without polling-only dependency.
- Reconnect works after forced transport interruption.
- Health metrics endpoint returns stable schema.
- Stream reliability test report generated.

### Dependencies
- Sprint 2 incident tables and mapping logic.

### Estimation
- 36 story points.

## Sprint 4: Command Center UI Vertical Slice
### Goal
Deliver first usable Ambient-style command center experience.

### Stories
1. Implement command center shell with top bar + tri-pane layout.
2. Build live priority alert stream with severity/status filters.
3. Build dynamic feed tile framework (event-linked promotion logic in UI).
4. Build incident context panel with key fields and quick actions.
5. Implement deterministic empty/loading/error/offline states.

### Acceptance Criteria
- Operator can select alert and see contextual incident details.
- New high-severity event appears in queue and highlighted feed area.
- No panel lacks loading/error behavior.
- Mobile breakpoint remains functional for essential actions.

### Dependencies
- Sprint 3 stream availability.
- Existing dashboard base components.

### Estimation
- 44 story points.

## Sprint 5: Incident Workflow and Auditability
### Goal
Enable full operator action workflow with audit trail.

### Stories
1. Implement incident actions (`acknowledge`, `assign`, `escalate`, `resolve`, `dismiss`).
2. Add incident timeline view of events and operator actions.
3. Add optimistic UI rules with rollback on failure.
4. Add keyboard shortcuts for top triage actions.
5. Add audit log query endpoint and UI panel.

### Acceptance Criteria
- All incident actions are persisted and visible in timeline.
- Invalid transitions show clear blocking message.
- Keyboard workflow handles acknowledge/resolve without mouse.
- Audit trail contains actor, action, timestamp, before/after status.

### Dependencies
- Sprint 2 transition logic and Sprint 4 UI shell.

### Estimation
- 38 story points.

## Sprint 6: Investigations and Evidence Workspace
### Goal
Provide historical analysis and evidence retrieval workflows.

### Stories
1. Implement investigations page with advanced filtering.
2. Add timeline query and correlated event view.
3. Add evidence viewer (snapshot/clip metadata and preview path handling).
4. Add export summary endpoint and downloadable report format.
5. Add pagination and query performance indexes.

### Acceptance Criteria
- Investigator can retrieve all events for camera/zone/time range.
- Incident summary export includes event list and action trail.
- Evidence fallback state appears when media is missing.
- Query performance meets agreed threshold in test dataset.

### Dependencies
- Stable event and incident linkage from prior sprints.

### Estimation
- 42 story points.

## Sprint 7: Rules, Zones, and Operational Controls
### Goal
Operationalize configuration control for detection behavior.

### Stories
1. Implement rules management UI/API (thresholds, cooldowns, schedules).
2. Implement zone configuration view and validation behavior.
3. Add configuration audit logging.
4. Add rule simulation mode (dry run against historical events).
5. Add guardrails for dangerous config changes.

### Acceptance Criteria
- Rule changes are versioned and auditable.
- Zone/rule validation prevents invalid payloads.
- Simulation returns predicted alert impact.
- Config changes are reversible with clear history.

### Dependencies
- Event schema and investigation querying.

### Estimation
- 36 story points.

## Sprint 8: Hardening, Performance, and Release Readiness
### Goal
Stabilize system for thesis demo and operational evaluation.

### Stories
1. Run end-to-end reliability and latency test suite.
2. Optimize dashboard render performance under event burst conditions.
3. Finalize accessibility pass and operator UX polish.
4. Complete runbook and troubleshooting documentation.
5. Execute final UAT checklist and signoff.

### Acceptance Criteria
- Latency and reliability targets measured and reported.
- Burst test passes without UI freeze or state corruption.
- Accessibility issues are tracked and criticals resolved.
- Demo runbook enables consistent reproduction.

### Dependencies
- All prior sprint deliverables integrated.

### Estimation
- 34 story points.

## 5. Cross-Sprint Technical Enablers
- CI checks for backend tests and dashboard tests.
- Feature flags for incomplete modules.
- Fixture datasets for repeatable alert/incident testing.
- Contract tests between vision producer and backend ingestion.

## 6. Critical Path
1. Contract freeze (Sprint 1).
2. Incident data model and APIs (Sprint 2).
3. Real-time transport and health signals (Sprint 3).
4. Command center vertical slice (Sprint 4).
5. Incident actions and auditability (Sprint 5).

## 7. Risk Register by Sprint
- Sprint 2 risk: schema churn due to unresolved contract details.
- Sprint 3 risk: transport instability or reconnect edge cases.
- Sprint 4 risk: UI complexity outruns backend readiness.
- Sprint 6 risk: query performance under large event volume.
- Sprint 8 risk: unresolved quality debt before demo.

## 8. Tracking Metrics Per Sprint
- Planned vs completed story points.
- Escaped defects by severity.
- Mean cycle time per story.
- Demo readiness confidence score.
- Cumulative reliability trend.

## 9. Backlog File Ownership
- Product/plan owner updates priorities weekly.
- Engineering owner updates estimates after each retro.
- QA owner updates acceptance evidence before sprint closure.

## 10. Linked Plan Document
Primary plan source:
- `docs/AMBIENT_STYLE_DASHBOARD_PLAN.md`

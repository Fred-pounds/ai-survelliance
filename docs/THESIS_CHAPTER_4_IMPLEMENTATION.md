# Chapter 4: Implementation

## 4.1 Introduction

Chapter 3 set out *why* the system was designed the way it was — the
development approach, the rationale for choosing YOLOv8 and BoT-SORT/ByteTrack
over alternatives such as DeepSORT, the data and annotation strategy, and the
testing and evaluation methodology. This chapter describes *what was actually
built*: the end-to-end architecture and data flow, and the concrete
implementation of each of the system's five subsystems — the vision pipeline,
the behaviour engine, the backend API and database, the real-time dashboard,
and the supporting evaluation/run-capture harness.

Every section below is grounded in the code as it exists in the submitted
project (file paths and line numbers are cited so the implementation can be
inspected directly), not in an idealised design. Where the implementation
diverges from the original plan — for example, the discovery of two silent
defects in the pipeline during evaluation (§4.4.5) — that divergence is
described honestly, because it is part of the engineering record and is
revisited in full in Chapter 5.

## 4.2 System Architecture and Data Flow

### 4.2.1 End-to-end architecture overview

The system is a five-stage pipeline, each stage implemented as an
independently runnable component:

```
Video Source  →  Vision Pipeline  →  Behaviour Engine  →  FastAPI Backend  →  React Dashboard
(webcam/RTSP/    (YOLOv8n detection   (per-zone, per-track   (PostgreSQL,        (SSE live feed,
 file, managed     + ByteTrack/BoT-    state machine:         REST API,           incident triage,
 by the Sources    SORT tracking,      debounce → dwell-      auto-correlation,   zone drawing,
 subsystem)        zone membership)    time → emission)       SSE bus)            hardware control)
```

Each arrow in this diagram is a concrete, inspectable interface rather than an
in-process function call:

- **Video Source → Vision Pipeline**: an OpenCV `cv2.VideoCapture` handle,
  opened against whatever `--source` resolves to (a webcam index, an RTSP URL,
  or an uploaded file path under `data/uploads/`).
- **Vision Pipeline → Behaviour Engine**: an in-process Python call,
  `engine.update_track(track_id, zone_id, in_zone, dt, now_ts)`
  (`vision/src/pipeline.py:402`), invoked once per tracked person per zone per
  frame. The engine is a plain dataclass with no I/O of its own — it is unit
  testable in total isolation from OpenCV, YOLO, or the network (see
  `vision/tests/test_behavior_engine.py`).
- **Vision Pipeline → Backend**: an HTTP `POST /alerts` carrying a JSON
  payload that conforms to the frozen **Alert Event Contract v1**
  (`docs/ALERT_EVENT_CONTRACT.md`, summarised in §4.3.6). This is the single
  most important interface boundary in the system — vision and backend can be
  developed, tested, and even replaced independently as long as both honour
  this contract.
- **Backend → Dashboard**: two channels — a conventional REST API
  (`fetchAlerts`, `fetchIncidents`, `fetchZones`, …, all in
  `dashboard/src/api.js`) for on-demand reads/writes, and a persistent
  Server-Sent-Events stream (`GET /stream`) for push updates the moment
  something changes on the backend (§4.5.7, §4.6.2).
- **Dashboard → Backend → Vision Pipeline** (control path): the dashboard's
  Hardware tab can register a source, draw a zone polygon on a live preview,
  and start/stop the corresponding pipeline subprocess — closing the loop so
  an operator can configure detection behaviour without touching a terminal
  (§4.5.6, §4.6.5).

### 4.2.2 Module decomposition and runtime topology

The five logical stages above map onto four runtime processes plus a shared
database:

| Process | Language/framework | Entry point | Responsibility |
|---|---|---|---|
| Vision pipeline | Python 3 / OpenCV / Ultralytics YOLO | `vision/src/pipeline.py` | Capture → detect → track → zone-check → behaviour analysis → alert dispatch |
| Backend API | Python 3 / FastAPI / `asyncpg`-style PostgreSQL access | `backend/app/main.py` | REST + SSE surface, persistence, incident correlation, source process management |
| Dashboard | React 18 (Vite) | `dashboard/src/App.jsx` | Operator UI: live monitoring, event log, incident triage, hardware/zone configuration |
| PostgreSQL | — | `backend/migrations/*.sql` | Durable store for alerts, incidents, zones, rules, cameras/sources |

The backend itself is internally layered into four modules
(`docs/BACKEND_CODE_DETAILED_EXPLANATION.md`), a decomposition that keeps HTTP
concerns, validation, persistence, and real-time fan-out independently
testable:

- **`main.py`** — route declarations, request/response wiring, startup
  (`db.init_db()`, skippable via `BACKEND_SKIP_DB_STARTUP=1` for unit tests),
  and centralised exception handling.
- **`schemas.py`** — Pydantic models that define and validate every request
  and response shape (enums `EventType`, `IncidentStatus`,
  `IncidentPriority`; `AlertIn`/`AlertOut`; `IncidentOut`/`IncidentCreateIn`/
  `IncidentUpdateIn`; `ZoneIn`/`ZoneOut`; `RuleIn`/`RuleOut`; `SourceOut`; …).
- **`db.py`** — all SQL and business logic that touches PostgreSQL: alert
  insertion, incident correlation/creation, status-transition rules, zone/rule
  upsert, and migration bookkeeping.
- **`realtime.py`** — the in-memory `EventBus`/`StreamEvent` machinery that
  turns backend state changes into a live SSE feed for the dashboard.

### 4.2.3 Data flow walkthrough: an intrusion alert end to end

To make the architecture concrete, trace one real event — a person entering a
monitored zone — through every layer of the system:

1. The vision pipeline's tracking loop assigns the person a persistent
   `track_id` and computes their bounding-box centre each frame
   (`pipeline.py:387-389`).
2. Once the track is old enough to be trusted
   (`state.age_frames >= cfg.min_track_age_frames`, `pipeline.py:398`), the
   pipeline checks the centre point against every zone polygon registered for
   this camera using `cv2.pointPolygonTest` (`point_in_polygon`,
   `pipeline.py:159-161`) and calls `engine.update_track(...)` once per zone.
3. Inside the engine, the entry-debounce counter reaches its threshold,
   `in_zone_confirmed` flips to `True`, and — because the zone's rule has
   `intrusion_enabled=True` — `_emit_if_allowed` checks the
   `(track_id, zone_id, "intrusion")` cooldown table, finds no recent emission,
   and returns an event dict (`behavior_engine.py:60-71`, `:101-123`).
4. The pipeline captures the current frame to disk as JPEG evidence
   (`cv2.imwrite`, filename `f"{camera_id}_{int(now_ts)}_{event_type}.jpg"`,
   `pipeline.py:411-415`) and assembles a payload that exactly matches the
   Alert Event Contract v1 — `timestamp`, `camera_id`, `track_id`, `zone_id`,
   `event_type`, `confidence`, `snapshot_path` (`pipeline.py:417-425`).
5. `post_alert()` `POST`s this JSON to the backend's `/alerts` endpoint
   (`pipeline.py:426-430`); the outcome (success/failure) and the full payload
   are appended to that run's `alerts.jsonl` for later evaluation
   (`pipeline.py:437-444`).
6. On the backend, `main.py`'s `POST /alerts` handler validates the payload
   against `schemas.AlertIn`, calls `db.create_alert()`, which inserts the row
   *and* runs the auto-correlation logic described in §4.5.3 — either linking
   the new alert to an existing open incident or creating a new one.
7. `db.create_alert()` (and the incident functions it calls) publish named
   events onto the shared `EventBus` — `alert.created`, and possibly
   `incident.created` or `incident.updated` (`realtime.py`).
8. Every dashboard client currently subscribed to `GET /stream` receives these
   events within ~750 ms (the SSE keepalive interval) without polling
   (`realtime.py`, `App.jsx:207-209`).
9. The dashboard's event handler updates `events`/`incidents` state, the
   Command tab's live feed and the Event Log both re-render with the new
   alert, the linked incident's status pill appears, and the JPEG evidence
   becomes viewable as a thumbnail via `getSnapshotUrl` (`App.jsx:628`).

This nine-step trace is not hypothetical — it is exactly the flow exercised
end-to-end by the evaluation runs described in Chapter 5, and the same flow an
operator sees during a live demo.

### 4.2.4 Technology stack: what was used (see Chapter 3 §3.4 for why)

| Layer | Technology | Where it appears |
|---|---|---|
| Detection | YOLOv8n (Ultralytics), `yolov8n.pt` | `vision/src/pipeline.py` model load |
| Tracking | ByteTrack (`bytetrack.yaml`) / BoT-SORT (`botsort.yaml`), selected via `--tracker-config` | `model.track(..., tracker=cfg.tracker_config)` |
| Computer vision utilities | OpenCV (`cv2`) — capture, polygon test, drawing, JPEG encode | `pipeline.py` throughout |
| Backend framework | FastAPI + Pydantic | `backend/app/main.py`, `schemas.py` |
| Database | PostgreSQL, plain-SQL migrations with a `schema_migrations` tracking table | `backend/migrations/000{1-4}_*.sql`, `db.run_migrations()` |
| Real-time transport | Server-Sent Events (hand-rolled `EventBus`, no external pub/sub) | `backend/app/realtime.py` |
| Frontend | React 18 + Vite, plain CSS (no UI framework) | `dashboard/src/` |
| Process orchestration | `subprocess` (pipeline launched/stopped as a managed child process per source) | `main.py` `/sources/{id}/start`, `/sources/{id}/stop` |

Chapter 3 §3.4 already justifies each of these choices (in particular why
BoT-SORT/ByteTrack were retained over DeepSORT, and why a hand-rolled SSE bus
was chosen over a message broker for a single-operator prototype). This table
exists only to anchor that rationale to the concrete implementation discussed
in the rest of this chapter.

## 4.3 Vision Pipeline Implementation

The vision pipeline (`vision/src/pipeline.py`, ~520 lines) is a single-process
Python program that owns the entire perception-to-alert path for one video
source. It is deliberately structured as a CLI tool first and a managed
subprocess second: every parameter that affects detection, tracking, or
behaviour is exposed as a command-line flag (and an environment-variable
fallback) via `VisionConfig` and `parse_args`/`build_config`, which is what
allows the backend's Sources subsystem to launch it programmatically with
per-camera settings (§4.5.6).

### 4.3.1 Detection and tracking integration

Detection and tracking are not implemented from scratch; the pipeline relies
on Ultralytics' combined `model.track()` API, which performs YOLOv8 inference
and feeds the resulting boxes into a configurable tracker (ByteTrack or
BoT-SORT) in one call:

```python
results = model.track(
    frame, persist=True, verbose=False,
    tracker=cfg.tracker_config, conf=cfg.tracker_confidence, iou=cfg.tracker_iou,
)
```

`persist=True` is essential — it tells Ultralytics to keep tracker state alive
across calls so that the same physical person retains the same `track_id`
from one frame to the next. The pipeline then filters detections to the
person class only (`cls_id == cfg.person_class_id`, default `0` — the COCO
"person" index) and computes each box's centroid as the point that is checked
against zone polygons (`pipeline.py:378-389`).

A **model/tracker warm-up call** — a single dummy `model.track()` invocation
on a blank `np.zeros((480, 640, 3))` frame issued immediately after the model
loads, before the timing loop starts — was added during the evaluation phase
to absorb the tracker's first-call lazy-import cost (~3.85 s in the test
environment) outside of any timed `dt`. This was not part of the original
design; it was added in direct response to a defect the evaluation surfaced
(§4.4.5, and Chapter 5 §1).

### 4.3.2 Configuration system

`VisionConfig` (`vision/src/config.py`) is a single dataclass that centralises
every tunable parameter the pipeline depends on — detection thresholds
(`tracker_confidence=0.25`, `tracker_iou=0.45`), behavioural thresholds
(`loiter_seconds_threshold=30.0`, `event_cooldown_s=10.0`,
`entry_debounce_frames=1`, `exit_debounce_frames=1`,
`min_track_age_frames=8`, `max_missed_frames=10`), networking
(`backend_alert_url`, `backend_timeout_s`), identity (`camera_id`,
`loiter_zone_id`, `loiter_zone_polygon`), and run-capture options
(`enable_run_capture`, `run_base_dir`, `run_label`, `log_interval_s`).

Every field can be set three ways — CLI flag, `VISION_*` environment variable
(via `VisionConfig.from_env()`), or dataclass default — which is what makes
the same `pipeline.py` usable both as a developer's command-line tool (the
exact invocation used for the Chapter 5 evaluation runs is reproduced in
`evaluation/results_eval_loiter_intrusion_01.md` §7) and as a subprocess
launched by the backend with parameters resolved from a camera's stored
configuration.

### 4.3.3 Zone model and multi-zone support

Zones are **normalised polygons**: each vertex is a pair of floats in
`[0.0, 1.0]`, expressed relative to frame width/height rather than in pixels.
`parse_polygon` (`pipeline.py`) detects whether incoming coordinates are
already normalised (`0.0 <= x <= 1.0`) and scales them to the current frame's
pixel dimensions before constructing the polygon used by
`cv2.pointPolygonTest`. This single design decision is what allows a zone
drawn once — in the dashboard, on a preview image of arbitrary resolution — to
be reused correctly by a pipeline processing frames at a different resolution,
and is the same normalised representation the Alert Event Contract and the
zones API exchange (`zone["polygon"]` is a semicolon-separated `"x,y;x,y;..."`
string of normalised floats).

Multi-zone support is implemented through four cooperating helpers
(`pipeline.py:159-235`):

- **`default_zones(cfg)`** builds a single-zone fallback dictionary from the
  CLI/env configuration (`cfg.loiter_zone_id`, `cfg.loiter_zone_polygon`, and
  a `ZoneRule` built from `cfg.loitering_enabled`/`cfg.intrusion_enabled`/
  `cfg.loiter_seconds_threshold`/`cfg.event_cooldown_s`). This guarantees the
  pipeline always has *something* to check against, even with no backend.
- **`zone_rule_from_rules(rules_for_zone, cfg)`** converts the backend's raw
  per-zone, per-event-type rule rows into a `ZoneRule` — picking up
  `threshold_seconds`/`cooldown_seconds` from whichever rule is present and
  defaulting missing fields back to the CLI configuration.
- **`fetch_remote_zones(base_url, camera_id, timeout_s, cfg)`** performs
  `GET /zones` and `GET /rules` against the backend, filters to zones whose
  `camera_id` matches this pipeline instance and which are `enabled`, and
  builds a `{zone_id: {polygon_spec, rule}}` mapping. **It returns `None` on
  any network failure or when the camera has no zones** — a deliberate
  fail-safe that lets the caller fall back to `default_zones(cfg)` rather than
  running with no zones at all (§4.7.2).
- The main loop calls `fetch_remote_zones` once at startup and then re-syncs
  every `ZONE_SYNC_INTERVAL_S = 15.0` seconds, so a zone drawn or edited in
  the dashboard takes effect on a *running* camera within 15 seconds, with no
  restart required.

Each frame, every tracked person's centroid is checked against **every**
zone polygon registered for that camera (`pipeline.py:399-409`), and
`engine.update_track()` is invoked once per `(track, zone)` pair — meaning a
single person can simultaneously be "loitering" in one zone and "intruding"
into an adjacent one, each tracked through completely independent state.

### 4.3.4 Run capture and structured logging

When `cfg.enable_run_capture` is set, `setup_run_dir()` creates a
timestamped directory under `cfg.run_base_dir`
(`evaluation/runs/<timestamp>[-<label>][-NN]/`, with a numeric suffix to avoid
collisions, `pipeline.py:241-258`), and `setup_logger()` attaches a
`logging.FileHandler` writing `runtime.log` inside it
(`pipeline.py:261-272`). Three further artefacts are written per run:

- **`run_meta.json`** — the resolved configuration and run directory path,
  written immediately at startup (`pipeline.py:290-295`).
- **`alerts.jsonl`** — one JSON line per alert dispatch attempt, recording the
  wall-clock timestamp, whether the `POST` succeeded, and the full payload
  (`pipeline.py:437-444`). This is the file the evaluation harness consumes
  (§4.3.6, Chapter 5 §2).
- **`summary.json`** — end-of-run aggregate metrics (frames processed,
  duration, average FPS, detection counts, alert success/failure totals,
  `started_at`), written once the main loop exits (`pipeline.py:507-509`).

This run-capture machinery exists purely to make the system *measurable*: it
is what turned "run the pipeline and eyeball the console" into a reproducible
artefact that could be scored against ground truth, compared between trackers,
and cited with concrete numbers in Chapter 5 — without it, the evaluation in
that chapter would not have been possible.

### 4.3.5 Evidence snapshot pipeline

Every emitted alert is paired with photographic evidence. `SNAPSHOTS_DIR`
(`pipeline.py:18-19`, resolved to `data/snapshots/` relative to the project
root) is created at import time, and the moment an event is emitted the
*current frame* — not a delayed or buffered one — is written to disk as a
JPEG via `cv2.imwrite`, named deterministically as
`f"{camera_id}_{int(now_ts)}_{event_type}.jpg"` (`pipeline.py:411-415`). The
relative URL `/snapshots/<filename>` is what travels inside the alert
payload's `snapshot_path` field; the backend mounts `data/snapshots/` as a
static directory at that prefix, and the dashboard renders it directly as an
`<img>` thumbnail in the Event Log (`getSnapshotUrl`, `App.jsx:628`).

Capturing on the *triggering* frame rather than recording continuously is a
deliberate storage/complexity trade-off discussed further in §4.7.3.

### 4.3.6 The Alert Event Contract and dispatch

`docs/ALERT_EVENT_CONTRACT.md` freezes the JSON shape exchanged between the
vision pipeline and the backend as **v1**:

| Field | Type | Notes |
|---|---|---|
| `timestamp` | number | epoch seconds, wall-clock |
| `camera_id` | string | identifies the source camera |
| `track_id` | integer | tracker-assigned persistent ID |
| `zone_id` | string | which zone triggered the event |
| `event_type` | enum | `"loitering"` \| `"intrusion"` |
| `confidence` | number \| null | reserved for future detection-confidence reporting; currently always `null` |
| `snapshot_path` | string \| null | relative URL to the evidence JPEG |

The contract document is explicit that this shape may only be **extended**
(new optional fields) without a version bump; any breaking change requires a
v2. Treating this as a frozen interface — rather than letting it drift in
lock-step with whichever module changed last — is what allows the vision
pipeline, the backend, and the evaluation harness to be developed and tested
independently while still guaranteeing they agree on the wire format. `
post_alert()` (`pipeline.py`) is the single function responsible for honouring
it: it serialises the payload, `POST`s it to `cfg.backend_alert_url` with a
configurable timeout, and returns a boolean success flag that feeds both the
in-memory run metrics and the `alerts.jsonl` audit trail.

## 4.4 Behaviour Engine Implementation

The behaviour engine (`vision/src/behavior_engine.py`, 124 lines) is the
component that turns raw "is this point inside this polygon this frame?"
booleans into meaningful, debounced, rate-limited *events*. It is implemented
as three small dataclasses and one state-machine method, with **no
dependency on OpenCV, the network, or even wall-clock time** (it accepts
`now_ts` as a parameter) — a design choice made specifically so it could be
exhaustively unit-tested with synthetic `dt`/`age_frames` sequences
(`vision/tests/test_behavior_engine.py`), independent of the rest of the
pipeline.

### 4.4.1 Data model

```python
@dataclass
class ZoneRule:
    loitering_enabled: bool = True
    intrusion_enabled: bool = True
    loiter_threshold_s: float | None = None
    cooldown_s: float | None = None

@dataclass
class TrackZoneState:
    in_zone_confirmed: bool = False
    dwell_time_s: float = 0.0
    loitering_emitted: bool = False
    pending_in_frames: int = 0
    pending_out_frames: int = 0
```

`BehaviorEngine` itself (`behavior_engine.py:22-30`) holds a global default
threshold/cooldown/debounce configuration, a `zone_rules` map for per-zone
overrides, a `track_states: dict[int, dict[str, TrackZoneState]]` — i.e. a
*nested* state table keyed first by track, then by zone — and a
`_last_emitted: dict[(track_id, zone_id, event_type), float]` cooldown table.
The nesting is what gives every `(track, zone)` pair fully independent dwell
accounting and emission history, which is what makes simultaneous
multi-zone behaviour (§4.3.3) correct rather than coincidental.

### 4.4.2 The `update_track` state machine

`update_track(track_id, zone_id, in_zone, dt, now_ts)`
(`behavior_engine.py:38-99`) is called once per `(track, zone)` per frame and
runs a small explicit state machine:

1. **Entry debounce.** While `in_zone` is `True`, `pending_in_frames`
   increments and `pending_out_frames` resets to zero. Once
   `pending_in_frames >= entry_debounce_frames` *and* the zone is not already
   confirmed, `in_zone_confirmed` flips to `True` — and, if the zone's rule
   enables intrusion detection, an **intrusion** event is requested via
   `_emit_if_allowed` (line 60-71). This debounce exists to absorb single-frame
   detector flicker at a zone boundary; with the system's chosen default
   (`entry_debounce_frames=1`) it degrates to "confirm on first in-zone
   frame", which — as Chapter 5 documents — has real behavioural consequences.
2. **Dwell accumulation.** Once confirmed, `dwell_time_s` accumulates `dt`
   every frame the track remains in zone. The moment it first crosses
   `loiter_threshold_s` *and* the zone enables loitering *and* it has not
   already fired (`loitering_emitted` is `False`), a **loitering** event is
   requested, and — critically — `loitering_emitted` is set to `True`
   *unconditionally on the attempt*, not only on a successful emission
   (line 73-90). This is the "one-shot" guarantee: a continuously-loitering
   subject produces exactly one loitering alert per zone visit, not one every
   frame.
3. **Exit debounce and reset.** While `in_zone` is `False`,
   `pending_out_frames` increments; once it reaches `exit_debounce_frames`
   *and* the zone was confirmed, the engine resets `in_zone_confirmed`,
   `dwell_time_s`, and `loitering_emitted` back to their initial values
   (line 91-97) — so a person who leaves and later re-enters the same zone is
   treated as a fresh visit, capable of triggering both alert types again.

### 4.4.3 Cooldown enforcement

`_emit_if_allowed` (`behavior_engine.py:101-123`) is the single choke point
through which every event must pass before being returned to the caller. It
looks up `_last_emitted[(track_id, zone_id, event_type)]`; if an emission
happened less than `cooldown_s` seconds ago, it returns `None` (suppressing
the event) — otherwise it records the current timestamp and constructs the
event dict (optionally carrying `dwell_time_s`, rounded to two decimals, for
loitering events). Centralising this check in one place — rather than
duplicating cooldown logic at each of the two call sites — is what guarantees
intrusion and loitering cooldowns behave identically and cannot drift apart as
the engine evolves.

### 4.4.4 Temporal rule definitions

The two supported behaviours are defined operationally, not just
conceptually, by this state machine:

- **Intrusion** = the *edge* event of a track's zone-membership transitioning
  from unconfirmed to confirmed (i.e. "this person just entered a zone they
  shouldn't be in"). It fires once per confirmed entry, gated by the entry
  debounce and the cooldown.
- **Loitering** = the *level* event of continuous confirmed dwell time
  crossing a configurable threshold (i.e. "this person has been in this zone
  too long"). It fires once per continuous visit, the moment the threshold is
  first crossed, gated by the one-shot flag and the cooldown.

Both are fully parameterised per zone via `ZoneRule` (threshold, cooldown,
and independent enable flags for each behaviour), which is what allows a
single deployment to define, say, a strict 5-second loiter threshold on a
restricted doorway and a lenient 60-second threshold on an open lobby, purely
through the dashboard's zone/rule configuration UI (§4.5.5, §4.6.5) — with no
code changes.

### 4.4.5 Interaction with track-age gating, and the bugs it exposed

The engine is intentionally ignorant of *how old* a track is — that
responsibility sits with the pipeline, which is supposed to withhold
`update_track()` calls until `state.age_frames >= cfg.min_track_age_frames`
(default `8`), so that a few frames of detector noise cannot masquerade as a
real, persistent track. This separation of concerns is sound in principle, but
the evaluation phase (Chapter 5) discovered that the original implementation
applied this gate *after* calling into the engine rather than *before* —
which, combined with the engine's one-shot/cooldown side effects, caused a
structural defect: any subject already inside a zone on first detection would
permanently never receive an intrusion alert, because the engine "burned" its
one-shot emission on a too-young, discarded observation. The fix
(`pipeline.py:398`, reproduced in §4.2.3 step 2) moved the age check to gate
the call to `engine.update_track()` itself. This episode — and a second,
related cold-start defect — are described in full, with timing data and
before/after evidence, in Chapter 5 §1; they are mentioned here only to
explain *why* the gating sits exactly where it does in the final code.

## 4.5 Backend Implementation

### 4.5.1 Layered architecture

The backend (`backend/app/`) is a FastAPI application split into the four
modules introduced in §4.2.2. The benefit of this separation is concrete: HTTP
route declarations (`main.py`) can change shape without touching SQL;
validation rules (`schemas.py`) are enforced identically regardless of which
route triggers them (FastAPI raises `RequestValidationError`, which
`main.py`'s `validation_exception_handler` wraps into a uniform
`{"error": {"code", "message"}}` envelope — `ApiErrorOut`/`ApiErrorDetail` in
`schemas.py`); and the realtime fan-out (`realtime.py`) is a single shared
object (`bus = EventBus()`) that any DB function can publish to without
knowing who is listening or how.

### 4.5.2 Database schema and migrations

Schema evolution is handled by a minimal home-grown migration runner,
`db.run_migrations()`, which scans `backend/migrations/*.sql` in filename
order and tracks which have been applied in a `schema_migrations` table —
deliberately simple (no rollback support, no ORM) because the project's scope
does not warrant a heavier tool. Four migrations define the entire schema:

| Migration | Tables | Purpose |
|---|---|---|
| `0001_create_alerts.sql` | `alerts` | `id, timestamp, camera_id, track_id, zone_id, event_type, confidence, snapshot_path, created_at` — the durable record of every event the vision layer ever emits |
| `0002_create_incidents.sql` | `incidents`, `incident_events`, `incident_actions` | Incident records with status/priority, a junction table linking incidents to the alerts that compose them, and an append-only audit timeline of operator actions |
| `0003_create_zones_rules.sql` | `zones`, `rules` | Per-camera zone polygons and per-`(zone_id, event_type)` behaviour rules (composite primary key) |
| `0004_create_sources.sql` | `sources` | `id, name, type ('webcam'\|'rtsp'\|'file'), path, status ('stopped'\|'running'\|'error'), pid, created_at, updated_at` plus a trigger that auto-maintains `updated_at` |

This schema is the persistence-layer mirror of the architecture diagram in
§4.2.1: `alerts` is the durable form of the Alert Event Contract; `zones` and
`rules` are the durable form of the behaviour-engine configuration described
in §4.4.4; `incidents`/`incident_events`/`incident_actions` exist purely to
support the operator-facing triage workflow described in §4.5.4; and
`sources` exists to support the camera-management workflow in §4.5.6.

### 4.5.3 Alert ingestion and incident auto-correlation

`POST /alerts` is the contract endpoint the vision pipeline targets. The
handler validates the body against `schemas.AlertIn` and calls
`db.create_alert()`, which does two things in one transaction: it inserts the
alert row, and it runs **auto-correlation** — `db._find_matching_active_incident()`
searches for an existing incident on the same camera and zone whose status is
`open`, `acknowledged`, or `in_progress` and whose most recent linked alert
falls within a configurable correlation window
(`get_incident_correlation_window_seconds()`, environment variable
`BACKEND_INCIDENT_CORRELATION_WINDOW_S`, default **300 seconds**). If a match
is found, the new alert is linked to that incident
(`_link_alert_to_incident_in_tx`); otherwise a fresh incident is created
(`_create_incident_for_alert`), with its initial priority derived from the
event type — `_priority_for_event_type()` maps `intrusion → high` and
`loitering → medium`.

This logic exists to solve a real operational problem: a single loitering
subject triggers a *new* loitering alert roughly every `event_cooldown_s`
seconds for as long as they remain (subject to the engine's one-shot/cooldown
behaviour, §4.4.2-4.4.3). Without correlation, an operator's incident queue
would fill with dozens of near-duplicate entries for one continuous event.
With it, all of those alerts collapse into a single incident that simply
accumulates linked alerts — exactly the abstraction an operator needs to
triage *situations*, not raw detector output.

### 4.5.4 Incident lifecycle: status FSM and audit timeline

Incidents move through an explicit status lifecycle —
`open → acknowledged → in_progress → {resolved, dismissed}` — enforced by
`db.update_incident()`, which only permits transitions the schema's
`IncidentStatus` enum and the backend's transition rules allow (terminal
states `resolved`/`dismissed` cannot be re-opened through this endpoint).
Every status change and every operator action is additionally recorded as an
immutable row in `incident_actions` via `create_incident_action()` — giving
the system an append-only audit trail of who did what and when
(`actor`, `action`, `created_at`), retrievable via
`GET /incidents/{id}/actions`. `IncidentPriority` (`low|medium|high|critical`)
is similarly mutable through `update_incident()`, which is what lets an
operator escalate an incident's priority as part of the same action that
changes its status (used directly by the dashboard's "Escalate" button,
§4.6.4).

### 4.5.5 Zone and rule management endpoints

`GET/PUT /zones[/{zone_id}]` and `GET/PUT /rules[/{zone_id}/{event_type}]`
expose the persistence layer that the vision pipeline's
`fetch_remote_zones()` reads from (§4.3.3) and that the dashboard's
zone-drawing UI writes to (§4.6.3). `rules` uses a composite primary key of
`(zone_id, event_type)`, which directly encodes the data model established in
§4.4.4 — each zone can have at most one loitering rule and one intrusion
rule, each independently enabled/disabled with its own threshold and cooldown.
One known gap, documented for completeness: `dashboard/src/api.js` exports a
`deleteZone()` client function that calls `DELETE /zones/{id}`, but no such
route is registered in `main.py` — it is currently unreachable dead code on
the frontend (it is not wired into any UI control), but would 404 if it ever
were.

### 4.5.6 Sources subsystem

The Sources subsystem (`sources` table, migration `0004`; seven endpoints
registered at `main.py:531-637`: `GET/POST /sources`,
`DELETE /sources/{id}`, `GET /sources/{id}/stream`,
`POST /sources/{id}/start`, `POST /sources/{id}/stop`, `POST /upload`) is what
turns the system from "a script you run by hand against a hardcoded camera"
into "a dashboard where an operator registers cameras and switches them on and
off". `POST /sources/{id}/start` launches `vision/src/pipeline.py` as a
managed `subprocess`, passing that source's stored configuration (camera ID,
path/URL, model, thresholds) as CLI arguments, records the resulting PID and
sets `status='running'`; `POST /sources/{id}/stop` terminates that process and
resets the status. `GET /sources/{id}/stream` proxies a live MJPEG feed from
the source for the dashboard's preview `<img>` element (`App.jsx:387-388`,
`getSourceStreamUrl`), and `POST /upload` (requiring `python-multipart` for
`UploadFile`/`File` handling — one of two hidden dependencies discovered
during this project's bring-up) accepts a video file and stores it under
`data/uploads/` so it can be registered as a `'file'`-type source — this is
how the evaluation clip in Chapter 5 reached the pipeline as a realistic
"camera".

### 4.5.7 Real-time delivery: the SSE event bus

Rather than have the dashboard poll the REST API on a timer — wasting
requests when nothing has changed and adding latency when something has — the
backend pushes state changes to connected clients over a single persistent
HTTP connection using Server-Sent Events. `realtime.py` implements this with
two small pieces: a `StreamEvent` dataclass (`seq`, `event_type`, `payload`)
and an `EventBus` — a thread-safe ring buffer (`deque`, `max_events=1000`)
with a monotonically increasing `_seq` counter. Every state-mutating route in
`main.py` calls `bus.publish(event_type, payload)` after a successful write —
named events include `alert.created`, `alerts.cleared`, `incident.created`,
`incident.updated`, `incident.action_created`, `incident.alert_linked`,
`zone.updated`, and `rule.updated`. `GET /stream` is an async generator
(`stream_events`) that converts buffered/new events to SSE wire format
(`_to_sse`: `id:`, `event: update`, `data:` lines) and sends a keepalive
comment every 0.75 seconds so idle connections are not dropped by
intermediate proxies. `bus.get_since(seq)` allows a reconnecting client to
request only events it missed — giving the stream at-least-once delivery
semantics across brief network interruptions without requiring a full
reload.

### 4.5.8 Error handling and validation

Every request body is validated against an explicit Pydantic schema before any
business logic runs; FastAPI's automatic 422 responses are intercepted by
`validation_exception_handler` and `http_exception_handler` and rewritten into
the uniform `{"error": {"code": ..., "message": ...}}` shape defined by
`ApiErrorOut`/`ApiErrorDetail`, so API consumers (the dashboard, the vision
pipeline, and the test suite) never have to special-case FastAPI's default
error format versus the application's own. `POST /alerts` additionally returns
a documented `503` (`responses={503: {"model": ApiErrorOut}}`) for the case
where the database is unreachable — a state the vision pipeline's
`post_alert()` handles by simply logging the failure and continuing (alerts
are not retried or queued; this trade-off is discussed in §4.7).

## 4.6 Dashboard Implementation

The dashboard (`dashboard/src/App.jsx`, 709 lines; `api.js`, 242 lines, 28
exported client functions; `styles.css`) is a single-page React application
built with Vite. It deliberately rejects a heavyweight component library or
state-management framework in favour of plain `useState`/`useMemo`/`useRef`
and a flat component tree — appropriate for an application whose entire job is
to display one operator's view of one backend's state in real time.

### 4.6.1 Three-tab structure

The UI is organised into three tabs, declared as a simple array of
`{id, label, short}` objects (`App.jsx:26-28`):

- **Command** (`monitor`, `renderMonitor()` at `App.jsx:381`) — the primary
  live-monitoring surface: current alerts, incident counts, health status.
- **Event Log** (`logs`, `renderLogs()` at `App.jsx:589`) — a filterable,
  chronological history of every alert, each row carrying its linked
  incident's status pill, action buttons, and evidence thumbnail.
- **Hardware** (`hardware`, `renderHardware()` at `App.jsx:456`) — camera/
  source registration, live preview, start/stop control, and in-browser zone
  drawing.

Tab switching (`App.jsx:681-682`) is a pure client-side state change
(`activeMode`); the main render function (`App.jsx:695-697`) dispatches to
exactly one of the three render functions, keeping each tab's logic isolated
and independently reasoned about.

### 4.6.2 Real-time data flow

On mount, `loadData()` (`App.jsx:153`) performs an initial bulk fetch using
`Promise.allSettled` across `fetchEvents`, `fetchIncidents`, `fetchCameras`,
`fetchHealthMetrics`, `fetchZones`, `fetchRules`, and `fetchSources` — tolerant
of any individual endpoint failing — and additionally builds
`incidentsByAlertId`, a lookup map from numeric alert ID to its linked
incident, by issuing a parallel `fetchIncidentAlerts(incident.id)` call for
every currently-active incident. This map is what lets the Event Log render an
incident-status pill *next to the alert that caused it* without the operator
needing to cross-reference two separate views.

After the initial load, a persistent `EventSource` connection
(`new EventSource(`${API_BASE_URL}/stream`)`, held in a `useRef` so it
survives re-renders, `App.jsx:207-209`) listens for the named SSE events
described in §4.5.7 and patches the relevant piece of local state directly —
no full reload, no polling interval driving the common case. (A timed
auto-cycle interval, `App.jsx:241`, exists separately, purely as a UX
convenience to rotate the operator's attention across cameras — it is not
the mechanism by which new data arrives.)

### 4.6.3 Zone-drawing UI

`ZoneDrawer` (`App.jsx:43`, a small presentational component taking
`{points, onClick, onClear, onSave}`) overlays an SVG polyline on the live
camera preview. It converts raw mouse-click pixel coordinates into the
**normalised** `[0,1]` coordinate space the rest of the system uses —
`(e.clientX - rect.left) / rect.width` and the equivalent for `y`, measured
against a `containerRef` bound to the preview image — and renders the
in-progress polygon as `points.map(p => `${p.x*100},${p.y*100}`)`. When the
operator finishes drawing (≥ 3 points) and saves
(`App.jsx:345-354`), the points are serialised into the same
`"x,y;x,y;..."` polygon-spec string the backend stores and the vision
pipeline's `parse_polygon` consumes, a fresh `zone-{sourceId}-{timestamp}` ID
is generated, and the zone is persisted via `upsertZone`/`upsertRule`. This is
the concrete mechanism behind the architectural claim in §4.2.1 that "drawing
a zone in the dashboard changes detection behaviour for that camera within 15
seconds" — there is no intermediate translation step or manual configuration
file; the browser writes exactly the representation the pipeline reads.

### 4.6.4 Incident action wiring

Each Event Log row that has a linked incident exposes Acknowledge/Escalate/
Resolve controls, driven by a small declarative map,
`INCIDENT_ACTIONS` — `acknowledge → status: 'acknowledged'`,
`escalate → status: 'in_progress', priority: 'high'`,
`resolve → status: 'resolved'` — and a guard function,
`isIncidentActionAvailable(status, actionKey)` (`App.jsx:37`), which disables
buttons that are not valid from the incident's current status (terminal states
`resolved`/`dismissed` disable everything; "Acknowledge" is only available
from `open`). `handleAction(alertId, actionType)` (`App.jsx:252`) looks up the
alert's linked incident via `incidentsByAlertId`, calls
`updateIncident(incident.id, {status, priority?})` — exercising exactly the
status-FSM enforced server-side in §4.5.4 — and then
`createIncidentAction(incident.id, {action, actor: 'dashboard-operator'})` to
write the audit-trail entry. Both calls are real backend round-trips; nothing
about incident state is faked or optimistically rendered without server
confirmation. New CSS classes (`.log-incident`, `.incident-pill` with status
colour variants, `.incident-actions`) give the pill and buttons a status-coded
appearance the operator can scan at a glance.

### 4.6.5 Hardware/sources management and live preview

`renderHardware()` (`App.jsx:456`) is the operator's control surface for the
Sources subsystem (§4.5.6): registering a new webcam/RTSP/file source
(`newSource` state, `upsertSource`), starting/stopping it
(`source.status === 'running' ? stopSource(source.id) : startSource(source.id)`,
`App.jsx:317`), uploading a video file with progress feedback
(`uploadVideo`, `uploadProgress` state, `App.jsx:329`), and viewing a live
MJPEG preview of the active source through a plain `<img src={getSourceStreamUrl(activeSource.id)}>`
element (`App.jsx:387-388`) — deliberately the simplest possible
browser-native mechanism for displaying a server-pushed live video stream,
requiring no WebRTC signalling or video-element buffering logic. The same tab
hosts the `ZoneDrawer` overlay (§4.6.3) directly on top of this preview, so
configuring *what* a camera watches for and *seeing* what it currently sees
are the same screen.

### 4.6.6 Evidence display

`mapEventToUI(event)` (`App.jsx:94`) normalises a raw alert object for
display — converting its epoch `timestamp` to a locale time string and its
`confidence` to a percentage — and the Event Log renders each alert's
`snapshot_path` as an `<img src={getSnapshotUrl(alert.snapshot_path)}>`
thumbnail (`App.jsx:628`), giving the operator immediate visual confirmation
of *what the camera saw* at the moment of the alert, sourced directly from the
JPEG the vision pipeline wrote to disk in §4.3.5 — with no separate review
step, no manual file lookup, and no risk of the evidence and the alert record
drifting apart, since both are written atomically from the same triggering
frame.

## 4.7 Engineering Decisions, Trade-offs, and Failure Handling

### 4.7.1 Configuration over hardcoding

Nearly every numeric and identifying parameter in the vision layer —
detection thresholds, behavioural thresholds, debounce/cooldown windows,
camera and zone identities — is a `VisionConfig` field reachable by CLI flag,
environment variable, or (for zones/rules) live backend fetch, rather than a
constant buried in the detection loop. The direct payoff is visible in the
evaluation: the Chapter 5 experiments needed a *5-second* loiter threshold
(rather than the system's 30-second operational default) to fit a meaningful
alert inside a short test clip, and a dedicated `cam-eval-01` identity to keep
test data cleanly separated from live data — both achieved with command-line
flags and zero code changes (`evaluation/results_eval_loiter_intrusion_01.md`
§7).

### 4.7.2 Graceful degradation in zone synchronisation

`fetch_remote_zones()` returning `None` on *any* failure — network error,
unreachable backend, or simply a camera with no zones configured yet — and the
caller falling back to `default_zones(cfg)` (§4.3.3) is a deliberate
fail-open design: a transient backend outage degrades the pipeline to its
single-zone CLI configuration rather than stopping detection altogether or
crashing. The cost of this choice is that a camera could silently run on stale
or default zone data for up to `ZONE_SYNC_INTERVAL_S` (15 s) after a network
blip — judged an acceptable trade-off for a campus-security prototype, where
"keep watching with slightly stale rules" is clearly preferable to "stop
watching".

### 4.7.3 Snapshot-on-event versus continuous recording

The system captures a still JPEG only at the moment an event is emitted
(§4.3.5), rather than recording continuous video. This trades the ability to
review the seconds *before* an alert (useful for understanding how a situation
developed) for a dramatic reduction in storage, bandwidth, and complexity —
no video encoding pipeline, no retention/rotation policy, no per-camera
storage budget to manage. For a final-year prototype whose job is to prove the
detection-to-alert path works end-to-end, a single frame of unambiguous
evidence per event was judged sufficient; continuous recording with a rolling
buffer is named explicitly as future work in Chapter 7.

### 4.7.4 Push (SSE) over polling

Choosing a hand-rolled SSE bus (§4.5.7) over having the dashboard poll
`GET /alerts` on an interval avoids the fundamental tension of polling — too
slow an interval means stale data and a sluggish-feeling UI; too fast wastes
requests and database load for no benefit when nothing has changed. SSE keeps
the dashboard current within roughly the keepalive interval (~750 ms) while
issuing a request only when there is something to send, at the cost of holding
one open connection per dashboard client — a cost that is negligible for the
single- or few-operator deployment this prototype targets, and that was judged
not to justify the operational complexity of an external broker (Redis
pub/sub, message queue) for this scale (Chapter 3 §3.4 expands on this
trade-off from the design-rationale side).

### 4.7.5 The correlation window as an operational tunable

Making the incident-correlation window an environment variable
(`BACKEND_INCIDENT_CORRELATION_WINDOW_S`, §4.5.3) rather than a hardcoded
constant acknowledges that "how long after the last sighting should we still
consider this the same situation" is fundamentally a *site policy* decision,
not an engineering one — a busy lobby and a quiet restricted corridor plausibly
warrant different windows. Exposing it as configuration means that policy can
be tuned by whoever operates the deployment without a code change or
redeployment.

### 4.7.6 Known limitations carried into the final system

Honesty about what remains imperfect is itself part of the engineering record:

- **Wall-clock vs. video-relative time.** The pipeline timestamps every alert
  with `time.time()` (wall-clock epoch seconds), but `cv2.VideoCapture.read()`
  on a video *file* decodes frames as fast as the CPU allows — not at the
  clip's native playback rate. `dwell_time_s` therefore accumulates against
  *real elapsed processing time*, not the footage's native timeline. This is
  invisible (and harmless) for live camera sources, where wall-clock time *is*
  the correct timeline, but it makes a single fixed ground-truth file
  meaningless across repeated file-based evaluation runs. The evaluation
  harness works around this by normalising onto a *run-relative* timeline
  (`evaluation/scripts/alerts_to_predictions_csv.py`); a complete fix would
  have the pipeline itself emit both wall-clock and source-relative
  timestamps. Documented in full, with measurements, in Chapter 5 §4.
- **`deleteZone()` has no server-side route** (§4.5.5) — present in the API
  client, absent from `main.py`, and (fortunately) not currently wired into
  any UI control, so it is dead rather than broken in practice.
- **No retry/queueing for failed alert posts.** `post_alert()` logs a failure
  and moves on (§4.5.8); a sustained backend outage would silently drop
  alerts generated during it, with only the run's `alerts.jsonl` (`posted_ok:
  false` entries) revealing that it happened. Acceptable for a prototype
  whose backend and vision layer are co-located and rarely partitioned from
  each other; a production deployment would need a durable local queue.
- **Minor code hygiene**: `main.py` imports `subprocess`/`shutil`/`Path`
  twice (once at the top of the file, once again near the Sources route
  block), and `UploadFile`/`File` are imported mid-file rather than with the
  rest of FastAPI's imports — both artefacts of incremental feature addition
  (the Sources subsystem was added well after the original API surface was
  stable) that have no functional impact but would be tidied in any further
  refactor.

None of these limitations block the system's core demonstration path —
camera input → detection → alert → dashboard — which Chapter 5 shows working
correctly, with perfect precision/recall on the available test scenario, end
to end.

## 4.8 Summary

This chapter has traced the system from architecture diagram down to specific
functions and line numbers: a five-stage pipeline (source → vision → behaviour
engine → backend → dashboard) connected by two frozen, independently-testable
interfaces — the Alert Event Contract between vision and backend, and the SSE
event stream between backend and dashboard. Each subsystem was described in
terms of the concrete data structures and control flow that implement it: the
`VisionConfig`-driven, multi-zone-aware detection loop with its run-capture
and snapshot machinery; the dataclass-based, debounce/cooldown/one-shot
`BehaviorEngine` state machine that turns raw zone membership into meaningful
events; the four-layer FastAPI backend with its auto-correlating incident
model, audit-trailed status lifecycle, and managed-subprocess Sources
subsystem; and the three-tab React dashboard that turns all of the above into
a live, actionable operator view. Section 4.7 was deliberately candid about
the trade-offs behind each major decision and the limitations that remain —
including the two real defects that the evaluation process (Chapter 5)
discovered and that this implementation now incorporates the fixes for. The
result is a system whose every claimed behaviour can be traced to a specific,
inspectable piece of code — which is precisely what made the rigorous,
quantitative evaluation in the next chapter possible.

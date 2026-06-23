# Technical Overview — Implementation Status

A reference-style technical summary of what is currently implemented, how it
works internally, and how it has been validated. This is the engineering
companion to [`docs/HOW_THE_SYSTEM_WORKS.md`](HOW_THE_SYSTEM_WORKS.md) (plain-
language version) and a condensed index into
[`docs/THESIS_CHAPTER_4_IMPLEMENTATION.md`](THESIS_CHAPTER_4_IMPLEMENTATION.md)
(full dissertation-grade write-up with prose justification). File:line
references point at the code as it exists in this repo.

---

## 1. Architecture

```
Video Source ──▶ Vision Pipeline ──▶ Behaviour Engine ──▶ FastAPI Backend ──▶ React Dashboard
 (webcam/RTSP/    (vision/src/         (vision/src/          (backend/app/,      (dashboard/src/,
  file; managed    pipeline.py;         behavior_engine.py;   PostgreSQL)         Vite + React 18)
  via Sources      YOLOv8n + ByteTrack  pure dataclass FSM,
  subsystem)       /BoT-SORT, OpenCV)   no I/O)
```

Process topology (4 runtime processes + shared DB):

| Process | Stack | Entry point |
|---|---|---|
| Vision pipeline | Python 3, OpenCV, Ultralytics YOLO | `vision/src/pipeline.py` |
| Backend API | Python 3, FastAPI, Pydantic, raw SQL over PostgreSQL | `backend/app/main.py` |
| Dashboard | React 18 + Vite, plain CSS | `dashboard/src/App.jsx` |
| Database | PostgreSQL | `backend/migrations/*.sql` |

Backend internal layering (4 modules — see `docs/BACKEND_CODE_DETAILED_EXPLANATION.md` for the exhaustive version):

- `main.py` — routes, request/response wiring, startup, exception handlers
- `schemas.py` — Pydantic request/response models + enums
- `db.py` — all SQL + business logic (alerts, incidents, correlation, zones/rules, migrations)
- `realtime.py` — `EventBus`/`StreamEvent`, SSE fan-out

### Interface contracts (the two boundaries that matter most)

1. **Alert Event Contract v1** (`docs/ALERT_EVENT_CONTRACT.md`) — frozen JSON
   shape POSTed from vision → backend:
   `{timestamp: float (epoch s), camera_id: str, track_id: int, zone_id: str,
   event_type: "loitering"|"intrusion", confidence: float|null, snapshot_path: str|null}`.
   Additive-only; breaking changes require a v2.
2. **SSE event stream** (`GET /stream`) — backend → dashboard push channel,
   named events: `alert.created`, `alerts.cleared`, `incident.created`,
   `incident.updated`, `incident.action_created`, `incident.alert_linked`,
   `zone.updated`, `rule.updated`.

---

## 2. Vision pipeline (`vision/src/pipeline.py`, ~520 lines)

### 2.1 Configuration (`vision/src/config.py`)

`VisionConfig` — a dataclass, resolvable from CLI flags, `VISION_*` env vars
(`from_env()`), or defaults. Key fields and defaults:

```
source="0"                         model_name="yolov8n.pt"        person_class_id=0
loiter_seconds_threshold=30.0      frame_time_fallback=1/30
backend_alert_url="http://127.0.0.1:8000/alerts"   backend_timeout_s=1.0
camera_id="cam-01"                 loiter_zone_id="zone-a"
loiter_zone_polygon="0.25,0.25;0.75,0.25;0.75,0.75;0.25,0.75"
tracker_config="bytetrack.yaml"    tracker_confidence=0.25   tracker_iou=0.45
loitering_enabled=True             intrusion_enabled=True
event_cooldown_s=10.0              entry_debounce_frames=1   exit_debounce_frames=1
min_track_age_frames=8             max_missed_frames=10      max_consecutive_dropped_frames=30
frame_retry_sleep_s=0.03           enable_run_capture=True   run_base_dir=""
run_label=""                       log_interval_s=2.0
```

### 2.2 Detection + tracking integration

Single combined call via Ultralytics:

```python
results = model.track(
    frame, persist=True, verbose=False,
    tracker=cfg.tracker_config,      # "bytetrack.yaml" | "botsort.yaml"
    conf=cfg.tracker_confidence, iou=cfg.tracker_iou,
)
```

`persist=True` keeps tracker state alive across calls (stable `track_id`
across frames). Detections are filtered to `cls_id == cfg.person_class_id`
(COCO class 0 = person); centroid `((x1+x2)/2, (y1+y2)/2)` is computed per box
(`pipeline.py:387-389`) and is the point checked against zone polygons.

**Warm-up call**: a single dummy `model.track(np.zeros((480,640,3),uint8), ...)`
is issued immediately after model load, before the timing loop starts. This
absorbs the tracker's lazy-import cost (~3.85 s observed:
`register_tracker → bot_sort/byte_tracker/matching → lap`) outside any timed
`dt`. Added in response to bug #1 below (§5).

### 2.3 Zone model + multi-zone sync

Zones are **normalised polygons**: vertex coordinates are floats in `[0,1]`
relative to frame width/height, serialised as `"x,y;x,y;..."`.
`parse_polygon()` detects normalised vs. pixel input (`0.0 <= x <= 1.0` test)
and scales to the current frame's resolution. `point_in_polygon()` wraps
`cv2.pointPolygonTest` (`pipeline.py:159-161`).

Multi-zone resolution chain (`pipeline.py:172-235`):

```
fetch_remote_zones(base_url, camera_id, timeout_s, cfg)
  ├─ GET /zones, GET /rules  (requests, timeout=cfg.backend_timeout_s)
  ├─ filter: zone.camera_id == camera_id AND zone.enabled == true
  ├─ build {zone_id: {polygon_spec, rule: ZoneRule}} via zone_rule_from_rules()
  └─ returns None on ANY RequestException OR empty result set
       → caller falls back to default_zones(cfg)  (single-zone, CLI-derived)
```

`zone_rule_from_rules()` maps raw `{event_type: rule_row}` dicts to a
`ZoneRule(loitering_enabled, intrusion_enabled, loiter_threshold_s,
cooldown_s)`, defaulting missing fields to the CLI config. Re-sync runs every
`ZONE_SYNC_INTERVAL_S = 15.0` seconds in the main loop — a zone edit in the
dashboard takes effect on a running camera within 15 s, no restart.

Each frame: every tracked centroid is tested against **every** zone polygon
registered for that camera; `engine.update_track()` is called once per
`(track_id, zone_id)` pair (`pipeline.py:399-409`) — independent state per
pair, so one person can simultaneously trigger loitering in zone A and
intrusion in zone B.

### 2.4 Track-age gating (and the bug it had)

```python
if state.age_frames >= cfg.min_track_age_frames:        # gate BEFORE calling engine
    for zone_id, polygon in zone_polygons.items():
        in_zone = point_in_polygon(center, polygon)
        events.extend(engine.update_track(track_id=track_id, zone_id=zone_id,
                                           in_zone=in_zone, dt=dt, now_ts=now_ts))
    for event in events:
        ... snapshot + post_alert + alerts.jsonl logging
```
(`pipeline.py:391-444`, gate at line 398)

The gate exists to stop a few frames of detector noise from being treated as
a confirmed track. It was originally placed *after* the call to
`engine.update_track()` (gating only the alert dispatch) — a structural defect
fixed during evaluation; see §5.

### 2.5 Run capture (`setup_run_dir`/`setup_logger`, `pipeline.py:241-272`)

When `enable_run_capture` is set, each run gets `evaluation/runs/<ts>[-label][-NN]/`
containing:

- `run_meta.json` — resolved config + run dir path (written at startup)
- `runtime.log` — `logging.FileHandler` output
- `alerts.jsonl` — one line per dispatch attempt: `{timestamp, posted_ok, payload}`
- `summary.json` — end-of-run aggregates: frames processed, duration, avg fps,
  detection counts, `alerts_posted_total`/`alerts_failed_total`, `started_at`

This is the instrumentation the evaluation harness consumes (§6).

### 2.6 Snapshot capture

```python
snap_filename = f"{cfg.camera_id}_{int(now_ts)}_{event['event_type']}.jpg"
snap_path = SNAPSHOTS_DIR / snap_filename     # data/snapshots/, created at import (pipeline.py:18-19)
cv2.imwrite(str(snap_path), frame)
snap_url = f"/snapshots/{snap_filename}"      # → AlertIn.snapshot_path; served as static mount by backend
```
(`pipeline.py:411-415`) — captured on the *triggering* frame, synchronously,
at the moment the event fires (no buffering/delay).

### 2.7 Alert dispatch

`post_alert(url, payload, timeout_s)` — `requests.post`, raises on non-2xx,
returns bool. Failure is logged + counted, **not retried or queued**
(`pipeline.py:426-444`).

---

## 3. Behaviour engine (`vision/src/behavior_engine.py`, 124 lines)

Pure dataclass-based finite-state machine. Zero I/O, zero wall-clock
dependency (`now_ts` injected) — fully unit-testable with synthetic
`dt`/`age_frames` sequences (`vision/tests/test_behavior_engine.py`).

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

@dataclass
class BehaviorEngine:
    loiter_threshold_s: float
    event_cooldown_s: float = 10.0
    entry_debounce_frames: int = 1
    exit_debounce_frames: int = 1
    zone_rules: dict[str, ZoneRule] = field(default_factory=dict)
    track_states: dict[int, dict[str, TrackZoneState]] = field(default_factory=dict)  # [track_id][zone_id]
    _last_emitted: dict[tuple[int, str, str], float] = field(default_factory=dict)    # (track,zone,type) → ts
```

### `update_track(track_id, zone_id, in_zone, dt, now_ts) -> list[dict]` (lines 38-99)

```
if in_zone:
    pending_in_frames += 1; pending_out_frames = 0
    if not in_zone_confirmed and pending_in_frames >= entry_debounce_frames:
        in_zone_confirmed = True
        if rule.intrusion_enabled:
            emit("intrusion") via _emit_if_allowed   # cooldown-gated
    if in_zone_confirmed:
        dwell_time_s += dt
        if rule.loitering_enabled and dwell_time_s >= rule.loiter_threshold_s and not loitering_emitted:
            loitering_emitted = True                  # set unconditionally on attempt — true one-shot
            emit("loitering", dwell_time_s=round(dwell_time_s, 2)) via _emit_if_allowed
else:
    pending_out_frames += 1; pending_in_frames = 0
    if in_zone_confirmed and pending_out_frames >= exit_debounce_frames:
        in_zone_confirmed = False; dwell_time_s = 0.0; loitering_emitted = False   # full reset → fresh visit next entry
```

### `_emit_if_allowed(track_id, zone_id, event_type, now_ts, cooldown_s, dwell_time_s=None)` (lines 101-123)

Single choke point for both event types:
```python
key = (track_id, zone_id, event_type)
if key in _last_emitted and now_ts - _last_emitted[key] < cooldown_s:
    return None
_last_emitted[key] = now_ts
return {"track_id":..., "zone_id":..., "event_type":..., **({"dwell_time_s":...} if given)}
```

**Operational definitions:**
- *Intrusion* = edge-triggered on `unconfirmed → confirmed` zone-membership transition (fires once per visit, gated by entry debounce + cooldown)
- *Loitering* = level-triggered on `dwell_time_s` first crossing `loiter_threshold_s` (fires once per visit, gated by one-shot flag + cooldown)

Both independently configurable per zone via `ZoneRule` (separate enable
flags, thresholds, cooldowns) — sourced from the backend's `rules` table
(composite PK `(zone_id, event_type)`) at runtime.

---

## 4. Backend (`backend/app/`)

### 4.1 Database schema (4 migrations, tracked via `schema_migrations`, run by `db.run_migrations()`)

| File | Tables / objects | Key columns |
|---|---|---|
| `0001_create_alerts.sql` | `alerts` | `id, timestamp, camera_id, track_id, zone_id, event_type, confidence, snapshot_path, created_at` |
| `0002_create_incidents.sql` | `incidents`, `incident_events`, `incident_actions` | incidents: status/priority; `incident_events`: alert↔incident junction; `incident_actions`: append-only audit timeline (`actor, action, created_at`) + indexes |
| `0003_create_zones_rules.sql` | `zones`, `rules` | `rules` PK = composite `(zone_id, event_type)` |
| `0004_create_sources.sql` | `sources` | `id, name, type('webcam'\|'rtsp'\|'file'), path, status('stopped'\|'running'\|'error'), pid, created_at, updated_at` + `update_updated_at_column()` trigger |

### 4.2 Schemas (`schemas.py`) — Pydantic models/enums

`EventType(loitering|intrusion)`, `IncidentStatus(open|acknowledged|in_progress|resolved|dismissed)`,
`IncidentPriority(low|medium|high|critical)`, `AlertIn/AlertOut`,
`IncidentOut/IncidentListOut/IncidentCreateIn/IncidentUpdateIn`,
`IncidentActionIn/Out/ListOut`, `IncidentEventLinkIn`, `IncidentAlertListOut`,
`CameraOut/ListOut`, `ZoneIn/Out/ListOut`, `RuleIn/Out/ListOut`, `SourceOut/ListOut`,
`HealthOut`, `AlertListOut`, `ClearAlertsOut`, `ApiErrorDetail/ApiErrorOut`.

### 4.3 Routes (`main.py`)

| Method/path | Purpose | Side effects |
|---|---|---|
| `GET /health` | liveness | — |
| `GET /stream` | SSE feed | subscribes caller to `EventBus` |
| `GET/POST/DELETE /alerts` | CRUD on alerts | POST → `db.create_alert()` (validates `AlertIn`, inserts, runs auto-correlation, publishes `alert.created` [+`incident.created`/`incident.updated`]); returns `503` on DB-down (`responses={503:...}`) |
| `GET/POST/PATCH /incidents` | incident CRUD/lifecycle | publishes `incident.created`/`incident.updated` |
| `POST/GET /incidents/{id}/actions` | audit timeline | publishes `incident.action_created` |
| `POST/GET /incidents/{id}/events` | alert↔incident linking | publishes `incident.alert_linked` |
| `GET /cameras` | camera list (derived) | — |
| `GET/PUT /zones[/{zone_id}]` | zone CRUD | PUT → publishes `zone.updated` |
| `GET/PUT /rules[/{zone_id}/{event_type}]` | rule CRUD | PUT → publishes `rule.updated` |
| `GET/POST /sources`, `DELETE /sources/{id}` | source registry | — |
| `GET /sources/{id}/stream` | MJPEG live preview proxy | — |
| `POST /sources/{id}/start` \| `/stop` | subprocess lifecycle | launches/kills `pipeline.py` via `subprocess`, records PID, sets `status` |
| `POST /upload` | video upload (`UploadFile`/`File`, needs `python-multipart`) | stores under `data/uploads/` |

CORS: all origins. Startup: `db.init_db()` (skip via `BACKEND_SKIP_DB_STARTUP=1`).
Errors: `http_exception_handler`/`validation_exception_handler` wrap everything
into `{"error": {"code", "message"}}` (`ApiErrorOut`).

**Known gap**: `dashboard/src/api.js` exports `deleteZone()` (`DELETE /zones/{id}`)
but no such route exists in `main.py` — unreachable on the frontend (not wired
to any control), would 404 if invoked.

### 4.4 Alert ingestion + auto-correlation (`db.create_alert`, `db._find_matching_active_incident`)

```
on POST /alerts:
  insert alerts row
  match = SELECT incidents WHERE camera_id=? AND zone_id=? AND status IN (open,acknowledged,in_progress)
            AND last_linked_alert_ts within correlation_window_s
  if match: link alert to match (incident_events row + incident_actions trail)
  else:     create new incident, priority = _priority_for_event_type(event_type)
              # intrusion → high, loitering → medium
```
`correlation_window_s` = `get_incident_correlation_window_seconds()` — env
`BACKEND_INCIDENT_CORRELATION_WINDOW_S`, **default 300 s**. Exists to collapse
a stream of cooldown-spaced alerts about one ongoing situation into a single
manageable incident rather than dozens of duplicates.

### 4.5 Incident lifecycle FSM

`open → acknowledged → in_progress → {resolved | dismissed}` (terminal states
not reversible through `update_incident()`). Every transition + every operator
action recorded immutably in `incident_actions` (`actor, action, created_at`).
Priority (`low|medium|high|critical`) mutable via the same endpoint —
supports e.g. "escalate" = `status:in_progress, priority:high` in one call.

### 4.6 Realtime (`realtime.py`)

```python
@dataclass
class StreamEvent: seq: int; event_type: str; payload: dict

class EventBus:
    _events: deque(maxlen=1000)   # ring buffer
    _seq: int                      # monotonic counter, thread-locked
    def publish(event_type, payload) -> StreamEvent
    def get_since(seq) -> list[StreamEvent]   # supports reconnect/replay

bus = EventBus()                   # module-level singleton
```
`stream_events(request, since=0)` — async generator; converts to SSE wire
format via `_to_sse()` (`id:`, `event: update`, `data:` lines); sends keepalive
comment every 0.75 s. Every state-mutating route calls `bus.publish(...)`
after a successful write (see event names in §1).

---

## 5. Validated defects (found during evaluation, fixed, re-verified)

| # | Symptom | Root cause | Fix | Location |
|---|---|---|---|---|
| 1 | Zero alerts for entire run (`alerts_posted_total: 0`) | `model.track()` lazy-imports tracker modules on first call (~3.85s); that latency landed in frame-1 `dt`, `dwell_time_s` jumped past threshold instantly, but `age_frames=1 < min_track_age_frames=8` silently dropped the event AND tripped the one-shot/cooldown guards permanently | Warm-up `model.track()` call on a blank frame before the timing loop starts | `pipeline.py` (model load site, §2.2) |
| 2 | Loitering fires correctly but intrusion never does | `BehaviorEngine.update_track()` mutates one-shot state (`loitering_emitted`, `_last_emitted`) as a side effect of *generating* an event; pipeline checked `age_frames >= min_track_age_frames` *after* calling it. With `entry_debounce_frames=1`, intrusion always generates at `age_frames=1` (`<8`), gets discarded, and the engine refuses to ever emit it again | Move the age-gate to wrap the call to `engine.update_track()` itself, not just the post-call dispatch | `pipeline.py:398` |

Both bugs were **silent** (no exceptions, no error logs — just missing
output), and neither would be caught by `test_behavior_engine.py` (which feeds
synthetic, already-correct `dt`/`age_frames`). They surfaced only under a real
end-to-end run against real timing — the textbook case for why integration
evaluation is necessary in addition to unit tests.

---

## 6. Evaluation harness + results

Pipeline: scenario manifest → run pipeline → `alerts.jsonl` →
`evaluation/scripts/alerts_to_predictions_csv.py` (normalises wall-clock epoch
→ run-relative seconds via `summary["started_at"]`) → `predicted_alerts.csv`
→ `evaluation/scripts/run_experiment.py` (greedy timestamp-tolerant alignment,
`timestamp_tolerance_s=2.0`, zone+camera match required) → scored against
`data/annotations/eval_loiter_intrusion_01_alerts_gt.csv`
(`gt-1,0.5,intrusion,window-area,cam-eval-01` / `gt-2,5.5,loitering,...`).

**Test clip**: `data/raw/eval_loiter_intrusion_01.mp4`, 9.0s/216 frames@24fps/640x360,
one subject continuously in-zone from frame 1 (deliberate — removes
boundary-crossing ambiguity from manual annotation).

**Scenario config**: zone `window-area` polygon `0.40,0.05;0.65,0.05;0.65,0.95;0.40,0.95`,
camera `cam-eval-01`, `yolov8n.pt`, `conf=0.25 iou=0.45`, `loiter_threshold=5s`
(lowered from 30s default to fit the clip), `cooldown=10s`, `entry_debounce=1`,
`min_track_age=8`.

Runs (post-fix): `evaluation/runs/20260608-1742-eval-bytetrack-clip01-final/`,
`evaluation/runs/20260608-1747-eval-botsort-clip01-final/`. Full write-up:
`evaluation/results_eval_loiter_intrusion_01.md`.

| Metric | ByteTrack | BoT-SORT |
|---|---|---|
| Frames / detections | 216 / 200 | 216 / 200 |
| Avg FPS (CPU-only) | 16.36 | 14.26 |
| Distinct track IDs / ID switches | 1 / 0 | 1 / 0 |
| Intrusion alert Δt (vs. expected t=0.5s) | 0.697s (err 0.197s) | 0.719s (err 0.219s) |
| Loitering alert Δt (vs. expected t=5.5s) | 5.928s (err 0.428s) | 5.710s (err 0.210s) |
| TP / FP / FN | 2 / 0 / 0 | 2 / 0 / 0 |
| Precision / Recall / F1 / Accuracy | 1.000 / 1.000 / 1.000 / 1.000 | 1.000 / 1.000 / 1.000 / 1.000 |

**Scope/limits of this evaluation** (explicit, not hidden): single clip, single
subject, no occlusion → IDF1/HOTA/ID-switch metrics are N/A (nothing to
disambiguate); footage is watermarked stock, placeholder only; no
false-positive (pass-through, non-loitering) scenarios yet. A
presentation-ready evaluation needs multi-subject/occlusion/lighting/
false-positive clips.

**Documented but unfixed limitation**: alert timestamps are wall-clock epoch
(`time.time()`), but `cv2.VideoCapture.read()` on a file decodes faster than
native playback rate — `dwell_time_s` (wall-clock-`dt`-accumulated) does not
track the clip's native timeline. No effect on live sources (wall-clock *is*
correct there); breaks fixed-epoch ground truth across repeated file-based
runs. Workaround: `alerts_to_predictions_csv.py` re-bases everything onto a
run-relative timeline using `summary["started_at"]`. Real fix: emit both
wall-clock and source-relative timestamps per alert.

---

## 7. Dashboard (`dashboard/src/App.jsx` 709 lines, `api.js` 242 lines / 28 exports, `styles.css`)

Plain React 18 + Vite, no UI framework, no external state manager — flat
component tree, `useState`/`useMemo`/`useRef`.

### 7.1 Structure

3 tabs (`App.jsx:26-28`): `monitor`("Command")/`logs`("Event Log")/`hardware`("Hardware"),
dispatched at `App.jsx:695-697`. Render functions: `renderMonitor()` (381),
`renderHardware()` (456), `renderLogs()` (589).

### 7.2 Data flow

`loadData()` (line 153): `Promise.allSettled` over `fetchEvents/fetchIncidents/
fetchCameras/fetchHealthMetrics/fetchZones/fetchRules/fetchSources`; builds
`incidentsByAlertId` map via parallel `fetchIncidentAlerts(incident.id)` calls
for each active incident. Persistent `EventSource` (`new EventSource(`${API_BASE_URL}/stream`)`,
`useRef`, lines 207-209) patches local state on named SSE events — no polling
in the common path. Separate auto-cycle interval (line 241) is a UX
convenience only, not the data-arrival mechanism.

### 7.3 Key components/functions

- `ZoneDrawer({points, onClick, onClear, onSave})` (line 43) — `containerRef`,
  normalises clicks to `[0,1]` via `(e.clientX-rect.left)/rect.width`,
  renders SVG polyline `points.map(p => `${p.x*100},${p.y*100}`)`. On save
  (≥3 points, lines 345-354): serialises to `"x,y;x,y;..."`, generates
  `zone-{sourceId}-{timestamp}` ID, persists via `upsertZone`/`upsertRule`.
- `mapEventToUI(event)` (line 94) — epoch→locale time, confidence→%.
- `INCIDENT_ACTIONS` map: `acknowledge→{status:'acknowledged'}`,
  `escalate→{status:'in_progress', priority:'high'}`,
  `resolve→{status:'resolved'}`; `isIncidentActionAvailable(status, actionKey)`
  (line 37) disables invalid transitions per current status.
- `handleAction(alertId, actionType)` (line 252) — looks up incident via
  `incidentsByAlertId`, calls real `updateIncident()` then
  `createIncidentAction(incident.id, {action, actor:'dashboard-operator'})`.
  Verified end-to-end against a live backend (ack/escalate/resolve all
  produced real DB rows + SSE updates).
- Hardware tab: `newSource`/`uploadProgress`/`configuringSource`/`drawPoints`
  state; `source.status==='running' ? stopSource() : startSource()` (line 317);
  live preview `<img src={getSourceStreamUrl(activeSource.id)}>` (lines 387-388).
- Evidence: `<img src={getSnapshotUrl(alert.snapshot_path)}>` (line 628).

New CSS for incident UI: `.log-incident`, `.incident-pill` (+ status colour
variants), `.incident-actions`.

---

## 8. Engineering trade-offs (condensed — see Ch.4 §4.7 for full rationale)

| Decision | Trade-off accepted |
|---|---|
| Config-driven (`VisionConfig`, env/CLI/backend-fetched) over hardcoded constants | More moving parts to document, but zero code changes needed to retarget a deployment or run an evaluation at different thresholds |
| `fetch_remote_zones()` returns `None` on any failure → fallback to `default_zones(cfg)` | Up to 15s of stale/default zone data after a backend blip, vs. fail-open (keep watching) over fail-stop |
| Snapshot-on-event (single JPEG) vs. continuous recording | No video pipeline/retention/storage-budget complexity; loses pre-event context |
| Hand-rolled SSE bus vs. external broker (Redis/MQ) | One open connection per dashboard client (negligible at this scale); avoids operational overhead of a broker for a single/few-operator prototype |
| Correlation window as env var, not constant | Acknowledges "same situation" is a site-policy judgement call, tunable without redeploy |
| No retry/queue on failed alert POST | Simpler; acceptable when vision+backend are co-located and rarely partitioned; a sustained outage would silently drop alerts (visible only via `alerts.jsonl: posted_ok=false`) |

---

## 9. Known tech debt / loose ends

- `deleteZone()` client fn with no server route (§4.3) — dead, not wired to UI
- `main.py` imports `subprocess`/`shutil`/`Path` twice (top + ~line 522);
  `UploadFile`/`File` imported mid-file — artefacts of incremental Sources-subsystem addition
- No tests yet for `/sources/*` endpoints (existing suite covers
  alerts/incidents/config via both unit (`test_*_api.py`) and DB-integration
  (`test_*_api_integration.py`) variants)
- `requirements.txt` needed two additions discovered at bring-up:
  `opencv-python==4.12.0.88` (import-time crash without it) and
  `python-multipart==0.0.20` (hidden dep for `/upload`'s `UploadFile`/`File`)

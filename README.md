# AI Surveillance Starter Repository

This repository is scaffolded for a real-time loitering and restricted-zone detection system.

## Structure

```text
backend/                 FastAPI API + DB integration
vision/                  Detection/tracking + behavior engine
dashboard/               Frontend monitoring UI
evaluation/              Metrics scripts and experiment outputs
infra/                   Docker and deployment assets
docs/                    Architecture and project docs
data/
  raw/                   Input videos
  processed/             Processed clips and outputs
  annotations/           Labels and scenario manifests
```

## Quick Start (Build Phase 1)

### 1) Start PostgreSQL

```bash
docker compose -f infra/docker-compose.yml up -d
```

### 2) Run backend API

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# Optional custom DSN:
# export BACKEND_DB_DSN='postgresql://surveillance:surveillance@127.0.0.1:5432/surveillance'
uvicorn app.main:app --reload
```

Apply migrations manually (optional; backend startup already applies them):

```bash
cd backend
source .venv/bin/activate
python3 -m app.migrate
```

Backend endpoints:
- `GET /health`
- `GET /alerts`
- `POST /alerts`
- `DELETE /alerts`

### 3) Run mock vision pipeline (no camera/model needed)

In another terminal:

```bash
cd vision
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd src
python3 mock_pipeline.py
```

### 3b) Run real vision pipeline with configurable runtime

In another terminal:

```bash
cd vision
source .venv/bin/activate
cd src
python3 pipeline.py --source 0 --model-name yolov8n.pt
```

The vision pipeline can be configured from environment variables and CLI overrides:

- `VISION_SOURCE` (`--source`): camera index (`0`) or file/rtsp path
- `VISION_MODEL_NAME` (`--model-name`): YOLO model name/path
- `VISION_BACKEND_ALERT_URL` (`--backend-alert-url`): backend `POST /alerts` URL
- `VISION_LOITER_ZONE_POLYGON` (`--loiter-zone-polygon`): polygon as `x,y;x,y;...`
  - normalized coordinates (`0.0`-`1.0`) are supported, otherwise pixel coordinates are used
- `VISION_TRACKER_CONFIG` (`--tracker-config`): tracker yaml (for example `bytetrack.yaml`)
- `VISION_LOITERING_ENABLED` (`--loitering-enabled`): enable/disable loitering events
- `VISION_INTRUSION_ENABLED` (`--intrusion-enabled`): enable/disable intrusion events
- `VISION_EVENT_COOLDOWN_S` (`--event-cooldown-s`): per-track/event cooldown window
- `VISION_ENTRY_DEBOUNCE_FRAMES` (`--entry-debounce-frames`): frames required before zone entry is confirmed
- `VISION_EXIT_DEBOUNCE_FRAMES` (`--exit-debounce-frames`): frames required before zone exit is confirmed
- `VISION_MIN_TRACK_AGE_FRAMES` (`--min-track-age-frames`): suppress unstable early tracks
- `VISION_MAX_MISSED_FRAMES` (`--max-missed-frames`): drop stale tracks after misses
- `VISION_MAX_CONSECUTIVE_DROPPED_FRAMES` (`--max-consecutive-dropped-frames`): stop after repeated read failures
- `VISION_ENABLE_RUN_CAPTURE` (`--enable-run-capture`): enable per-run artifact capture
- `VISION_RUN_BASE_DIR` (`--run-base-dir`): custom base folder for run outputs
- `VISION_RUN_LABEL` (`--run-label`): optional suffix for run directory name
- `VISION_LOG_INTERVAL_S` (`--log-interval-s`): runtime structured log cadence in seconds

When run capture is enabled, each execution writes:

- `evaluation/runs/YYYYMMDD-HHMM[-label]/run_meta.json`
- `evaluation/runs/YYYYMMDD-HHMM[-label]/runtime.log`
- `evaluation/runs/YYYYMMDD-HHMM[-label]/alerts.jsonl`
- `evaluation/runs/YYYYMMDD-HHMM[-label]/summary.json`

### 4) Check alerts arriving

In a third terminal:

```bash
curl http://127.0.0.1:8000/alerts
```

### 5) Run backend tests

```bash
cd backend
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
```

Run DB-backed integration tests:

```bash
docker compose -f ../infra/docker-compose.yml up -d
cd backend
source .venv/bin/activate
export BACKEND_TEST_DB_DSN='postgresql://surveillance:surveillance@127.0.0.1:5432/surveillance'
pytest -q -m integration
```

### 6) Run dashboard

```bash
cd dashboard
npm install
cp .env.example .env
npm run dev
```

Open `http://127.0.0.1:5173`.

## Next Build Milestones

1. Add backend tests and migration tooling for PostgreSQL-backed alerts.
2. Connect real `pipeline.py` detection output to zone geometry checks.
3. Build dashboard UI for live alerts and detail view.
4. Add experiment run logging under `evaluation/runs/`.

## Planning Docs

- `EXECUTION_GANTT_24_WEEKS.md`
- `THESIS_CHAPTER_OUTLINE.md`
- `FYP_SURVEILLANCE_PLAN.md`

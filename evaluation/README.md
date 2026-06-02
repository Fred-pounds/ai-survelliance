# Evaluation Starter

Track these outputs per experiment:
- Detection metrics (precision/recall)
- Tracking metrics (IDF1/HOTA/ID switches if available)
- Alert metrics (precision/recall/false positives)
- Runtime metrics (FPS and latency)

Store each run under:

```text
evaluation/runs/YYYYMMDD-HHMM/
```

Current pipeline run artifacts:
- `run_meta.json` (runtime config snapshot)
- `runtime.log` (JSON structured logs with FPS/detections/tracks/alerts)
- `alerts.jsonl` (posted alert records and delivery status)
- `summary.json` (run-level totals and average FPS)

Evaluate alerts CSV:

```bash
python3 evaluation/scripts/evaluate_alerts.py evaluation/runs/<run>/alerts_eval.csv \
  --model yolov8n.pt \
  --tracker bytetrack.yaml \
  --thresholds "conf=0.25,iou=0.45,loiter=30s" \
  --video-source "data/raw/sample.mp4" \
  --output-dir evaluation/runs/<run>/
```

Expected CSV columns:
- Required: `predicted`, `ground_truth`
- Optional: `event_type`, `confidence`, plus any extra metadata columns

Generated report files:
- `evaluation_summary.json`
- `evaluation_summary.md`

## Scenario Manifest Workflow

Manifest spec:
- `evaluation/scenarios/MANIFEST_FORMAT.md`
- example: `evaluation/scenarios/sample_manifest.json`

Run a repeatable experiment from manifest + predictions:

```bash
python3 evaluation/scripts/run_experiment.py \
  --manifest evaluation/scenarios/sample_manifest.json \
  --predictions evaluation/runs/<vision-run>/predicted_alerts.csv \
  --ground-truth data/annotations/<scenario>_alerts_gt.csv
```

This command creates a timestamped folder under `evaluation/runs/` and writes:
- `scenario_manifest.json` (copied manifest)
- `experiment_metadata.json` (resolved metadata used for evaluation)
- `alerts_eval.csv` (aligned prediction/ground-truth rows)
- `evaluation_summary.json`
- `evaluation_summary.md`

Alignment rules currently applied:
- Match `event_type` exactly.
- Match timestamps within `timestamp_tolerance_s`.
- Optionally enforce `zone_id` and `camera_id` matching.
- One-to-one greedy matching (closest timestamp first).

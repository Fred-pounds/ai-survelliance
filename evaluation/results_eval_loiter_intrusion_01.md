# Evaluation Results — `eval_loiter_intrusion_01`

First real (non-dry-run) evaluation of the vision pipeline: a single annotated
test clip scored against ground truth, run through both supported trackers
(ByteTrack and BotSort) for a head-to-head comparison.

## 1. Test clip

- File: `data/raw/eval_loiter_intrusion_01.mp4` — 9.0s, 216 frames @ 24fps, 640x360
- Source: trimmed from `/home/ricky/Videos/room.mp4` (stock footage, **carries a
  visible watermark — placeholder only, replace with real campus footage before
  the final submission/demo**)
- Content: one person standing continuously near a window/bookshelf. The clip
  is trimmed to start at the moment she is already settled, so she is present
  in the monitored zone for the **entire** 9 seconds, frame 1 onward. This was
  a deliberate choice: it removes "when exactly does she cross the zone
  boundary" as an unknown, which would otherwise require frame-accurate manual
  annotation against a pipeline whose internal clock (see §4) does not track
  video playback time.

## 2. Scenario configuration

Zone `window-area` (polygon `0.40,0.05;0.65,0.05;0.65,0.95;0.40,0.95`),
camera `cam-eval-01`, model `yolov8n.pt`, `conf=0.25 iou=0.45`,
`loiter_threshold=5s` (lowered from the 30s default so the alert fires inside
a short clip), `cooldown=10s`, `entry_debounce=1`, `min_track_age=8`.

Expected behaviour (the ground truth, `data/annotations/eval_loiter_intrusion_01_alerts_gt.csv`):
since the subject is in-zone from the first frame, an **intrusion** alert
should fire almost immediately (annotated at run-relative `t=0.5s`, allowing
~0.5s for model/inference latency in a real-time system) and a **loitering**
alert should fire once continuous dwell crosses the 5s threshold (`t=5.5s`).

## 3. Bugs found and fixed during this evaluation

Running the pipeline against this clip surfaced two real defects — both were
silent (no error, no log line, just a missing alert), which is exactly the
kind of thing a from-scratch evaluation is supposed to catch.

### 3.1 Cold-start latency corrupts the first frame's `dt` (fixed)

`model.track()` lazily imports tracker modules on its *first* call
(`register_tracker → bot_sort/byte_tracker/matching → lap`), which took ~3.85s
in this environment. That latency landed straight in `dt = now_ts - prev_ts`
for frame 1. With `entry_debounce_frames=1` the zone is confirmed on frame 1,
so `dwell_time_s` jumped past the 5s loiter threshold *immediately* — but
`age_frames=1 < min_track_age_frames=8`, so the event was generated, silently
dropped by the age gate, and the engine's one-shot `loitering_emitted` flag +
cooldown then permanently suppressed it for the rest of the run. Net effect:
**zero alerts** for the entire clip (`alerts_posted_total: 0,
alerts_failed_total: 0`).

Fix: warm up the model/tracker with one dummy `.track()` call on a blank frame
before starting the timing loop, so the lazy-import cost lands before `dt` is
ever measured ([pipeline.py](../vision/src/pipeline.py) — model load site).
This is standard practice for any model that does first-call JIT/lazy-import
work and would equally have bitten a freshly started live camera feed.

### 3.2 Engine marks events "emitted" before the age gate runs (fixed)

After fixing 3.1, loitering started firing correctly — but **intrusion never
did**. Root cause: `BehaviorEngine.update_track()` mutates one-shot state
(`loitering_emitted`, the per-`(track, zone, event_type)` cooldown timestamp)
as a *side effect* of generating an event, and the pipeline only checked
`age_frames >= min_track_age_frames` *after* calling `update_track()` — i.e.
after that state was already mutated. With `entry_debounce_frames=1`, zone
entry is confirmed (and intrusion generated) on the very first in-zone frame,
which is *always* `age_frames=1`, always `< 8`. So the intrusion event was
generated, immediately discarded by the age gate, and the engine then refused
to ever emit it again (one-shot flag + 10s cooldown) — even once the same
track legitimately aged past 8 frames. This is a **structural** bug distinct
from 3.1: any subject who is already inside a zone when first detected (e.g.
walks directly through a doorway that the zone covers) would never trigger an
intrusion alert.

Fix: move the `age_frames >= min_track_age_frames` check to gate the call to
`engine.update_track()` itself, not just the alert dispatch that follows it
([pipeline.py:398](../vision/src/pipeline.py#L398)). The engine now simply
doesn't see a track until it's old enough to be trusted, so it can't burn its
one-shot emission on a too-young observation. Re-running after this fix
produced both alerts correctly (see §5).

## 4. Known framework limitation: wall-clock vs. video-relative time

The pipeline timestamps alerts with wall-clock epoch seconds (`time.time()`),
but `cv2.VideoCapture.read()` on a video **file** decodes frames as fast as
the CPU/codec allow — not at native playback rate (this run processed a
9.0s/216-frame clip in ~13–15s wall-clock, i.e. ~16 fps, not 24 fps).
`BehaviorEngine` accumulates `dwell_time_s` from wall-clock `dt`, so loitering
thresholds are evaluated against *real* elapsed processing time, not the
clip's native timeline. There is currently no normalisation step that converts
between the two, which makes a single fixed-epoch ground-truth file meaningless
across repeated runs (each run starts at a different wall-clock time).

Workaround used here: `evaluation/scripts/alerts_to_predictions_csv.py`
normalises each run's `alerts.jsonl` onto a **run-relative** timeline by
subtracting that run's `started_at` (from `summary.json`), and the ground
truth is annotated on that same run-relative timeline. This makes one
ground-truth file reusable across repeated runs/trackers. A production-quality
fix would have the pipeline itself emit both wall-clock and
video-source-relative timestamps per alert.

## 5. Tracker comparison: ByteTrack vs. BotSort

Both trackers were run on the identical clip, zone, model and thresholds
(post-fix pipeline). Runs: [`20260608-1742-eval-bytetrack-clip01-final`](runs/20260608-1742-eval-bytetrack-clip01-final/),
[`20260608-1747-eval-botsort-clip01-final`](runs/20260608-1747-eval-botsort-clip01-final/).

| Metric | ByteTrack | BotSort |
|---|---|---|
| Frames processed | 216 | 216 |
| Wall-clock duration | 13.21s | 15.15s |
| Avg. FPS | **16.36** | 14.26 |
| Person detections | 200 | 200 |
| Distinct track IDs | 1 | 1 |
| ID switches | 0 | 0 |
| Intrusion alert fired | yes (Δt=0.697s from run start) | yes (Δt=0.719s) |
| Loitering alert fired | yes (Δt=5.928s) | yes (Δt=5.710s) |

ByteTrack is ~15% faster (16.36 vs 14.26 avg FPS) on this CPU-only setup, which
matches its reputation as the lighter-weight tracker (no appearance
re-identification model, unlike BotSort). On this single-subject, no-occlusion
clip, **track stability is identical** — both maintained one continuous track
ID with zero switches — so BotSort's extra re-ID cost buys nothing here; its
advantages would only show up in multi-subject/occlusion-heavy footage, which
this placeholder clip doesn't exercise.

## 6. Alert accuracy (Precision / Recall / F1 / Accuracy / IDF1-style timing)

Scored via `run_experiment.py` (greedy timestamp-tolerant alignment,
`timestamp_tolerance_s=2.0`, zone+camera match required) against the canonical
ground truth. Full reports: [`.../scoring/evaluation_summary.md`](runs/20260608-1742-eval-bytetrack-clip01-final/scoring/evaluation_summary.md) (ByteTrack), [`.../scoring/evaluation_summary.md`](runs/20260608-1747-eval-botsort-clip01-final/scoring/evaluation_summary.md) (BotSort).

| Metric | ByteTrack | BotSort |
|---|---|---|
| TP / FP / FN | 2 / 0 / 0 | 2 / 0 / 0 |
| Precision | 1.000 | 1.000 |
| Recall | 1.000 | 1.000 |
| F1 | 1.000 | 1.000 |
| Accuracy | 1.000 | 1.000 |
| Intrusion timestamp error | 0.197s | 0.219s |
| Loitering timestamp error | 0.428s | 0.210s |

Both trackers detect both expected events with no false positives or false
negatives, and land within ~0.2–0.4s of the expected (annotated) emission time
— well inside the 2.0s alignment tolerance, and small relative to the
`event_cooldown_s=10s` / `loiter_threshold_s=5s` granularity the system
actually operates at.

## 7. How to reproduce

```bash
# Run the pipeline (repeat with --tracker-config botsort.yaml for comparison)
./vision/venv/bin/python3 vision/src/pipeline.py \
  --source "$(pwd)/data/raw/eval_loiter_intrusion_01.mp4" \
  --model-name "$(pwd)/vision/yolov8n.pt" \
  --camera-id cam-eval-01 --loiter-zone-id window-area \
  --loiter-zone-polygon "0.40,0.05;0.65,0.05;0.65,0.95;0.40,0.95" \
  --loiter-seconds-threshold 5.0 --tracker-config bytetrack.yaml \
  --backend-alert-url http://127.0.0.1:8099/alerts --event-cooldown-s 10.0 \
  --run-base-dir "$(pwd)/evaluation/runs" --run-label eval-bytetrack-clip01

# Convert alerts.jsonl -> predictions CSV (run-relative timeline)
./vision/venv/bin/python3 evaluation/scripts/alerts_to_predictions_csv.py \
  --run-dir evaluation/runs/<run-dir> \
  --output-csv evaluation/runs/<run-dir>/predicted_alerts.csv

# Align + score against ground truth
./vision/venv/bin/python3 evaluation/scripts/run_experiment.py \
  --manifest evaluation/scenarios/eval_loiter_intrusion_01_bytetrack.json \
  --predictions evaluation/runs/<run-dir>/predicted_alerts.csv \
  --run-dir evaluation/runs/<run-dir>/scoring
```

## 8. Caveats / what this is (and isn't)

- **One clip, one subject, no occlusion.** This validates the alert pipeline
  end-to-end and gives a real (if narrow) FPS/precision/recall data point —
  it is not a statistically meaningful benchmark. A presentation-ready
  evaluation needs multiple clips covering: multiple simultaneous subjects
  (to actually stress tracker ID-switch behaviour and IDF1), occlusion,
  varying lighting, false-positive scenarios (people who pass through without
  loitering/intruding), and zone-exit/re-entry sequences.
- **Placeholder footage.** The clip is copyrighted stock footage with a visible
  watermark — fine for validating the measurement pipeline, not for the final
  submission. Swap in real campus footage and re-run before the demo.
- **Single-subject scenario can't compare IDF1/HOTA meaningfully** — those
  metrics are about *multi-target* identity preservation under occlusion/
  crossing, which a one-person clip cannot exercise.

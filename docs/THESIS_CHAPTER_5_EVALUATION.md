# Chapter 5: Experimental Setup and Evaluation

## 5.1 Introduction

This chapter presents the experimental evaluation of the AI-based surveillance
prototype described in Chapters 3 and 4. The objective of this evaluation is
threefold: (i) to verify that the system correctly detects the two target
behaviours — zone **intrusion** and **loitering** — under controlled
conditions; (ii) to compare the two multi-object tracking algorithms
integrated into the vision pipeline, ByteTrack and BoT-SORT, on runtime
performance and identity stability; and (iii) to demonstrate that the
evaluation methodology itself is capable of surfacing defects that unit-level
testing cannot reach. The third objective proved unexpectedly central: the
process of building and running the first genuine evaluation experiment
exposed two previously undetected, silent defects in the production pipeline,
both of which were diagnosed, fixed, and re-validated as part of this work.
This chapter therefore reports not only *what the system achieves* but *how
the act of evaluating it improved it* — a result that speaks directly to the
value of building an evaluation harness early rather than treating it as an
afterthought.

## 5.2 Experimental Setup

### 5.2.1 Test clip and scenario design

A central challenge in evaluating a real-time behavioural-analytics pipeline
is establishing *ground truth* — a record of what *should* be detected, and
*when*, against which the system's output can be scored. For a loitering/
intrusion system this requires knowing, to a useful precision, the moment a
subject crosses into a monitored zone and how long they continuously remain
inside it.

Two practical constraints shaped the design of the first test scenario:

1. **Avoiding an unconstrained annotation problem.** Frame-accurate manual
   annotation of zone-crossing instants in arbitrary footage is laborious and
   error-prone, and — as discussed in §5.2.2 — the pipeline's internal sense
   of time does not correspond one-to-one with the video's native timeline,
   which would make such annotation ambiguous to interpret in any case.
2. **Producing a short, fast-running, repeatable clip.** Repeated experiments
   (one per tracker, plus iterative debugging runs while diagnosing the
   defects in §5.4) needed to complete in well under a minute each.

The chosen approach was to construct a clip in which the subject is
**continuously present inside the target zone from the very first frame**.
This removes "when does the subject cross the boundary" as an unknown
entirely — by construction, the only two events that *can* occur are an
intrusion alert (triggered on first confirmed zone entry) and, after a
configured dwell period, a loitering alert. A 9.0-second, 216-frame, 24 fps,
640×360 clip (`eval_loiter_intrusion_01.mp4`) was produced by trimming a
longer source recording of a person standing near a window/bookshelf, starting
the trim at the point where she is already settled in place. Manual frame
inspection (cross-checked against the tracker's own per-frame output — a
single continuous track, zero missed-detection frames, bounding-box centre
remaining within a tight normalised coordinate band for the full clip)
confirmed that the subject occupies the defined zone polygon
(`window-area`, vertices `(0.40,0.05)–(0.65,0.05)–(0.65,0.95)–(0.40,0.95)`
in normalised image coordinates) for the entire duration.

> **Limitation acknowledged.** The source recording is stock footage carrying
> a visible watermark. It served its purpose — validating the measurement
> pipeline end-to-end — but is explicitly a placeholder that should be
> replaced with footage recorded on the target campus before any public
> demonstration or final submission, both for licensing reasons and because a
> single static-subject clip cannot stand in for the varied conditions
> (multiple subjects, occlusion, lighting variation) a deployed system would
> face. §5.6 returns to this point.

### 5.2.2 Configuration

The scenario used the following pipeline configuration, summarised here for
reproducibility (full manifest: `evaluation/scenarios/eval_loiter_intrusion_01_*.json`):

| Parameter | Value |
|---|---|
| Detection model | YOLOv8n (`yolov8n.pt`) |
| Detector confidence / IoU | 0.25 / 0.45 |
| Tracker (compared) | ByteTrack vs. BoT-SORT |
| Zone | `window-area`, single polygon, camera `cam-eval-01` |
| Loiter threshold | 5.0 s *(reduced from the system default of 30 s so that the alert occurs within a short clip)* |
| Event cooldown | 10.0 s |
| Entry/exit debounce | 1 frame |
| Minimum track age | 8 frames |

### 5.2.3 Ground truth

Ground truth was expressed as two expected alert records:

| id | event | expected time (run-relative) | rationale |
|---|---|---|---|
| gt-1 | intrusion | t ≈ 0.5 s | subject is in-zone from frame 1; with a 1-frame entry debounce, the system should confirm entry — and therefore raise an intrusion alert — almost immediately. The 0.5 s allowance accounts for unavoidable model/inference latency in any real-time system. |
| gt-2 | loitering | t ≈ 5.5 s | continuous dwell should cross the configured 5.0 s threshold ~5 s after entry is confirmed, plus the same ~0.5 s latency allowance. |

These values were derived **analytically from the configured thresholds and
the known content of the clip**, not copied from any observed pipeline output
— an important methodological point, since using observed values as "ground
truth" would make the subsequent scoring tautological. A timestamp tolerance
of ±2.0 s was used for alignment (matching the convention already established
in the project's manifest format), and both `zone_id` and `camera_id` matching
were required.

### 5.2.4 A note on time: wall-clock vs. video-native timestamps

An important subtlety surfaced during scenario design and is worth recording
as a methodological finding in its own right. The vision pipeline timestamps
every alert with a wall-clock value (`time.time()`), and the behaviour engine
accumulates dwell time using *wall-clock* deltas between processed frames
(`dt = now_ts - prev_ts`). However, `cv2.VideoCapture.read()` on a video
**file** decodes frames as fast as the CPU and codec allow — *not* at the
clip's native playback rate. In this environment the 9.0 s / 216-frame clip
(native 24 fps) was processed in roughly 13–15 seconds of wall-clock time,
i.e. at ≈ 14–16 fps. Consequently, "5 seconds of `dwell_time_s`" corresponds
to "5 seconds of wall-clock processing time", **not** "5 seconds of footage
playback time" — these are only the same thing for a live camera feed, where
frames arrive at the camera's native rate.

This has two consequences that this evaluation had to design around:

1. A single ground-truth file with fixed wall-clock timestamps could only ever
   be valid for one specific run (since each run starts at a different
   wall-clock instant). To keep the ground truth canonical and reusable across
   repeated runs and trackers, a small conversion utility
   (`evaluation/scripts/alerts_to_predictions_csv.py`) was written to
   normalise each run's `alerts.jsonl` onto a **run-relative** timeline by
   subtracting that run's recorded start time — the same basis the ground
   truth is expressed on.
2. More importantly, it means the system's *behavioural* timing (how long
   someone must dwell before being flagged) is presently coupled to the
   *processing* rate of the host machine rather than to the *video's*
   timeline. For a live camera feed this coupling is benign (frames *do*
   arrive at roughly their native rate), but it would produce subtly
   inconsistent behaviour when replaying recorded footage at different
   processing speeds — a point discussed further as a recommended
   improvement in §5.6 and Chapter 7.

## 5.3 Evaluation Methodology

The evaluation pipeline mirrors the structure already established in the
project's `evaluation/` framework (Chapter 4):

1. **Run the vision pipeline** against the test clip with run-capture enabled,
   producing a timestamped run directory containing `summary.json` (FPS,
   frame/detection totals), `runtime.log` (structured per-interval metrics),
   and `alerts.jsonl` (every alert the pipeline attempted to dispatch, with
   delivery status).
2. **Normalise predictions.** `alerts_to_predictions_csv.py` converts
   `alerts.jsonl` into a `predicted_alerts.csv` with `timestamp` expressed
   relative to the run's start, alongside `event_type`, `zone_id`,
   `camera_id`, and `confidence`.
3. **Align predictions with ground truth.** `align_alerts.py` performs
   greedy, closest-timestamp, one-to-one matching between ground-truth and
   predicted rows: a candidate pair is *compatible* if `event_type` matches
   exactly (and, per the alignment rules, `zone_id`/`camera_id` match), and a
   match is accepted only if the absolute timestamp difference is within the
   configured tolerance. Unmatched predictions become false positives;
   unmatched ground-truth rows become false negatives.
4. **Score.** `evaluate_alerts.py` computes true/false positive and negative
   counts and derives Precision, Recall, F1, Accuracy, False-Positive Rate and
   False-Negative Rate, writing both a machine-readable summary
   (`evaluation_summary.json`) and a human-readable report
   (`evaluation_summary.md`).
5. **Orchestration.** `run_experiment.py` chains steps 3–4 given a scenario
   manifest (which records the model, tracker, thresholds, and alignment
   rules used) and a predictions file, producing a self-contained,
   reproducible scoring directory per run — the methodology the project's
   evaluation framework was designed to support (Chapter 4), exercised here
   for the first time against real pipeline output rather than a dry run.

Two scenario manifests were created — `eval_loiter_intrusion_01_bytetrack.json`
and `eval_loiter_intrusion_01_botsort.json` — identical except for the
`tracker` field, so that the *only* variable between the two experiments was
the tracking algorithm.

## 5.4 Defects Discovered During Evaluation

Before any meaningful results could be obtained, the very first end-to-end
run produced **zero alerts** (`alerts_posted_total: 0, alerts_failed_total: 0`)
despite the subject being continuously present in the zone for the full
9-second clip and the loiter threshold being a modest 5 seconds. Diagnosing
this — and a second, related anomaly that emerged once the first was fixed —
is reported here as a substantive evaluation finding, because both defects
were **silent**: no exception, no error log, simply an absent alert that a
casual run would not have flagged as wrong. This is precisely the category of
defect that an isolated unit test of the behaviour engine (which exercises
`update_track()` with synthetic, hand-chosen `dt` and `age_frames` values)
structurally cannot expose, but that a full pipeline evaluation run, by
construction, will.

### 5.4.1 Defect 1 — cold-start latency corrupts the first frame's timing

**Symptom.** The run completed without error, processed all 216 frames and
200 detections, but emitted no alerts whatsoever.

**Diagnosis.** A systematic elimination process was used: the zone-polygon
geometry was unit-tested in isolation and found correct; the zone/rule
resolution logic was checked and found to be selecting the expected zone; the
behaviour engine was driven directly with synthetic inputs and fired correctly
in isolation; and a faithful line-by-line replica of the pipeline's main loop,
instrumented with debug output, *also* fired correctly when run a second time
(i.e., with a warm OS page cache and pre-imported libraries). This last
observation was the key: the bug was specific to the *first* invocation's
timing characteristics, not to the detection or behavioural logic. Examining
the structured runtime log confirmed it — the very first reported interval
showed an effective frame rate of 0.26 fps (≈ 3.85 seconds for a single
frame), against a steady-state rate of 16–19 fps for every subsequent
interval.

The root cause: the Ultralytics tracking API performs **lazy, first-call
imports** of its tracker backends (`bot_sort` / `byte_tracker` / `matching`,
which in turn imports the `lap` linear-assignment library) — work that, on
this hardware, took roughly 3.85 seconds. Because this latency occurred
*during* the very first call to `model.track()`, inside the pipeline's main
timing loop, it was captured directly in the wall-clock delta
`dt = now_ts - prev_ts` for frame 1. With `entry_debounce_frames = 1`, the
zone-entry was confirmed on that very first frame, so `dwell_time_s`
immediately accumulated this artificially inflated `dt` and leapt straight
past the 5-second loiter threshold — *on frame one*. The resulting loitering
(and intrusion) events were generated by the behaviour engine, but the
pipeline's age gate (`age_frames = 1 < min_track_age_frames = 8`) silently
discarded them — and, critically, the engine had already mutated its one-shot
`loitering_emitted` flag and per-event cooldown timestamp as a side effect of
generating those events, permanently preventing them from ever being emitted
again for the remainder of the (short) clip.

**Fix.** A standard model/tracker *warm-up* call — one dummy invocation of
`model.track()` against a blank frame, performed once after the model is
loaded but before the timing loop begins — was added immediately before the
frame-capture loop in `pipeline.py`. This absorbs the lazy-import cost outside
the region where `dt` is measured. Re-running confirmed the loitering alert
now fired correctly and was logged with the expected payload.

**Significance.** This defect would equally have affected a freshly started
live camera feed — the very use case the system is designed for — making it
considerably more than a test-harness artefact. It is the kind of "first
request after a cold start is slow and sometimes wrong" class of bug that is
common in systems with lazily-initialised dependencies, and is a textbook
argument for warm-up routines in any latency-sensitive pipeline.

### 5.4.2 Defect 2 — emission state is mutated before the age gate runs

**Symptom.** After fixing Defect 1, the loitering alert fired correctly — but
the **intrusion** alert, for the same track, in the same zone, on the same
run, was still entirely absent from the output.

**Diagnosis.** Re-examining the order of operations in the pipeline's main
loop revealed a structural issue independent of cold-start timing. The
behaviour engine's `update_track()` mutates one-shot bookkeeping
(`in_zone_confirmed`, `loitering_emitted`, and a per-`(track, zone,
event_type)` cooldown timestamp dictionary) **as a side effect of generating
an event** — this is by design, since the engine is meant to emit each event
type at most once per qualifying dwell, subject to a cooldown. The pipeline,
however, only checked `age_frames >= min_track_age_frames` *after* calling
`update_track()` and receiving its events — i.e., *after* that one-shot state
had already been irreversibly mutated.

Because `entry_debounce_frames = 1`, zone entry — and therefore intrusion —
is confirmed and generated on the very *first* frame in which a track is
observed inside the zone. For a subject who is inside the zone from the
moment they are first detected (exactly the scenario constructed for this
experiment, but also a entirely realistic real-world case — e.g. someone
walking directly through a doorway that the zone polygon covers), that first
qualifying frame is necessarily `age_frames = 1`, which is *always* less than
the configured minimum track age of 8. The intrusion event is generated,
silently discarded by the age gate, and the engine then refuses to ever emit
it again for that track — both because its one-shot flag is now set and
because its cooldown window (10 seconds) has started ticking. The bug is thus
**not** a timing fluke but a **structural mismatch** between two configuration
parameters (`entry_debounce_frames` and `min_track_age_frames`) whose
interaction silently disables intrusion detection for an entire — and
plausible — class of subject behaviour.

**Fix.** The age-gate check was relocated to wrap the call to
`engine.update_track()` itself, rather than only the alert-dispatch logic that
follows it (`pipeline.py`, main loop). The pipeline now simply does not
present a track to the behaviour engine until that track is old enough to be
trusted — so the engine cannot "spend" a one-shot emission on an observation
that will be discarded. Re-running the full scenario after this fix produced
**both** the intrusion and loitering alerts correctly, with no further
anomalies (§5.5).

**Significance.** This defect is arguably more concerning than Defect 1,
because it is *not* a cold-start artefact — it would reproducibly occur on
*every* run, cold or warm, live or recorded, for any subject whose track
begins already inside a monitored zone. Left unfixed, it would have produced
a system that *appeared* to work (it correctly flags loitering, and correctly
flags intrusion for subjects who are detected outside a zone and walk in) but
silently failed for a specific, realistic entry pattern — exactly the kind of
defect that erodes trust in a security system once discovered in the field,
and exactly the kind of defect that a real evaluation, rather than a
hand-picked unit test, is positioned to catch.

## 5.5 Results

### 5.5.1 Tracker comparison: ByteTrack vs. BoT-SORT

Both trackers were run, after the fixes above, against the identical clip,
zone, model, and thresholds — varying only the `--tracker-config` argument
(`bytetrack.yaml` vs. `botsort.yaml`).

| Metric | ByteTrack | BoT-SORT |
|---|---|---|
| Frames processed | 216 | 216 |
| Wall-clock duration | 13.21 s | 15.15 s |
| Average FPS | **16.36** | 14.26 |
| Person detections | 200 | 200 |
| Distinct track IDs assigned | 1 | 1 |
| Identity (ID) switches | 0 | 0 |
| Intrusion alert raised | Yes (Δ = 0.70 s from run start) | Yes (Δ = 0.72 s) |
| Loitering alert raised | Yes (Δ = 5.93 s) | Yes (Δ = 5.71 s) |

**Runtime performance.** ByteTrack processed the clip roughly 15% faster than
BoT-SORT on this CPU-only hardware (16.36 vs. 14.26 average FPS). This is
consistent with the architectural difference between the two: ByteTrack
performs association using only motion and detection-confidence cues, while
BoT-SORT additionally runs an appearance re-identification model per detection
to aid association under occlusion — extra computation that costs throughput
whether or not the scene actually requires it.

**Identity stability.** Both trackers maintained a single, continuous track
identity for the full clip with zero identity switches. This is an expected —
and not particularly informative — result for a single-subject,
no-occlusion scenario: there is simply no association ambiguity for either
algorithm to resolve. **This is precisely the condition under which BoT-SORT's
additional re-identification cost buys nothing**: its principal advantage over
ByteTrack (robustness to identity switches when tracks cross or are briefly
occluded) cannot manifest in a scene with only one subject. §5.6 identifies
multi-subject, occlusion-bearing footage as the necessary next step to make
this comparison genuinely discriminating.

### 5.5.2 Alert detection accuracy

Both runs were scored independently against the same canonical ground truth
(§5.2.3), using the alignment and scoring procedure described in §5.3
(timestamp tolerance ±2.0 s, zone and camera matching required).

| Metric | ByteTrack | BoT-SORT |
|---|---|---|
| True Positives | 2 | 2 |
| False Positives | 0 | 0 |
| False Negatives | 0 | 0 |
| **Precision** | **1.000** | **1.000** |
| **Recall** | **1.000** | **1.000** |
| **F1-score** | **1.000** | **1.000** |
| **Accuracy** | **1.000** | **1.000** |
| Intrusion timing error \|Δt\| | 0.197 s | 0.219 s |
| Loitering timing error \|Δt\| | 0.428 s | 0.210 s |

Both trackers detected both expected events with no false positives and no
false negatives, and the emitted alert timestamps fell within roughly
0.2–0.4 seconds of the analytically-derived expected times — well inside the
±2.0 s alignment tolerance, and small relative to the granularity at which the
system actually operates (a 5-second loiter threshold and a 10-second
cooldown). On this controlled scenario, **the choice of tracker makes no
difference to detection correctness** — the measurable difference between the
two is purely one of runtime cost (§5.5.1).

## 5.6 Discussion and Limitations

The results in §5.5 demonstrate that the end-to-end pipeline — detection,
tracking, zone-membership checking, behavioural-state accumulation, and
alerting — functions correctly and with sub-second timing accuracy on a
controlled single-subject scenario, for both supported trackers, *once the two
defects identified in §5.4 are fixed*. That caveat is itself the chapter's
most important methodological finding: **the first genuine evaluation run
caught two silent, production-affecting defects that had survived the
project's existing unit-test suite**, because those tests necessarily exercise
the behaviour engine with hand-chosen, idealised inputs rather than the
genuinely-measured timing and track-age values a live pipeline produces. This
is a direct, concrete illustration of why end-to-end evaluation is not
optional polish on top of unit testing, but a distinct and necessary layer
that catches a different class of defect — interaction and integration bugs
that only manifest when real components run together under real timing
conditions.

That said, this first evaluation is intentionally narrow, and its limitations
should be stated plainly so that the results above are not over-read:

- **Single clip, single subject, no occlusion.** The scenario was designed to
  *eliminate* ambiguity (continuous presence from frame 1) precisely so that
  the measurement methodology itself could be validated without first solving
  a harder annotation problem. It therefore cannot exercise — and these
  results say nothing about — multi-subject scenes, identity-switch
  resilience under occlusion or crossing paths (where IDF1/HOTA-style metrics
  would become meaningful and discriminating between trackers), false-positive
  behaviour for subjects who pass through a zone *without* loitering or
  intruding, or zone exit/re-entry sequences.
- **Placeholder footage.** The clip is short, single-condition stock footage
  with a visible watermark. A presentation- and submission-ready evaluation
  requires real campus footage spanning multiple cameras, times of day,
  lighting conditions, and crowd densities.
- **Wall-clock/video-time coupling (§5.2.4).** The pipeline's behavioural
  timing is currently coupled to processing throughput rather than to the
  source video's native timeline. This is benign for a live camera (the
  system's actual deployment target) but means that recorded-footage replay at
  different processing speeds would produce subtly different behavioural
  outcomes — worth resolving (e.g. by deriving `dt` from the video's reported
  frame rate when the source is a file) before recorded footage is used as a
  primary evaluation tool at scale.

## 5.7 Summary

This chapter reported the first genuine, non-trivial evaluation of the
surveillance prototype's vision pipeline. A controlled single-subject test
scenario was constructed with an explicit, analytically-derived ground truth,
and scored using the project's existing alignment-and-scoring framework. In
the course of building this evaluation, two silent defects were discovered in
the production pipeline — a cold-start timing artefact that suppressed *all*
alerts on a fresh run, and a structural ordering bug that permanently
suppressed intrusion alerts for any subject detected already inside a zone —
both of which were diagnosed to their root cause, fixed, and re-validated.
With both fixes applied, the system achieved perfect alert-detection accuracy
(Precision = Recall = F1 = Accuracy = 1.0) and sub-second alert-timing
precision for both supported trackers (ByteTrack and BoT-SORT), with
ByteTrack offering roughly 15% higher throughput at identical detection
correctness and identity stability on this scenario. These results, together
with the defects found and fixed while producing them, form the evidentiary
basis for the discussion of strengths, limitations, and recommended future
work that follows in Chapters 6 and 7.

---

*Supporting artefacts referenced in this chapter:*
- *Scenario manifests:* `evaluation/scenarios/eval_loiter_intrusion_01_bytetrack.json`, `evaluation/scenarios/eval_loiter_intrusion_01_botsort.json`
- *Ground truth:* `data/annotations/eval_loiter_intrusion_01_alerts_gt.csv`
- *Run artefacts:* `evaluation/runs/20260608-1742-eval-bytetrack-clip01-final/`, `evaluation/runs/20260608-1747-eval-botsort-clip01-final/`
- *Full results write-up (source for the tables above):* `evaluation/results_eval_loiter_intrusion_01.md`
- *Conversion utility:* `evaluation/scripts/alerts_to_predictions_csv.py`
- *Code change (Defects 1 & 2 fixes):* `vision/src/pipeline.py`

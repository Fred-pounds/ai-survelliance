# Chapter 3: Methodology

## 3.1 Introduction

This chapter describes *how* the AI-based surveillance prototype was planned,
designed, built, and evaluated — as distinct from *what* was built (Chapter 4,
Implementation) or *what was found* when it was tested (Chapter 5,
Experimental Setup and Evaluation). It sets out the development approach
adopted, the rationale behind the major design and technology decisions, the
strategy used for acquiring and annotating test data, the layered approach
taken to verification and testing, and the ethical considerations that shaped
how data was handled during development. Where a decision was later validated
or challenged by results reported elsewhere in this dissertation, that
cross-reference is given so the reader can trace the chain from *plan* to
*execution* to *evidence*.

## 3.2 Development Approach

### 3.2.1 A phased, prototype-driven build

The project followed a **phased, iterative development approach** rather than
attempting to design the complete system up front. A scope-freeze step at the
outset fixed the functional target to five capabilities — person detection,
multi-object tracking with persistent identities, zone-intrusion alerting,
loitering (dwell-time) alerting, and an alert log with a monitoring dashboard
— deliberately excluding more ambitious goals (e.g. multi-camera handoff,
re-identification across cameras, anomaly classes beyond loitering/intrusion)
that would have expanded the project beyond a single-student, time-boxed
scope. This "freeze scope, then build in phases" approach was chosen for two
reasons specific to a project of this kind:

1. **Real-time computer-vision systems have a long tail of integration
   problems** that only appear once components are connected (a claim this
   dissertation substantiates directly in Chapter 5, where the first
   end-to-end evaluation run surfaced two silent defects that no
   isolated-component test had caught). A phased approach that gets a thin,
   working, end-to-end slice running early — even before it is accurate —
   exposes those integration problems while there is still time to fix them,
   rather than discovering them in the final weeks.
2. **Tracking quality, not detection quality, was identified up front as the
   primary technical risk** (see §3.4.2). Committing early to a single
   tracker would have made a later comparative study impossible; committing
   to an architecture that could not swap trackers would have made the same
   true. The phased plan therefore prioritised getting a *configurable*
   pipeline working before optimising any single configuration of it.

The resulting plan moved through six phases — scope freeze; core vision
pipeline; zone and dwell-time logic; backend and storage; dashboard; and
evaluation/optimisation — each with an explicit **exit criterion** that had to
be satisfied before the next phase began (e.g. "stable track IDs in normal
walking scenes" before zone logic was layered on top of tracking; "API serves
live and historical alerts with filters" before the dashboard was built
against it). This gating discipline is what allowed later phases to assume
earlier ones worked, and is the reason the architecture in Chapter 4 has the
clean layered shape it does — each layer was a phase boundary.

### 3.2.2 Numeric success criteria, defined before building

Before implementation began, the project defined the *categories* of metric
against which the finished system would be judged: detection metrics
(precision/recall), tracking metrics (identity switches, IDF1/HOTA where
applicable), alert metrics (precision/recall/false-alarm rate), and system
metrics (FPS, end-to-end latency), with an early informal throughput target of
"≥ 15 FPS end-to-end on the target hardware". Defining these categories *before*
writing the vision pipeline served a methodological purpose beyond simply
"knowing what to measure later": it directly shaped the implementation,
because a system whose outputs cannot be timestamped, attributed to a
track/zone/camera, and logged in a structured, machine-readable form cannot be
scored against any of these metrics after the fact. This is why the vision
pipeline was built from the outset to emit structured JSON-lines alert
records and per-interval runtime statistics into timestamped, self-contained
run directories (`evaluation/runs/<timestamp>/{summary.json, runtime.log,
alerts.jsonl}`) — an "evaluation-first" instrumentation decision that paid for
itself directly in Chapter 5, where those exact artefacts were the raw
material the evaluation was built from.

## 3.3 System Design Methodology

### 3.3.1 Decomposition into independently testable layers

The system was decomposed into five loosely-coupled layers, each
corresponding to a distinct concern and, not coincidentally, to a distinct
build phase (§3.2.1):

```
Video Source → Vision Pipeline (YOLO + Tracker) → Behaviour Engine
            → FastAPI Backend (PostgreSQL) → Dashboard (React)
                         ↘
                    Evaluation Harness
```

The guiding design principle was that **each layer should be testable and
independently replaceable without the others changing**. Concretely:

- The **vision pipeline** (detection + tracking + zone-membership geometry) is
  parameterised entirely through a single configuration object
  (`VisionConfig`), readable from environment variables or CLI flags, so that
  the model, tracker, thresholds, zones, and behavioural rules can all be
  varied per run without touching code — a prerequisite for the controlled,
  single-variable comparative experiments reported in Chapter 5 (where the
  *only* difference between the ByteTrack and BoT-SORT runs was one
  configuration field).
- The **behaviour engine** is a pure, stateful component that consumes
  per-frame `(track_id, zone_id, in_zone, dt, now_ts)` tuples and emits
  intrusion/loitering events according to configurable per-zone rules
  (thresholds, cooldowns, debounce windows). Deliberately, it has *no*
  dependency on OpenCV, the detection model, or the network — which makes it
  unit-testable in complete isolation (§3.5.1) and reusable regardless of
  which detector or tracker feeds it.
- The **backend** exposes a REST API over a relational store, decoupling
  "detecting an event" from "persisting, correlating, and serving it" — so
  that the dashboard, the evaluation harness, and any future client can all
  consume the same alert/incident history through one contract.
- The **dashboard** consumes only the backend's public API, never the vision
  pipeline directly, so that monitoring/operator UI concerns are fully
  separated from detection concerns.
- The **evaluation harness** is a separate, file-based toolchain that
  consumes the same structured artefacts (`alerts.jsonl`, `summary.json`)
  the production pipeline already emits — meaning evaluation requires no
  special "test mode" in the pipeline itself, and what is measured is
  *exactly* what the deployed system would produce.

This decomposition is the direct methodological ancestor of the architecture
presented in Chapter 4: it was arrived at by asking, for each candidate
boundary, "can I test what's on each side of this line without the other
side existing yet?" — and drawing the line where the answer was yes.

### 3.3.2 Zone and rule modelling

Restricted zones are modelled as polygons in normalised image coordinates
(`x, y ∈ [0, 1]`), checked against a tracked subject's bounding-box centroid
using a standard point-in-polygon test. This representation was chosen over
pixel coordinates specifically so that a zone definition is **resolution-
independent** — the same zone specification is valid whether the source is a
640×360 test clip or a 1920×1080 production camera, which matters both for
reusing scenario manifests across cameras and for the dashboard's
draw-a-polygon zone editor (which naturally produces normalised coordinates
relative to a displayed frame of arbitrary size). Each zone carries its own
independently configurable rule set (loitering enabled/threshold/cooldown,
intrusion enabled/cooldown), fetched by the pipeline from the backend at
start-up and re-synchronised periodically — so that an operator can change
zone behaviour from the dashboard without restarting the camera's pipeline
process.

## 3.4 Technology Selection Methodology

Each major technology choice was made by weighing implementation risk against
academic value, with a deliberate bias toward "lower risk, still defensible"
where the two were in tension — a bias justified by the single-student,
time-boxed nature of the project (§3.2.1).

### 3.4.1 Detection model: YOLOv8n

A lightweight YOLOv8 variant (`yolov8n.pt`) was selected as the detection
backbone. The "nano" size was chosen specifically to keep the system
**CPU-feasible**: the target deployment and development hardware does not
include a dedicated inference accelerator, and the early-defined throughput
target (≥ 15 FPS end-to-end) could not be met with a heavier backbone without
either export/quantisation work (ONNX/TensorRT/OpenVINO) that would have
consumed time better spent elsewhere, or accepting a much lower frame rate
that would distort the dwell-time logic described next. This is a classic
speed/accuracy trade-off, made consciously in favour of speed because the
behavioural logic under test (loitering, intrusion) depends on *temporal*
continuity of detection far more than on per-frame bounding-box precision —
a missed frame here and there is absorbed by debounce/grace-period logic
(§3.3.2, Chapter 4); a pipeline too slow to keep up with its camera is not
recoverable by any amount of downstream cleverness.

### 3.4.2 Tracking algorithms: ByteTrack and BoT-SORT in place of DeepSORT

The original project proposal listed DeepSORT as a candidate tracker for a
comparative study. During planning, this was reassessed: DeepSORT's reference
implementations carry legacy dependencies (TensorFlow 1.x-era requirements in
several widely cited repositories) that would have introduced substantial,
academically uninteresting integration risk — exactly the kind of "hidden
cost" the project's own risk assessment had flagged as a threat to schedule.
ByteTrack and BoT-SORT, by contrast, are natively supported by the Ultralytics
tracking API used for detection, share a configuration interface, and
represent two genuinely different points on the design spectrum that matters
most for this application:

- **ByteTrack** associates detections to tracks using only motion and
  detection-confidence cues (no appearance model), and is correspondingly
  lightweight.
- **BoT-SORT** additionally incorporates an appearance re-identification
  model to aid association under occlusion and crossing paths, at additional
  computational cost.

This pairing was judged the more *informative* comparison for this project's
central concern — **identity stability under the exact zone/dwell-time logic
being evaluated** — than a ByteTrack-vs-DeepSORT comparison would have been,
while eliminating a substantial integration-risk item. The trade-off accepted
in choosing this pairing — that it does not produce a comparison against the
specific algorithm named in the original proposal — is recorded here
explicitly so the rationale is auditable; Chapter 5 reports the resulting
comparison (§5.5.1) and is candid about where its single-subject test scenario
does and does not allow this pairing to be discriminating.

### 3.4.3 Backend: FastAPI + PostgreSQL

A FastAPI service backed by PostgreSQL was chosen for the storage and alerting
tier. FastAPI's async support and automatic schema validation (via Pydantic
models — see `backend/app/schemas.py`) made it straightforward to build a
strongly-typed contract between the vision pipeline (the producer of alert
events) and every consumer (dashboard, evaluation harness, future clients) —
a contract whose stability the project treats as a first-class concern (see
`docs/ALERT_EVENT_CONTRACT.md`). PostgreSQL was chosen over a simpler
file-based store because alerts naturally relate to zones, cameras, rules, and
incidents (a single loitering event may correlate with an existing open
incident; a zone may have several time-varying rules), and a relational model
with migrations gives a clean, auditable way to evolve that schema as the
system's scope grew (e.g. the later addition of a `sources` subsystem for
managing multiple camera inputs, migration `0004_create_sources.sql`).

### 3.4.4 Dashboard: React

A React single-page application was chosen for the operator-facing dashboard,
consuming the backend's REST and server-sent-event (`/stream`) endpoints. This
choice followed directly from the layering principle in §3.3.1: the dashboard
needed to be replaceable and independently iterable without touching detection
code, which a thin client over a stable API contract guarantees by
construction. No part of the dashboard talks to the vision pipeline, the
model, or the database directly.

### 3.4.5 Configuration-as-code and reproducibility tooling

A cross-cutting methodological choice — not a single technology, but a
discipline applied throughout — was to centralise every tunable parameter
(detector confidence/IoU, tracker selection, loiter threshold, cooldowns,
debounce windows, minimum track age, alert delivery target, run-capture
options) in one configuration surface (`vision/src/config.py`'s
`VisionConfig`, overridable via environment variables or CLI flags) and to
have every run record a snapshot of that configuration alongside its outputs
(`run_meta.json`). This "configuration-as-code, with provenance" discipline is
what makes the experiments in Chapter 5 *reproducible* — anyone can re-run
exactly the configuration that produced a given result — and is itself a
direct response to a risk the initial project plan explicitly named:
"optimisation can consume a lot of time" is far less true when every
configuration tried is automatically logged and comparable, rather than
something the experimenter must remember to write down.

## 3.5 Verification and Testing Strategy

The project adopted a **two-layer testing strategy**, and — as Chapter 5
documents in detail — the existence of *both* layers, not just one, turned out
to be essential.

### 3.5.1 Layer 1 — Unit-level testing of the behaviour engine

The behaviour engine (§3.3.1) was designed to be testable in isolation
precisely so that its rule logic — debounce thresholds, cooldown windows,
one-shot emission per qualifying dwell, zone-entry/exit confirmation — could
be verified against hand-constructed scenarios with known expected outcomes,
independent of any detector, tracker, or video source
(`vision/tests/test_behavior_engine.py`). This layer answers the question
*"given a particular sequence of zone-membership observations and elapsed
times, does the rule engine do what its specification says it should?"* — and
it answers that question quickly, deterministically, and without needing a
camera, a model, or a database.

### 3.5.2 Layer 2 — End-to-end evaluation against a running pipeline

What Layer 1 *cannot* do — by construction, since it supplies its own
hand-chosen inputs — is verify that the values the behaviour engine actually
*receives* in production (elapsed wall-clock time between processed frames;
how old a track is when it first qualifies for an event) are themselves
correct, well-formed, and arrive in the order the engine's contract assumes.
The methodology therefore treats end-to-end evaluation — running the complete,
unmodified pipeline against real video and scoring its real output against
ground truth — not as a "bigger version of the same test", but as a
**categorically different layer** that exercises the *integration* between
components: timing, ordering, state mutation side effects, and the
interaction between independently-reasonable configuration values (e.g. an
entry-debounce of 1 frame and a minimum-track-age of 8 frames, each defensible
on its own, whose *combination* — discovered only by running the real system —
silently disabled an entire class of alert; see Chapter 5, §5.4.2).

This two-layer structure is, in retrospect, the methodological finding this
chapter most wants to make explicit: **a system can pass every unit test and
still be silently broken**, because unit tests by design control the very
inputs whose *real* values are the thing most likely to be wrong. Chapter 5
is, among other things, the empirical demonstration of this claim — it reports
two defects that Layer 1 testing structurally could not have caught, both
caught by Layer 2 on its very first real run.

## 3.6 Data Acquisition and Annotation Strategy

The original plan called for a mixed data strategy: public footage/datasets to
validate baseline detection and tracking behaviour, plus small, custom,
scenario-specific clips engineered to exercise the *exact* zone/dwell-time
rules under test (since public anomaly-detection datasets are rarely annotated
against an arbitrary project's specific zone polygons and thresholds). The
evaluation reported in Chapter 5 follows the second half of that strategy: a
short, purpose-built scenario clip was constructed (rather than sourced
pre-annotated) precisely *because* meaningful ground truth for this system's
alerts (zone-crossing instants, dwell-time crossings) does not pre-exist in
any public corpus and would have to be manually derived from raw footage
regardless of its source.

The annotation method adopted — and a methodological contribution in its own
right — was to **engineer the test scenario so that the ground truth could be
derived analytically from the system's own configuration and the scenario's
known structure**, rather than annotated by hand frame-by-frame. By
constructing a clip in which the subject is continuously present in the target
zone from the first frame, the only two events that can occur (an immediate
intrusion, and a loitering alert once the configured dwell threshold elapses)
become *predictable from the configuration alone* — removing a laborious,
error-prone, frame-accurate manual-annotation step entirely, and — just as
importantly — avoiding the methodological trap of treating *observed* pipeline
output as its own ground truth (which would make any subsequent scoring
tautological). Chapter 5, §5.2, gives the full account of this design and the
ground-truth values it produced; §5.2.4 there also documents a subtle
consequence of this approach that had to be designed around — that the
pipeline's notion of elapsed time is wall-clock-based rather than
video-native, which shapes how predictions and ground truth must be expressed
on a common timeline.

This single-scenario approach is appropriate for *validating the measurement
methodology itself* — which was the immediate goal — but is explicitly **not**
sufficient as the project's complete evaluation data strategy; §3.6.1 below
and Chapter 5 §5.6 both record what additional scenarios remain to be
constructed.

### 3.6.1 Planned extensions to the data strategy

To fully exercise the metric categories defined in §3.2.2 — in particular
identity-switch resilience and tracking metrics (IDF1/HOTA), and alert
*precision* under realistic conditions (false-positive behaviour) — the data
strategy calls for additional scenario clips covering: multiple simultaneous
subjects and path-crossing/occlusion (the condition under which ByteTrack and
BoT-SORT are expected to differ most, and the condition the single-subject
scenario in Chapter 5 cannot exercise); subjects who pass through a zone
*without* loitering or intruding (to measure false-alarm rate, which a
scenario engineered to always trigger an alert structurally cannot measure);
and zone exit/re-entry sequences (to exercise the engine's debounce and
cooldown logic under conditions its one-shot-per-dwell design is specifically
meant to handle).

## 3.7 Evaluation Methodology Overview

The full evaluation procedure — alignment, scoring, and the experiments run —
is described in detail in Chapter 5 (§5.3–§5.5); this section records the
*methodological* commitments that procedure embodies, so that its design can
be assessed independently of its results.

- **Score what the system actually produces, not a special test-mode output.**
  The evaluation harness consumes the same `alerts.jsonl`/`summary.json`
  artefacts the production pipeline emits on every run (§3.2.2); there is no
  separate "evaluation build" of the pipeline. This guarantees that what is
  measured is what would be deployed.
- **Tolerant, compatibility-checked alignment rather than exact matching.**
  Because both detection and ground-truth annotation carry irreducible timing
  uncertainty (model latency, frame-processing jitter, annotation
  granularity), predicted and ground-truth alerts are matched by a greedy,
  closest-timestamp algorithm that requires an exact `event_type` match
  (optionally also `zone_id`/`camera_id`) within a configurable timestamp
  tolerance — rather than demanding bit-exact agreement, which would be both
  unachievable and uninformative for a real-time system.
- **Single-variable comparative experiments.** The tracker comparison was
  designed so that *only* the tracker configuration field differed between
  the two experiments — same clip, same model, same zones, same thresholds,
  same scoring procedure — so that any measured difference in outcome could
  be attributed to the tracker alone, and not to confounded changes elsewhere.
- **Standard, interpretable metrics.** Precision, Recall, F1, and Accuracy
  were chosen for alert-level scoring because they map directly onto
  operationally meaningful questions a security operator would ask ("when it
  alerts, is it usually right?"; "does it miss real incidents?"), and FPS/
  latency were retained as first-class metrics because a security system that
  cannot keep pace with its camera feed is not a viable system regardless of
  how accurate its (stale) alerts are.

## 3.8 Ethical and Data-Handling Considerations

Because this project concerns surveillance — a domain with direct privacy
implications — data-handling choices were made deliberately during
development, even though the project's deployment-scale ethical analysis
belongs to the Discussion chapter (Chapter 6). Two practical commitments
shaped the methodology described above:

1. **No identifiable real-world subjects from the target deployment context
   were used during development or evaluation.** The test footage used to
   validate the measurement pipeline (Chapter 5) was sourced, licensed stock
   footage of a posed scenario — not recordings of real students, staff, or
   visitors at the institution the system is ultimately intended to serve.
   This was a deliberate choice to avoid any data-protection question arising
   from processing identifiable footage of real individuals before the
   system, its retention policies, and its access controls have been formally
   reviewed.
2. **Evidence artefacts (snapshots) are scoped to alerts, not continuous
   recording.** The system is designed to capture a still image only at the
   moment an alert is raised (Chapter 4), rather than to retain continuous
   video — a data-minimisation choice consistent with the principle that a
   system should retain no more personal data than its stated purpose
   requires.

These are necessarily *development-time* mitigations; they do not substitute
for the formal consent, notice, retention-policy, and data-protection-impact
analysis that any real deployment of a system like this would require, and
which Chapter 6 discusses as a condition of moving from prototype to practice.

## 3.9 Summary

This chapter has set out the methodology behind the system evaluated in this
dissertation: a phased, exit-criterion-gated build process that prioritised
getting a thin, configurable, end-to-end pipeline working early; a layered
architecture derived by asking where independent testability could be drawn;
technology choices made by explicitly weighing academic value against
integration risk (most consequentially, substituting a BoT-SORT comparison for
the originally proposed DeepSORT one); a two-layer testing strategy whose
necessity — not just its existence — is empirically demonstrated in Chapter 5;
a data-annotation strategy that derives ground truth analytically rather than
by hand-labelling, specifically to avoid both an intractable annotation
workload and the methodological trap of tautological scoring; and a set of
data-handling commitments adopted during development pending the fuller
ethical treatment in Chapter 6. Chapter 4 now turns to *what* this methodology
produced — the system's implementation in detail — before Chapter 5 reports
what happened when that system was run and measured.

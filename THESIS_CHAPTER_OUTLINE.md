# Thesis Chapter Outline (Mapped to Build Phases)

## Chapter 1: Introduction
- Background: limitations of traditional CCTV monitoring.
- Problem statement: delayed suspicious-activity detection.
- Aim and objectives.
- Scope and exclusions.
- Contributions.

Maps to: Project scope freeze (Weeks 1-2).

## Chapter 2: Literature Review
- Intelligent surveillance overview.
- Object detection models for real-time surveillance.
- Multi-object tracking methods (SORT, DeepSORT, ByteTrack, BoT-SORT).
- Behavioral analytics for loitering and zone intrusion.
- Gaps in prior work and rationale for your chosen architecture.

Maps to: Method selection before implementation (Weeks 1-4).

## Chapter 3: Methodology — DRAFTED (see `docs/THESIS_CHAPTER_3_METHODOLOGY.md`)
**Renumbered/replaced** from the original "System Design and Architecture"
slot at the user's request (2026-06-08): a distinct Methodology chapter
covering development approach, design/technology-selection rationale, data &
annotation strategy, two-layer testing strategy, evaluation methodology
overview, and ethical/data-handling considerations. Heavy architecture detail
("end-to-end architecture", "data flow and module decomposition", "technology
stack justification") that *was* slated for this slot now belongs in
Chapter 4 (Implementation) — §3.3 of the new chapter covers design
*rationale* only and cross-references Chapter 4 for the *what*.

Maps to: Design and baseline system implementation (Weeks 3-10).

## Chapter 4: Implementation — DRAFTED (see `docs/THESIS_CHAPTER_4_IMPLEMENTATION.md`)
- System architecture and data flow (absorbs the "end-to-end architecture",
  "data flow and module decomposition", "zone model and temporal rule
  definitions", and "technology stack" content displaced from the old Ch.3
  slot — focused on the *what*, since Ch.3 §3.4 already covers the *why*).
- Vision pipeline: detection + tracking integration, configuration system,
  multi-zone model, run capture, evidence snapshot pipeline, Alert Event
  Contract v1.
- Behaviour engine: `ZoneRule`/`TrackZoneState`/`BehaviorEngine` data model,
  the `update_track` debounce/dwell/one-shot state machine, cooldown
  enforcement, temporal rule definitions, and its interaction with track-age
  gating (cross-references the two bugs found during evaluation, detailed in
  Ch.5).
- Backend: layered architecture, DB schema/migrations 0001-0004, alert
  ingestion + incident auto-correlation, incident status FSM + audit
  timeline, zone/rule endpoints, Sources subsystem (register/start/stop/
  upload/MJPEG), SSE event bus, error handling.
- Dashboard: three-tab structure, real-time SSE data flow, `ZoneDrawer`,
  incident action wiring (`handleAction`/`INCIDENT_ACTIONS`), Hardware/
  sources management + live preview, evidence thumbnails.
- Engineering decisions, tradeoffs, and failure handling: config-over-
  hardcoding, graceful zone-sync degradation, snapshot-on-event vs continuous
  recording, push vs poll, correlation window as a tunable, and known
  limitations (wall-clock vs video-relative time, missing `DELETE /zones/{id}`,
  no alert-post retry/queue, minor import duplication).

Maps to: Core build (Weeks 3-17).

## Chapter 5: Experimental Setup and Evaluation — DRAFTED (see `docs/THESIS_CHAPTER_5_EVALUATION.md`)
- Dataset/test scenario construction and labeling protocol.
- Metrics:
  - Detection metrics (precision, recall, optional mAP subset).
  - Tracking metrics (IDF1, HOTA, identity switches).
  - Alert metrics (precision, recall, false alarm rate).
  - System metrics (FPS, end-to-end latency).
- Baseline and comparative experiments (e.g., ByteTrack/BoT-SORT vs DeepSORT).
- Results tables/graphs and error analysis.

**Status (2026-06-08):** First draft written, backed by a real (non-dry-run)
evaluation: one annotated test clip, ByteTrack vs BoT-SORT comparison, full
P/R/F1/Accuracy scoring (both trackers: 1.0/1.0/1.0/1.0, sub-second alert
timing accuracy). The evaluation also surfaced and fixed two silent production
bugs in `vision/src/pipeline.py` — a strong "evaluation finds real defects"
narrative for this chapter. **Still needed before this chapter is final:**
multi-subject/occlusion footage (current scenario is single-subject, so
IDF1/HOTA/ID-switch metrics are reported as N/A — there's no ambiguity for a
tracker to resolve), real campus footage (current clip is watermarked stock
footage), and false-positive scenarios (subjects who pass through without
loitering/intruding).

Maps to: Evaluation and optimization (Weeks 18-22).

## Chapter 6: Discussion
- Interpretation of results against objectives.
- Strengths and limitations (occlusion, crowded scenes, camera angle dependence).
- Ethical and privacy considerations.
- Practical deployment implications for campus/facility security.

Maps to: Post-evaluation reflection (Weeks 22-23).

## Chapter 7: Conclusion and Future Work
- Summary of achieved objectives.
- Final contribution statement.
- Suggested future work:
  - Multi-camera handoff,
  - richer anomaly modeling,
  - edge deployment scaling.

Maps to: Final write-up (Weeks 23-24).

## Appendices
- API endpoints.
- Database schema.
- Hyperparameter/configuration snapshots.
- Additional visual results and failure cases.

Maps to: Supporting artifacts for submission.

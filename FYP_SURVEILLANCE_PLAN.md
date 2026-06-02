# AI-Based Intelligent Surveillance and Loitering Detection (FYP Report)

Date: February 16, 2026

## 1. Overall Strength as a Final Year Project

Short answer: this is a **strong FYP topic** if executed with clear scope control.

Rating: **8.5/10** for a Computer Science final year project.

Why it is strong:
- Covers core CS areas: computer vision, real-time systems, backend engineering, and evaluation.
- Has clear measurable outputs (accuracy, ID consistency, latency, FPS).
- Has practical relevance (campus/facility security).
- Can be demonstrated live and evaluated on recorded scenarios.

What can weaken it if unmanaged:
- Real-time performance tuning can consume a lot of time.
- Tracking quality can fail under occlusion/crowding.
- Data collection/annotation workload is often underestimated.
- DeepSORT legacy dependencies can create integration friction.

## 2. Research-Backed Feasibility Findings

## 2.1 Detection and Tracking Stack

- Your proposed stack (YOLO + tracking + zone/time logic) is feasible and standard for this class of system.
- Ultralytics tracking mode supports BoT-SORT and ByteTrack out of the box, with configurable thresholds and optional ReID.
- DeepSORT is still valid academically, but the reference repo is older and includes TensorFlow 1.5-era notes, increasing engineering risk compared with modern tracker integrations.

Implication for your project:
- You can keep **DeepSORT in proposal scope** (good academically), but consider implementing:
  - Baseline: `YOLO + ByteTrack/BoT-SORT` (faster implementation),
  - Comparative experiment: `YOLO + DeepSORT` (for thesis analysis).

## 2.2 Real-Time Constraints

- Model size directly affects speed/accuracy tradeoff (YOLOv8 docs publish CPU ONNX and A100 TensorRT timings by model size).
- Ultralytics benchmark mode and export options (ONNX/TensorRT/OpenVINO) support deployment tuning.
- MOTChallenge metrics and benchmark conventions support strong, defendable tracking evaluation.

Implication:
- Define target performance early (example: >=15 FPS end-to-end on your hardware).
- Freeze target hardware by Month 2 to avoid endless optimization drift.

## 2.3 Behavioral Logic (Loitering + Restricted Zone)

- Restricted zone detection is straightforward with point-in-polygon checks on tracked centroids.
- Loitering detection is practical using dwell time per track ID inside polygon zones.
- The hard part is not coding the rule; it is **tracking stability** (ID switches can break dwell-time continuity).

Implication:
- Include ID-switch resilience logic (short grace periods, re-entry tolerance, or optional ReID).

## 2.4 Data and Evaluation

- Public anomaly datasets exist, but many are not directly tailored to your exact zone/dwell-time rule.
- A practical FYP route is to use a mixed strategy:
  - Public videos/datasets for baseline tracking validation.
  - Small custom, scenario-specific dataset for loitering/restricted-zone logic tests.

## 3. What It Will Cost to Build (Effort Breakdown)

Estimated effort (single student, 6 months):
- Detection/tracking integration: **3-5 weeks**
- Spatial-temporal behavior engine: **2-3 weeks**
- Data collection + annotation + test harness: **3-4 weeks**
- Backend + DB + alert APIs: **2-3 weeks**
- Dashboard UI + alert visualization: **2-3 weeks**
- Optimization + evaluation + thesis writing: **5-7 weeks**

Main hidden costs:
- Annotation and test-case curation.
- Debugging ID-switch edge cases.
- Real-time pipeline profiling and I/O bottlenecks.

## 4. Recommended Build Plan (Execution Order)

## Phase 0 (Week 1): Freeze Scope and Success Criteria
- Lock functional scope to:
  - Person detection
  - Multi-object tracking with IDs
  - Loitering alert in zone
  - Restricted-zone intrusion alert
  - Alert log + dashboard
- Define numeric targets (draft):
  - Detection precision/recall on test clips
  - IDF1 / HOTA for tracking subset
  - Alert precision/recall
  - End-to-end latency
  - FPS

## Phase 1 (Weeks 2-4): Core Vision Pipeline
- Implement video ingestion (`RTSP/file/webcam`) with frame timestamps.
- Integrate YOLO inference (start with lightweight model).
- Integrate tracker (start ByteTrack or BoT-SORT for fast progress).
- Persist per-frame track records: `track_id`, bbox, confidence, timestamp.

Exit criteria:
- Stable track IDs in normal walking scenes.
- Real-time display with overlays.

## Phase 2 (Weeks 5-6): Zone + Dwell-Time Logic Engine
- Define zones as polygons in image coordinates.
- Intrusion rule:
  - `if centroid in restricted_zone for N frames -> intrusion event`
- Loitering rule:
  - `accumulate dwell_time(track_id, zone_id)`
  - `if dwell_time > threshold -> loitering event`
- Add anti-noise logic:
  - min consecutive frames,
  - cooldown per track/zone,
  - short occlusion grace window.

Exit criteria:
- Correct alerts on scripted test clips:
  - normal walk-through,
  - loitering,
  - restricted entry.

## Phase 3 (Weeks 7-8): Backend + Storage
- Build FastAPI endpoints:
  - `/alerts`, `/tracks`, `/health`, `/zones`
- Store alerts + metadata in PostgreSQL.
- Save evidence snapshots for each alert.
- Optional: WebSocket push for live alerts.

Exit criteria:
- API serves live and historical alerts with filters.

## Phase 4 (Weeks 9-10): Dashboard
- Implement dashboard pages:
  - Live feed panel
  - Alert timeline
  - Zone configuration view
  - Alert detail with snapshot + timestamps
- Add status indicators (FPS, latency, dropped frames).

Exit criteria:
- End-to-end demo usable by non-technical reviewer.

## Phase 5 (Weeks 11-14): Evaluation and Optimization
- Build evaluation protocol and labeled scenarios.
- Measure:
  - Detection metrics (precision/recall)
  - Tracking metrics (IDF1/HOTA/MOTA where applicable)
  - Alert precision/recall
  - FPS and latency
- Optimize:
  - model size selection,
  - confidence/IoU thresholds,
  - tracker thresholds,
  - export format (ONNX/TensorRT/OpenVINO if needed).

Exit criteria:
- Reproducible tables/graphs for final report.

## Phase 6 (Weeks 15-24): Finalization
- Comparative study (e.g., DeepSORT vs ByteTrack/BoT-SORT).
- Robustness tests (occlusion, lighting changes, crowd density).
- Ethics, privacy, and limitations write-up.
- Final dissertation + demo prep.

## 5. Learning Roadmap (What You Need to Learn)

Priority order:

1. **Computer Vision Fundamentals**
- Bounding boxes, IoU, NMS
- Detection metrics (precision, recall, mAP)
- Tracking concepts: data association, Kalman filter, Hungarian matching

2. **Tracking Evaluation**
- MOTA, IDF1, HOTA and when each is informative
- Identity switches and fragmentation analysis

3. **Ultralytics YOLO Tooling**
- Inference, tracking mode, tracker YAML tuning
- Benchmark/export workflow (ONNX/TensorRT/OpenVINO)

4. **OpenCV Video Pipeline**
- Reliable stream ingestion and frame loop handling
- Timestamping, dropped-frame handling, overlay rendering
- Polygon zone operations (point-in-polygon)

5. **Backend Engineering (FastAPI + PostgreSQL)**
- API design for streaming + historical analytics
- Async patterns/WebSockets
- Event schema design and indexing for alert queries

6. **Frontend Dashboard Basics**
- Real-time alert updates
- Filtering/searching event logs
- Video snapshot and metadata presentation

7. **MLOps/Experiment Discipline**
- Configuration management for thresholds
- Reproducible experiment logs
- Simple ablation studies and error analysis

8. **Research Writing and Evaluation Design**
- Problem framing, baselines, metrics justification
- Threats to validity and limitation statements

## 6. Recommended Technical Decisions (Pragmatic)

- Keep your proposal title/scope as-is.
- Implement **ByteTrack or BoT-SORT first** for faster stable baseline.
- Add DeepSORT as comparative model in evaluation chapter.
- Start with YOLOv8 as planned, but acknowledge newer Ultralytics generations in literature review.
- Build behavior logic as explicit rule engine (transparent and easy to defend in viva).

## 7. Risks and Mitigations

- Risk: ID switches cause wrong dwell time.
  - Mitigation: tune tracker thresholds, enable ReID selectively, add grace logic.

- Risk: low FPS on available hardware.
  - Mitigation: lighter model, resize input, exported runtime formats, frame skipping policy.

- Risk: weak evaluation quality.
  - Mitigation: create scripted scenario set and strict labeling protocol early.

- Risk: scope creep (adding face recognition, multi-camera sync, anomaly transformers).
  - Mitigation: keep excluded items explicitly out until after core milestones are complete.

## 8. Suggested Deliverables for Final Submission

- Running prototype (live + recorded input)
- Annotated test set and scenario scripts
- Evaluation report with metric tables/plots
- Architecture diagram + API docs
- Demo video
- Dissertation chapter with limitations and ethics

## 9. Bottom-Line Assessment

This is a very good final-year CS project if you execute it as an **engineering + evaluation project**, not just a model demo.  
Your current document is already well structured. The key upgrade needed is to lock measurable success criteria and implement a staged baseline-first plan.

## Sources

- Ultralytics tracking docs: https://docs.ultralytics.com/modes/track/
- Ultralytics YOLOv8 model docs (speed/accuracy tables): https://docs.ultralytics.com/models/yolov8/
- Ultralytics benchmark mode: https://docs.ultralytics.com/modes/benchmark/
- Ultralytics licensing overview: https://docs.ultralytics.com/
- DeepSORT repo (implementation details/dependencies): https://github.com/nwojke/deep_sort
- DeepSORT paper (arXiv): https://arxiv.org/abs/1703.07402
- SORT paper (arXiv): https://arxiv.org/abs/1602.00763
- ByteTrack paper (arXiv): https://arxiv.org/abs/2110.06864
- BoT-SORT paper (arXiv): https://arxiv.org/abs/2206.14651
- HOTA metric paper (arXiv): https://arxiv.org/abs/2009.07736
- MOTChallenge metrics/results reference: https://motchallenge.net/results/MOT17/
- OpenCV VideoCapture API: https://docs.opencv.org/4.x/d8/dfe/classcv_1_1VideoCapture.html
- OpenCV point-in-polygon API: https://docs.opencv.org/4.x/d3/dc0/group__imgproc__shape.html
- FastAPI main docs: https://fastapi.tiangolo.com/
- FastAPI WebSockets: https://fastapi.tiangolo.com/advanced/websockets/
- PostgreSQL LISTEN/NOTIFY (current docs): https://www.postgresql.org/docs/current/sql-listen.html
- Avenue dataset reference page (includes loitering examples): https://www.cse.cuhk.edu.hk/~leojia/projects/detectabnormal/dataset.html
- UCF-Crime project page: https://www.crcv.ucf.edu/research/real-world-anomaly-detection-in-surveillance-videos/
- ShanghaiTech anomaly dataset page: https://svip-lab.github.io/dataset/campus_dataset.html

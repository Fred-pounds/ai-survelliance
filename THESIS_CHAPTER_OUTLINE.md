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

## Chapter 3: System Design and Architecture
- End-to-end architecture (input, AI processing, behavior engine, backend, UI).
- Data flow and module decomposition.
- Zone model and temporal rule definitions.
- Technology stack justification (FastAPI, PostgreSQL, OpenCV, YOLO, tracker).

Maps to: Design and baseline system implementation (Weeks 3-10).

## Chapter 4: Implementation
- Vision pipeline: detection + tracking integration.
- Spatial-temporal behavior engine implementation.
- Backend APIs, database schema, evidence snapshot pipeline.
- Dashboard implementation for real-time monitoring and alert history.
- Engineering decisions, tradeoffs, and failure handling.

Maps to: Core build (Weeks 3-17).

## Chapter 5: Experimental Setup and Evaluation
- Dataset/test scenario construction and labeling protocol.
- Metrics:
  - Detection metrics (precision, recall, optional mAP subset).
  - Tracking metrics (IDF1, HOTA, identity switches).
  - Alert metrics (precision, recall, false alarm rate).
  - System metrics (FPS, end-to-end latency).
- Baseline and comparative experiments (e.g., ByteTrack/BoT-SORT vs DeepSORT).
- Results tables/graphs and error analysis.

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

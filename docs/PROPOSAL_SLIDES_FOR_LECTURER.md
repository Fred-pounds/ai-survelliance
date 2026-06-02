# Proposal Slides: AI-Based Intelligent Surveillance and Loitering Detection

Use this file as your slide script for today's lecturer presentation.
Suggested duration: 8-12 minutes.

---

## Slide 1 - Title

**Title:** AI-Based Intelligent Surveillance and Loitering Detection

**Content on slide:**
- Your name, matric number
- Course / FYP code
- Supervisor / Lecturer name
- Date: 3 March 2026

**What to say:**
- Introduce the project as a real-time surveillance assistant.
- State that your focus is suspicious behavior detection, specifically loitering and restricted-zone intrusion.

---

## Slide 2 - Problem Background

**Title:** Problem Statement

**Content on slide:**
- Traditional CCTV requires constant human monitoring.
- Human operators can miss prolonged suspicious behavior.
- Need: automated, real-time alerts with evidence for faster response.

**What to say:**
- Emphasize that this is not replacing security staff.
- It is decision support: detect early, reduce delay, improve consistency.

---

## Slide 3 - Aim and Objectives

**Title:** Project Aim and Objectives

**Content on slide:**
- **Aim:** Build a real-time intelligent surveillance prototype.
- **Objective 1:** Detect persons and track identities across frames.
- **Objective 2:** Detect loitering using dwell-time rules in zones.
- **Objective 3:** Detect restricted-zone intrusion.
- **Objective 4:** Push alerts to backend and show on dashboard.
- **Objective 5:** Evaluate accuracy and runtime performance.

**What to say:**
- Mention that each objective is measurable through metrics and demo scenarios.

---

## Slide 4 - Scope and Boundaries

**Title:** Scope (In / Out)

**Content on slide:**
- **In scope:**
  - Single-camera video input (webcam/file/RTSP)
  - Person detection + multi-object tracking
  - Zone-based intrusion + loitering alerts
  - Backend alert API + monitoring dashboard
- **Out of scope (for FYP):**
  - Face recognition
  - Multi-camera identity handoff
  - Full forensic analytics platform

**What to say:**
- Show scope control clearly to demonstrate feasibility.

---

## Slide 5 - Proposed System Architecture

**Title:** End-to-End Architecture

**Content on slide (diagram):**
Video Source -> Vision Pipeline (YOLO + Tracker) -> Behavior Engine (Zone + Dwell Rules) -> FastAPI Backend -> Dashboard + Alert Log

**What to say:**
- Briefly explain each module.
- Mention that modular design allows independent testing and replacement of components.

---

## Slide 6 - Current Implementation Status

**Title:** Current Progress (Prototype Scaffold)

**Content on slide:**
- Backend API exists (`/health`, `/alerts`, POST `/alerts`).
- Vision pipeline scaffold exists (YOLO tracking call + alert posting).
- Behavior engine implemented for per-track loitering timer.
- Evaluation script available for alert precision/recall from CSV.

**What to say:**
- Be transparent: core skeleton is ready, now moving into robust zone logic, storage, dashboard integration, and full evaluation.

---

## Slide 7 - Methodology and Technical Choices

**Title:** Methodology

**Content on slide:**
- Detection model: YOLO (real-time performance)
- Tracking baseline: ByteTrack / BoT-SORT
- Comparative experiment: DeepSORT
- Behavior rules:
  - Intrusion: centroid enters restricted polygon
  - Loitering: dwell time > threshold in zone

**What to say:**
- Justify rule-based behavior layer: interpretable and easier to defend during viva.

---

## Slide 8 - Evaluation Plan

**Title:** How Success Will Be Measured

**Content on slide:**
- Detection: precision, recall
- Tracking: IDF1, identity switches (or HOTA where possible)
- Alert quality: alert precision, recall, false alarm rate
- System performance: FPS, end-to-end latency

**What to say:**
- Mention evaluation on both scripted custom scenarios and public surveillance clips.

---

## Slide 9 - Work Plan (24 Weeks)

**Title:** Timeline and Milestones

**Content on slide:**
- Week 1-6: Vision baseline (detection + tracking)
- Week 7-10: Zone and loitering logic
- Week 11-14: Backend + storage APIs
- Week 15-17: Dashboard
- Week 18-22: Evaluation + optimization + comparison
- Week 23-24: Thesis writing + final demo

**What to say:**
- Point out milestone checkpoints and that scope freeze happens early to control risk.

---

## Slide 10 - Risks and Mitigation

**Title:** Project Risks

**Content on slide:**
- ID switches break loitering time continuity
  - Mitigation: tracker tuning + grace logic
- Low FPS on available hardware
  - Mitigation: lighter model, frame resize, threshold tuning
- Data labeling workload underestimated
  - Mitigation: early scenario protocol and weekly annotation targets

**What to say:**
- Demonstrate risk awareness and practical mitigation, not just ideal assumptions.

---

## Slide 11 - Expected Deliverables

**Title:** Final Outputs

**Content on slide:**
- Working prototype (live + recorded feed)
- Alert backend + dashboard monitoring UI
- Evaluation report with metrics and comparisons
- Dissertation chapters with ethics and limitations
- Demo video and reproducible artifacts

**What to say:**
- Tie deliverables directly to objectives and assessment criteria.

---

## Slide 12 - Closing

**Title:** Conclusion and Feedback Request

**Content on slide:**
- Project is feasible and scoped for FYP timeline.
- Core architecture and initial scaffold are prepared.
- Next immediate step: complete robust zone logic + scenario-based evaluation.
- **Request feedback:** scope, metrics, and baseline/comparison setup.

**What to say:**
- Ask lecturer 2 direct questions:
  - "Is the scope depth appropriate for final year level?"
  - "Do you agree with ByteTrack baseline + DeepSORT comparison for evaluation?"

---

## Suggested Slide Design (Simple and Professional)

- Theme: white background, dark text, one accent color (navy or green).
- Font pair: Poppins (titles) + Source Sans 3 (body).
- Keep to <= 6 bullet lines per slide.
- Use 1 architecture diagram, 1 timeline/Gantt graphic, 1 metrics table.
- Avoid dense paragraphs.

---

## 3-Minute Backup Version (If Time Is Short)

If lecturer gives very limited time, only present slides:
1. Problem Statement
2. Objectives + Scope
3. Architecture
4. Timeline
5. Evaluation Metrics
6. Risks + Closing

---

## Presenter Script Tips

- Start with impact in one sentence: "This project turns passive CCTV into active early-warning alerts."
- Do not claim completed features that are still planned.
- Use "current prototype" vs "next phase" language clearly.
- End by requesting specific feedback, not general comments.


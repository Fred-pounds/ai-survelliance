# Phase 1 Presentation Guide (March 25, 2026)

## 1. Purpose of This Presentation
Your objective is to present **Phase 1 implementation progress** clearly and defensibly to your supervisor.

This is not a final project defense. It is a status checkpoint that should prove:
- You are building according to proposal scope.
- Core technical integration is working.
- You can explain what is done, what is pending, and what comes next.

## 2. Core Message to Deliver
Use one clear message throughout:

> "Phase 1 delivered a working end-to-end platform foundation: alert ingestion, incident workflow, real-time operator dashboard, and configuration controls. Model comparison and full evaluation metrics are the next phase focus."

## 3. Recommended Presentation Length and Structure
Target total: **10-12 minutes**
- 7-8 minutes talk + walkthrough
- 3-4 minutes Q&A

Suggested structure:
1. Context and phase objective (1 min)
2. What was planned for Phase 1 (1 min)
3. What is implemented now (2 min)
4. Architecture and workflow (1 min)
5. Live demo (3-4 min)
6. Risks/gaps and next steps (1-2 min)

## 4. Slide-by-Slide Plan
Use 7 slides maximum. Keep each slide simple.

## Slide 1: Title + Phase Context
Title: `AI-Based Intelligent Surveillance and Loitering Detection — Phase 1 Progress`

Say:
- Project title and date.
- "Today I am presenting implementation progress for Phase 1 only."

## Slide 2: Phase 1 Scope (Planned)
Show two columns:
- `Phase 1 In Scope`
- `Out of Scope for this phase`

In scope:
- Backend alert and incident APIs
- Dashboard operator workflow
- Real-time update mechanism
- Configuration management (zones/rules)

Out of scope (for now):
- Deep model comparison experiments
- Full thesis-level evaluation charts/tables
- Multi-camera handoff

Say:
- "This keeps delivery focused and measurable."

## Slide 3: What Has Been Implemented
Use grouped bullets:

Backend:
- Alerts APIs
- Incident lifecycle APIs
- Action logging
- Alert-to-incident linking
- Auto-correlation on alert ingest
- SSE stream endpoint
- Cameras/Zones/Rules APIs

Frontend:
- Incident queue
- Live alerts panel
- Incident action workspace
- Linked alerts view
- Zone/rule management panels
- Stream status + polling fallback

Database:
- Migrations for incidents and configuration tables

Say:
- "The platform layer is now operational end-to-end."

## Slide 4: Current Architecture and Data Flow
Show a simple diagram:
`Vision Pipeline -> Backend APIs -> Incident Engine/DB -> Dashboard`

Include flow steps:
1. Alert arrives from vision pipeline.
2. Backend stores alert and correlates incident.
3. SSE event notifies dashboard.
4. Operator triages and logs action.

Say:
- "This aligns with my proposal architecture and operator-centered workflow."

## Slide 5: Live Demo (Execution Proof)
This slide should just list demo steps. Do the demo live.

Demo order:
1. Open dashboard.
2. Trigger an alert via API call.
3. Show alert appears in live list.
4. Show incident queue update and linked alert.
5. Change incident status (`acknowledged` -> `resolved`).
6. Add note and show timeline update.
7. Open config section and save a zone/rule.

Say during demo:
- "I am demonstrating creation, triage, and configuration workflows."

## Slide 6: Evidence and Validation
Show concrete evidence items:
- Key API endpoints implemented
- Migration files created
- Build status (`vite build` success)
- Test files added (unit/integration)

Say:
- "Code compiles and frontend builds successfully. Runtime integration testing will be expanded in Phase 2."

## Slide 7: Gaps, Risks, and Next Phase Plan
Be transparent.

What remains:
- Tracking comparison (ByteTrack/BoT-SORT vs DeepSORT)
- IDF1/HOTA/identity-switch analysis
- Alert precision/recall reporting tables
- FPS and latency experiment reporting

Next phase plan:
1. Run controlled experiments and capture metrics.
2. Produce report-ready comparison tables and graphs.
3. Refine behavior thresholds based on results.

Say:
- "Phase 2 focuses on quantitative validation to match dissertation expectations."

## 5. Live Demo Commands (Quick Runbook)
Use these before presentation.

Terminal 1 (DB):
```bash
cd /home/ricky/Documents/Projects/ai_survelliance
docker compose -f infra/docker-compose.yml up -d
```

Terminal 2 (backend):
```bash
cd /home/ricky/Documents/Projects/ai_survelliance/backend
source .venv/bin/activate
python3 -m app.migrate
uvicorn app.main:app --reload
```

Terminal 3 (dashboard):
```bash
cd /home/ricky/Documents/Projects/ai_survelliance/dashboard
npm run dev
```

Seed alert for demo:
```bash
curl -X POST http://127.0.0.1:8000/alerts \
  -H "Content-Type: application/json" \
  -d '{"timestamp":1710015000,"camera_id":"cam-01","track_id":1,"zone_id":"zone-a","event_type":"intrusion","confidence":0.9,"snapshot_path":null}'
```

## 6. Presentation Delivery Tips (Important)
- Start with scope and boundaries to control expectations.
- Focus on **implemented workflows**, not just code quantity.
- Avoid saying "everything is done". Say "Phase 1 goals are done; evaluation phase is next."
- Show one clean demo path; do not improvise many paths.
- Keep explanations simple: input -> processing -> operator action -> audit trail.

## 7. Likely Supervisor Questions and Strong Responses
## Q1: "Have you done model analysis yet?"
Recommended response:
- "Not fully in this phase. I prepared the infrastructure and evaluation scaffolding; detailed model/tracker comparisons are Phase 2 deliverables."

## Q2: "Are you still aligned with your proposal?"
Recommended response:
- "Yes. Architecture and functional scope are aligned. The remaining major block is quantitative evaluation and comparison reporting."

## Q3: "What is your biggest risk now?"
Recommended response:
- "The biggest risk is evaluation depth and experiment quality. I am managing this by defining a structured evaluation workflow next phase."

## Q4: "What exactly will be done by next review?"
Recommended response:
- "I will deliver tracker comparison results, metric tables (precision/recall/IDF1/HOTA where applicable), and runtime performance analysis."

## 8. Pre-Presentation Checklist (Tonight)
- [ ] Slides complete (7 max)
- [ ] Demo commands tested once end-to-end
- [ ] Docker/Postgres starts correctly
- [ ] Backend starts without migration errors
- [ ] Dashboard opens and connects to backend
- [ ] At least one alert can be posted live
- [ ] Incident status update tested
- [ ] Zone/rule save tested
- [ ] Backup screenshots prepared in case demo fails

## 9. Backup Plan if Live Demo Fails
If live system breaks, immediately switch to:
1. Screenshots of dashboard states
2. Endpoint list and sample JSON payloads
3. Migration files and build/test evidence

Say:
- "Live demo is unavailable due to environment issue, but implementation evidence is here and reproducible."

## 10. Suggested Closing Statement
"Phase 1 successfully established the full platform backbone and operator workflow. The next phase is focused on model-level comparison and rigorous evaluation metrics to complete the thesis requirements."

---

Prepared for: Supervisor progress presentation, March 25, 2026.

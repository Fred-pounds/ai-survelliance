# 24-Week Gantt-Style Build Plan

Start date reference: February 16, 2026

## Weekly Timeline

| Week | Phase | Core Tasks | Deliverables |
|---|---|---|---|
| 1 | Scope Freeze | Lock scope, KPIs, hardware, ethical constraints | Signed scope + KPI sheet |
| 2 | Data/Test Design | Define scenarios, annotation protocol, folder conventions | Test protocol v1 |
| 3 | Vision Pipeline | Video ingestion loop (file/webcam/RTSP), timestamps | Ingestion module |
| 4 | Vision Pipeline | YOLO person detection baseline + overlays | Detection demo |
| 5 | Vision Pipeline | Tracker integration (ByteTrack/BoT-SORT baseline) | ID-tracking demo |
| 6 | Vision Pipeline | Tracking parameter tuning + failure logs | Tuning report v1 |
| 7 | Behavior Engine | Polygon zone config + point-in-polygon checks | Zone engine |
| 8 | Behavior Engine | Restricted-zone intrusion rules + cooldown | Intrusion alerts |
| 9 | Behavior Engine | Dwell-time accumulation per `track_id` | Loitering alerts |
| 10 | Behavior Engine | Edge handling (occlusion grace, debounce) | Logic engine v1 |
| 11 | Backend | FastAPI app skeleton, health/check routes | API baseline |
| 12 | Backend | Alert + track schemas, PostgreSQL integration | DB migrations |
| 13 | Backend | Snapshot capture + evidence storage | Evidence pipeline |
| 14 | Backend | Query/filter APIs + WebSocket push | API v1 |
| 15 | Dashboard | UI skeleton (live feed + alert list) | Dashboard baseline |
| 16 | Dashboard | Alert details, timeline, filtering | Dashboard v1 |
| 17 | Dashboard | Zone view/editor (if in scope), UX cleanup | Usability pass |
| 18 | Evaluation | Build labeled test set + scripts | Evaluation dataset |
| 19 | Evaluation | Detection/tracking metrics (PR, IDF1/HOTA) | Metrics report v1 |
| 20 | Evaluation | Alert precision/recall, latency/FPS pipeline | Performance report |
| 21 | Optimization | Runtime tuning (model size, thresholds, export) | Optimization log |
| 22 | Comparative Study | DeepSORT comparison experiment | Baseline vs DeepSORT |
| 23 | Writing | Dissertation results, discussion, ethics, limitations | Draft thesis |
| 24 | Finalization | Final thesis polish + demo rehearsal/video | Final submission pack |

## Milestones

- M1 (Week 6): Stable person detection + ID tracking.
- M2 (Week 10): Reliable loitering + intrusion logic.
- M3 (Week 14): Backend alert pipeline fully operational.
- M4 (Week 17): End-to-end system demo from UI.
- M5 (Week 22): Evaluation complete, comparative evidence included.
- M6 (Week 24): Dissertation + final demo complete.

## Buffer and Risk Control

- Reserve ~20% weekly slack for debugging and annotation overhead.
- If delayed by >1 week before Week 10, drop optional zone editor and prioritize evaluation quality.
- Freeze feature scope after Week 14; only bug fixes and performance tuning after that point.

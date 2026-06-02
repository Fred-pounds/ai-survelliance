# Concrete Starter Layout

```text
.
├── README.md
├── FYP_SURVEILLANCE_PLAN.md
├── EXECUTION_GANTT_24_WEEKS.md
├── THESIS_CHAPTER_OUTLINE.md
├── backend
│   ├── app
│   │   ├── main.py
│   │   └── schemas.py
│   └── requirements.txt
├── vision
│   ├── src
│   │   ├── config.py
│   │   ├── pipeline.py
│   │   └── behavior_engine.py
│   └── requirements.txt
├── dashboard
│   └── README.md
├── evaluation
│   ├── scripts
│   │   └── evaluate_alerts.py
│   └── README.md
├── infra
│   ├── docker-compose.yml
│   └── README.md
└── data
    ├── raw
    ├── processed
    └── annotations
```

## Notes

- Keep model/tracker/runtime parameters centralized in `vision/src/config.py`.
- Keep event contract stable between `vision` and `backend/app/schemas.py`.
- Keep experiment outputs in timestamped folders under `evaluation/`.

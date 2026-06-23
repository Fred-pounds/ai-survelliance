"""Convert a pipeline run's alerts.jsonl into a predictions CSV for scoring.

The vision pipeline timestamps alerts with wall-clock epoch seconds
(`time.time()`), but scenario ground truth is naturally expressed relative to
when the clip/run starts (e.g. "loitering should be flagged ~5s in"). This
converter normalises predictions onto that same run-relative timeline by
subtracting the run's `started_at` (from summary.json), so they can be aligned
against a single reusable ground-truth CSV regardless of when the run happened
to start.
"""

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Convert alerts.jsonl to a predictions CSV")
    parser.add_argument("--run-dir", required=True, help="Pipeline run directory (contains alerts.jsonl + summary.json)")
    parser.add_argument("--output-csv", required=True, help="Output predictions CSV path")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    run_dir = Path(args.run_dir).resolve()

    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    started_epoch = datetime.fromisoformat(summary["started_at"]).timestamp()

    rows: list[dict[str, str]] = []
    alerts_path = run_dir / "alerts.jsonl"
    with open(alerts_path, "r", encoding="utf-8") as f:
        for idx, line in enumerate(f):
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            payload = record["payload"]
            rows.append(
                {
                    "id": f"pred-{idx + 1}",
                    "timestamp": f"{record['timestamp'] - started_epoch:.3f}",
                    "event_type": payload["event_type"],
                    "zone_id": payload["zone_id"],
                    "camera_id": payload["camera_id"],
                    "confidence": "" if payload.get("confidence") is None else payload["confidence"],
                }
            )

    output_path = Path(args.output_csv).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["id", "timestamp", "event_type", "zone_id", "camera_id", "confidence"])
        writer.writeheader()
        writer.writerows(rows)

    print(f"wrote {len(rows)} predictions to {output_path} (anchored to run start {summary['started_at']})")


if __name__ == "__main__":
    main()

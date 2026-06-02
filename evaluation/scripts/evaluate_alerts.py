import argparse
import csv
from datetime import datetime
import json
from pathlib import Path
from typing import Any


def safe_div(num: float, den: float) -> float:
    return num / den if den else 0.0


def parse_bool(value: str) -> int:
    lowered = value.strip().lower()
    if lowered in {"1", "true", "yes", "y"}:
        return 1
    if lowered in {"0", "false", "no", "n"}:
        return 0
    return int(value)


def compute_metrics(rows: list[dict[str, str]]) -> dict[str, Any]:
    tp = tn = fp = fn = 0
    event_type_counts: dict[str, dict[str, int]] = {}
    confidences: list[float] = []

    for row in rows:
        pred = parse_bool(row["predicted"])
        gt = parse_bool(row["ground_truth"])
        event_type = row.get("event_type", "unknown") or "unknown"

        if pred == 1 and gt == 1:
            tp += 1
        elif pred == 0 and gt == 0:
            tn += 1
        elif pred == 1 and gt == 0:
            fp += 1
        elif pred == 0 and gt == 1:
            fn += 1

        bucket = event_type_counts.setdefault(
            event_type, {"tp": 0, "fp": 0, "fn": 0, "count": 0}
        )
        bucket["count"] += 1
        if pred == 1 and gt == 1:
            bucket["tp"] += 1
        elif pred == 1 and gt == 0:
            bucket["fp"] += 1
        elif pred == 0 and gt == 1:
            bucket["fn"] += 1

        confidence_raw = row.get("confidence", "")
        if confidence_raw.strip():
            try:
                confidences.append(float(confidence_raw))
            except ValueError:
                pass

    total = tp + tn + fp + fn
    precision = safe_div(tp, tp + fp)
    recall = safe_div(tp, tp + fn)
    f1 = safe_div(2 * precision * recall, precision + recall)
    accuracy = safe_div(tp + tn, total)
    false_positive_rate = safe_div(fp, fp + tn)
    false_negative_rate = safe_div(fn, fn + tp)

    by_event_type: dict[str, dict[str, float | int]] = {}
    for event_type, counts in event_type_counts.items():
        et_precision = safe_div(counts["tp"], counts["tp"] + counts["fp"])
        et_recall = safe_div(counts["tp"], counts["tp"] + counts["fn"])
        by_event_type[event_type] = {
            "count": counts["count"],
            "tp": counts["tp"],
            "fp": counts["fp"],
            "fn": counts["fn"],
            "precision": round(et_precision, 6),
            "recall": round(et_recall, 6),
        }

    confidence_avg = safe_div(sum(confidences), len(confidences))
    confidence_min = min(confidences) if confidences else None
    confidence_max = max(confidences) if confidences else None

    return {
        "totals": {
            "rows": total,
            "tp": tp,
            "tn": tn,
            "fp": fp,
            "fn": fn,
        },
        "metrics": {
            "precision": round(precision, 6),
            "recall": round(recall, 6),
            "f1": round(f1, 6),
            "accuracy": round(accuracy, 6),
            "false_positive_rate": round(false_positive_rate, 6),
            "false_negative_rate": round(false_negative_rate, 6),
        },
        "confidence": {
            "count": len(confidences),
            "avg": round(confidence_avg, 6) if confidences else None,
            "min": round(confidence_min, 6) if confidence_min is not None else None,
            "max": round(confidence_max, 6) if confidence_max is not None else None,
        },
        "by_event_type": by_event_type,
    }


def build_metadata(args: argparse.Namespace) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "model": args.model,
        "tracker": args.tracker,
        "thresholds": args.thresholds,
        "video_source": args.video_source,
        "notes": args.notes,
    }
    if args.metadata_json:
        with open(args.metadata_json, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        metadata.update(loaded)
    filtered: dict[str, Any] = {}
    for key, value in metadata.items():
        if value is None:
            continue
        if isinstance(value, str) and value == "":
            continue
        filtered[key] = value
    return filtered


def write_report(output_dir: Path, report: dict[str, Any]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    summary_json = output_dir / "evaluation_summary.json"
    summary_md = output_dir / "evaluation_summary.md"

    with open(summary_json, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    lines = [
        "# Evaluation Summary",
        "",
        f"- Generated at: {report['generated_at']}",
        f"- Input file: {report['input_file']}",
        "",
        "## Totals",
        "",
        f"- Rows: {report['totals']['rows']}",
        f"- TP: {report['totals']['tp']}",
        f"- TN: {report['totals']['tn']}",
        f"- FP: {report['totals']['fp']}",
        f"- FN: {report['totals']['fn']}",
        "",
        "## Metrics",
        "",
        f"- Precision: {report['metrics']['precision']:.4f}",
        f"- Recall: {report['metrics']['recall']:.4f}",
        f"- F1: {report['metrics']['f1']:.4f}",
        f"- Accuracy: {report['metrics']['accuracy']:.4f}",
        f"- False Positive Rate: {report['metrics']['false_positive_rate']:.4f}",
        f"- False Negative Rate: {report['metrics']['false_negative_rate']:.4f}",
    ]

    if report["metadata"]:
        lines.extend(["", "## Metadata", ""])
        for key, value in report["metadata"].items():
            lines.append(f"- {key}: {value}")

    with open(summary_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate alert predictions")
    parser.add_argument("input_csv", help="CSV with at least predicted and ground_truth columns")
    parser.add_argument("--output-dir", default="", help="Directory to write summary artifacts")
    parser.add_argument("--metadata-json", default="", help="Path to metadata JSON override")
    parser.add_argument("--model", default="", help="Model name/version for this run")
    parser.add_argument("--tracker", default="", help="Tracker name/version for this run")
    parser.add_argument("--thresholds", default="", help="Threshold config summary")
    parser.add_argument("--video-source", default="", help="Video source identifier/path")
    parser.add_argument("--notes", default="", help="Free-form run notes")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    input_path = Path(args.input_csv).resolve()
    with open(input_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    metrics = compute_metrics(rows)
    report = {
        "generated_at": datetime.now().isoformat(),
        "input_file": str(input_path),
        **metrics,
        "metadata": build_metadata(args),
    }

    print(f"Rows={report['totals']['rows']} TP={report['totals']['tp']} FP={report['totals']['fp']} FN={report['totals']['fn']}")
    print(f"Precision={report['metrics']['precision']:.4f}")
    print(f"Recall={report['metrics']['recall']:.4f}")
    print(f"F1={report['metrics']['f1']:.4f}")
    print(f"Accuracy={report['metrics']['accuracy']:.4f}")

    output_dir = Path(args.output_dir).resolve() if args.output_dir else input_path.parent
    write_report(output_dir, report)
    print(f"Summary written to: {output_dir / 'evaluation_summary.json'}")
    print(f"Summary written to: {output_dir / 'evaluation_summary.md'}")


if __name__ == "__main__":
    main()

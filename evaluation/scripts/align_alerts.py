import argparse
import csv
from dataclasses import dataclass
from pathlib import Path


@dataclass
class AlertRow:
    row_id: str
    timestamp: float
    event_type: str
    zone_id: str
    camera_id: str
    confidence: str


def read_alerts(path: Path) -> list[AlertRow]:
    rows: list[AlertRow] = []
    with open(path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for idx, row in enumerate(reader):
            rows.append(
                AlertRow(
                    row_id=row.get("id", str(idx)),
                    timestamp=float(row["timestamp"]),
                    event_type=row.get("event_type", ""),
                    zone_id=row.get("zone_id", ""),
                    camera_id=row.get("camera_id", ""),
                    confidence=row.get("confidence", ""),
                )
            )
    return rows


def compatible(
    gt: AlertRow,
    pred: AlertRow,
    require_zone_match: bool,
    require_camera_match: bool,
) -> bool:
    if gt.event_type != pred.event_type:
        return False
    if require_zone_match and gt.zone_id != pred.zone_id:
        return False
    if require_camera_match and gt.camera_id != pred.camera_id:
        return False
    return True


def align_alerts(
    gt_rows: list[AlertRow],
    pred_rows: list[AlertRow],
    tolerance_s: float,
    require_zone_match: bool,
    require_camera_match: bool,
) -> list[dict[str, str]]:
    gt_sorted = sorted(gt_rows, key=lambda r: r.timestamp)
    pred_sorted = sorted(pred_rows, key=lambda r: r.timestamp)
    gt_used: set[int] = set()
    pred_used: set[int] = set()
    eval_rows: list[dict[str, str]] = []

    for pred_idx, pred in enumerate(pred_sorted):
        best_gt_idx = None
        best_delta = None
        for gt_idx, gt in enumerate(gt_sorted):
            if gt_idx in gt_used:
                continue
            if not compatible(gt, pred, require_zone_match, require_camera_match):
                continue
            delta = abs(gt.timestamp - pred.timestamp)
            if delta > tolerance_s:
                continue
            if best_delta is None or delta < best_delta:
                best_delta = delta
                best_gt_idx = gt_idx

        if best_gt_idx is None:
            eval_rows.append(
                {
                    "predicted": "1",
                    "ground_truth": "0",
                    "event_type": pred.event_type or "unknown",
                    "confidence": pred.confidence,
                    "prediction_id": pred.row_id,
                    "ground_truth_id": "",
                    "timestamp_delta_s": "",
                }
            )
            pred_used.add(pred_idx)
            continue

        gt = gt_sorted[best_gt_idx]
        gt_used.add(best_gt_idx)
        pred_used.add(pred_idx)
        eval_rows.append(
            {
                "predicted": "1",
                "ground_truth": "1",
                "event_type": pred.event_type or "unknown",
                "confidence": pred.confidence,
                "prediction_id": pred.row_id,
                "ground_truth_id": gt.row_id,
                "timestamp_delta_s": f"{abs(gt.timestamp - pred.timestamp):.3f}",
            }
        )

    for gt_idx, gt in enumerate(gt_sorted):
        if gt_idx in gt_used:
            continue
        eval_rows.append(
            {
                "predicted": "0",
                "ground_truth": "1",
                "event_type": gt.event_type or "unknown",
                "confidence": "",
                "prediction_id": "",
                "ground_truth_id": gt.row_id,
                "timestamp_delta_s": "",
            }
        )

    return eval_rows


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Align predicted alerts with ground truth")
    parser.add_argument("--ground-truth", required=True, help="Ground truth alerts CSV")
    parser.add_argument("--predictions", required=True, help="Predicted alerts CSV")
    parser.add_argument("--output-csv", required=True, help="Output aligned eval CSV")
    parser.add_argument(
        "--timestamp-tolerance-s",
        type=float,
        default=2.0,
        help="Absolute timestamp tolerance for matching",
    )
    parser.add_argument(
        "--require-zone-match",
        action="store_true",
        help="Require matching zone_id for a valid match",
    )
    parser.add_argument(
        "--require-camera-match",
        action="store_true",
        help="Require matching camera_id for a valid match",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    gt_rows = read_alerts(Path(args.ground_truth).resolve())
    pred_rows = read_alerts(Path(args.predictions).resolve())

    aligned = align_alerts(
        gt_rows=gt_rows,
        pred_rows=pred_rows,
        tolerance_s=args.timestamp_tolerance_s,
        require_zone_match=args.require_zone_match,
        require_camera_match=args.require_camera_match,
    )
    output_path = Path(args.output_csv).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    fields = [
        "predicted",
        "ground_truth",
        "event_type",
        "confidence",
        "prediction_id",
        "ground_truth_id",
        "timestamp_delta_s",
    ]
    with open(output_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(aligned)

    print(f"Aligned rows: {len(aligned)}")
    print(f"Wrote: {output_path}")


if __name__ == "__main__":
    main()

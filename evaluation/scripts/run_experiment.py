import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run repeatable evaluation experiment")
    parser.add_argument("--manifest", required=True, help="Scenario manifest JSON")
    parser.add_argument("--predictions", required=True, help="Predictions CSV")
    parser.add_argument("--ground-truth", default="", help="Ground truth CSV override")
    parser.add_argument("--run-dir", default="", help="Optional output run directory")
    return parser.parse_args()


def create_run_dir(manifest: dict, requested: str) -> Path:
    if requested:
        run_dir = Path(requested).resolve()
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir

    root = Path(__file__).resolve().parents[1] / "runs"
    root.mkdir(parents=True, exist_ok=True)
    scenario_id = manifest.get("scenario_id", "scenario").replace(" ", "-")
    ts = datetime.now().strftime("%Y%m%d-%H%M")
    run_dir = root / f"{ts}-{scenario_id}"
    suffix = 1
    while run_dir.exists():
        run_dir = root / f"{ts}-{scenario_id}-{suffix:02d}"
        suffix += 1
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


def run_command(command: list[str]) -> None:
    subprocess.run(command, check=True)


def main() -> None:
    args = parse_args()
    manifest_path = Path(args.manifest).resolve()
    predictions_path = Path(args.predictions).resolve()

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    gt_path = (
        Path(args.ground_truth).resolve()
        if args.ground_truth
        else Path(manifest["ground_truth_file"]).resolve()
    )

    run_dir = create_run_dir(manifest, args.run_dir)
    shutil.copy2(manifest_path, run_dir / "scenario_manifest.json")

    alignment = manifest.get("alignment_rules", {})
    tolerance_s = alignment.get("timestamp_tolerance_s", 2.0)
    require_zone = bool(alignment.get("require_zone_match", True))
    require_camera = bool(alignment.get("require_camera_match", True))

    alerts_eval_csv = run_dir / "alerts_eval.csv"
    align_cmd = [
        sys.executable,
        str((Path(__file__).resolve().parent / "align_alerts.py")),
        "--ground-truth",
        str(gt_path),
        "--predictions",
        str(predictions_path),
        "--output-csv",
        str(alerts_eval_csv),
        "--timestamp-tolerance-s",
        str(tolerance_s),
    ]
    if require_zone:
        align_cmd.append("--require-zone-match")
    if require_camera:
        align_cmd.append("--require-camera-match")
    run_command(align_cmd)

    metadata = {
        "scenario_id": manifest.get("scenario_id", ""),
        "description": manifest.get("description", ""),
        "video_source": manifest.get("video_source", ""),
        "model": manifest.get("model", ""),
        "tracker": manifest.get("tracker", ""),
        "thresholds": manifest.get("thresholds", ""),
        "alignment_rules": manifest.get("alignment_rules", {}),
    }
    metadata_path = run_dir / "experiment_metadata.json"
    with open(metadata_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    eval_cmd = [
        sys.executable,
        str((Path(__file__).resolve().parent / "evaluate_alerts.py")),
        str(alerts_eval_csv),
        "--output-dir",
        str(run_dir),
        "--metadata-json",
        str(metadata_path),
    ]
    run_command(eval_cmd)

    print(f"Experiment run complete: {run_dir}")
    print(f"- manifest copy: {run_dir / 'scenario_manifest.json'}")
    print(f"- aligned eval csv: {alerts_eval_csv}")
    print(f"- report json: {run_dir / 'evaluation_summary.json'}")
    print(f"- report md: {run_dir / 'evaluation_summary.md'}")


if __name__ == "__main__":
    main()

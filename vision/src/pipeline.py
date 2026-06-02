import argparse
from dataclasses import asdict, dataclass
from datetime import datetime
import json
import logging
from pathlib import Path
import time
from typing import Any

import cv2
import numpy as np
import requests
from ultralytics import YOLO

from behavior_engine import BehaviorEngine, ZoneRule
from config import VisionConfig


@dataclass
class TrackRuntimeState:
    age_frames: int = 0
    missed_frames: int = 0


@dataclass
class RuntimeMetrics:
    start_ts: float
    frames_total: int = 0
    alerts_posted: int = 0
    alerts_failed: int = 0
    detections_total: int = 0
    last_log_ts: float = 0.0
    last_log_frames: int = 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AI surveillance vision pipeline")
    parser.add_argument("--source")
    parser.add_argument("--model-name")
    parser.add_argument("--backend-alert-url")
    parser.add_argument("--camera-id")
    parser.add_argument("--loiter-zone-id")
    parser.add_argument("--loiter-zone-polygon")
    parser.add_argument("--loiter-seconds-threshold", type=float)
    parser.add_argument("--tracker-config")
    parser.add_argument("--tracker-confidence", type=float)
    parser.add_argument("--tracker-iou", type=float)
    parser.add_argument("--loitering-enabled")
    parser.add_argument("--intrusion-enabled")
    parser.add_argument("--event-cooldown-s", type=float)
    parser.add_argument("--entry-debounce-frames", type=int)
    parser.add_argument("--exit-debounce-frames", type=int)
    parser.add_argument("--min-track-age-frames", type=int)
    parser.add_argument("--max-missed-frames", type=int)
    parser.add_argument("--max-consecutive-dropped-frames", type=int)
    parser.add_argument("--enable-run-capture")
    parser.add_argument("--run-base-dir")
    parser.add_argument("--run-label")
    parser.add_argument("--log-interval-s", type=float)
    return parser.parse_args()


def build_config(args: argparse.Namespace) -> VisionConfig:
    cfg = VisionConfig.from_env()
    if args.source is not None:
        cfg.source = args.source
    if args.model_name is not None:
        cfg.model_name = args.model_name
    if args.backend_alert_url is not None:
        cfg.backend_alert_url = args.backend_alert_url
    if args.camera_id is not None:
        cfg.camera_id = args.camera_id
    if args.loiter_zone_id is not None:
        cfg.loiter_zone_id = args.loiter_zone_id
    if args.loiter_zone_polygon is not None:
        cfg.loiter_zone_polygon = args.loiter_zone_polygon
    if args.loiter_seconds_threshold is not None:
        cfg.loiter_seconds_threshold = args.loiter_seconds_threshold
    if args.tracker_config is not None:
        cfg.tracker_config = args.tracker_config
    if args.tracker_confidence is not None:
        cfg.tracker_confidence = args.tracker_confidence
    if args.tracker_iou is not None:
        cfg.tracker_iou = args.tracker_iou
    if args.loitering_enabled is not None:
        cfg.loitering_enabled = args.loitering_enabled.lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
    if args.intrusion_enabled is not None:
        cfg.intrusion_enabled = args.intrusion_enabled.lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
    if args.event_cooldown_s is not None:
        cfg.event_cooldown_s = args.event_cooldown_s
    if args.entry_debounce_frames is not None:
        cfg.entry_debounce_frames = args.entry_debounce_frames
    if args.exit_debounce_frames is not None:
        cfg.exit_debounce_frames = args.exit_debounce_frames
    if args.min_track_age_frames is not None:
        cfg.min_track_age_frames = args.min_track_age_frames
    if args.max_missed_frames is not None:
        cfg.max_missed_frames = args.max_missed_frames
    if args.max_consecutive_dropped_frames is not None:
        cfg.max_consecutive_dropped_frames = args.max_consecutive_dropped_frames
    if args.enable_run_capture is not None:
        cfg.enable_run_capture = args.enable_run_capture.lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
    if args.run_base_dir is not None:
        cfg.run_base_dir = args.run_base_dir
    if args.run_label is not None:
        cfg.run_label = args.run_label
    if args.log_interval_s is not None:
        cfg.log_interval_s = args.log_interval_s
    return cfg


def parse_polygon(spec: str, width: int, height: int) -> list[tuple[int, int]]:
    vertices: list[tuple[float, float]] = []
    for point in spec.split(";"):
        values = point.strip().split(",")
        if len(values) != 2:
            continue
        try:
            x = float(values[0])
            y = float(values[1])
        except ValueError:
            continue
        vertices.append((x, y))

    if len(vertices) < 3:
        return [
            (int(width * 0.25), int(height * 0.25)),
            (int(width * 0.75), int(height * 0.25)),
            (int(width * 0.75), int(height * 0.75)),
            (int(width * 0.25), int(height * 0.75)),
        ]

    normalized = all(0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 for x, y in vertices)
    if normalized:
        return [(int(x * width), int(y * height)) for x, y in vertices]
    return [(int(x), int(y)) for x, y in vertices]


def point_in_polygon(point: tuple[int, int], polygon: list[tuple[int, int]]) -> bool:
    contour = np.array(polygon, dtype=np.int32)
    return cv2.pointPolygonTest(contour, point, False) >= 0


def post_alert(url: str, payload: dict[str, Any], timeout_s: float) -> bool:
    try:
        response = requests.post(url, json=payload, timeout=timeout_s)
        response.raise_for_status()
        return True
    except requests.RequestException:
        return False


def setup_run_dir(cfg: VisionConfig) -> Path | None:
    if not cfg.enable_run_capture:
        return None
    root = (
        Path(cfg.run_base_dir)
        if cfg.run_base_dir
        else Path(__file__).resolve().parents[2] / "evaluation" / "runs"
    )
    root.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M")
    suffix = f"-{cfg.run_label}" if cfg.run_label else ""
    run_dir = root / f"{ts}{suffix}"
    counter = 1
    while run_dir.exists():
        run_dir = root / f"{ts}{suffix}-{counter:02d}"
        counter += 1
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


def setup_logger(run_dir: Path | None) -> logging.Logger:
    logger = logging.getLogger("vision.pipeline")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(stream_handler)
    logger.propagate = False

    if run_dir is not None:
        file_handler = logging.FileHandler(run_dir / "runtime.log", encoding="utf-8")
        file_handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(file_handler)

    return logger


def log_event(logger: logging.Logger, event: dict[str, Any]) -> None:
    logger.info(json.dumps(event, separators=(",", ":")))


def main() -> None:
    args = parse_args()
    cfg = build_config(args)
    run_dir = setup_run_dir(cfg)
    logger = setup_logger(run_dir)
    alerts_file = run_dir / "alerts.jsonl" if run_dir is not None else None

    if run_dir is not None:
        with open(run_dir / "run_meta.json", "w", encoding="utf-8") as f:
            json.dump(
                {
                    "started_at": datetime.now().isoformat(),
                    "run_dir": str(run_dir),
                    "config": asdict(cfg),
                },
                f,
                indent=2,
            )

    model = YOLO(cfg.model_name)
    cap = cv2.VideoCapture(0 if cfg.source == "0" else cfg.source)
    engine = BehaviorEngine(
        loiter_threshold_s=cfg.loiter_seconds_threshold,
        event_cooldown_s=cfg.event_cooldown_s,
        entry_debounce_frames=cfg.entry_debounce_frames,
        exit_debounce_frames=cfg.exit_debounce_frames,
        zone_rules={
            cfg.loiter_zone_id: ZoneRule(
                loitering_enabled=cfg.loitering_enabled,
                intrusion_enabled=cfg.intrusion_enabled,
                loiter_threshold_s=cfg.loiter_seconds_threshold,
                cooldown_s=cfg.event_cooldown_s,
            )
        },
    )
    track_runtime: dict[int, TrackRuntimeState] = {}
    dropped_frames = 0
    metrics = RuntimeMetrics(start_ts=time.time())
    metrics.last_log_ts = metrics.start_ts

    prev_ts = time.time()
    while cap.isOpened():
        ok, frame = cap.read()
        if not ok:
            dropped_frames += 1
            if dropped_frames > cfg.max_consecutive_dropped_frames:
                break
            time.sleep(cfg.frame_retry_sleep_s)
            continue
        dropped_frames = 0

        now_ts = time.time()
        dt = max(now_ts - prev_ts, cfg.frame_time_fallback)
        prev_ts = now_ts
        metrics.frames_total += 1
        frame_height, frame_width = frame.shape[:2]
        loiter_polygon = parse_polygon(
            spec=cfg.loiter_zone_polygon,
            width=frame_width,
            height=frame_height,
        )

        results = model.track(
            frame,
            persist=True,
            verbose=False,
            tracker=cfg.tracker_config,
            conf=cfg.tracker_confidence,
            iou=cfg.tracker_iou,
        )
        seen_track_ids: set[int] = set()
        person_detections = 0
        frame_alerts = 0
        frame_alert_failures = 0
        if results and results[0].boxes is not None and results[0].boxes.id is not None:
            ids = results[0].boxes.id.int().tolist()
            classes = results[0].boxes.cls.int().tolist()
            boxes_xyxy = results[0].boxes.xyxy.int().tolist()
            for track_id, cls_id, box in zip(ids, classes, boxes_xyxy):
                if cls_id != cfg.person_class_id:
                    continue
                person_detections += 1
                seen_track_ids.add(track_id)
                state = track_runtime.setdefault(track_id, TrackRuntimeState())
                state.age_frames += 1
                state.missed_frames = 0

                center_x = int((box[0] + box[2]) / 2)
                center_y = int((box[1] + box[3]) / 2)
                in_loiter_zone = point_in_polygon((center_x, center_y), loiter_polygon)
                events = engine.update_track(
                    track_id=track_id,
                    zone_id=cfg.loiter_zone_id,
                    in_zone=in_loiter_zone,
                    dt=dt,
                    now_ts=now_ts,
                )
                if state.age_frames >= cfg.min_track_age_frames:
                    for event in events:
                        payload = {
                            "timestamp": now_ts,
                            "camera_id": cfg.camera_id,
                            "track_id": event["track_id"],
                            "zone_id": event["zone_id"],
                            "event_type": event["event_type"],
                            "confidence": None,
                            "snapshot_path": None,
                        }
                        ok = post_alert(
                            cfg.backend_alert_url,
                            payload,
                            timeout_s=cfg.backend_timeout_s,
                        )
                        if ok:
                            frame_alerts += 1
                            metrics.alerts_posted += 1
                        else:
                            frame_alert_failures += 1
                            metrics.alerts_failed += 1
                        if alerts_file is not None:
                            with open(alerts_file, "a", encoding="utf-8") as f:
                                record = {
                                    "timestamp": now_ts,
                                    "posted_ok": ok,
                                    "payload": payload,
                                }
                                f.write(json.dumps(record, separators=(",", ":")) + "\n")

        metrics.detections_total += person_detections

        for track_id in list(track_runtime):
            if track_id in seen_track_ids:
                continue
            state = track_runtime[track_id]
            state.missed_frames += 1
            if state.missed_frames > cfg.max_missed_frames:
                track_runtime.pop(track_id, None)
                engine.clear_track(track_id)

        elapsed_since_log = now_ts - metrics.last_log_ts
        if elapsed_since_log >= cfg.log_interval_s:
            frames_since_log = metrics.frames_total - metrics.last_log_frames
            interval_fps = frames_since_log / elapsed_since_log if elapsed_since_log > 0 else 0.0
            log_event(
                logger,
                {
                    "event": "runtime_stats",
                    "ts": round(now_ts, 3),
                    "fps": round(interval_fps, 2),
                    "detections_frame": person_detections,
                    "active_tracks": len(track_runtime),
                    "alerts_posted_frame": frame_alerts,
                    "alerts_failed_frame": frame_alert_failures,
                    "alerts_posted_total": metrics.alerts_posted,
                    "alerts_failed_total": metrics.alerts_failed,
                    "dropped_frames_consecutive": dropped_frames,
                },
            )
            metrics.last_log_ts = now_ts
            metrics.last_log_frames = metrics.frames_total

        cv2.polylines(
            frame,
            [np.array(loiter_polygon, dtype=np.int32)],
            isClosed=True,
            color=(0, 255, 255),
            thickness=2,
        )

        cv2.imshow("vision-pipeline", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

    cap.release()
    cv2.destroyAllWindows()
    end_ts = time.time()
    duration_s = max(end_ts - metrics.start_ts, 1e-6)
    summary = {
        "started_at": datetime.fromtimestamp(metrics.start_ts).isoformat(),
        "finished_at": datetime.fromtimestamp(end_ts).isoformat(),
        "duration_s": round(duration_s, 3),
        "frames_total": metrics.frames_total,
        "avg_fps": round(metrics.frames_total / duration_s, 2),
        "detections_total": metrics.detections_total,
        "alerts_posted_total": metrics.alerts_posted,
        "alerts_failed_total": metrics.alerts_failed,
    }
    log_event(logger, {"event": "run_summary", **summary})
    if run_dir is not None:
        with open(run_dir / "summary.json", "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)


if __name__ == "__main__":
    main()

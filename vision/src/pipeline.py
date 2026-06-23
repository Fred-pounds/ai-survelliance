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
from face_recognizer import FaceRecognizer

SNAPSHOTS_DIR = Path(__file__).resolve().parents[2] / "data" / "snapshots"
SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)

STREAMS_DIR = Path(__file__).resolve().parents[2] / "data" / "streams"
STREAMS_DIR.mkdir(parents=True, exist_ok=True)

BACKEND_PORT = 8080  # fallback, real value comes from cfg.backend_alert_url
ZONE_SYNC_INTERVAL_S = 15.0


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
    parser.add_argument("--headless", action="store_true", help="Disable cv2.imshow (no display required)")
    parser.add_argument("--loop", action="store_true", help="Loop file-based sources back to frame 0 on end")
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


def backend_base_url(alert_url: str) -> str:
    if alert_url.endswith("/alerts"):
        return alert_url[: -len("/alerts")]
    return alert_url.rstrip("/")


def default_zones(cfg: VisionConfig) -> dict[str, dict[str, Any]]:
    return {
        cfg.loiter_zone_id: {
            "polygon_spec": cfg.loiter_zone_polygon,
            "rule": ZoneRule(
                loitering_enabled=cfg.loitering_enabled,
                intrusion_enabled=cfg.intrusion_enabled,
                loiter_threshold_s=cfg.loiter_seconds_threshold,
                cooldown_s=cfg.event_cooldown_s,
            ),
        }
    }


def zone_rule_from_rules(rules_for_zone: dict[str, dict[str, Any]], cfg: VisionConfig) -> ZoneRule:
    loiter_rule = rules_for_zone.get("loitering")
    intrusion_rule = rules_for_zone.get("intrusion")
    cooldown_rule = loiter_rule or intrusion_rule
    return ZoneRule(
        loitering_enabled=bool(loiter_rule and loiter_rule.get("enabled", False)),
        intrusion_enabled=bool(intrusion_rule and intrusion_rule.get("enabled", False)),
        loiter_threshold_s=(
            loiter_rule["threshold_seconds"] if loiter_rule else cfg.loiter_seconds_threshold
        ),
        cooldown_s=(
            cooldown_rule["cooldown_seconds"] if cooldown_rule else cfg.event_cooldown_s
        ),
    )


def fetch_remote_zones(
    base_url: str, camera_id: str, timeout_s: float, cfg: VisionConfig
) -> dict[str, dict[str, Any]] | None:
    """Fetch this camera's enabled zones + rules from the backend.

    Returns None on any fetch error or when the camera has no zones, so the
    caller can keep using the previously known zone set / CLI fallback.
    """
    try:
        zones_resp = requests.get(f"{base_url}/zones", timeout=timeout_s)
        zones_resp.raise_for_status()
        rules_resp = requests.get(f"{base_url}/rules", timeout=timeout_s)
        rules_resp.raise_for_status()
    except requests.RequestException:
        return None

    rules_by_zone: dict[str, dict[str, dict[str, Any]]] = {}
    for rule in rules_resp.json().get("rules", []):
        rules_by_zone.setdefault(rule["zone_id"], {})[rule["event_type"]] = rule

    zones = {
        zone["id"]: {
            "polygon_spec": zone["polygon"],
            "rule": zone_rule_from_rules(rules_by_zone.get(zone["id"], {}), cfg),
        }
        for zone in zones_resp.json().get("zones", [])
        if zone.get("camera_id") == camera_id and zone.get("enabled", True)
    }
    return zones or None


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
    # First-call latency (lazy tracker imports, JIT, codec init) can run into
    # seconds. Without this warm-up that latency lands in frame 1's `dt`,
    # which can push dwell_time_s past the loiter threshold before the track
    # satisfies min_track_age_frames — silently dropping the alert and tripping
    # the one-shot loitering/cooldown guards so it never fires for that dwell.
    model.track(
        np.zeros((480, 640, 3), dtype=np.uint8),
        persist=True,
        verbose=False,
        tracker=cfg.tracker_config,
        conf=cfg.tracker_confidence,
        iou=cfg.tracker_iou,
    )
    cap = cv2.VideoCapture(0 if cfg.source == "0" else cfg.source)

    api_url = backend_base_url(cfg.backend_alert_url)
    zones = fetch_remote_zones(api_url, cfg.camera_id, cfg.backend_timeout_s, cfg) or default_zones(cfg)
    engine = BehaviorEngine(
        loiter_threshold_s=cfg.loiter_seconds_threshold,
        event_cooldown_s=cfg.event_cooldown_s,
        entry_debounce_frames=cfg.entry_debounce_frames,
        exit_debounce_frames=cfg.exit_debounce_frames,
        zone_rules={zone_id: zone["rule"] for zone_id, zone in zones.items()},
    )
    face_recognizer = FaceRecognizer(api_url)
    face_recognizer.load()
    face_recognizer.sync(0.0)  # force immediate first sync

    last_zone_sync_ts = time.time()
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
                if args.loop:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    dropped_frames = 0
                    continue
                break
            time.sleep(cfg.frame_retry_sleep_s)
            continue
        dropped_frames = 0

        now_ts = time.time()
        dt = max(now_ts - prev_ts, cfg.frame_time_fallback)
        prev_ts = now_ts
        metrics.frames_total += 1

        face_recognizer.sync(now_ts)

        if now_ts - last_zone_sync_ts >= ZONE_SYNC_INTERVAL_S:
            remote_zones = fetch_remote_zones(api_url, cfg.camera_id, cfg.backend_timeout_s, cfg)
            if remote_zones is not None:
                zones = remote_zones
                engine.zone_rules = {zone_id: zone["rule"] for zone_id, zone in zones.items()}
            last_zone_sync_ts = now_ts

        frame_height, frame_width = frame.shape[:2]
        zone_polygons = {
            zone_id: parse_polygon(spec=zone["polygon_spec"], width=frame_width, height=frame_height)
            for zone_id, zone in zones.items()
        }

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
        # Collect per-track draw info for the annotation pass below
        draw_tracks: list[dict[str, Any]] = []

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
                center = (center_x, center_y)

                in_any_zone = any(
                    point_in_polygon(center, poly) for poly in zone_polygons.values()
                )
                draw_tracks.append({
                    "track_id": track_id,
                    "box": box,
                    "in_zone": in_any_zone,
                    "trusted": state.age_frames >= cfg.min_track_age_frames,
                    "dwell": round(
                        max(
                            (s.dwell_time_s for s in engine.track_states.get(track_id, {}).values()),
                            default=0.0,
                        ),
                        1,
                    ),
                })

                events: list[dict[str, Any]] = []
                # Gate the engine update itself (not just the alert dispatch) on
                # track age. `update_track` mutates one-shot state (`loitering_emitted`,
                # `_last_emitted` cooldown) as a side effect of emitting an event, so
                # gating only the dispatch let a track that enters a zone on its very
                # first frame "use up" its intrusion/loitering emission while still
                # too young to be trusted -- permanently suppressing the real alert
                # once the track aged past `min_track_age_frames`.
                if state.age_frames >= cfg.min_track_age_frames:
                    for zone_id, polygon in zone_polygons.items():
                        in_zone = point_in_polygon(center, polygon)
                        events.extend(
                            engine.update_track(
                                track_id=track_id,
                                zone_id=zone_id,
                                in_zone=in_zone,
                                dt=dt,
                                now_ts=now_ts,
                            )
                        )
                    for event in events:
                        authorized, person_name = face_recognizer.is_authorized_for_zone(
                            frame, box, event["zone_id"], track_id
                        )
                        if authorized:
                            log_event(logger, {
                                "type": "authorized_access_suppressed",
                                "track_id": track_id,
                                "zone_id": event["zone_id"],
                                "event_type": event["event_type"],
                                "person_name": person_name,
                                "timestamp": now_ts,
                            })
                            post_alert(
                                cfg.backend_alert_url,
                                {
                                    "timestamp": now_ts,
                                    "camera_id": cfg.camera_id,
                                    "track_id": event["track_id"],
                                    "zone_id": event["zone_id"],
                                    "event_type": "authorized_access",
                                    "confidence": None,
                                    "snapshot_path": None,
                                    "person_name": person_name,
                                },
                                timeout_s=cfg.backend_timeout_s,
                            )
                            continue

                        # Save snapshot
                        snap_filename = f"{cfg.camera_id}_{int(now_ts)}_{event['event_type']}.jpg"
                        snap_path = SNAPSHOTS_DIR / snap_filename
                        cv2.imwrite(str(snap_path), frame)
                        snap_url = f"/snapshots/{snap_filename}"

                        payload = {
                            "timestamp": now_ts,
                            "camera_id": cfg.camera_id,
                            "track_id": event["track_id"],
                            "zone_id": event["zone_id"],
                            "event_type": event["event_type"],
                            "confidence": None,
                            "snapshot_path": snap_url,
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
                face_recognizer.clear_track(track_id)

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

        # ── Annotation pass ──────────────────────────────────────────────────
        annotated = frame.copy()

        # Zone fills + borders
        overlay = annotated.copy()
        for zone_id, polygon in zone_polygons.items():
            pts = np.array(polygon, dtype=np.int32)
            zone_occupied = any(
                point_in_polygon(
                    (int((t["box"][0] + t["box"][2]) / 2),
                     int((t["box"][1] + t["box"][3]) / 2)),
                    polygon,
                )
                for t in draw_tracks
            )
            fill_color = (0, 60, 200) if zone_occupied else (200, 200, 0)
            cv2.fillPoly(overlay, [pts], fill_color)
        cv2.addWeighted(overlay, 0.25, annotated, 0.75, 0, annotated)

        for zone_id, polygon in zone_polygons.items():
            pts = np.array(polygon, dtype=np.int32)
            zone_occupied = any(
                point_in_polygon(
                    (int((t["box"][0] + t["box"][2]) / 2),
                     int((t["box"][1] + t["box"][3]) / 2)),
                    polygon,
                )
                for t in draw_tracks
            )
            border_color = (0, 80, 255) if zone_occupied else (0, 230, 230)
            cv2.polylines(annotated, [pts], isClosed=True, color=border_color, thickness=2)
            # Zone label in top-left corner of bounding rect
            x, y, w, h = cv2.boundingRect(pts)
            label = f"ZONE:{zone_id}"
            cv2.rectangle(annotated, (x, y - 18), (x + len(label) * 8 + 4, y), border_color, -1)
            cv2.putText(annotated, label, (x + 2, y - 4),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)

        # Bounding boxes + labels
        for t in draw_tracks:
            x1, y1, x2, y2 = t["box"]
            if not t["trusted"]:
                color = (120, 120, 120)   # grey — not yet trusted
            elif t["in_zone"]:
                color = (0, 60, 255)      # red — inside zone
            else:
                color = (0, 210, 0)       # green — tracked, outside zone
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
            dwell_str = f" {t['dwell']}s" if t["in_zone"] and t["dwell"] > 0 else ""
            label = f"#{t['track_id']}{dwell_str}"
            lw = len(label) * 9
            cv2.rectangle(annotated, (x1, y1 - 20), (x1 + lw, y1), color, -1)
            cv2.putText(annotated, label, (x1 + 2, y1 - 5),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)

        # Write annotated frame to shared stream file for the dashboard
        stream_path = STREAMS_DIR / f"{cfg.camera_id}_latest.jpg"
        cv2.imwrite(str(stream_path), annotated, [cv2.IMWRITE_JPEG_QUALITY, 80])

        if not args.headless:
            cv2.imshow("vision-pipeline", annotated)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    cap.release()
    if not args.headless:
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

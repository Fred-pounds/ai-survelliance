import os
from dataclasses import dataclass


@dataclass
class VisionConfig:
    source: str = "0"  # webcam index or file/rtsp path
    model_name: str = "yolov8n.pt"
    person_class_id: int = 0
    loiter_seconds_threshold: float = 30.0
    frame_time_fallback: float = 1.0 / 30.0
    backend_alert_url: str = "http://127.0.0.1:8000/alerts"
    backend_timeout_s: float = 1.0
    camera_id: str = "cam-01"
    loiter_zone_id: str = "zone-a"
    loiter_zone_polygon: str = "0.25,0.25;0.75,0.25;0.75,0.75;0.25,0.75"
    tracker_config: str = "bytetrack.yaml"
    tracker_confidence: float = 0.25
    tracker_iou: float = 0.45
    loitering_enabled: bool = True
    intrusion_enabled: bool = True
    event_cooldown_s: float = 10.0
    entry_debounce_frames: int = 1
    exit_debounce_frames: int = 1
    min_track_age_frames: int = 8
    max_missed_frames: int = 10
    max_consecutive_dropped_frames: int = 30
    frame_retry_sleep_s: float = 0.03
    enable_run_capture: bool = True
    run_base_dir: str = ""
    run_label: str = ""
    log_interval_s: float = 2.0

    @classmethod
    def from_env(cls) -> "VisionConfig":
        return cls(
            source=os.getenv("VISION_SOURCE", cls.source),
            model_name=os.getenv("VISION_MODEL_NAME", cls.model_name),
            person_class_id=int(
                os.getenv("VISION_PERSON_CLASS_ID", str(cls.person_class_id))
            ),
            loiter_seconds_threshold=float(
                os.getenv(
                    "VISION_LOITER_SECONDS_THRESHOLD",
                    str(cls.loiter_seconds_threshold),
                )
            ),
            frame_time_fallback=float(
                os.getenv("VISION_FRAME_TIME_FALLBACK", str(cls.frame_time_fallback))
            ),
            backend_alert_url=os.getenv(
                "VISION_BACKEND_ALERT_URL", cls.backend_alert_url
            ),
            backend_timeout_s=float(
                os.getenv("VISION_BACKEND_TIMEOUT_S", str(cls.backend_timeout_s))
            ),
            camera_id=os.getenv("VISION_CAMERA_ID", cls.camera_id),
            loiter_zone_id=os.getenv("VISION_LOITER_ZONE_ID", cls.loiter_zone_id),
            loiter_zone_polygon=os.getenv(
                "VISION_LOITER_ZONE_POLYGON", cls.loiter_zone_polygon
            ),
            tracker_config=os.getenv("VISION_TRACKER_CONFIG", cls.tracker_config),
            tracker_confidence=float(
                os.getenv("VISION_TRACKER_CONFIDENCE", str(cls.tracker_confidence))
            ),
            tracker_iou=float(os.getenv("VISION_TRACKER_IOU", str(cls.tracker_iou))),
            loitering_enabled=os.getenv(
                "VISION_LOITERING_ENABLED", str(cls.loitering_enabled)
            ).lower()
            in {"1", "true", "yes", "on"},
            intrusion_enabled=os.getenv(
                "VISION_INTRUSION_ENABLED", str(cls.intrusion_enabled)
            ).lower()
            in {"1", "true", "yes", "on"},
            event_cooldown_s=float(
                os.getenv("VISION_EVENT_COOLDOWN_S", str(cls.event_cooldown_s))
            ),
            entry_debounce_frames=int(
                os.getenv(
                    "VISION_ENTRY_DEBOUNCE_FRAMES",
                    str(cls.entry_debounce_frames),
                )
            ),
            exit_debounce_frames=int(
                os.getenv(
                    "VISION_EXIT_DEBOUNCE_FRAMES",
                    str(cls.exit_debounce_frames),
                )
            ),
            min_track_age_frames=int(
                os.getenv("VISION_MIN_TRACK_AGE_FRAMES", str(cls.min_track_age_frames))
            ),
            max_missed_frames=int(
                os.getenv("VISION_MAX_MISSED_FRAMES", str(cls.max_missed_frames))
            ),
            max_consecutive_dropped_frames=int(
                os.getenv(
                    "VISION_MAX_CONSECUTIVE_DROPPED_FRAMES",
                    str(cls.max_consecutive_dropped_frames),
                )
            ),
            frame_retry_sleep_s=float(
                os.getenv("VISION_FRAME_RETRY_SLEEP_S", str(cls.frame_retry_sleep_s))
            ),
            enable_run_capture=os.getenv(
                "VISION_ENABLE_RUN_CAPTURE", str(cls.enable_run_capture)
            ).lower()
            in {"1", "true", "yes", "on"},
            run_base_dir=os.getenv("VISION_RUN_BASE_DIR", cls.run_base_dir),
            run_label=os.getenv("VISION_RUN_LABEL", cls.run_label),
            log_interval_s=float(
                os.getenv("VISION_LOG_INTERVAL_S", str(cls.log_interval_s))
            ),
        )

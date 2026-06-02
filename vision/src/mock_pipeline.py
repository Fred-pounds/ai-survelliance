import random
import time
from typing import Any

import requests

from config import VisionConfig


def post_alert(url: str, payload: dict[str, Any]) -> bool:
    try:
        response = requests.post(url, json=payload, timeout=2.0)
        response.raise_for_status()
        return True
    except requests.RequestException:
        return False


def main() -> None:
    cfg = VisionConfig.from_env()
    print(f"Mock pipeline posting to: {cfg.backend_alert_url}")
    print("Press Ctrl+C to stop.")

    track_ids = [101, 102, 103]
    zone_ids = ["zone-a", "zone-b"]

    try:
        while True:
            now_ts = time.time()
            payload = {
                "timestamp": now_ts,
                "camera_id": "cam-dev-01",
                "track_id": random.choice(track_ids),
                "zone_id": random.choice(zone_ids),
                "event_type": random.choice(["loitering", "intrusion"]),
                "confidence": round(random.uniform(0.65, 0.98), 2),
                "snapshot_path": None,
            }
            ok = post_alert(cfg.backend_alert_url, payload)
            status = "sent" if ok else "failed"
            print(f"[{time.strftime('%H:%M:%S')}] {status}: {payload}")
            time.sleep(2.0)
    except KeyboardInterrupt:
        print("\nMock pipeline stopped.")


if __name__ == "__main__":
    main()

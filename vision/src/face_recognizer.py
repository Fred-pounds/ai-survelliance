from __future__ import annotations

import logging
import time
from typing import Any

import numpy as np
import requests

logger = logging.getLogger(__name__)

FACE_SYNC_INTERVAL_S = 30.0    # Sync authorized persons every 30s (was 60)
SIMILARITY_THRESHOLD = 0.35    # Cosine similarity threshold (was 0.45 — too strict)
FALSE_CACHE_TTL_S = 5.0        # Re-try face check after 5s if previously undecided


def _cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return float(np.dot(a, b) / (norm_a * norm_b))


class FaceRecognizer:
    def __init__(self, backend_base: str, threshold: float = SIMILARITY_THRESHOLD) -> None:
        self._backend_base = backend_base.rstrip("/")
        self._threshold = threshold
        # zone_id -> list of (person_id, name, normed_embedding)
        self._authorized: dict[str, list[tuple[int, str, np.ndarray]]] = {}
        # track_id -> (authorized, person_name, cached_at)
        # True results cached indefinitely; False results expire after FALSE_CACHE_TTL_S
        self._cache: dict[int, tuple[bool, str | None, float]] = {}
        self._app: Any = None
        self._last_sync: float = 0.0
        self._enabled: bool = False

    def load(self) -> None:
        try:
            from insightface.app import FaceAnalysis
            self._app = FaceAnalysis(name="buffalo_sc", providers=["CPUExecutionProvider"])
            self._app.prepare(ctx_id=-1, det_size=(640, 640))
            self._enabled = True
            logger.info("[face] insightface loaded (buffalo_sc, CPU, det_size=640)")
        except Exception as exc:
            logger.warning("[face] insightface unavailable — recognition disabled: %s", exc)
            self._enabled = False

    def sync(self, now_ts: float) -> None:
        if now_ts - self._last_sync < FACE_SYNC_INTERVAL_S:
            return
        self._last_sync = now_ts
        try:
            resp = requests.get(f"{self._backend_base}/persons", timeout=5.0)
            if not resp.ok:
                return
            data = resp.json()
            new_authorized: dict[str, list[tuple[int, str, np.ndarray]]] = {}
            for person in data.get("persons", []):
                raw_emb = person.get("embedding")
                if not raw_emb:
                    continue
                emb = np.array(raw_emb, dtype=np.float32)
                for zone_id in person.get("authorized_zones", []):
                    new_authorized.setdefault(zone_id, []).append(
                        (person["id"], person["name"], emb)
                    )
            self._authorized = new_authorized
            total = sum(len(v) for v in new_authorized.values())
            logger.info("[face] synced %d zones, %d authorized entries", len(new_authorized), total)
        except Exception as exc:
            logger.debug("[face] sync failed: %s", exc)

    def clear_track(self, track_id: int) -> None:
        self._cache.pop(track_id, None)

    def is_authorized_for_zone(
        self, frame: np.ndarray, bbox: list[int], zone_id: str, track_id: int
    ) -> tuple[bool, str | None]:
        """Returns (authorized, person_name). person_name is set when authorized."""
        if not self._enabled:
            return False, None
        authorized = self._authorized.get(zone_id)
        if not authorized:
            return False, None

        now = time.monotonic()
        cached = self._cache.get(track_id)
        if cached is not None:
            auth, name, cached_at = cached
            if auth:
                return True, name           # Confirmed authorized — always trust
            if now - cached_at < FALSE_CACHE_TTL_S:
                return False, None          # Recently checked, not recognized yet

        result, name = self._recognize(frame, bbox, authorized)
        if result is True:
            self._cache[track_id] = (True, name, now)
            logger.info("[face] AUTHORIZED: %s in zone %s (track %d)", name, zone_id, track_id)
            return True, name
        if result is False:
            self._cache[track_id] = (False, None, now)
        # result is None → face not visible this frame, will retry next frame
        return False, None

    def _recognize(
        self,
        frame: np.ndarray,
        bbox: list[int],
        authorized: list[tuple[int, str, np.ndarray]],
    ) -> tuple[bool | None, str | None]:
        """Returns (decision, name). decision is None if no face found this frame."""
        if self._app is None:
            return False, None
        x1, y1, x2, y2 = bbox
        h, w = frame.shape[:2]

        # Crop the HEAD area (top 45% of body bbox) — face occupies much more of
        # this crop than the full-body box, improving detection at distance.
        body_h = y2 - y1
        head_y2 = y1 + max(30, int(body_h * 0.45))
        margin = 20
        crop = frame[max(0, y1 - margin):min(h, head_y2 + margin),
                     max(0, x1 - margin):min(w, x2 + margin)]
        if crop.size == 0:
            return None, None
        try:
            faces = self._app.get(crop)
            if not faces:
                logger.debug("[face] no face detected in head crop (track bbox %s)", bbox)
                return None, None  # face not visible this frame — don't cache

            emb = faces[0].normed_embedding
            best_sim = 0.0
            best_name = None
            for _, name, enrolled_emb in authorized:
                sim = _cosine_sim(emb, enrolled_emb)
                if sim > best_sim:
                    best_sim = sim
                    best_name = name

            if best_sim >= self._threshold:
                logger.info("[face] recognized %s (sim=%.3f >= %.2f)",
                            best_name, best_sim, self._threshold)
                return True, best_name

            logger.info("[face] face detected but not recognized "
                        "(best sim=%.3f < threshold %.2f)",
                        best_sim, self._threshold)
            return False, None
        except Exception as exc:
            logger.debug("[face] recognition error: %s", exc)
            return None, None

import time
from dataclasses import dataclass, field


@dataclass
class ZoneRule:
    loitering_enabled: bool = True
    intrusion_enabled: bool = True
    loiter_threshold_s: float | None = None
    cooldown_s: float | None = None


@dataclass
class TrackZoneState:
    in_zone_confirmed: bool = False
    dwell_time_s: float = 0.0
    loitering_emitted: bool = False
    pending_in_frames: int = 0
    pending_out_frames: int = 0


@dataclass
class BehaviorEngine:
    loiter_threshold_s: float
    event_cooldown_s: float = 10.0
    entry_debounce_frames: int = 1
    exit_debounce_frames: int = 1
    zone_rules: dict[str, ZoneRule] = field(default_factory=dict)
    track_states: dict[int, dict[str, TrackZoneState]] = field(default_factory=dict)
    _last_emitted: dict[tuple[int, str, str], float] = field(default_factory=dict)

    def clear_track(self, track_id: int) -> None:
        self.track_states.pop(track_id, None)
        stale_keys = [key for key in self._last_emitted if key[0] == track_id]
        for key in stale_keys:
            self._last_emitted.pop(key, None)

    def update_track(
        self,
        track_id: int,
        zone_id: str,
        in_zone: bool,
        dt: float,
        now_ts: float | None = None,
    ) -> list[dict]:
        ts = now_ts if now_ts is not None else time.time()
        rule = self.zone_rules.get(zone_id, ZoneRule())
        if rule.loiter_threshold_s is None:
            rule.loiter_threshold_s = self.loiter_threshold_s
        if rule.cooldown_s is None:
            rule.cooldown_s = self.event_cooldown_s

        zone_states = self.track_states.setdefault(track_id, {})
        state = zone_states.setdefault(zone_id, TrackZoneState())
        events: list[dict] = []

        if in_zone:
            state.pending_in_frames += 1
            state.pending_out_frames = 0
            if not state.in_zone_confirmed and state.pending_in_frames >= self.entry_debounce_frames:
                state.in_zone_confirmed = True
                if rule.intrusion_enabled:
                    intrusion_event = self._emit_if_allowed(
                        track_id=track_id,
                        zone_id=zone_id,
                        event_type="intrusion",
                        now_ts=ts,
                        cooldown_s=rule.cooldown_s,
                    )
                    if intrusion_event is not None:
                        events.append(intrusion_event)

            if state.in_zone_confirmed:
                state.dwell_time_s += dt
                if (
                    rule.loitering_enabled
                    and state.dwell_time_s >= rule.loiter_threshold_s
                    and not state.loitering_emitted
                ):
                    loiter_event = self._emit_if_allowed(
                        track_id=track_id,
                        zone_id=zone_id,
                        event_type="loitering",
                        now_ts=ts,
                        cooldown_s=rule.cooldown_s,
                        dwell_time_s=state.dwell_time_s,
                    )
                    if loiter_event is not None:
                        state.loitering_emitted = True
                        events.append(loiter_event)
        else:
            state.pending_out_frames += 1
            state.pending_in_frames = 0
            if state.in_zone_confirmed and state.pending_out_frames >= self.exit_debounce_frames:
                state.in_zone_confirmed = False
                state.dwell_time_s = 0.0
                state.loitering_emitted = False

        return events

    def _emit_if_allowed(
        self,
        track_id: int,
        zone_id: str,
        event_type: str,
        now_ts: float,
        cooldown_s: float,
        dwell_time_s: float | None = None,
    ) -> dict | None:
        key = (track_id, zone_id, event_type)
        last_ts = self._last_emitted.get(key)
        if last_ts is not None and now_ts - last_ts < cooldown_s:
            return None

        self._last_emitted[key] = now_ts
        event = {
            "track_id": track_id,
            "zone_id": zone_id,
            "event_type": event_type,
        }
        if dwell_time_s is not None:
            event["dwell_time_s"] = round(dwell_time_s, 2)
        return event

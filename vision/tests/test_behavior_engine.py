import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from behavior_engine import BehaviorEngine, ZoneRule


def test_intrusion_emits_after_entry_debounce() -> None:
    engine = BehaviorEngine(
        loiter_threshold_s=10.0,
        event_cooldown_s=5.0,
        entry_debounce_frames=2,
        exit_debounce_frames=1,
        zone_rules={
            "zone-a": ZoneRule(
                loitering_enabled=False,
                intrusion_enabled=True,
            )
        },
    )

    assert engine.update_track(1, "zone-a", in_zone=True, dt=0.2, now_ts=0.0) == []
    events = engine.update_track(1, "zone-a", in_zone=True, dt=0.2, now_ts=0.2)
    assert [event["event_type"] for event in events] == ["intrusion"]


def test_loitering_emits_once_until_exit_and_reentry() -> None:
    engine = BehaviorEngine(
        loiter_threshold_s=3.0,
        event_cooldown_s=0.0,
        entry_debounce_frames=1,
        exit_debounce_frames=1,
        zone_rules={
            "zone-a": ZoneRule(
                loitering_enabled=True,
                intrusion_enabled=False,
                loiter_threshold_s=3.0,
            )
        },
    )

    assert engine.update_track(7, "zone-a", in_zone=True, dt=1.0, now_ts=0.0) == []
    assert engine.update_track(7, "zone-a", in_zone=True, dt=1.0, now_ts=1.0) == []
    events = engine.update_track(7, "zone-a", in_zone=True, dt=1.0, now_ts=2.0)
    assert [event["event_type"] for event in events] == ["loitering"]
    assert engine.update_track(7, "zone-a", in_zone=True, dt=1.0, now_ts=3.0) == []

    assert engine.update_track(7, "zone-a", in_zone=False, dt=0.1, now_ts=4.0) == []
    assert engine.update_track(7, "zone-a", in_zone=True, dt=1.0, now_ts=5.0) == []
    assert engine.update_track(7, "zone-a", in_zone=True, dt=1.0, now_ts=6.0) == []
    events = engine.update_track(7, "zone-a", in_zone=True, dt=1.0, now_ts=7.0)
    assert [event["event_type"] for event in events] == ["loitering"]


def test_intrusion_cooldown_blocks_immediate_reentry() -> None:
    engine = BehaviorEngine(
        loiter_threshold_s=10.0,
        event_cooldown_s=10.0,
        entry_debounce_frames=1,
        exit_debounce_frames=1,
        zone_rules={
            "zone-a": ZoneRule(
                loitering_enabled=False,
                intrusion_enabled=True,
            )
        },
    )

    first = engine.update_track(11, "zone-a", in_zone=True, dt=0.1, now_ts=0.0)
    assert [event["event_type"] for event in first] == ["intrusion"]
    assert engine.update_track(11, "zone-a", in_zone=False, dt=0.1, now_ts=1.0) == []

    blocked = engine.update_track(11, "zone-a", in_zone=True, dt=0.1, now_ts=2.0)
    assert blocked == []

    assert engine.update_track(11, "zone-a", in_zone=False, dt=0.1, now_ts=11.0) == []
    allowed = engine.update_track(11, "zone-a", in_zone=True, dt=0.1, now_ts=12.0)
    assert [event["event_type"] for event in allowed] == ["intrusion"]


def test_per_zone_loiter_thresholds_are_independent() -> None:
    engine = BehaviorEngine(
        loiter_threshold_s=9.0,
        event_cooldown_s=0.0,
        entry_debounce_frames=1,
        exit_debounce_frames=1,
        zone_rules={
            "zone-a": ZoneRule(
                loitering_enabled=True,
                intrusion_enabled=False,
                loiter_threshold_s=2.0,
            ),
            "zone-b": ZoneRule(
                loitering_enabled=True,
                intrusion_enabled=False,
                loiter_threshold_s=4.0,
            ),
        },
    )

    assert engine.update_track(3, "zone-a", in_zone=True, dt=1.0, now_ts=0.0) == []
    zone_a_events = engine.update_track(3, "zone-a", in_zone=True, dt=1.0, now_ts=1.0)
    assert [event["event_type"] for event in zone_a_events] == ["loitering"]

    assert engine.update_track(3, "zone-b", in_zone=True, dt=1.0, now_ts=2.0) == []
    assert engine.update_track(3, "zone-b", in_zone=True, dt=1.0, now_ts=3.0) == []
    assert engine.update_track(3, "zone-b", in_zone=True, dt=1.0, now_ts=4.0) == []
    zone_b_events = engine.update_track(3, "zone-b", in_zone=True, dt=1.0, now_ts=5.0)
    assert [event["event_type"] for event in zone_b_events] == ["loitering"]

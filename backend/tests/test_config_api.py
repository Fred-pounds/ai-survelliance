import os

os.environ["BACKEND_SKIP_DB_STARTUP"] = "1"

from fastapi.testclient import TestClient

from app.main import app
from app.schemas import CameraOut, RuleIn, RuleOut, ZoneIn, ZoneOut

_cameras: list[CameraOut] = [CameraOut(camera_id="cam-01")]
_zones: dict[str, ZoneOut] = {}
_rules: dict[tuple[str, str], RuleOut] = {}


def _reset() -> None:
    _zones.clear()
    _rules.clear()


def _fake_list_cameras() -> list[CameraOut]:
    return list(_cameras)


def _fake_list_zones() -> list[ZoneOut]:
    return list(_zones.values())


def _fake_upsert_zone(zone_id: str, payload: ZoneIn) -> ZoneOut:
    zone = ZoneOut(
        id=zone_id,
        camera_id=payload.camera_id,
        polygon=payload.polygon,
        enabled=payload.enabled,
        updated_at="2026-03-24T12:00:00+00:00",
    )
    _zones[zone_id] = zone
    return zone


def _fake_list_rules() -> list[RuleOut]:
    return list(_rules.values())


def _fake_upsert_rule(zone_id: str, event_type: str, payload: RuleIn) -> RuleOut | None:
    if zone_id not in _zones:
        return None
    key = (zone_id, event_type)
    rule = RuleOut(
        zone_id=zone_id,
        event_type=event_type,
        threshold_seconds=payload.threshold_seconds,
        cooldown_seconds=payload.cooldown_seconds,
        active_schedule=payload.active_schedule,
        enabled=payload.enabled,
        updated_at="2026-03-24T12:01:00+00:00",
    )
    _rules[key] = rule
    return rule


def test_config_endpoints(monkeypatch) -> None:
    monkeypatch.setattr("app.main.db.list_cameras", _fake_list_cameras)
    monkeypatch.setattr("app.main.db.list_zones", _fake_list_zones)
    monkeypatch.setattr("app.main.db.upsert_zone", _fake_upsert_zone)
    monkeypatch.setattr("app.main.db.list_rules", _fake_list_rules)
    monkeypatch.setattr("app.main.db.upsert_rule", _fake_upsert_rule)
    _reset()

    client = TestClient(app)

    cameras_response = client.get("/cameras")
    assert cameras_response.status_code == 200
    assert cameras_response.json()["cameras"][0]["camera_id"] == "cam-01"

    zone_response = client.put(
        "/zones/zone-a",
        json={"camera_id": "cam-01", "polygon": "0,0;1,1;1,0", "enabled": True},
    )
    assert zone_response.status_code == 200

    list_zones_response = client.get("/zones")
    assert list_zones_response.status_code == 200
    assert len(list_zones_response.json()["zones"]) == 1

    rule_response = client.put(
        "/rules/zone-a/intrusion",
        json={
            "threshold_seconds": 12,
            "cooldown_seconds": 30,
            "active_schedule": None,
            "enabled": True,
        },
    )
    assert rule_response.status_code == 200

    list_rules_response = client.get("/rules")
    assert list_rules_response.status_code == 200
    assert len(list_rules_response.json()["rules"]) == 1


def test_rule_requires_existing_zone(monkeypatch) -> None:
    monkeypatch.setattr("app.main.db.upsert_rule", _fake_upsert_rule)
    _reset()

    client = TestClient(app)
    response = client.put(
        "/rules/zone-missing/intrusion",
        json={"threshold_seconds": 10, "cooldown_seconds": 20, "enabled": True},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_404"

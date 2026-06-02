import os

os.environ["BACKEND_SKIP_DB_STARTUP"] = "1"

from fastapi.testclient import TestClient

from app.main import app
from app.schemas import AlertIn, AlertOut


_store: list[AlertOut] = []


def _fake_list_alerts() -> list[AlertOut]:
    return list(_store)


def _fake_create_alert(alert: AlertIn) -> AlertOut:
    created = AlertOut(id=len(_store) + 1, **alert.model_dump())
    _store.append(created)
    return created


def _fake_clear_alerts() -> int:
    count = len(_store)
    _store.clear()
    return count


def _fake_health_metrics() -> dict[str, int | float | None]:
    return {
        "alerts_total": 12,
        "latest_alert_timestamp": 1710015000.0,
        "incidents_total": 4,
        "incidents_open": 2,
        "actions_total": 9,
        "zones_enabled": 3,
        "rules_enabled": 5,
    }


def test_create_list_and_clear_alerts(monkeypatch) -> None:
    monkeypatch.setattr("app.main.db.list_alerts", _fake_list_alerts)
    monkeypatch.setattr("app.main.db.create_alert", _fake_create_alert)
    monkeypatch.setattr("app.main.db.clear_alerts", _fake_clear_alerts)
    _store.clear()

    client = TestClient(app)

    payload = {
        "timestamp": 1710000000.0,
        "camera_id": "cam-01",
        "track_id": 77,
        "zone_id": "zone-a",
        "event_type": "loitering",
        "confidence": 0.91,
        "snapshot_path": None,
    }

    create_response = client.post("/alerts", json=payload)
    assert create_response.status_code == 200
    assert create_response.json()["event_type"] == "loitering"
    assert create_response.json()["id"] == 1

    list_response = client.get("/alerts")
    assert list_response.status_code == 200
    items = list_response.json()["alerts"]
    assert len(items) == 1
    assert items[0]["track_id"] == 77

    clear_response = client.delete("/alerts")
    assert clear_response.status_code == 200
    assert clear_response.json() == {"cleared": 1}


def test_health_metrics(monkeypatch) -> None:
    monkeypatch.setattr("app.main.db.get_health_metrics", _fake_health_metrics)

    client = TestClient(app)
    response = client.get("/health/metrics")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["db_connected"] is True
    assert body["alerts_total"] == 12
    assert body["incidents_open"] == 2


def test_rejects_invalid_event_type(monkeypatch) -> None:
    monkeypatch.setattr("app.main.db.create_alert", _fake_create_alert)

    client = TestClient(app)
    payload = {
        "timestamp": 1710000000.0,
        "camera_id": "cam-01",
        "track_id": 1,
        "zone_id": "zone-a",
        "event_type": "unknown",
        "confidence": 0.9,
        "snapshot_path": None,
    }

    response = client.post("/alerts", json=payload)
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"


def test_rejects_confidence_out_of_bounds(monkeypatch) -> None:
    monkeypatch.setattr("app.main.db.create_alert", _fake_create_alert)

    client = TestClient(app)
    payload = {
        "timestamp": 1710000000.0,
        "camera_id": "cam-01",
        "track_id": 1,
        "zone_id": "zone-a",
        "event_type": "intrusion",
        "confidence": 1.5,
        "snapshot_path": None,
    }

    response = client.post("/alerts", json=payload)
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"

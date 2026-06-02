import os

os.environ["BACKEND_SKIP_DB_STARTUP"] = "1"

from fastapi.testclient import TestClient

from app.main import app
from app.schemas import (
    AlertOut,
    IncidentActionIn,
    IncidentActionOut,
    IncidentCreateIn,
    IncidentOut,
    IncidentSummaryOut,
    IncidentUpdateIn,
)

_incidents: list[IncidentOut] = []
_actions: list[IncidentActionOut] = []
_alert_links: dict[int, list[AlertOut]] = {}


def _reset() -> None:
    _incidents.clear()
    _actions.clear()
    _alert_links.clear()


def _fake_list_incidents() -> list[IncidentOut]:
    return list(_incidents)


def _fake_create_incident(payload: IncidentCreateIn) -> IncidentOut:
    incident_id = len(_incidents) + 1
    item = IncidentOut(
        id=incident_id,
        status=payload.status,
        priority=payload.priority,
        assignee=payload.assignee,
        opened_at="2026-03-24T11:00:00+00:00",
        updated_at="2026-03-24T11:00:00+00:00",
        resolved_at=None,
        linked_event_count=0,
    )
    _incidents.append(item)
    return item


def _fake_update_incident(incident_id: int, payload: IncidentUpdateIn) -> IncidentOut | None:
    for idx, existing in enumerate(_incidents):
        if existing.id != incident_id:
            continue
        updated = existing.model_copy(
            update={
                "status": payload.status or existing.status,
                "priority": payload.priority or existing.priority,
                "assignee": payload.assignee if payload.assignee is not None else existing.assignee,
                "updated_at": "2026-03-24T11:05:00+00:00",
            }
        )
        _incidents[idx] = updated
        return updated
    return None


def _fake_get_incident_by_id(incident_id: int) -> IncidentOut | None:
    return next((item for item in _incidents if item.id == incident_id), None)


def _fake_create_incident_action(
    incident_id: int, payload: IncidentActionIn
) -> IncidentActionOut | None:
    exists = any(i.id == incident_id for i in _incidents)
    if not exists:
        return None
    action_id = len(_actions) + 1
    row = IncidentActionOut(
        id=action_id,
        incident_id=incident_id,
        action=payload.action,
        actor=payload.actor,
        note=payload.note,
        created_at="2026-03-24T11:06:00+00:00",
    )
    _actions.append(row)
    return row


def _fake_list_incident_actions(incident_id: int) -> list[IncidentActionOut] | None:
    exists = any(i.id == incident_id for i in _incidents)
    if not exists:
        return None
    return [a for a in _actions if a.incident_id == incident_id]


def _fake_link_alert_to_incident(incident_id: int, alert_id: int) -> IncidentOut | None:
    for idx, incident in enumerate(_incidents):
        if incident.id != incident_id:
            continue
        links = _alert_links.setdefault(incident_id, [])
        if not any(a.id == alert_id for a in links):
            links.append(
                AlertOut(
                    id=alert_id,
                    timestamp=1710000000.0 + alert_id,
                    camera_id=f"cam-{alert_id}",
                    track_id=alert_id,
                    zone_id="zone-a",
                    event_type="intrusion",
                    confidence=0.8,
                    snapshot_path=None,
                )
            )
        updated = incident.model_copy(
            update={
                "linked_event_count": len(links),
                "updated_at": "2026-03-24T11:07:00+00:00",
            }
        )
        _incidents[idx] = updated
        return updated
    return None


def _fake_list_incident_alerts(incident_id: int) -> list[AlertOut] | None:
    exists = any(i.id == incident_id for i in _incidents)
    if not exists:
        return None
    return list(_alert_links.get(incident_id, []))


def _fake_list_events(
    camera_id: str | None = None,
    zone_id: str | None = None,
    event_type: str | None = None,
    incident_id: int | None = None,
    from_ts: float | None = None,
    to_ts: float | None = None,
    limit: int = 200,
    offset: int = 0,
    sort_by: str = "timestamp",
    sort_dir: str = "desc",
) -> list[AlertOut]:
    del from_ts, to_ts
    events = [alert for links in _alert_links.values() for alert in links]
    if camera_id:
        events = [e for e in events if e.camera_id == camera_id]
    if zone_id:
        events = [e for e in events if e.zone_id == zone_id]
    if event_type:
        events = [e for e in events if e.event_type == event_type]
    if incident_id is not None:
        events = list(_alert_links.get(incident_id, []))
    if sort_by == "id":
        events = sorted(events, key=lambda event: event.id, reverse=(sort_dir != "asc"))
    else:
        events = sorted(events, key=lambda event: event.timestamp, reverse=(sort_dir != "asc"))
    return events[offset : offset + limit]


def _fake_count_events(
    camera_id: str | None = None,
    zone_id: str | None = None,
    event_type: str | None = None,
    incident_id: int | None = None,
    from_ts: float | None = None,
    to_ts: float | None = None,
) -> int:
    del from_ts, to_ts
    events = [alert for links in _alert_links.values() for alert in links]
    if camera_id:
        events = [e for e in events if e.camera_id == camera_id]
    if zone_id:
        events = [e for e in events if e.zone_id == zone_id]
    if event_type:
        events = [e for e in events if e.event_type == event_type]
    if incident_id is not None:
        events = list(_alert_links.get(incident_id, []))
    return len(events)


def _fake_get_incident_summary(incident_id: int) -> IncidentSummaryOut | None:
    incident = next((i for i in _incidents if i.id == incident_id), None)
    if incident is None:
        return None
    return IncidentSummaryOut(
        incident=incident,
        alerts=list(_alert_links.get(incident_id, [])),
        actions=[a for a in _actions if a.incident_id == incident_id],
    )


def _fake_get_event_by_id(event_id: int) -> AlertOut | None:
    for links in _alert_links.values():
        for event in links:
            if event.id == event_id:
                return event
    return None


def _fake_list_audit_logs(
    actor: str | None = None,
    action: str | None = None,
    incident_id: int | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[IncidentActionOut], int]:
    logs = list(_actions)
    if actor:
        logs = [log for log in logs if log.actor == actor]
    if action:
        logs = [log for log in logs if log.action == action]
    if incident_id is not None:
        logs = [log for log in logs if log.incident_id == incident_id]
    total = len(logs)
    return logs[offset : offset + limit], total


def test_incident_create_list_update_and_action(monkeypatch) -> None:
    monkeypatch.setattr("app.main.db.list_incidents", _fake_list_incidents)
    monkeypatch.setattr("app.main.db.create_incident", _fake_create_incident)
    monkeypatch.setattr("app.main.db.get_incident_by_id", _fake_get_incident_by_id)
    monkeypatch.setattr("app.main.db.update_incident", _fake_update_incident)
    monkeypatch.setattr("app.main.db.create_incident_action", _fake_create_incident_action)
    monkeypatch.setattr("app.main.db.list_incident_actions", _fake_list_incident_actions)
    monkeypatch.setattr("app.main.db.link_alert_to_incident", _fake_link_alert_to_incident)
    monkeypatch.setattr("app.main.db.list_incident_alerts", _fake_list_incident_alerts)
    monkeypatch.setattr("app.main.db.list_events", _fake_list_events)
    monkeypatch.setattr("app.main.db.count_events", _fake_count_events)
    monkeypatch.setattr("app.main.db.get_incident_summary", _fake_get_incident_summary)
    monkeypatch.setattr("app.main.db.get_event_by_id", _fake_get_event_by_id)
    monkeypatch.setattr("app.main.db.list_audit_logs", _fake_list_audit_logs)
    _reset()

    client = TestClient(app)

    create_response = client.post(
        "/incidents",
        json={"priority": "high", "assignee": "operator-1", "status": "open"},
    )
    assert create_response.status_code == 200
    assert create_response.json()["id"] == 1

    list_response = client.get("/incidents")
    assert list_response.status_code == 200
    assert len(list_response.json()["incidents"]) == 1

    update_response = client.patch(
        "/incidents/1",
        json={"status": "acknowledged", "priority": "critical"},
    )
    assert update_response.status_code == 200
    assert update_response.json()["status"] == "acknowledged"
    assert update_response.json()["priority"] == "critical"

    action_response = client.post(
        "/incidents/1/actions",
        json={"action": "acknowledge", "actor": "operator-1", "note": "Investigating"},
    )
    assert action_response.status_code == 201
    assert action_response.json()["incident_id"] == 1

    actions_response = client.get("/incidents/1/actions")
    assert actions_response.status_code == 200
    assert len(actions_response.json()["actions"]) == 1

    link_response = client.post("/incidents/1/events", json={"alert_id": 77})
    assert link_response.status_code == 200
    assert link_response.json()["linked_event_count"] == 1

    linked_alerts_response = client.get("/incidents/1/events")
    assert linked_alerts_response.status_code == 200
    assert len(linked_alerts_response.json()["alerts"]) == 1

    events_response = client.get("/events?incident_id=1&event_type=intrusion")
    assert events_response.status_code == 200
    assert len(events_response.json()["events"]) == 1
    assert events_response.json()["total"] == 1
    assert events_response.json()["sort_by"] == "timestamp"
    assert events_response.json()["sort_dir"] == "desc"

    event_response = client.get("/events/77")
    assert event_response.status_code == 200
    assert event_response.json()["id"] == 77

    summary_response = client.get("/incidents/1/summary")
    assert summary_response.status_code == 200
    assert summary_response.json()["incident"]["id"] == 1
    assert len(summary_response.json()["alerts"]) == 1
    assert len(summary_response.json()["actions"]) == 1

    audit_response = client.get("/audit/logs?actor=operator-1")
    assert audit_response.status_code == 200
    assert audit_response.json()["total"] == 1
    assert len(audit_response.json()["logs"]) == 1


def test_incident_update_returns_404_for_missing_id(monkeypatch) -> None:
    monkeypatch.setattr("app.main.db.get_incident_by_id", _fake_get_incident_by_id)
    monkeypatch.setattr("app.main.db.update_incident", _fake_update_incident)
    _reset()

    client = TestClient(app)
    response = client.patch("/incidents/999", json={"status": "resolved"})

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_404"


def test_incident_action_returns_404_for_missing_id(monkeypatch) -> None:
    monkeypatch.setattr("app.main.db.create_incident_action", _fake_create_incident_action)
    _reset()

    client = TestClient(app)
    response = client.post(
        "/incidents/999/actions",
        json={"action": "note", "actor": "operator-1", "note": "No incident"},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_404"


def test_incident_update_rejects_invalid_transition(monkeypatch) -> None:
    monkeypatch.setattr("app.main.db.create_incident", _fake_create_incident)
    monkeypatch.setattr("app.main.db.get_incident_by_id", _fake_get_incident_by_id)
    monkeypatch.setattr("app.main.db.update_incident", _fake_update_incident)
    _reset()

    client = TestClient(app)
    create_response = client.post(
        "/incidents",
        json={"priority": "medium", "status": "open"},
    )
    assert create_response.status_code == 200

    resolve_response = client.patch("/incidents/1", json={"status": "resolved"})
    assert resolve_response.status_code == 200

    invalid_response = client.patch("/incidents/1", json={"status": "in_progress"})
    assert invalid_response.status_code == 409
    assert invalid_response.json()["error"]["code"] == "http_409"


def test_list_incident_actions_returns_404_for_missing_id(monkeypatch) -> None:
    monkeypatch.setattr("app.main.db.list_incident_actions", _fake_list_incident_actions)
    _reset()

    client = TestClient(app)
    response = client.get("/incidents/999/actions")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_404"


def test_incident_link_returns_404_for_missing_id(monkeypatch) -> None:
    monkeypatch.setattr("app.main.db.link_alert_to_incident", _fake_link_alert_to_incident)
    monkeypatch.setattr("app.main.db.list_incident_alerts", _fake_list_incident_alerts)
    _reset()

    client = TestClient(app)

    response = client.post("/incidents/999/events", json={"alert_id": 1})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_404"

    response = client.get("/incidents/999/events")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_404"


def test_incident_summary_returns_404_for_missing_id(monkeypatch) -> None:
    monkeypatch.setattr("app.main.db.get_incident_summary", _fake_get_incident_summary)
    _reset()

    client = TestClient(app)
    response = client.get("/incidents/999/summary")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_404"


def test_get_event_returns_404_for_missing_id(monkeypatch) -> None:
    monkeypatch.setattr("app.main.db.get_event_by_id", _fake_get_event_by_id)
    _reset()

    client = TestClient(app)
    response = client.get("/events/999")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_404"


def test_incident_create_rejects_invalid_priority() -> None:
    client = TestClient(app)
    response = client.post("/incidents", json={"priority": "urgent"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"

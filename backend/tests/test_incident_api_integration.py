import os

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app


pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def integration_client() -> TestClient:
    test_dsn = os.getenv("BACKEND_TEST_DB_DSN")
    if not test_dsn:
        pytest.skip("BACKEND_TEST_DB_DSN is not set; skipping integration tests")

    os.environ["BACKEND_DB_DSN"] = test_dsn
    db.run_migrations()
    with TestClient(app) as client:
        yield client


@pytest.fixture(autouse=True)
def clear_tables() -> None:
    test_dsn = os.getenv("BACKEND_TEST_DB_DSN")
    if not test_dsn:
        return
    os.environ["BACKEND_DB_DSN"] = test_dsn
    db.clear_incidents()
    db.clear_alerts()


def test_db_create_list_update_incident(integration_client: TestClient) -> None:
    create_response = integration_client.post(
        "/incidents", json={"priority": "high", "assignee": "operator-int-1"}
    )
    assert create_response.status_code == 200
    incident = create_response.json()
    assert incident["status"] == "open"
    incident_id = incident["id"]

    list_response = integration_client.get("/incidents")
    assert list_response.status_code == 200
    incidents = list_response.json()["incidents"]
    assert len(incidents) == 1
    assert incidents[0]["priority"] == "high"

    patch_response = integration_client.patch(
        f"/incidents/{incident_id}",
        json={"status": "acknowledged", "priority": "critical"},
    )
    assert patch_response.status_code == 200
    patched = patch_response.json()
    assert patched["status"] == "acknowledged"
    assert patched["priority"] == "critical"


def test_db_create_incident_action(integration_client: TestClient) -> None:
    create_response = integration_client.post("/incidents", json={})
    incident_id = create_response.json()["id"]

    action_response = integration_client.post(
        f"/incidents/{incident_id}/actions",
        json={"action": "note", "actor": "operator-int-1", "note": "Investigating"},
    )
    assert action_response.status_code == 201
    action = action_response.json()
    assert action["incident_id"] == incident_id
    assert action["action"] == "note"

    list_response = integration_client.get(f"/incidents/{incident_id}/actions")
    assert list_response.status_code == 200
    actions = list_response.json()["actions"]
    assert len(actions) == 1
    assert actions[0]["actor"] == "operator-int-1"


def test_db_link_alert_to_incident(integration_client: TestClient) -> None:
    alert_response = integration_client.post(
        "/alerts",
        json={
            "timestamp": 1710003000.0,
            "camera_id": "cam-int-03",
            "track_id": 5003,
            "zone_id": "zone-c",
            "event_type": "intrusion",
            "confidence": 0.95,
            "snapshot_path": None,
        },
    )
    assert alert_response.status_code == 200
    alert_id = alert_response.json()["id"]

    incident_response = integration_client.post("/incidents", json={"priority": "high"})
    assert incident_response.status_code == 200
    incident_id = incident_response.json()["id"]

    link_response = integration_client.post(
        f"/incidents/{incident_id}/events", json={"alert_id": alert_id}
    )
    assert link_response.status_code == 200
    assert link_response.json()["linked_event_count"] == 1

    list_response = integration_client.get(f"/incidents/{incident_id}/events")
    assert list_response.status_code == 200
    alerts = list_response.json()["alerts"]
    assert len(alerts) == 1
    assert alerts[0]["id"] == alert_id

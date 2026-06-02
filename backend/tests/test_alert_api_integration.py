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
def clear_table() -> None:
    test_dsn = os.getenv("BACKEND_TEST_DB_DSN")
    if not test_dsn:
        return
    os.environ["BACKEND_DB_DSN"] = test_dsn
    db.clear_incidents()
    db.clear_alerts()


def test_db_create_and_list_alert(integration_client: TestClient) -> None:
    payload = {
        "timestamp": 1710001000.0,
        "camera_id": "cam-int-01",
        "track_id": 5001,
        "zone_id": "zone-integration",
        "event_type": "intrusion",
        "confidence": 0.88,
        "snapshot_path": None,
    }

    create_response = integration_client.post("/alerts", json=payload)
    assert create_response.status_code == 200
    assert create_response.json()["track_id"] == 5001

    list_response = integration_client.get("/alerts")
    assert list_response.status_code == 200
    items = list_response.json()["alerts"]
    assert len(items) == 1
    assert items[0]["camera_id"] == "cam-int-01"


def test_db_clear_alerts(integration_client: TestClient) -> None:
    payload = {
        "timestamp": 1710002000.0,
        "camera_id": "cam-int-02",
        "track_id": 5002,
        "zone_id": "zone-a",
        "event_type": "loitering",
        "confidence": 0.72,
        "snapshot_path": None,
    }
    integration_client.post("/alerts", json=payload)

    clear_response = integration_client.delete("/alerts")
    assert clear_response.status_code == 200
    assert clear_response.json()["cleared"] == 1

    list_response = integration_client.get("/alerts")
    assert list_response.status_code == 200
    assert list_response.json() == {"alerts": []}


def test_alert_auto_creates_and_correlates_incidents(
    integration_client: TestClient,
) -> None:
    first = integration_client.post(
        "/alerts",
        json={
            "timestamp": 1710010000.0,
            "camera_id": "cam-int-10",
            "track_id": 7001,
            "zone_id": "zone-x",
            "event_type": "intrusion",
            "confidence": 0.94,
            "snapshot_path": None,
        },
    )
    assert first.status_code == 200

    second = integration_client.post(
        "/alerts",
        json={
            "timestamp": 1710010100.0,
            "camera_id": "cam-int-10",
            "track_id": 7002,
            "zone_id": "zone-x",
            "event_type": "intrusion",
            "confidence": 0.89,
            "snapshot_path": None,
        },
    )
    assert second.status_code == 200

    incidents_after_two = integration_client.get("/incidents")
    assert incidents_after_two.status_code == 200
    two_items = incidents_after_two.json()["incidents"]
    assert len(two_items) == 1
    assert two_items[0]["linked_event_count"] == 2

    third = integration_client.post(
        "/alerts",
        json={
            "timestamp": 1710010501.0,
            "camera_id": "cam-int-10",
            "track_id": 7003,
            "zone_id": "zone-x",
            "event_type": "intrusion",
            "confidence": 0.83,
            "snapshot_path": None,
        },
    )
    assert third.status_code == 200

    incidents_after_three = integration_client.get("/incidents")
    assert incidents_after_three.status_code == 200
    three_items = incidents_after_three.json()["incidents"]
    assert len(three_items) == 2

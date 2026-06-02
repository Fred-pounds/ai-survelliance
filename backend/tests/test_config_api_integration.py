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
    db.clear_zones()
    db.clear_incidents()
    db.clear_alerts()


def test_db_upsert_zone_and_rule(integration_client: TestClient) -> None:
    zone_response = integration_client.put(
        "/zones/zone-int-1",
        json={
            "camera_id": "cam-int-z1",
            "polygon": "0,0;1,0;1,1;0,1",
            "enabled": True,
        },
    )
    assert zone_response.status_code == 200
    assert zone_response.json()["id"] == "zone-int-1"

    zones_response = integration_client.get("/zones")
    assert zones_response.status_code == 200
    assert len(zones_response.json()["zones"]) >= 1

    rule_response = integration_client.put(
        "/rules/zone-int-1/intrusion",
        json={
            "threshold_seconds": 15,
            "cooldown_seconds": 45,
            "active_schedule": "24x7",
            "enabled": True,
        },
    )
    assert rule_response.status_code == 200
    assert rule_response.json()["zone_id"] == "zone-int-1"

    rules_response = integration_client.get("/rules")
    assert rules_response.status_code == 200
    assert any(r["zone_id"] == "zone-int-1" for r in rules_response.json()["rules"])


def test_db_list_cameras_from_zones_and_alerts(integration_client: TestClient) -> None:
    integration_client.put(
        "/zones/zone-int-2",
        json={
            "camera_id": "cam-zones-only",
            "polygon": "0,0;1,0;1,1;0,1",
            "enabled": True,
        },
    )
    integration_client.post(
        "/alerts",
        json={
            "timestamp": 1710015000.0,
            "camera_id": "cam-alerts-only",
            "track_id": 8801,
            "zone_id": "zone-int-2",
            "event_type": "loitering",
            "confidence": 0.8,
            "snapshot_path": None,
        },
    )

    cameras_response = integration_client.get("/cameras")
    assert cameras_response.status_code == 200
    camera_ids = [c["camera_id"] for c in cameras_response.json()["cameras"]]
    assert "cam-zones-only" in camera_ids
    assert "cam-alerts-only" in camera_ids

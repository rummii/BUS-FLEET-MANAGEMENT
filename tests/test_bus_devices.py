"""Two-device architecture (ADR-0018): onboard computer vs conductor PDA."""
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.store import Store

ADMIN = {"X-Role": "admin", "X-Actor": "test-admin"}
DEVICE = {"X-Role": "device", "X-Actor": "onboard-1"}


@pytest.fixture()
def seeded(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "devices.db"))
    vehicle = store.register_vehicle(bus_number="DEV-01", plate_number="P-1")
    monkeypatch.setattr(main, "store", store)
    client = TestClient(main.app, raise_server_exceptions=False)
    return store, client, vehicle["vehicle_id"]


def _location(vehicle_id, device_id):
    return {
        "vehicle_id": vehicle_id,
        "latitude": 13.62, "longitude": 123.19,
        "device_id": device_id,
        "source": "onboard_computer",
        "event_id": f"loc-{device_id}",
    }


def test_register_onboard_and_pda_one_active_each(seeded):
    store, client, vehicle_id = seeded
    onboard = client.post("/v1/devices", json={
        "vehicle_id": vehicle_id, "role": "onboard_computer", "device_id": "onboard-1",
    }, headers=ADMIN)
    assert onboard.status_code == 200, onboard.text
    pda = client.post("/v1/devices", json={
        "vehicle_id": vehicle_id, "role": "conductor_pda", "device_id": "pda-1",
        "printer_model": "test-thermal-58mm",
    }, headers=ADMIN)
    assert pda.status_code == 200 and pda.json()["printer_model"] == "test-thermal-58mm"

    # Replacing the onboard computer revokes the previous one.
    client.post("/v1/devices", json={
        "vehicle_id": vehicle_id, "role": "onboard_computer", "device_id": "onboard-2",
    }, headers=ADMIN)
    assert store.get_bus_device("onboard-1")["status"] == "revoked"
    assert store.get_bus_device("onboard-2")["status"] == "active"
    assert store.get_bus_device("pda-1")["status"] == "active"


def test_only_onboard_computer_may_stream_gps(seeded):
    store, client, vehicle_id = seeded
    client.post("/v1/devices", json={
        "vehicle_id": vehicle_id, "role": "onboard_computer", "device_id": "onboard-1",
    }, headers=ADMIN)
    client.post("/v1/devices", json={
        "vehicle_id": vehicle_id, "role": "conductor_pda", "device_id": "pda-1",
    }, headers=ADMIN)

    ok = client.post("/v1/device/location", json=_location(vehicle_id, "onboard-1"), headers=DEVICE)
    assert ok.status_code == 200, ok.text
    assert store.get_bus_device("onboard-1")["last_seen_at"] is not None

    rejected = client.post("/v1/device/location", json=_location(vehicle_id, "pda-1"), headers={
        "X-Role": "conductor", "X-Actor": "cond-1",
    })
    assert rejected.status_code == 403
    assert rejected.json()["detail"] == "device_role_mismatch"

    # Store layer enforces the same rule if a caller bypasses the route.
    with pytest.raises(ValueError, match="device_role_mismatch"):
        store.record_location(
            vehicle_id=vehicle_id, latitude=13.62, longitude=123.19,
            device_id="pda-1", event_id="loc-store-pda",
        )


def test_heartbeat_and_revoke(seeded):
    store, client, vehicle_id = seeded
    client.post("/v1/devices", json={
        "vehicle_id": vehicle_id, "role": "onboard_computer", "device_id": "onboard-1",
    }, headers=ADMIN)

    beat = client.post("/v1/devices/onboard-1/heartbeat", json={
        "battery_percent": 87, "temperature_c": 41.5, "network_type": "4g",
    }, headers=DEVICE)
    assert beat.status_code == 200
    assert beat.json()["last_battery_percent"] == 87
    assert beat.json()["last_temperature_c"] == 41.5

    assert client.post("/v1/devices/onboard-1/heartbeat", json={}, headers=DEVICE).status_code == 200
    revoked = client.post("/v1/devices/onboard-1/revoke", headers=ADMIN)
    assert revoked.json()["status"] == "revoked"
    assert client.post("/v1/devices/onboard-1/heartbeat", json={
        "battery_percent": 50,
    }, headers=DEVICE).status_code == 404

    # A revoked onboard computer can no longer stream.
    resp = client.post("/v1/device/location", json=_location(vehicle_id, "onboard-1"), headers=DEVICE)
    assert resp.status_code == 403 and resp.json()["detail"] == "device_revoked"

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


def test_only_onboard_computer_may_stream_vehicle_gps_but_pda_reports_own(seeded):
    store, client, vehicle_id = seeded
    client.post("/v1/devices", json={
        "vehicle_id": vehicle_id, "role": "onboard_computer", "device_id": "onboard-1",
    }, headers=ADMIN)
    client.post("/v1/devices", json={
        "vehicle_id": vehicle_id, "role": "conductor_pda", "device_id": "pda-1",
    }, headers=ADMIN)

    ok = client.post("/v1/device/location", json=_location(vehicle_id, "onboard-1"), headers=DEVICE)
    assert ok.status_code == 200, ok.text
    assert ok.json()["position_kind"] == "vehicle"
    assert store.get_bus_device("onboard-1")["last_seen_at"] is not None

    # ADR-0018 exception: the PDA may report its OWN position — stored
    # separately, labelled conductor, proximity-checked against the bus.
    pda_headers = {"X-Role": "conductor", "X-Actor": "cond-1"}
    near = _location(vehicle_id, "pda-1")
    near["latitude"], near["longitude"] = 13.6205, 123.1905  # ~80 m from bus fix
    resp = client.post("/v1/device/location", json=near, headers=pda_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["position_kind"] == "conductor"
    assert body["device_role"] == "conductor_pda"
    assert body["proximity_status"] == "near_bus"
    assert body["distance_to_bus_m"] < 1000

    # The bus marker did not move: PDA fix never touches vehicle telemetry.
    current = store.vehicle_location_by_number(
        store.get_vehicle(vehicle_id)["bus_number"]
    )
    assert current["location"]["latitude"] == pytest.approx(13.62)

    # Far from the bus -> flagged (lost-device aid), still recorded.
    far = _location(vehicle_id, "pda-1")
    far.update({"latitude": 14.6, "longitude": 121.0, "event_id": "loc-pda-far"})
    far_resp = client.post("/v1/device/location", json=far, headers=pda_headers).json()
    assert far_resp["proximity_status"] == "far_from_bus"
    assert far_resp["distance_to_bus_m"] > 1000

    # Admin lost-device lookup returns the latest PDA fix.
    lookup = client.get("/v1/devices/pda-1/location", headers=ADMIN)
    assert lookup.status_code == 200
    assert lookup.json()["latest_location"]["latitude"] == pytest.approx(14.6)
    listing = client.get("/v1/conductor-devices/locations", headers=ADMIN).json()
    assert [d["device"]["device_id"] for d in listing] == ["pda-1"]

    # Store vehicle path still refuses PDA device ids (route delegates first).
    with pytest.raises(ValueError, match="device_role_mismatch"):
        store.record_location(
            vehicle_id=vehicle_id, latitude=13.62, longitude=123.19,
            device_id="pda-1", event_id="loc-store-pda",
        )


def test_conductor_locations_are_admin_only(seeded):
    store, client, vehicle_id = seeded
    client.post("/v1/devices", json={
        "vehicle_id": vehicle_id, "role": "onboard_computer", "device_id": "onboard-1",
    }, headers=ADMIN)
    client.post("/v1/devices", json={
        "vehicle_id": vehicle_id, "role": "conductor_pda", "device_id": "pda-1",
    }, headers=ADMIN)
    client.post("/v1/device/location", json=_location(vehicle_id, "onboard-1"), headers=DEVICE)
    client.post("/v1/device/location", json=_location(vehicle_id, "pda-1"),
                headers={"X-Role": "conductor", "X-Actor": "cond-1"})

    for role in ("customer", "conductor", "viewer", "operator"):
        headers = {"X-Role": role, "X-Actor": "probe"}
        assert client.get("/v1/conductor-devices/locations", headers=headers).status_code == 403
        assert client.get("/v1/devices/pda-1/location", headers=headers).status_code == 403

    assert client.get("/v1/conductor-devices/locations", headers=ADMIN).status_code == 200
    assert client.get("/v1/devices/pda-1/location", headers=ADMIN).status_code == 200
    # The onboard computer's (vehicle) lookup is not a conductor-location leak.
    assert client.get("/v1/devices/onboard-1/location", headers=ADMIN).status_code == 200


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

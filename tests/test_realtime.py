from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main
from app.store import Store


def test_in_process_realtime_location_and_stopover_fanout(tmp_path: Path) -> None:
    main.store = Store(tmp_path / "realtime.db")
    client = TestClient(main.app, raise_server_exceptions=False)
    headers = {"X-Role": "conductor", "X-Actor": "conductor-test"}
    vehicle = client.post("/v1/vehicles", json={"bus_number": "RT-1"}, headers={"X-Role": "fleet_manager"}).json()
    trip = client.post("/v1/trips", json={"vehicle_id": vehicle["vehicle_id"]}, headers=headers).json()

    with client.websocket_connect("/v1/realtime") as websocket:
        ready = websocket.receive_json()
        assert ready["event_type"] == "connection.ready"
        websocket.send_json({"type": "ping"})
        pong = websocket.receive_json()
        assert pong["event_type"] == "pong"

        response = client.post("/v1/device/location", json={"vehicle_id": vehicle["vehicle_id"], "trip_id": trip["trip_id"], "latitude": 1, "longitude": 1, "event_id": "rt-location"}, headers=headers)
        assert response.status_code == 200
        event = websocket.receive_json()
        assert event["event_type"] == "vehicle.location"
        assert event["vehicle_id"] == vehicle["vehicle_id"]
        assert event["payload"]["latitude"] == 1

        response = client.post(f"/v1/trips/{trip['trip_id']}/stopovers", json={"start_time": "2026-12-08T12:00:00Z", "boarding": 1, "alighting": 0, "occupancy_before": 0, "occupancy_after": 1, "paying": 1}, headers=headers)
        assert response.status_code == 200, response.text
        stopover_event = websocket.receive_json()
        assert stopover_event["event_type"] == "stopover.updated"
        headcount_event = websocket.receive_json()
        assert headcount_event["event_type"] == "headcount.updated"
        assert headcount_event["payload"]["boarding"] == 1

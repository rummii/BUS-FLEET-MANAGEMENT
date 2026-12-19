from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.store import Store


def fresh_store(tmp_path: Path) -> Store:
    return Store(tmp_path / "test.db")


def make_scheduled(store: Store, vehicle_id: str, route: str = "Cubao to Legazpi") -> dict:
    return store.create_scheduled_trip(
        vehicle_id=vehicle_id,
        route_name=route,
        scheduled_start="2026-12-20T07:00:00Z",
        scheduled_end="2026-12-20T15:00:00Z",
        capacity=30,
        fare_minor=90000,
        origin="Cubao",
        destination="Legazpi",
    )


def test_live_buses_only_lists_linked_active_trips(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    vehicle = store.register_vehicle(bus_number="MAP-1", capacity=30)
    scheduled = make_scheduled(store, vehicle["vehicle_id"])
    trip = store.start_trip(vehicle_id=vehicle["vehicle_id"], conductor_id="c", scheduled_trip_id=scheduled["trip_id"])
    store.record_location(
        vehicle_id=vehicle["vehicle_id"],
        trip_id=trip["trip_id"],
        latitude=14.5,
        longitude=121.0,
        timestamp="2026-12-20T08:00:00Z",
        event_id="map-loc-1",
        source="android_phone",
    )
    result = store.live_buses_for_scheduled_trip(scheduled["trip_id"])
    assert result["route_name"] == "Cubao to Legazpi"
    assert result["bus_count"] == 1
    assert result["located_count"] == 1
    bus = result["buses"][0]
    assert bus["bus_number"] == "MAP-1"
    assert bus["location"]["latitude"] == 14.5
    assert bus["location"]["source"] == "gps_recorded"
    assert result["no_location_invented"] is True
    assert result["server_authoritative"] is True
    assert result["historical_average_speed_mps"] is None
    assert result["historical_speed_samples"] == 0

    other = make_scheduled(store, vehicle["vehicle_id"], route="Cubao to Baguio")
    empty = store.live_buses_for_scheduled_trip(other["trip_id"])
    assert empty["bus_count"] == 0
    assert empty["buses"] == []


def test_historical_average_speed_from_recorded_gps_only(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    vehicle = store.register_vehicle(bus_number="MAP-3", capacity=30)
    scheduled = make_scheduled(store, vehicle["vehicle_id"])
    trip = store.start_trip(vehicle_id=vehicle["vehicle_id"], conductor_id="c", scheduled_trip_id=scheduled["trip_id"])
    for index, speed in enumerate((10.0, 14.0), start=1):
        store.record_location(
            vehicle_id=vehicle["vehicle_id"],
            trip_id=trip["trip_id"],
            latitude=14.5,
            longitude=121.0,
            timestamp=f"2026-12-20T08:0{index}:00Z",
            event_id=f"speed-loc-{index}",
            speed_meters_per_second=speed,
            source="android_phone",
        )
    result = store.live_buses_for_scheduled_trip(scheduled["trip_id"])
    assert result["historical_speed_samples"] == 2
    assert result["historical_average_speed_mps"] == 12.0


def test_bus_without_recorded_location_stays_unknown(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    vehicle = store.register_vehicle(bus_number="MAP-2", capacity=30)
    scheduled = make_scheduled(store, vehicle["vehicle_id"])
    store.start_trip(vehicle_id=vehicle["vehicle_id"], conductor_id="c", scheduled_trip_id=scheduled["trip_id"])
    result = store.live_buses_for_scheduled_trip(scheduled["trip_id"])
    assert result["bus_count"] == 1
    assert result["located_count"] == 0
    assert result["buses"][0]["location"] is None
    assert result["unknowns"] and result["unknowns"][0].startswith("location_not_recorded")


def test_live_buses_for_unknown_scheduled_trip(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    with pytest.raises(KeyError, match="scheduled trip not found"):
        store.live_buses_for_scheduled_trip("scheduled-trip-missing")


def test_live_buses_endpoint_returns_route_scope() -> None:
    client = TestClient(main.app)
    vehicle = main.store.register_vehicle(bus_number="MAP-API-1", capacity=20)
    scheduled = make_scheduled(main.store, vehicle["vehicle_id"], route="Cubao to Naga")
    response = client.get(f"/v1/scheduled/trips/{scheduled['trip_id']}/live-buses")
    assert response.status_code == 200
    body = response.json()
    assert body["scheduled_trip_id"] == scheduled["trip_id"]
    assert body["route_name"] == "Cubao to Naga"
    assert isinstance(body["buses"], list)

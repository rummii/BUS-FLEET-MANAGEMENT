"""God's Eye View transit adapter + map-matching (sandbox)."""
import re

from app.routemap import CUBAO_TO_LEGAZPI, corridor_for, match_fix, snap_to_corridor
from app.store import Store

FEED_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")


def test_snap_pulls_offroad_fix_onto_corridor():
    # A hand-typed fix in Ragay Gulf, ~25 km from the highway.
    snapped = snap_to_corridor(13.92, 122.52, CUBAO_TO_LEGAZPI)
    assert snapped["distance_m"] < 40_000
    matched = match_fix(13.6218, 123.1948, "Cubao to Naga")  # Naga City itself
    assert matched["map_matched"] is True
    assert matched["snap_distance_m"] < 600


def test_match_fix_never_invents_without_corridor():
    matched = match_fix(13.0, 122.0, "Nowhere Line")
    assert matched["map_matched"] is False
    assert matched["snap_distance_m"] is None
    assert matched["latitude"] == 13.0 and matched["longitude"] == 122.0
    assert corridor_for("Nowhere Line") is None


def test_far_fix_is_left_raw_and_unmatched():
    matched = match_fix(10.0, 120.0, "Cubao to Naga")  # Mindoro strait
    assert matched["map_matched"] is False
    assert matched["snap_distance_m"] > 2500


def _seeded_store(tmp_path):
    store = Store(str(tmp_path / "gev.db"))
    vehicle_id = "vehicle-gev-1"
    store.register_vehicle(bus_number="BUS-01", vehicle_id=vehicle_id, plate_number="ABC-123")
    store.create_scheduled_trip(
        vehicle_id=vehicle_id, route_name="Cubao to Naga",
        scheduled_start="2026-12-24T07:00:00Z", scheduled_end="2026-12-24T19:00:00Z",
        capacity=40, fare_minor=50000, currency="PHP",
        trip_id="sched-1", origin="Cubao", destination="Legazpi",
    )
    store.start_trip(
        vehicle_id=vehicle_id, conductor_id="cond-1",
        trip_id="trip-1", scheduled_trip_id="sched-1",
    )
    store.record_location(
        vehicle_id=vehicle_id, trip_id="trip-1",
        latitude=13.6218, longitude=123.1948,  # Naga City (recorded)
        timestamp="2026-12-24T00:04:00+00:00",
        heading_degrees=101.0,
        speed_meters_per_second=12.5,
    )
    return store


def test_gev_endpoints_shape_and_ids(tmp_path, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "store", _seeded_store(tmp_path))
    from fastapi.testclient import TestClient

    client = TestClient(main.app, raise_server_exceptions=False)

    feeds = client.get("/api/transit/feeds")
    assert feeds.status_code == 200
    feed_ids = [f["id"] for f in feeds.json()["feeds"]]
    assert "bus-fleet-ph" in feed_ids
    assert "cubao-to-naga" in feed_ids
    assert all(FEED_ID_PATTERN.match(i) for i in feed_ids)

    snap = client.get("/api/transit/vehicles/bus-fleet-ph")
    assert snap.status_code == 200
    body = snap.json()
    assert body["fetchedAt"] > 0 and body["count"] == 1 and body["unknownCount"] == 0
    vehicle = body["vehicles"][0]
    assert vehicle["id"] == "vehicle-gev-1"
    assert vehicle["label"] == "BUS-01"
    assert vehicle["routeId"] == "Cubao to Naga"
    assert vehicle["routeType"] == 3
    assert vehicle["positionSource"] == "gps"
    assert vehicle["mapMatched"] is True
    assert abs(vehicle["recordedLat"] - 13.6218) < 1e-9
    assert vehicle["timestamp"] > 0

    route_snap = client.get("/api/transit/vehicles/cubao-to-naga").json()
    assert route_snap["count"] == 1

    assert client.get("/api/transit/vehicles/no-such-feed").status_code == 404


def test_ceo_assistant_includes_globe_link(tmp_path, monkeypatch):
    monkeypatch.setenv("BUS_FLEET_GEV_URL", "http://127.0.0.1:4173/")
    from app.executive import ExecutiveAssistant

    assistant = ExecutiveAssistant(_seeded_store(tmp_path))
    for question in ("where are the buses?", "how many buses are in service?"):
        answer = assistant.ask(question)
        assert "http://127.0.0.1:4173" in " ".join(answer["lines"])
    assert assistant.detect_intent("show me the live map") == "routes_today"


def test_gev_excludes_bus_without_fix_and_counts_it(tmp_path, monkeypatch):
    import app.main as main

    seeded = _seeded_store(tmp_path)
    seeded.register_vehicle(bus_number="BUS-02", vehicle_id="vehicle-gev-2", plate_number="XYZ-9")
    seeded.start_trip(
        vehicle_id="vehicle-gev-2", conductor_id="cond-2",
        trip_id="trip-2", scheduled_trip_id="sched-1",
    )
    monkeypatch.setattr(main, "store", seeded)
    from fastapi.testclient import TestClient

    body = TestClient(main.app, raise_server_exceptions=False).get(
        "/api/transit/vehicles/fleet"
    ).json()
    assert body["count"] == 1
    assert body["unknownCount"] == 1
    assert "BUS-02" in body["unknowns"][0]

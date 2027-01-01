from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main
from app.demo_live import DEMO_LIVE_TRIP_PREFIX, advance_demo_positions
from app.demo_seed import seed_demo_if_empty
from app.routemap import DEMO_ROUTES
from app.store import Store


def test_demo_seed_gives_live_fleet_and_working_routes(tmp_path: Path) -> None:
    store = Store(tmp_path / "demo.db")
    assert seed_demo_if_empty(store) is True
    # Second boot on a populated database must not duplicate anything.
    assert seed_demo_if_empty(store) is False

    vehicles = store.list_vehicles()
    assert len(vehicles) == 6
    bus_numbers = {vehicle["bus_number"] for vehicle in vehicles}
    assert bus_numbers == {f"PROV-10{i}" for i in range(1, 7)}

    scheduled = store.list_scheduled_trips()
    assert len(scheduled) >= len(DEMO_ROUTES) * 5
    route_names = {trip["route_name"] for trip in scheduled}
    assert route_names == {route["route_name"] for route in DEMO_ROUTES}
    # Every demo route has departures across several upcoming days.
    days = {str(trip["scheduled_start"])[:10] for trip in scheduled}
    assert len(days) >= 5

    # Every demo bus has a fresh, live GPS position on an active trip.
    for bus_number in bus_numbers:
        location = store.vehicle_location_by_number(bus_number)
        assert location["tracking_status"] in {"on_trip", "idle"}, bus_number
        assert location["stale"] is False
        assert location["location"]["latitude"] is not None
        assert location["location"]["longitude"] is not None

    active = [trip for trip in store.list_trips(status="active") if trip["trip_id"].startswith(DEMO_LIVE_TRIP_PREFIX)]
    assert len(active) == 6

    # Completed trips carry remitted cash for the revenue panels.
    completed = store.list_trips(status="completed")
    assert len(completed) == 2
    assert store.trip_reconciliation(completed[0]["trip_id"])["remitted_cash_minor"] is not None

    # Demo bookings exist for management, lookup, QR and print.
    bookings = {row["reservation_id"]: row for row in store.list_reservations()}
    assert set(bookings) == {"reservation-demo-1", "reservation-demo-2", "reservation-demo-3"}
    assert bookings["reservation-demo-1"]["payment_status"] == "paid"
    assert bookings["reservation-demo-3"]["status"] == "held"
    found = store.find_reservations("Maria")
    assert [row["reservation_id"] for row in found] == ["reservation-demo-2"]


def test_demo_vehicle_moves_and_stays_fresh(tmp_path: Path) -> None:
    store = Store(tmp_path / "moving.db")
    seed_demo_if_empty(store)
    before = store.vehicle_location_by_number("PROV-102")["location"]
    later = datetime.now(timezone.utc) + timedelta(seconds=30)
    written = advance_demo_positions(store, now=later)
    assert written == 6
    after = store.vehicle_location_by_number("PROV-102")
    assert after["location"] != before
    assert after["source"] == "demo_simulator"
    assert after["stale"] is False
    # Only the newest fix is current, so the old synthetic history can be pruned.
    cutoff = (later - timedelta(seconds=10)).isoformat()
    removed = store.prune_location_events(source="demo_simulator", before=cutoff)
    assert removed >= 1


def test_routes_endpoint_lists_demo_routes_with_corridors(tmp_path: Path) -> None:
    main.store = Store(tmp_path / "routes.db")
    client = TestClient(main.app)
    payload = client.get("/v1/routes").json()
    assert payload["production"] is False
    routes = payload["routes"]
    assert [route["route_name"] for route in routes] == [route["route_name"] for route in DEMO_ROUTES]
    for route in routes:
        assert route["origin"] == "EDSA Cubao"
        assert len(route["points"]) >= 5
        assert route["distance_km"] and route["distance_km"] > 10
        assert route["fare_minor"] > 0


def test_customer_page_has_demo_routes_and_live_tracking_ui(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    html = (root / "apps" / "customer" / "index.html").read_text(encoding="utf-8")
    js = (root / "apps" / "customer" / "app.js").read_text(encoding="utf-8")
    css = (root / "apps" / "customer" / "styles.css").read_text(encoding="utf-8")
    assert 'id="route-cards"' in html
    assert 'id="tracking-samples"' in html
    assert "/v1/routes" in js
    assert "renderRouteMap" in js
    assert "renderTrackingCard" in js
    assert "loadTrackingSamples" in js
    assert ".route-map" in css
    assert ".tracking-card" in css

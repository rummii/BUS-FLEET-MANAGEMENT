from __future__ import annotations

import json
from pathlib import Path

from app.domain import detect_stopovers
from app.store import Store

ROOT = Path(__file__).resolve().parents[1]


def test_recorded_replay_and_sample_fixture_duplicate_late_correction(tmp_path: Path) -> None:
    fixture_path = ROOT / "test-data" / "sample-provincial-trip.json"
    fixture = json.loads(fixture_path.read_text())
    events = fixture["location_events"]
    candidates = detect_stopovers(events, trip_id=fixture["trip_id"], vehicle_id=fixture["vehicle_id"], min_duration_seconds=10, stop_radius_meters=50)
    assert len(candidates) >= 1
    assert all(c["stopover_type"] == "unknown" for c in candidates)

    store = Store(tmp_path / "replay.db")
    vehicle = store.register_vehicle(bus_number="REPLAY", capacity=30)
    vehicle_id = vehicle["vehicle_id"]
    trip_id = store.start_trip(vehicle_id=vehicle_id)["trip_id"]
    for event in events + events:  # recorded replay + duplicate delivery
        store.record_location(vehicle_id=vehicle_id, trip_id=trip_id, event_id=event["event_id"], timestamp=event["timestamp"], latitude=event["latitude"], longitude=event["longitude"], accuracy_meters=event.get("accuracy_meters"), source="recorded_replay")
    stored = store.trip_location_history(trip_id, limit=5000)
    assert len(stored) == len(events)
    assert len({e["event_id"] for e in stored}) == len(stored)


def test_separate_web_apps_and_mobile_scaffold_source_and_no_secrets() -> None:
    customer = (ROOT / "apps" / "customer" / "index.html").read_text()
    customer_js = (ROOT / "apps" / "customer" / "app.js").read_text()
    conductor = (ROOT / "apps" / "conductor" / "index.html").read_text()
    conductor_js = (ROOT / "apps" / "conductor" / "app.js").read_text()
    maintenance = (ROOT / "apps" / "maintenance" / "index.html").read_text()
    maintenance_js = (ROOT / "apps" / "maintenance" / "app.js").read_text()
    admin = (ROOT / "apps" / "admin" / "index.html").read_text()

    assert "Find a bus by number" in customer
    assert "tracking-status" in customer
    assert "stale" in customer_js
    assert "Reservation" in customer or "reservation" in customer
    assert "Pay sandbox + issue QR ticket" in customer + customer_js
    assert "Booking management" in customer
    assert "conditional" in customer.lower()

    assert "Trip Status" in conductor
    assert "Stopover Type" in conductor
    assert "Checkpoint" in conductor
    assert "Total onboard" in conductor
    assert "total_onboard" in conductor_js
    assert "stopover-type" in conductor_js
    assert "checkpoint-alert" in conductor
    assert "No active trip" in conductor or "active trip" in conductor.lower()

    assert "Separate maintenance-department tablet" in maintenance
    assert "Fleet Efficiency &amp; Financial Control" in maintenance
    assert "service roster" in maintenance.lower()
    assert "tire" in maintenance.lower()
    assert "brake" in maintenance.lower()
    assert "mechanical" in maintenance.lower()
    assert "invoice" in maintenance.lower()
    assert "accounting" in maintenance.lower()
    assert "trial balance" in maintenance.lower()
    assert "safety" in maintenance.lower()
    assert "approval" in maintenance.lower()
    assert "conditional" in maintenance.lower()
    assert "unknown" in maintenance.lower()
    assert "X-Role" in maintenance_js
    assert "no_AI_ledger" not in maintenance_js

    assert "Accounting" in admin

    combined = "\n".join([customer, customer_js, conductor, conductor_js, maintenance, maintenance_js, admin])
    for secret_marker in ["AKIA", "PRIVATE KEY", "password=", "api_key=", "sk-live", "sk-test", "card-number", "card_number", "cardNumber", "CVV"]:
        if secret_marker == "CVV":
            # CVV must not be requested; explicitly saying it isn't requested is safe.
            lowered = combined.lower()
            assert 'id="cvv"' not in lowered
            assert 'name="cvv"' not in lowered
            assert 'id="cvc"' not in lowered
            assert 'name="cvc"' not in lowered
            continue
        assert secret_marker not in combined


def test_customer_booking_reference_style_and_query_params() -> None:
    customer = (ROOT / "apps" / "customer" / "index.html").read_text()
    customer_js = (ROOT / "apps" / "customer" / "app.js").read_text()
    combined = customer + customer_js
    for required in [
        "booking-origin",
        "booking-destination",
        "booking-date",
        "EDSA Cubao",
        "origin",
        "date",
        "Search trips",
        "Select trip",
        "Passenger details",
        "Payment",
        "Show seats",
        "Select your seat",
        "Pick up",
        "Drop off",
        "Fare per seat",
        "Total fare",
        "Bus type",
        "Trip code",
        "Seats left",
        "Proceed",
        "QR ticket",
        "trip-results",
        "seat-map",
        "booking-steps",
        "renderTripCard",
        "renderSeatSelection",
        "renderPassengerStep",
        "renderPaymentStep",
        "renderConfirmation",
    ]:
        assert required in combined
    assert "params.get('origin')" in customer_js
    assert "params.get('date')" in customer_js
    assert 'value="EDSA Cubao"' in customer
    assert "No card number, CVV" in customer_js or "No card number, CVV" in customer


def test_mobile_flutter_app_is_customer_only_and_no_production() -> None:
    mobile = (ROOT / "apps" / "mobile").resolve()
    main = (mobile / "lib" / "main.dart").read_text()
    booking = (mobile / "lib" / "customer_booking.dart").read_text()
    bus_map = (mobile / "lib" / "bus_map.dart").read_text()
    api = (mobile / "lib" / "api_service.dart").read_text()
    pubspec = (mobile / "pubspec.yaml").read_text()
    readme = (mobile / "README.md").read_text()
    assert "Customer" in main and "Map" in main and "Track" in main
    assert "label: 'Conductor'" not in main and "label: 'Maintenance'" not in main
    assert "Geolocator" in bus_map
    assert "MobileScanner" not in main
    assert "QrImageView" in booking
    assert "Customer booking" in readme and "live bus map" in readme
    assert "X-Role" in api
    assert "qr_flutter" in pubspec
    assert "validated" in readme.lower()
    assert "not release-signed" in readme.lower()
    assert "production secrets" in readme.lower() or "no production secrets" in readme.lower()

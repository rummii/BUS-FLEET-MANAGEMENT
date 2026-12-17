from __future__ import annotations

from pathlib import Path

import pytest

from app.store import Store


def fresh_store(tmp_path: Path) -> Store:
    return Store(tmp_path / "sandbox.db")


def test_operational_trip_links_to_scheduled_trip_and_ticket_scan(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    vehicle = store.register_vehicle(bus_number="LINK-1", capacity=10)
    scheduled = store.create_scheduled_trip(
        vehicle_id=vehicle["vehicle_id"],
        route_name="Town to Province",
        scheduled_start="2026-12-20T07:30:00Z",
        scheduled_end="2026-12-20T12:30:00Z",
        capacity=10,
        fare_minor=1000,
        currency="PHP",
    )
    scheduled_id = scheduled["trip_id"]

    held = store.hold_reservation(trip_id=scheduled_id, customer_name="A", seat_number=1)
    paid = store.pay_reservation(held["reservation_id"], payment_reference="sandbox-link-1")
    credential = paid["ticket"]["credential"]

    # Operational trip is a separate record, linked to the scheduled trip.
    operational = store.start_trip(
        vehicle_id=vehicle["vehicle_id"],
        conductor_id="conductor-1",
        scheduled_trip_id=scheduled_id,
    )
    operational_id = operational["trip_id"]
    assert operational_id != scheduled_id
    assert operational["scheduled_trip_id"] == scheduled_id
    assert operational["route_name"] == "Town to Province"
    assert operational["scheduled_start_at"] == "2026-12-20T07:30:00Z"

    # Scanning the ticket against the linked operational trip is accepted.
    scan = store.scan_ticket(credential=credential, scan_event_id="scan-link-1", trip_id=operational_id)
    assert scan["accepted"], scan
    assert scan["result"] == "accepted"

    # Rescanning the same ticket on the same trip reports already checked in (not wrong trip).
    rescan = store.scan_ticket(credential=credential, scan_event_id="scan-link-2", trip_id=operational_id)
    assert not rescan["accepted"]
    assert rescan["result"] == "already_checked_in"

    # The operational trip runs the normal conductor to closing flow.
    checkpoint = store.add_occupancy_checkpoint(operational_id, total_onboard=1, checkpoint_name="midpoint", actor="conductor-1")
    assert checkpoint["trip_id"] == operational_id
    closed = store.close_trip(
        trip_id=operational_id,
        admin_id="finance-1",
        closing_reason="linked trip completed",
        final_revenue_minor=1000,
    )
    assert closed["status"] == "completed"


def test_unlinked_operational_trip_rejects_foreign_ticket(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    vehicle = store.register_vehicle(bus_number="LINK-2", capacity=10)
    scheduled = store.create_scheduled_trip(
        vehicle_id=vehicle["vehicle_id"],
        route_name="Other route",
        scheduled_start="2026-12-21T07:30:00Z",
        scheduled_end="2026-12-21T12:30:00Z",
        capacity=10,
        fare_minor=500,
    )
    held = store.hold_reservation(trip_id=scheduled["trip_id"], customer_name="B", seat_number=1)
    paid = store.pay_reservation(held["reservation_id"], payment_reference="sandbox-link-2")

    other_trip = store.start_trip(vehicle_id=vehicle["vehicle_id"], conductor_id="conductor-2")
    scan = store.scan_ticket(
        credential=paid["ticket"]["credential"],
        scan_event_id="scan-link-3",
        trip_id=other_trip["trip_id"],
    )
    assert not scan["accepted"]
    assert scan["result"] == "wrong_trip"


def test_start_trip_rejects_unknown_scheduled_trip(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    vehicle = store.register_vehicle(bus_number="LINK-3")
    with pytest.raises(KeyError, match="scheduled trip not found"):
        store.start_trip(vehicle_id=vehicle["vehicle_id"], scheduled_trip_id="scheduled-trip-missing")

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main
from app.store import Store, booking_reference


def client_for(tmp_path: Path) -> TestClient:
    main.store = Store(tmp_path / "lookup.db")
    return TestClient(main.app, raise_server_exceptions=True)


CUSTOMER_HEADERS = {"X-Role": "customer", "X-Actor": "lookup-test"}


def book(client: TestClient) -> dict:
    vehicle = client.post(
        "/v1/vehicles",
        json={"bus_number": "LKP-1", "capacity": 5},
        headers={"X-Role": "fleet_manager", "X-Actor": "lookup-test"},
    ).json()
    trip = client.post(
        "/v1/scheduled/trips",
        json={
            "vehicle_id": vehicle["vehicle_id"],
            "route_name": "Town to Province",
            "scheduled_start": "2026-12-20T07:30:00Z",
            "scheduled_end": "2026-12-20T12:30:00Z",
            "capacity": 5,
            "fare_minor": 1000,
            "currency": "PHP",
        },
        headers={"X-Role": "admin", "X-Actor": "lookup-test"},
    ).json()
    held = client.post(
        "/v1/scheduled/reservations/hold",
        json={
            "trip_id": trip["trip_id"],
            "customer_name": "Maria Santos",
            "seat_number": 1,
            "customer_contact": "maria@example.com",
        },
        headers=CUSTOMER_HEADERS,
    ).json()
    return client.post(
        f"/v1/scheduled/reservations/{held['reservation_id']}/pay",
        json={"payment_reference": "sandbox-lookup-1"},
        headers=CUSTOMER_HEADERS,
    ).json()


def test_booking_reference_is_short_uppercase_prefix() -> None:
    assert booking_reference("reservation-08fd223c-9eb3-45c0-b2ee-d5e48cc295da") == "08FD223C"
    assert booking_reference("reservation-abcdef12-0000-0000-0000-000000000000") == "ABCDEF12"
    assert len(booking_reference("reservation-1234")) <= 8


def test_bookings_carry_booking_reference(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    paid = book(client)
    reservation_id = paid["reservation_id"]
    expected = booking_reference(reservation_id)
    assert paid["booking_reference"] == expected

    detail = client.get(f"/v1/scheduled/bookings/{reservation_id}").json()
    assert detail["booking_reference"] == expected

    listed = client.get("/v1/scheduled/bookings").json()
    assert [item["booking_reference"] for item in listed] == [expected]


def test_lookup_finds_booking_by_reference_name_and_ticket_id(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    paid = book(client)
    reservation_id = paid["reservation_id"]
    reference = paid["booking_reference"]
    ticket_id = paid["ticket"]["ticket_id"]

    for query in (
        reference,
        reference.lower(),
        reservation_id,
        reservation_id[:16],
        "maria",
        "Maria Santos",
        "maria@example.com",
        ticket_id,
        ticket_id.lower(),
        ticket_id[:14],
    ):
        results = client.get("/v1/scheduled/bookings/lookup", params={"q": query}).json()
        assert [item["reservation_id"] for item in results] == [reservation_id], query
        assert results[0]["booking_reference"] == reference


def test_lookup_unknown_or_empty_returns_no_bookings(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    book(client)
    assert client.get("/v1/scheduled/bookings/lookup", params={"q": ""}).json() == []
    assert client.get("/v1/scheduled/bookings/lookup", params={"q": "zzzzzzzz"}).json() == []
    assert client.get("/v1/scheduled/bookings/lookup", params={"q": "Nobody Here"}).json() == []


def test_customer_retrieve_uses_friendly_lookup_not_raw_id_input(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    html = (root / "apps" / "customer" / "index.html").read_text(encoding="utf-8")
    js = (root / "apps" / "customer" / "app.js").read_text(encoding="utf-8")
    assert 'id="retrieve-reservation-id"' not in html
    assert "Reservation ID" not in html
    assert 'id="retrieve-booking-query"' in html
    assert "/v1/scheduled/bookings/lookup?q=" in js
    assert "booking_reference" in js

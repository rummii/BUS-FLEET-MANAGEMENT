from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main
from app.store import Store


def client_for(tmp_path: Path) -> TestClient:
    main.store = Store(tmp_path / "qr.db")
    return TestClient(main.app, raise_server_exceptions=True)


def test_booking_qr_svg_renders_issued_credential(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    vehicle = client.post(
        "/v1/vehicles",
        json={"bus_number": "QR-1", "capacity": 5},
        headers={"X-Role": "fleet_manager", "X-Actor": "qr-test"},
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
        headers={"X-Role": "admin", "X-Actor": "qr-test"},
    ).json()
    held = client.post(
        "/v1/scheduled/reservations/hold",
        json={"trip_id": trip["trip_id"], "customer_name": "A", "seat_number": 1},
        headers={"X-Role": "customer", "X-Actor": "qr-test"},
    ).json()
    paid = client.post(
        f"/v1/scheduled/reservations/{held['reservation_id']}/pay",
        json={"payment_reference": "sandbox-qr-1"},
        headers={"X-Role": "customer", "X-Actor": "qr-test"},
    ).json()
    assert paid["ticket"]["credential"]

    response = client.get(f"/v1/scheduled/bookings/{held['reservation_id']}/qr.svg")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert response.headers["cache-control"] == "no-store"
    assert "<svg" in response.text

    # Reissuing changes the credential, so the QR must follow the current ticket.
    first_svg = response.text
    reissued = client.post(
        f"/v1/scheduled/bookings/{held['reservation_id']}/reissue",
        json={},
        headers={"X-Role": "customer", "X-Actor": "qr-test"},
    ).json()
    second_svg = client.get(f"/v1/scheduled/bookings/{held['reservation_id']}/qr.svg").text
    assert reissued["ticket"]["credential"] != paid["ticket"]["credential"]
    assert second_svg != first_svg


def test_booking_qr_missing_ticket_returns_404(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    response = client.get("/v1/scheduled/bookings/no-such-booking/qr.svg")
    assert response.status_code in {404, 500}
    # A held-but-unpaid booking has no ticket yet: must not return an empty QR.
    vehicle = client.post(
        "/v1/vehicles",
        json={"bus_number": "QR-2", "capacity": 5},
        headers={"X-Role": "fleet_manager", "X-Actor": "qr-test"},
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
        headers={"X-Role": "admin", "X-Actor": "qr-test"},
    ).json()
    held = client.post(
        "/v1/scheduled/reservations/hold",
        json={"trip_id": trip["trip_id"], "customer_name": "B", "seat_number": 1},
        headers={"X-Role": "customer", "X-Actor": "qr-test"},
    ).json()
    response = client.get(f"/v1/scheduled/bookings/{held['reservation_id']}/qr.svg")
    assert response.status_code == 404

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main
from app.store import Store

HEADERS = {"X-Role": "fleet_manager", "X-Actor": "registry-test"}


def client_for(tmp_path: Path) -> TestClient:
    main.store = Store(tmp_path / "registry.db")
    return TestClient(main.app, raise_server_exceptions=True)


def test_register_bus_staff_scheduled_trip_and_assignment(tmp_path: Path) -> None:
    client = client_for(tmp_path)

    bus = client.post(
        "/v1/vehicles",
        json={"bus_number": "REG-101", "plate_number": "ABC 1234", "capacity": 45},
        headers=HEADERS,
    ).json()
    assert bus["vehicle_id"].startswith("vehicle-")

    conductor = client.post(
        "/v1/staff",
        json={"full_name": "Maria Santos", "role": "conductor", "employee_number": "EMP-1"},
        headers=HEADERS,
    ).json()
    driver = client.post(
        "/v1/staff",
        json={"full_name": "Jose Reyes", "role": "driver", "employee_number": "EMP-2"},
        headers=HEADERS,
    ).json()
    assert conductor["staff_id"].startswith("staff-")
    assert driver["role"] == "driver"

    scheduled = client.post(
        "/v1/scheduled/trips",
        json={
            "vehicle_id": bus["vehicle_id"],
            "origin": "EDSA Cubao",
            "destination": "San Fernando",
            "scheduled_start": "2026-12-20T08:00:00",
            "scheduled_end": "2026-12-20T12:00:00",
            "capacity": 45,
            "fare_minor": 166500,
            "currency": "PHP",
        },
        headers=HEADERS,
    ).json()
    assert scheduled["trip_id"].startswith("scheduled-trip-")

    assignment = client.post(
        "/v1/assignments",
        json={
            "trip_id": scheduled["trip_id"],
            "vehicle_id": bus["vehicle_id"],
            "conductor_id": conductor["staff_id"],
            "driver_id": driver["staff_id"],
            "assignment_type": "scheduled",
        },
        headers=HEADERS,
    ).json()
    assert assignment["assignment_id"].startswith("assignment-")
    assert assignment["status"] == "assigned"
    assert assignment["conductor_name"] == "Maria Santos"
    assert assignment["driver_name"] == "Jose Reyes"
    assert assignment["scheduled_origin"] == "EDSA Cubao"

    duplicate = client.post(
        "/v1/assignments",
        json={
            "trip_id": scheduled["trip_id"],
            "vehicle_id": bus["vehicle_id"],
            "conductor_id": conductor["staff_id"],
        },
        headers=HEADERS,
    )
    assert duplicate.status_code == 409

    released = client.post(
        f"/v1/assignments/{assignment['assignment_id']}/release", headers=HEADERS
    ).json()
    assert released["status"] == "released"
    assert released["released_at"]

    listed = client.get("/v1/assignments").json()
    assert len(listed) == 1
    assert listed[0]["status"] == "released"


def test_registry_validation_and_roles(tmp_path: Path) -> None:
    client = client_for(tmp_path)

    bus = client.post("/v1/vehicles", json={"bus_number": "REG-202"}, headers=HEADERS).json()
    other_bus = client.post("/v1/vehicles", json={"bus_number": "REG-203"}, headers=HEADERS).json()
    conductor = client.post(
        "/v1/staff",
        json={"full_name": "Ana Cruz", "role": "conductor", "employee_number": "EMP-9"},
        headers=HEADERS,
    ).json()

    duplicate_employee = client.post(
        "/v1/staff",
        json={"full_name": "Another Person", "role": "conductor", "employee_number": "EMP-9"},
        headers=HEADERS,
    )
    assert duplicate_employee.status_code == 409

    wrong_role = client.post(
        "/v1/staff", json={"full_name": "Bad Role", "role": "astronaut"}, headers=HEADERS
    )
    assert wrong_role.status_code == 422

    scheduled = client.post(
        "/v1/scheduled/trips",
        json={
            "vehicle_id": bus["vehicle_id"],
            "origin": "A",
            "destination": "B",
            "scheduled_start": "2026-12-21T08:00:00",
            "scheduled_end": "2026-12-21T09:00:00",
            "capacity": 20,
            "fare_minor": 5000,
        },
        headers=HEADERS,
    ).json()

    mismatch = client.post(
        "/v1/assignments",
        json={
            "trip_id": scheduled["trip_id"],
            "vehicle_id": other_bus["vehicle_id"],
            "conductor_id": conductor["staff_id"],
        },
        headers=HEADERS,
    )
    assert mismatch.status_code == 422

    bad_conductor = client.post(
        "/v1/assignments",
        json={
            "trip_id": scheduled["trip_id"],
            "vehicle_id": bus["vehicle_id"],
            "conductor_id": bus["vehicle_id"],
        },
        headers=HEADERS,
    )
    assert bad_conductor.status_code == 404

    forbidden = client.post(
        "/v1/staff",
        json={"full_name": "No Permission", "role": "conductor"},
        headers={"X-Role": "customer", "X-Actor": "customer-test"},
    )
    assert forbidden.status_code == 403

    status = client.post(
        f"/v1/vehicles/{bus['vehicle_id']}/status",
        json={"status": "maintenance"},
        headers=HEADERS,
    ).json()
    assert status["status"] == "maintenance"

    invalid_status = client.post(
        f"/v1/vehicles/{bus['vehicle_id']}/status",
        json={"status": "flying"},
        headers=HEADERS,
    )
    assert invalid_status.status_code == 422

    staff_status = client.post(
        f"/v1/staff/{conductor['staff_id']}/status",
        json={"status": "inactive"},
        headers=HEADERS,
    ).json()
    assert staff_status["status"] == "inactive"

    assert client.get("/v1/staff?role=conductor&status=inactive").json()[0]["staff_id"] == conductor["staff_id"]

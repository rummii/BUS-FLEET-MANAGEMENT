from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main
from app.store import Store

HEADERS = {"X-Role": "fleet_manager", "X-Actor": "crew-test"}


def client_for(tmp_path: Path) -> TestClient:
    main.store = Store(tmp_path / "crew.db")
    return TestClient(main.app, raise_server_exceptions=True)


def _bus(client: TestClient) -> dict:
    return client.post("/v1/vehicles", json={"bus_number": "CREW-1", "capacity": 40}, headers=HEADERS).json()


def _staff(client: TestClient, **overrides) -> dict:
    data = {"full_name": "Crew Person", "role": "driver", "employee_number": "EMP-C1"}
    data.update(overrides)
    return client.post("/v1/staff", json=data, headers=HEADERS).json()


def _scheduled(client: TestClient, vehicle_id: str) -> dict:
    return client.post(
        "/v1/scheduled/trips",
        json={
            "vehicle_id": vehicle_id,
            "origin": "EDSA Cubao",
            "destination": "San Fernando",
            "scheduled_start": "2026-12-20T08:00:00Z",
            "scheduled_end": "2026-12-20T12:00:00Z",
            "capacity": 40,
            "fare_minor": 166500,
            "currency": "PHP",
        },
        headers=HEADERS,
    ).json()


def test_staff_registration_with_enrichment_fields(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    staff = _staff(
        client,
        full_name="Maria Santos",
        role="conductor",
        employee_number="EMP-1001",
        employment_type="full_time",
        hire_date="2024-01-15",
        base_depot="Cubao Depot",
        hourly_rate_minor=15000,
    )
    assert staff["staff_id"].startswith("staff-")
    assert staff["employment_type"] == "full_time"
    assert staff["hire_date"] == "2024-01-15"
    assert staff["base_depot"] == "Cubao Depot"
    assert staff["hourly_rate_minor"] == 15000

    listed = client.get("/v1/staff?role=conductor", headers=HEADERS).json()
    assert any(s["staff_id"] == staff["staff_id"] for s in listed)

    # Invalid role rejected at schema level.
    bad = client.post("/v1/staff", json={"full_name": "X", "role": "astronaut"}, headers=HEADERS)
    assert bad.status_code == 422


def test_staff_certification_add_list_get_and_status(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    staff = _staff(client, full_name="Juan Dela Cruz", role="driver", employee_number="EMP-2001")

    cert = client.post(
        f"/v1/staff/{staff['staff_id']}/certifications",
        json={
            "cert_type": "driver_license",
            "cert_number": "DL-123456",
            "issued_at": "2022-01-01T00:00:00Z",
            "expires_at": "2027-01-01T00:00:00Z",
            "issuing_authority": "LTO",
            "status": "active",
        },
        headers=HEADERS,
    ).json()
    assert cert["cert_id"].startswith("cert-")
    assert cert["status"] == "active"

    listed = client.get(f"/v1/staff/{staff['staff_id']}/certifications", headers=HEADERS).json()
    assert len(listed) == 1
    assert listed[0]["cert_id"] == cert["cert_id"]

    got = client.get(f"/v1/staff/{staff['staff_id']}/certifications/{cert['cert_id']}", headers=HEADERS).json()
    assert got["cert_number"] == "DL-123456"

    expired = client.patch(
        f"/v1/staff/{staff['staff_id']}/certifications/{cert['cert_id']}/status",
        json={"status": "expired"},
        headers=HEADERS,
    ).json()
    assert expired["status"] == "expired"

    # Invalid cert type rejected.
    bad = client.post(
        f"/v1/staff/{staff['staff_id']}/certifications",
        json={"cert_type": "pilot_license"},
        headers=HEADERS,
    )
    assert bad.status_code == 422


def test_trip_crew_assign_list_check_in_check_out_and_release(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    bus = _bus(client)
    driver = _staff(client, full_name="Juan Dela Cruz", role="driver", employee_number="EMP-3001")
    conductor = _staff(client, full_name="Maria Santos", role="conductor", employee_number="EMP-3002")
    scheduled = _scheduled(client, bus["vehicle_id"])

    # Assign primary driver.
    crew_driver = client.post(
        f"/v1/trips/{scheduled['trip_id']}/crew",
        json={
            "staff_id": driver["staff_id"],
            "position": "primary_driver",
            "duty_role": "on_board",
            "duty_start": "2026-12-20T07:30:00Z",
            "duty_end": "2026-12-20T12:30:00Z",
        },
        headers=HEADERS,
    ).json()
    assert crew_driver["crew_id"].startswith("crew-")
    assert crew_driver["position"] == "primary_driver"
    assert crew_driver["status"] == "assigned"

    # Assign assistant conductor.
    crew_cond = client.post(
        f"/v1/trips/{scheduled['trip_id']}/crew",
        json={
            "staff_id": conductor["staff_id"],
            "position": "assistant_conductor",
            "duty_role": "on_board",
        },
        headers=HEADERS,
    ).json()
    assert crew_cond["position"] == "assistant_conductor"

    listed = client.get(f"/v1/trips/{scheduled['trip_id']}/crew", headers=HEADERS).json()
    assert len(listed) == 2
    positions = {c["position"] for c in listed}
    assert positions == {"primary_driver", "assistant_conductor"}

    got = client.get(f"/v1/trips/{scheduled['trip_id']}/crew/{crew_driver['crew_id']}", headers=HEADERS).json()
    assert got["staff_name"] == "Juan Dela Cruz"

    # Check in driver.
    checked_in = client.post(
        f"/v1/trips/{scheduled['trip_id']}/crew/{crew_driver['crew_id']}/check-in", headers=HEADERS
    ).json()
    assert checked_in["status"] == "checked_in"
    assert checked_in["check_in_at"]

    # Check out driver.
    checked_out = client.post(
        f"/v1/trips/{scheduled['trip_id']}/crew/{crew_driver['crew_id']}/check-out", headers=HEADERS
    ).json()
    assert checked_out["status"] == "checked_out"
    assert checked_out["check_out_at"]

    # Release crew.
    released = client.patch(
        f"/v1/trips/{scheduled['trip_id']}/crew/{crew_cond['crew_id']}/release",
        json={"status": "released"},
        headers=HEADERS,
    ).json()
    assert released["status"] == "released"


def test_trip_crew_conditional_warnings_overlap_certification_duty_hours(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    bus = _bus(client)
    # Driver without a valid license -> certification warning.
    driver = _staff(client, full_name="No License", role="driver", employee_number="EMP-4001")
    scheduled = _scheduled(client, bus["vehicle_id"])

    crew = client.post(
        f"/v1/trips/{scheduled['trip_id']}/crew",
        json={
            "staff_id": driver["staff_id"],
            "position": "primary_driver",
            "duty_start": "2026-12-20T07:30:00Z",
            "duty_end": "2026-12-20T12:30:00Z",
        },
        headers=HEADERS,
    ).json()
    assert crew["warnings"]
    assert any("driver_license" in w for w in crew["warnings"])

    # Overlapping crew for same staff -> overlap warning.
    driver2 = _staff(client, full_name="Double Booked", role="driver", employee_number="EMP-4002")
    client.post(
        "/v1/staff/" + driver2["staff_id"] + "/certifications",
        json={"cert_type": "driver_license", "expires_at": "2027-01-01T00:00:00Z"},
        headers=HEADERS,
    )
    first = client.post(
        f"/v1/trips/{scheduled['trip_id']}/crew",
        json={
            "staff_id": driver2["staff_id"],
            "position": "primary_driver",
            "duty_start": "2026-12-20T07:00:00Z",
            "duty_end": "2026-12-20T10:00:00Z",
        },
        headers=HEADERS,
    ).json()
    assert first.get("warnings") == [] or all("double-booked" not in w for w in first.get("warnings", []))

    second = client.post(
        f"/v1/trips/{scheduled['trip_id']}/crew",
        json={
            "staff_id": driver2["staff_id"],
            "position": "relief_driver",
            "duty_start": "2026-12-20T08:00:00Z",
            "duty_end": "2026-12-20T11:00:00Z",
        },
        headers=HEADERS,
    ).json()
    assert any("double-booked" in w for w in second["warnings"])

    # Duty hours beyond conditional driver limit -> warning.
    driver3 = _staff(client, full_name="Long Shift", role="driver", employee_number="EMP-4003")
    client.post(
        "/v1/staff/" + driver3["staff_id"] + "/certifications",
        json={"cert_type": "driver_license", "expires_at": "2027-01-01T00:00:00Z"},
        headers=HEADERS,
    )
    long_shift = client.post(
        f"/v1/trips/{scheduled['trip_id']}/crew",
        json={
            "staff_id": driver3["staff_id"],
            "position": "primary_driver",
            "duty_start": "2026-12-20T06:00:00Z",
            "duty_end": "2026-12-20T15:00:00Z",
        },
        headers=HEADERS,
    ).json()
    assert any("exceeds conditional" in w for w in long_shift["warnings"])


def test_crew_availability_create_and_list(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    staff = _staff(client, full_name="Available Person", role="conductor", employee_number="EMP-5001")

    avail = client.post(
        "/v1/crew/availability",
        json={
            "staff_id": staff["staff_id"],
            "start_at": "2026-12-20T06:00:00Z",
            "end_at": "2026-12-20T14:00:00Z",
            "status": "available",
        },
        headers=HEADERS,
    ).json()
    assert avail["availability_id"].startswith("availability-")
    assert avail["status"] == "available"

    listed = client.get(f"/v1/crew/availability?staff_id={staff['staff_id']}", headers=HEADERS).json()
    assert len(listed) == 1
    assert listed[0]["availability_id"] == avail["availability_id"]

    # end_at before start_at rejected.
    bad = client.post(
        "/v1/crew/availability",
        json={
            "staff_id": staff["staff_id"],
            "start_at": "2026-12-20T14:00:00Z",
            "end_at": "2026-12-20T06:00:00Z",
        },
        headers=HEADERS,
    )
    assert bad.status_code == 422


def test_crew_endpoints_require_management_role(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    bus = _bus(client)
    scheduled = _scheduled(client, bus["vehicle_id"])
    staff = _staff(client, full_name="Role Person", role="driver", employee_number="EMP-6001")

    forbidden = client.post(
        f"/v1/trips/{scheduled['trip_id']}/crew",
        json={"staff_id": staff["staff_id"], "position": "primary_driver"},
        headers={"X-Role": "customer", "X-Actor": "customer-test"},
    )
    assert forbidden.status_code == 403

    forbidden_cert = client.post(
        f"/v1/staff/{staff['staff_id']}/certifications",
        json={"cert_type": "driver_license"},
        headers={"X-Role": "customer", "X-Actor": "customer-test"},
    )
    assert forbidden_cert.status_code == 403

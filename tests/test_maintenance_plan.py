from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main
from app.store import Store

HEADERS = {"X-Role": "fleet_manager", "X-Actor": "maint-test"}


def client_for(tmp_path: Path) -> TestClient:
    main.store = Store(tmp_path / "maint.db")
    return TestClient(main.app, raise_server_exceptions=True)


def _bus(client: TestClient) -> dict:
    return client.post("/v1/vehicles", json={"bus_number": "MAINT-1", "capacity": 40}, headers=HEADERS).json()


def test_maintenance_plan_register_list_get_and_update(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    bus = _bus(client)

    plan = client.post(
        f"/v1/vehicles/{bus['vehicle_id']}/maintenance-plan",
        json={
            "bus_type": "standard",
            "manufacturer": "Volvo",
            "model": "B7RLE",
            "year": 2020,
            "current_odometer_km": 45000.0,
            "current_engine_hours": 1800.0,
            "last_service_at": "2026-01-15T00:00:00Z",
            "last_service_odometer_km": 40000.0,
            "last_service_engine_hours": 1600.0,
            "oil_change_interval_km": 5000.0,
            "oil_change_interval_hours": 200.0,
            "oil_change_interval_days": 90,
            "service_interval_km": 10000.0,
            "service_interval_days": 180,
            "tire_rotation_interval_km": 8000.0,
            "brake_inspection_interval_km": 12000.0,
            "notes": "Onboarded from dealer records",
        },
        headers=HEADERS,
    ).json()
    assert plan["plan_id"].startswith("plan-")
    assert plan["bus_type"] == "standard"
    assert plan["current_odometer_km"] == 45000.0
    # Due km should be current + interval
    assert plan["next_oil_change_due_km"] == 50000.0
    assert plan["next_service_due_km"] == 55000.0
    assert plan["next_tire_rotation_due_km"] == 53000.0
    assert plan["next_brake_inspection_due_km"] == 57000.0

    # Get single plan
    got = client.get(f"/v1/vehicles/{bus['vehicle_id']}/maintenance-plan", headers=HEADERS).json()
    assert got["plan_id"] == plan["plan_id"]

    # List plans
    listed = client.get(f"/v1/vehicles/{bus['vehicle_id']}/maintenance-plans", headers=HEADERS).json()
    assert len(listed) == 1

    # Update odometer (simulates new reading)
    updated = client.patch(
        f"/v1/maintenance-plans/{plan['plan_id']}",
        json={"current_odometer_km": 47000.0},
        headers=HEADERS,
    ).json()
    assert updated["current_odometer_km"] == 47000.0

    # Invalid bus type rejected
    bad = client.post(
        f"/v1/vehicles/{bus['vehicle_id']}/maintenance-plan",
        json={"bus_type": "flying_bus"},
        headers=HEADERS,
    )
    assert bad.status_code == 422


def test_maintenance_plan_schedule_report(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    bus = _bus(client)

    plan = client.post(
        f"/v1/vehicles/{bus['vehicle_id']}/maintenance-plan",
        json={
            "bus_type": "standard",
            "current_odometer_km": 45000.0,
            "oil_change_interval_km": 5000.0,
            "service_interval_km": 10000.0,
            "tire_rotation_interval_km": 8000.0,
            "brake_inspection_interval_km": 12000.0,
        },
        headers=HEADERS,
    ).json()

    report = client.post(
        f"/v1/vehicles/{bus['vehicle_id']}/maintenance-schedule-report",
        json={"plan_id": plan["plan_id"], "currency": "PHP"},
        headers=HEADERS,
    ).json()
    assert report["plan_id"] == plan["plan_id"]
    assert report["vehicle_id"] == bus["vehicle_id"]
    assert report["bus_type"] == "standard"
    assert "headline" in report
    assert "summary" in report
    assert report["summary"]["total_service_types"] == 5
    assert "sections" in report
    assert report["sections"][0]["title"] == "Maintenance Schedule"
    assert len(report["sections"][0]["items"]) == 5

    # Oil change should be due soon (45000 + 5000 = 50000 due, current 45000, 5000 remaining)
    oil_item = report["sections"][0]["items"][0]
    assert oil_item["label"] == "Oil change"
    assert oil_item["status"] == "ok"  # 5000 km remaining > 1000

    # Findings should exist
    assert report["findings"]
    assert any(f["code"] == "maintenance_plan_conditional" for f in report["findings"])
    assert report["disclaimer"]  # disclaimer present

    # Raw plan carried through
    assert report["raw"]["plan_id"] == plan["plan_id"]


def test_service_reminders_crud_and_list(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    bus = _bus(client)
    plan = client.post(
        f"/v1/vehicles/{bus['vehicle_id']}/maintenance-plan",
        json={
            "bus_type": "standard",
            "current_odometer_km": 45000.0,
            "oil_change_interval_km": 5000.0,
        },
        headers=HEADERS,
    ).json()

    reminder = client.post(
        f"/v1/vehicles/{bus['vehicle_id']}/maintenance-reminders",
        json={
            "plan_id": plan["plan_id"],
            "reminder_type": "oil_change",
            "description": "Oil change due at 50000 km",
            "due_odometer_km": 50000.0,
            "current_odometer_km_at_creation": 45000.0,
            "notes": "First oil change after onboarding",
        },
        headers=HEADERS,
    ).json()
    assert reminder["reminder_id"].startswith("reminder-")
    assert reminder["reminder_type"] == "oil_change"
    assert reminder["status"] == "pending"
    assert reminder["km_remaining"] == 5000.0

    # List reminders for vehicle
    listed = client.get(f"/v1/vehicles/{bus['vehicle_id']}/maintenance-reminders", headers=HEADERS).json()
    assert len(listed) == 1
    assert listed[0]["reminder_id"] == reminder["reminder_id"]

    # Get single reminder
    got = client.get(f"/v1/maintenance-reminders/{reminder['reminder_id']}", headers=HEADERS).json()
    assert got["reminder_id"] == reminder["reminder_id"]

    # Update reminder status
    updated = client.patch(
        f"/v1/maintenance-reminders/{reminder['reminder_id']}",
        json={"status": "acknowledged", "acknowledged_by": "mechanic-1"},
        headers=HEADERS,
    ).json()
    assert updated["status"] == "acknowledged"
    assert updated["acknowledged_by"] == "mechanic-1"

    # List fleet-wide reminders
    fleet = client.get("/v1/fleet/maintenance-reminders", headers=HEADERS).json()
    assert len(fleet) == 1

    # Invalid reminder type rejected
    bad = client.post(
        f"/v1/vehicles/{bus['vehicle_id']}/maintenance-reminders",
        json={
            "reminder_type": "engine_rebuild",
            "description": "Bad type",
        },
        headers=HEADERS,
    )
    assert bad.status_code == 422


def test_maintenance_reminder_overdue_detection(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    bus = _bus(client)
    # Create plan with current odometer 45000, interval 5000 -> next due at 50000
    plan = client.post(
        f"/v1/vehicles/{bus['vehicle_id']}/maintenance-plan",
        json={
            "bus_type": "standard",
            "current_odometer_km": 45000.0,
            "oil_change_interval_km": 5000.0,
        },
        headers=HEADERS,
    ).json()
    assert plan["next_oil_change_due_km"] == 50000.0

    # Update odometer to 52000 -> now past due date of 50000
    updated = client.patch(
        f"/v1/maintenance-plans/{plan['plan_id']}",
        json={"current_odometer_km": 52000.0},
        headers=HEADERS,
    ).json()
    assert updated["current_odometer_km"] == 52000.0

    # Generate schedule report - oil change should be critical (due now)
    report = client.post(
        f"/v1/vehicles/{bus['vehicle_id']}/maintenance-schedule-report",
        json={"plan_id": plan["plan_id"]},
        headers=HEADERS,
    ).json()
    oil_item = report["sections"][0]["items"][0]
    assert oil_item["status"] == "critical"
    assert oil_item["display"] == "Due now"

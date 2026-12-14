"""Seed synthetic scheduled booking test trips in disposable sandbox only."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.store import Store  # noqa: E402

if os.getenv("BUS_FLEET_ENV", "sandbox") != "sandbox":
    raise SystemExit("Sandbox only")

store = Store(os.getenv("BUS_FLEET_DB", ROOT / "sandbox.db"))
vehicle = store.register_vehicle(bus_number="SANDBOX-BUS-1", capacity=45, vehicle_model="Synthetic test bus")
vehicle_id = vehicle["vehicle_id"]

trip = store.create_scheduled_trip(
    vehicle_id=vehicle_id,
    scheduled_start="2026-12-08T07:30:00Z",
    scheduled_end="2026-12-08T10:30:00Z",
    capacity=45,
    fare_minor=166500,
    currency="PHP",
    origin="EDSA Cubao",
    destination="San Fernando",
    route_name="EDSA Cubao to San Fernando",
    bus_type="Synthetic AC bus",
    trip_code="SANDBOX-001",
    operator="Synthetic sandbox operator",
    amenities=["Synthetic test only"],
)
print(trip)

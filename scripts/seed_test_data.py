"""Seed disposable synthetic sandbox data. No real passenger + conductor + payment + invoice + revenue + location."""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.store import Store  # noqa: E402

if os.getenv("BUS_FLEET_ENV", "sandbox") != "sandbox":
    raise SystemExit("Sandbox only")

store = Store(os.getenv("BUS_FLEET_DB", ROOT / "sandbox.db"))
vehicle = store.register_vehicle(bus_number="PROV-001", fleet_number="P001", capacity=30, vehicle_model="Test provincial bus", fuel_type="diesel")
vid = vehicle["vehicle_id"]
trip = store.start_trip(vehicle_id=vid, conductor_id="conductor-test", route_name="Sandbox provincial corridor", province="Test Province", occupancy_start=0)
now = datetime.now(timezone.utc)
start = now - timedelta(minutes=15)
end = start + timedelta(minutes=5)
store.record_location(vehicle_id=vid, trip_id=trip["trip_id"], latitude=1.0, longitude=1.0, timestamp=start.isoformat(), event_id="seed-location-1", accuracy_meters=10, source="synthetic")
store.add_stopover(
    trip["trip_id"], start_time=start.isoformat(), end_time=end.isoformat(), latitude=1.0001, longitude=1.0001, accuracy_meters=10,
    location_name="Synthetic village square", stopover_type="passenger_stop_confirmed", boarding=2, alighting=1, occupancy_before=1, occupancy_after=2,
    paying=1, free=1, revenue_minor=100, payment_type="cash", evidence_ids=["seed-location-1"], note="Synthetic sandbox test; no real person + payment + evidence",
)
store.register_component(vehicle_id=vid, component_type="tire", name="Synthetic FL tire", position="wheel_FL", inspection_required=True, safety_critical=True)
store.register_component(vehicle_id=vid, component_type="brake_pad", name="Synthetic front brake", position="front", inspection_required=True, safety_critical=True)
store.register_component(vehicle_id=vid, component_type="engine", name="Synthetic engine", inspection_required=True)
print("Seeded sandbox vehicle + trip + stopover + components", vid, trip["trip_id"])

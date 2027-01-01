"""Seed a rich synthetic demo dataset on first boot (empty database).

Used by cloud demo deployments: sandbox.db is not committed, so a fresh
deploy starts empty. This module fills it with clearly-synthetic data so
every screen — dashboard, departure board, live map, booking, reports —
has something honest to show. No real people, payments, or locations.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from .routemap import corridor_for, corridor_length_m, point_at_along_m


def seed_demo_if_empty(store: Any) -> bool:
    """Seed when there are no vehicles. Returns True if it seeded."""
    if os.getenv("BUS_FLEET_SEED_DEMO", "1").strip().lower() not in {"1", "true", "yes"}:
        return False
    if store.list_vehicles():
        return False

    now = datetime.now(timezone.utc)

    # --- fleet ---
    bus1 = store.register_vehicle(bus_number="PROV-101", plate_number="ABC-1234", fleet_number="P101", capacity=45, vehicle_model="Hino RK1J", fuel_type="diesel")
    bus2 = store.register_vehicle(bus_number="PROV-102", plate_number="DEF-5678", fleet_number="P102", capacity=45, vehicle_model="Hino RK1J", fuel_type="diesel")

    # --- scheduled trips (relative to now, so the departure board is alive) ---
    plans = [
        (bus1["vehicle_id"], "Cubao to Naga", "Cubao", "Legazpi", now + timedelta(minutes=40), now + timedelta(hours=12)),
        (bus1["vehicle_id"], "Cubao to Naga", "Cubao", "Legazpi", now + timedelta(hours=3), now + timedelta(hours=15)),
        (bus2["vehicle_id"], "EDSA Cubao to San Fernando", "EDSA Cubao", "San Fernando", now + timedelta(hours=6), now + timedelta(hours=8, minutes=30)),
        (bus1["vehicle_id"], "Cubao to Naga", "Cubao", "Legazpi", now + timedelta(days=1), now + timedelta(days=1, hours=12)),
    ]
    scheduled_ids: list[str] = []
    for vehicle_id, route, origin, dest, start, end in plans:
        created = store.create_scheduled_trip(
            vehicle_id=vehicle_id, route_name=route,
            scheduled_start=start.isoformat(), scheduled_end=end.isoformat(),
            capacity=45, fare_minor=88000, currency="PHP",
            origin=origin, destination=dest,
            bus_type="Air-conditioned provincial bus", operator="Provincial Transport (demo)",
        )
        scheduled_ids.append(created["trip_id"])

    # --- an active trip with a live bus on the road ---
    active_trip = store.start_trip(
        vehicle_id=bus2["vehicle_id"], conductor_id="conductor-demo-map",
        route_name="Cubao to Naga", trip_id="trip-demo-live",
        scheduled_trip_id=scheduled_ids[1],
    )
    corridor = corridor_for("Cubao to Naga")
    if corridor:
        total = corridor_length_m(corridor)
        along = total * 0.55
        speed = 45 / 3.6
        for i in range(4):
            age_s = (3 - i) * 60
            lat, lon, heading = point_at_along_m(corridor, max(0.0, along - speed * age_s))
            store.record_location(
                vehicle_id=bus2["vehicle_id"], trip_id=active_trip["trip_id"],
                latitude=lat, longitude=lon,
                timestamp=(now - timedelta(seconds=age_s)).isoformat(),
                heading_degrees=round(heading, 1), speed_meters_per_second=speed,
                accuracy_meters=8.0, source="demo_seed",
            )

    # --- a paid reservation + ticket so booking/revenue views have data ---
    try:
        store.hold_reservation(
            trip_id=scheduled_ids[0], customer_name="Demo Passenger",
            seat_number=1, customer_contact="demo@example.com",
            reservation_id="reservation-demo-1",
        )
        store.pay_reservation("reservation-demo-1", payment_reference="sandbox-demo-pay-1")
    except Exception:
        pass  # demo nicety only; a booking failure must never block boot

    print("[demo-seed] Seeded synthetic demo fleet, trips, live bus, booking")
    return True

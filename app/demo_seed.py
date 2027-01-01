"""Seed a rich synthetic demo dataset on first boot (empty database).

Used by the cloud demo deployment: sandbox.db is not committed, so every
fresh deploy starts empty. This module fills it with clearly-synthetic data so
every screen a client can open — departure board, route search, live bus
tracking, admin fleet map, bookings, QR ticket, revenue/reconciliation — has
something to show and test. No real people, payments, or locations.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from .demo_live import DEMO_LIVE_TRIP_PREFIX, advance_demo_positions
from .routemap import DEMO_ROUTES

DEMO_ROUTES_BY_NAME = {route["route_name"]: route for route in DEMO_ROUTES}

DEMO_BUSES = [
    {"bus_number": "PROV-101", "plate_number": "ABC-1234", "fleet_number": "P101", "capacity": 45, "vehicle_model": "Hino RK1J", "fuel_type": "diesel"},
    {"bus_number": "PROV-102", "plate_number": "DEF-5678", "fleet_number": "P102", "capacity": 45, "vehicle_model": "Hino RK1J", "fuel_type": "diesel"},
    {"bus_number": "PROV-103", "plate_number": "GHI-9012", "fleet_number": "P103", "capacity": 49, "vehicle_model": "Yutong ZK6122", "fuel_type": "diesel"},
    {"bus_number": "PROV-104", "plate_number": "JKL-3456", "fleet_number": "P104", "capacity": 45, "vehicle_model": "Daewoo BH120", "fuel_type": "diesel"},
    {"bus_number": "PROV-105", "plate_number": "MNO-7890", "fleet_number": "P105", "capacity": 29, "vehicle_model": "Hino RK2J", "fuel_type": "diesel"},
    {"bus_number": "PROV-106", "plate_number": "PQR-2345", "fleet_number": "P106", "capacity": 45, "vehicle_model": "Yutong ZK6122", "fuel_type": "diesel"},
]

DEMO_STAFF = [
    {"full_name": "Demo Conductor One", "role": "conductor", "employee_number": "EMP-C01"},
    {"full_name": "Demo Conductor Two", "role": "conductor", "employee_number": "EMP-C02"},
    {"full_name": "Demo Conductor Three", "role": "conductor", "employee_number": "EMP-C03"},
    {"full_name": "Demo Driver One", "role": "driver", "employee_number": "EMP-D01"},
    {"full_name": "Demo Driver Two", "role": "driver", "employee_number": "EMP-D02"},
    {"full_name": "Demo Driver Three", "role": "driver", "employee_number": "EMP-D03"},
]

# Seeded live buses: (scheduled route, bus index in DEMO_BUSES, conductor employee number)
DEMO_LIVE_TRIPS = [
    ("EDSA Cubao to Legazpi", 1, "EMP-C01"),
    ("EDSA Cubao to San Fernando", 0, "EMP-C02"),
    ("EDSA Cubao to Batangas", 2, "EMP-C03"),
    ("EDSA Cubao to Baguio", 5, "EMP-C01"),
    ("EDSA Cubao to Lucena", 4, "EMP-C02"),
    ("EDSA Cubao to Olongapo", 3, "EMP-C03"),
]


def seed_demo_if_empty(store: Any) -> bool:
    """Seed when there are no vehicles. Returns True if it seeded."""
    if os.getenv("BUS_FLEET_SEED_DEMO", "1").strip().lower() not in {"1", "true", "yes"}:
        return False
    if store.list_vehicles():
        return False

    now = datetime.now(timezone.utc)

    # --- fleet ---
    buses = []
    for bus in DEMO_BUSES:
        buses.append(store.register_vehicle(**bus))

    # --- staff (for assignments, conductor names, crew views) ---
    staff_by_employee: dict[str, dict[str, Any]] = {}
    for person in DEMO_STAFF:
        try:
            created = store.register_staff(**person)
            staff_by_employee[person["employee_number"]] = created
        except Exception as error:
            print(f"[demo-seed] staff skipped: {type(error).__name__}: {error}")

    # --- scheduled trips: 3 departures per route per day for the next 8 days ---
    # Spread through the day so the customer's "today" date rail always has
    # trips regardless of the client's timezone.
    trips_by_route: dict[str, list[dict[str, Any]]] = {}
    for day in range(8):
        for route in DEMO_ROUTES:
            for hour_offset in (2, 8, 15):
                start = now + timedelta(days=day, hours=hour_offset)
                end = start + timedelta(minutes=route["duration_minutes"])
                vehicle = buses[(day + hour_offset + len(route["route_name"])) % len(buses)]
                try:
                    created = store.create_scheduled_trip(
                        vehicle_id=vehicle["vehicle_id"],
                        route_name=route["route_name"],
                        scheduled_start=start.isoformat(),
                        scheduled_end=end.isoformat(),
                        capacity=vehicle["capacity"],
                        fare_minor=route["fare_minor"],
                        currency=route["currency"],
                        origin=route["origin"],
                        destination=route["destination"],
                        bus_type=route["bus_type"],
                        operator=route["operator"],
                        amenities=route["amenities"],
                    )
                    trips_by_route.setdefault(route["route_name"], []).append(created)
                except Exception as error:
                    print(f"[demo-seed] scheduled trip skipped: {type(error).__name__}: {error}")

    # --- a couple of completed, remitted trips so the revenue panels are not empty ---
    for index, (route_name, bus_index) in enumerate(
        [("EDSA Cubao to San Fernando", 3), ("EDSA Cubao to Batangas", 4)], start=1
    ):
        route = DEMO_ROUTES_BY_NAME[route_name]
        conductor = staff_by_employee.get(f"EMP-C0{index}") or {}
        try:
            trip = store.start_trip(
                vehicle_id=buses[bus_index]["vehicle_id"],
                conductor_id=conductor.get("staff_id") or f"conductor-demo-{index}",
                route_name=route_name,
                trip_id=f"trip-demo-completed-{index}",
                occupancy_start=10,
                actor="demo-seed",
            )
            trip_start = now - timedelta(hours=7 - index * 2)
            revenue_minor = 88000 if index == 1 else 54000
            store.add_stopover(
                trip["trip_id"],
                start_time=(trip_start + timedelta(minutes=20)).isoformat(),
                end_time=(trip_start + timedelta(minutes=22)).isoformat(),
                stopover_type="passenger_stop_confirmed",
                boarding=8,
                alighting=2,
                occupancy_before=10,
                occupancy_after=16,
                paying=8,
                free=0,
                rejected=0,
                revenue_minor=revenue_minor,
                payment_type="cash",
                currency=route["currency"],
                actor="demo-seed",
            )
            store.end_trip(trip["trip_id"], occupancy_end=16, actor="demo-seed")
            store.remittance(
                conductor_id=conductor.get("staff_id") or f"conductor-demo-{index}",
                trip_id=trip["trip_id"],
                amount_minor=revenue_minor,
                payment_type="cash",
                verified=True,
                verified_by="demo-finance",
                actor="demo-seed",
                currency=route["currency"],
            )
        except Exception as error:
            print(f"[demo-seed] completed trip skipped: {type(error).__name__}: {error}")

    # --- active trips with live buses on the road (synthetic GPS loop) ---
    # Started after the completed trips so every demo bus ends in service with
    # a live position.
    live_trip_ids: list[str] = []
    for index, (route_name, bus_index, employee_number) in enumerate(DEMO_LIVE_TRIPS, start=1):
        route_trips = trips_by_route.get(route_name) or []
        scheduled = route_trips[0] if route_trips else None
        conductor = staff_by_employee.get(employee_number)
        try:
            trip = store.start_trip(
                vehicle_id=buses[bus_index]["vehicle_id"],
                conductor_id=(conductor or {}).get("staff_id") or f"conductor-demo-{index}",
                driver_id=(staff_by_employee.get("EMP-D" + str(((index - 1) % 3) + 1).zfill(2)) or {}).get("staff_id"),
                route_name=route_name,
                trip_id=f"{DEMO_LIVE_TRIP_PREFIX}-{index}",
                scheduled_trip_id=scheduled["trip_id"] if scheduled else None,
                occupancy_start=12 + index * 3,
            )
            live_trip_ids.append(trip["trip_id"])
        except Exception as error:
            print(f"[demo-seed] live trip skipped: {type(error).__name__}: {error}")

    # --- demo bookings so booking management, lookup, QR and print have data ---
    booking_plans = [
        ("reservation-demo-1", "EDSA Cubao to Legazpi", "Demo Passenger", "demo@example.com", 1, 600, "paid"),
        ("reservation-demo-2", "EDSA Cubao to San Fernando", "Maria Santos", "maria@example.com", 2, 300, "paid"),
        ("reservation-demo-3", "EDSA Cubao to Batangas", "Alex Reyes", "alex@example.com", 3, 1440, "held"),
    ]
    for reservation_id, route_name, name, contact, seat, hold_minutes, mode in booking_plans:
        route_trips = trips_by_route.get(route_name) or []
        if not route_trips:
            continue
        trip = route_trips[min(len(route_trips) - 1, 1)]
        try:
            store.hold_reservation(
                trip_id=trip["trip_id"],
                customer_name=name,
                customer_contact=contact,
                seat_number=seat,
                pickup=trip.get("origin"),
                dropoff=trip.get("destination"),
                reservation_id=reservation_id,
                hold_minutes=hold_minutes,
            )
            if mode == "paid":
                store.pay_reservation(reservation_id, payment_reference=f"sandbox-demo-pay-{reservation_id[-1]}")
        except Exception as error:
            print(f"[demo-seed] booking skipped ({reservation_id}): {type(error).__name__}: {error}")

    # Write the first batch of synthetic GPS fixes so the very first page load
    # already has fresh positions for every demo bus.
    try:
        advance_demo_positions(store, now=datetime.now(timezone.utc))
    except Exception as error:
        print(f"[demo-seed] live positions skipped: {type(error).__name__}: {error}")

    print(
        f"[demo-seed] Seeded synthetic demo: {len(buses)} buses, "
        f"{sum(len(items) for items in trips_by_route.values())} scheduled trips, "
        f"{len(live_trip_ids)} live buses, {len(booking_plans)} bookings"
    )
    return True

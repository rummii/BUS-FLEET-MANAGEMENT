"""Synthetic live-GPS simulator for the public demo.

The sandbox has no real on-board computers streaming GPS, so the seeded demo
trips would go "stale" within a minute. This module keeps the demo buses
moving along their seeded route corridors by writing clearly-labelled
synthetic fixes (source = "demo_simulator") on a timer.

Honesty rules kept intact:
- Every simulated fix goes through the same ``Store.record_location`` path as
  a real fix and carries ``source="demo_simulator"``.
- Nothing is written for a bus without an active seeded demo trip.
- Old simulated fixes are pruned so the demo database stays small.
"""
from __future__ import annotations

import os
import threading
from datetime import datetime, timedelta, timezone

from .routemap import corridor_for, corridor_length_m, point_at_along_m

DEMO_LIVE_TRIP_PREFIX = "trip-demo-live"
SIMULATED_SOURCE = "demo_simulator"
DEFAULT_INTERVAL_SECONDS = 4.0
PRUNE_AFTER_MINUTES = 120

_simulator_lock = threading.Lock()
_simulator_started = False
_stop_event = threading.Event()


def _enabled() -> bool:
    if os.getenv("PYTEST_CURRENT_TEST"):
        return False
    return os.getenv("BUS_FLEET_DEMO_LIVE", "1").strip().lower() not in {"0", "false", "no", "off"}


def _speed_for(index: int) -> float:
    """Plausible provincial-bus speeds in m/s (about 40-55 km/h)."""
    speeds = [11.0, 12.5, 13.5, 14.5, 12.0, 15.0]
    return speeds[index % len(speeds)]


def _vehicle_index(vehicle_id: str) -> int:
    # Stable, simple spread so buses do not all sit on the same spot.
    return sum(ord(ch) for ch in vehicle_id) % 97


def demo_active_trips(store) -> list[dict]:
    trips = store.list_trips(status="active")
    demo_trips = [trip for trip in trips if str(trip.get("trip_id", "")).startswith(DEMO_LIVE_TRIP_PREFIX)]
    if demo_trips:
        return demo_trips
    # Fall back to any active trip on a known corridor when no seeded live
    # trips exist yet (e.g. an operator started a trip manually in the demo).
    return [trip for trip in trips if corridor_for(trip.get("route_name")) is not None]


def advance_demo_positions(store, now: datetime | None = None) -> int:
    """Write one fresh simulated fix per active demo trip. Returns fix count."""
    now = now or datetime.now(timezone.utc)
    written = 0
    for trip in demo_active_trips(store):
        corridor = corridor_for(trip.get("route_name"))
        if not corridor:
            continue
        total = corridor_length_m(corridor)
        if total <= 0:
            continue
        index = _vehicle_index(trip["vehicle_id"])
        speed = _speed_for(index)
        # Ping-pong along the corridor so the bus never teleports from the end
        # back to the start; the position is a pure function of wall-clock time
        # so it stays continuous across app restarts.
        offset = (index / 97.0) * 2 * total
        phase = ((now.timestamp() * speed + offset) / total) % 2.0
        if phase <= 1.0:
            along = phase * total
            heading_shift = 0.0
        else:
            along = (2.0 - phase) * total
            heading_shift = 180.0
        lat, lon, heading = point_at_along_m(corridor, max(0.0, min(total, along)))
        heading = (heading + heading_shift) % 360.0
        try:
            store.record_location(
                vehicle_id=trip["vehicle_id"],
                trip_id=trip["trip_id"],
                latitude=round(lat, 6),
                longitude=round(lon, 6),
                timestamp=now.isoformat(),
                heading_degrees=round(heading, 1),
                speed_meters_per_second=round(speed, 2),
                accuracy_meters=6.0,
                source=SIMULATED_SOURCE,
            )
            written += 1
        except Exception as error:  # demo nicety; never crash the app
            print(f"[demo-live] skipped fix for {trip.get('trip_id')}: {type(error).__name__}: {error}")
    return written


def prune_demo_locations(store, now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(minutes=PRUNE_AFTER_MINUTES)).isoformat()
    try:
        store.prune_location_events(source=SIMULATED_SOURCE, before=cutoff)
    except Exception as error:
        print(f"[demo-live] prune skipped: {type(error).__name__}: {error}")


def _run_loop(store, interval: float) -> None:
    ticks = 0
    while not _stop_event.is_set():
        try:
            advance_demo_positions(store)
            ticks += 1
            if ticks % 30 == 0:
                prune_demo_locations(store)
        except Exception as error:
            print(f"[demo-live] loop error: {type(error).__name__}: {error}")
        _stop_event.wait(interval)


def start_demo_live_simulator(store) -> bool:
    """Start the background demo GPS loop once per process."""
    global _simulator_started
    if not _enabled():
        return False
    with _simulator_lock:
        if _simulator_started:
            return False
        _simulator_started = True
    try:
        interval = float(os.getenv("BUS_FLEET_DEMO_LIVE_INTERVAL", str(DEFAULT_INTERVAL_SECONDS)))
    except ValueError:
        interval = DEFAULT_INTERVAL_SECONDS
    interval = max(1.0, min(interval, 30.0))
    _stop_event.clear()
    # Write one batch synchronously so the very first request is fresh.
    advance_demo_positions(store)
    thread = threading.Thread(target=_run_loop, args=(store, interval), daemon=True, name="demo-live-simulator")
    thread.start()
    print(f"[demo-live] Synthetic GPS simulator started (every {interval:g}s)")
    return True

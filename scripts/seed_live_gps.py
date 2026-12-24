"""Record fresh, on-road sandbox GPS fixes for active trips.

GEV (and the customer map) age out fixes older than ~10 minutes, and the
hand-typed sandbox samples sit off-road. This script walks the active
trip's vehicle along its route corridor (app.routemap) and records a short
trail ending *now*, so the globe draws a moving bus on the highway.

Synthetic sandbox data only. Usage:
    python scripts/seed_live_gps.py [--along-km 320] [--speed-kmh 45]
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.routemap import corridor_for, corridor_length_m, point_at_along_m  # noqa: E402
from app.store import Store  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--along-km", type=float, default=None,
                        help="distance along the route to place the newest fix (default: 60%% of route)")
    parser.add_argument("--speed-kmh", type=float, default=45.0)
    parser.add_argument("--fixes", type=int, default=4, help="fixes in the trail (last is now)")
    parser.add_argument("--interval-s", type=int, default=60)
    args = parser.parse_args()

    store = Store(str(Path(__file__).resolve().parents[1] / "sandbox.db"))
    with store.connect() as conn:
        rows = [dict(r) for r in conn.execute(
            """
            SELECT t.trip_id, t.vehicle_id, t.route_name
            FROM trips t WHERE t.status='active'
            ORDER BY t.started_at DESC
            """
        ).fetchall()]

    if not rows:
        print("No active trips; nothing to seed.")
        return 1

    seeded = 0
    seen: set[str] = set()
    for row in rows:
        vehicle_id = row["vehicle_id"]
        if vehicle_id in seen:
            continue
        seen.add(vehicle_id)
        corridor = corridor_for(row["route_name"])
        if corridor is None:
            print(f"skip {vehicle_id}: no corridor for route {row['route_name']!r}")
            continue
        total_m = corridor_length_m(corridor)
        along_m = (args.along_km * 1000) if args.along_km is not None else total_m * 0.6
        speed_mps = args.speed_kmh / 3.6
        now = datetime.now(timezone.utc)
        for i in range(args.fixes):
            age_s = (args.fixes - 1 - i) * args.interval_s
            at_m = along_m - speed_mps * (age_s if i < args.fixes - 1 else 0)
            # fixes are spaced along the road by time*speed, ending at along_m now
            at_m = along_m - speed_mps * age_s
            lat, lon, heading = point_at_along_m(corridor, max(0.0, at_m))
            ts = (now - timedelta(seconds=age_s)).isoformat()
            inserted, event_id = store.record_location(
                vehicle_id=vehicle_id,
                trip_id=row["trip_id"],
                latitude=lat,
                longitude=lon,
                timestamp=ts,
                heading_degrees=round(heading, 1),
                speed_meters_per_second=speed_mps,
                accuracy_meters=8.0,
                source="sandbox_seed",
            )
            print(f"{vehicle_id} {ts} lat={lat:.4f} lon={lon:.4f} hdg={heading:.0f} inserted={inserted} event={event_id}")
            seeded += 1
    print(f"Seeded {seeded} on-road sandbox fixes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

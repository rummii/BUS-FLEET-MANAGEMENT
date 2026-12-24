"""Sandbox route corridors + simple map-matching.

The sandbox GPS samples were hand-typed and some sit off-road (e.g. in Ragay
Gulf). This module snaps a recorded fix to the nearest point on the route
corridor so the live map / God's Eye View draws the bus on the road.

Honesty rule: a snapped position is an *estimate*. Raw recorded coordinates
are never overwritten in the store; snapping happens at read time and the
result is labelled (``map_matched`` + ``snap_distance_m``). A fix farther
than ``MAX_SNAP_M`` from every corridor is left unsnapped and flagged
``snap_distance_m`` = distance to the nearest corridor point, so callers can
decide to show it as unknown instead of placing it wrongly.
"""
from __future__ import annotations

import math
from typing import Any

# AH26 (Pan-Philippine Hwy) corridor, Cubao -> Legazpi, approximate town
# coordinates along the real road. Sandbox only; a production build would
# snap against the operator's GTFS shapes / a routing engine.
CUBAO_TO_LEGAZPI: list[tuple[float, float]] = [
    (14.619, 121.052),  # Cubao, QC
    (14.596, 121.065),  # Mandaluyong
    (14.554, 121.024),  # Makati / EDSA south
    (14.466, 121.020),  # Pasay
    (14.402, 121.055),  # Muntinlupa / Alabang
    (14.300, 121.110),  # San Pedro, Laguna
    (14.211, 121.163),  # Calamba
    (14.109, 121.141),  # Santo Tomas, Batangas
    (14.030, 121.350),  # Tiaong, Quezon
    (13.937, 121.617),  # Lucena
    (13.965, 122.080),  # Pagbilao
    (13.990, 122.190),  # Atimonan
    (13.930, 122.400),  # Gumaca
    (13.870, 122.430),  # Lopez / Ragay approach
    (13.830, 122.640),  # Ragay
    (13.770, 122.980),  # Sipocot
    (13.620, 123.190),  # Naga City
    (13.420, 123.410),  # Iriga
    (13.300, 123.580),  # Ligao
    (13.140, 123.730),  # Legazpi
]

CUBAO_TO_SAN_FERNANDO: list[tuple[float, float]] = [
    (14.619, 121.052),  # Cubao, QC
    (14.656, 121.050),  # Kamuning / QC north
    (14.730, 121.038),  # North EDSA / Balintawak
    (14.790, 120.980),  # Valenzuela
    (14.830, 120.900),  # Meycauayan
    (14.880, 120.850),  # Marilao
    (14.940, 120.800),  # Bocaue
    (15.000, 120.760),  # Balagtas
    (15.060, 120.750),  # Guiguinto
    (15.100, 120.690),  # Malolos
    (15.140, 120.650),  # Calumpit
    (15.020, 120.690),  # Apalit (Pampanga approach)
    (15.030, 120.700),  # San Fernando, Pampanga
]

# route_name (as stored on scheduled_trips / trips) -> corridor polyline.
ROUTE_CORRIDORS: dict[str, list[tuple[float, float]]] = {
    "Cubao to Naga": CUBAO_TO_LEGAZPI,
    "Cubao to Legazpi": CUBAO_TO_LEGAZPI,
    "EDSA Cubao to San Fernando": CUBAO_TO_SAN_FERNANDO,
    "Cubao to San Fernando": CUBAO_TO_SAN_FERNANDO,
}

MAX_SNAP_M = 2500.0

_M_PER_DEG_LAT = 111_320.0


def _m_per_deg_lon(lat: float) -> float:
    return 111_320.0 * math.cos(math.radians(lat))


def _project_m(lat: float, lon: float, ref_lat: float) -> tuple[float, float]:
    return lon * _m_per_deg_lon(ref_lat), lat * _M_PER_DEG_LAT


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def corridor_for(route_name: str | None) -> list[tuple[float, float]] | None:
    if not route_name:
        return None
    if route_name in ROUTE_CORRIDORS:
        return ROUTE_CORRIDORS[route_name]
    # Fall back on a case-insensitive substring match (origin/destination names).
    low = route_name.lower()
    for key, corridor in ROUTE_CORRIDORS.items():
        if key.lower() in low or low in key.lower():
            return corridor
    if "naga" in low or "legazpi" in low or "bicol" in low:
        return CUBAO_TO_LEGAZPI
    if "san fernando" in low or "pampanga" in low:
        return CUBAO_TO_SAN_FERNANDO
    return None


def snap_to_corridor(
    latitude: float,
    longitude: float,
    corridor: list[tuple[float, float]],
) -> dict[str, Any]:
    """Nearest point on the polyline. Returns snapped lat/lon + distance."""
    ref_lat = latitude
    px, py = _project_m(latitude, longitude, ref_lat)
    best: dict[str, Any] | None = None
    along_m = 0.0
    for (lat1, lon1), (lat2, lon2) in zip(corridor, corridor[1:]):
        ax, ay = _project_m(lat1, lon1, ref_lat)
        bx, by = _project_m(lat2, lon2, ref_lat)
        dx, dy = bx - ax, by - ay
        seg_len2 = dx * dx + dy * dy
        seg_len = math.sqrt(seg_len2)
        t = 0.0 if seg_len2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_len2))
        sx, sy = ax + t * dx, ay + t * dy
        dist = math.hypot(px - sx, py - sy)
        snap_lat = lat1 + t * (lat2 - lat1)
        snap_lon = lon1 + t * (lon2 - lon1)
        if best is None or dist < best["distance_m"]:
            best = {
                "latitude": snap_lat,
                "longitude": snap_lon,
                "distance_m": dist,
                "along_m": along_m + t * seg_len,
                "segment": [ [lat1, lon1], [lat2, lon2] ],
            }
        along_m += seg_len
    assert best is not None
    return best


def corridor_length_m(corridor: list[tuple[float, float]]) -> float:
    return sum(
        haversine_m(a[0], a[1], b[0], b[1])
        for a, b in zip(corridor, corridor[1:])
    )


def point_at_along_m(corridor: list[tuple[float, float]], along_m: float) -> tuple[float, float, float]:
    """Point `along_m` metres along the corridor + heading (deg True)."""
    remaining = max(0.0, along_m)
    for (lat1, lon1), (lat2, lon2) in zip(corridor, corridor[1:]):
        seg = haversine_m(lat1, lon1, lat2, lon2)
        if remaining <= seg:
            t = 0.0 if seg == 0 else remaining / seg
            lat = lat1 + t * (lat2 - lat1)
            lon = lon1 + t * (lon2 - lon1)
            heading = math.degrees(math.atan2(
                (lon2 - lon1) * _m_per_deg_lon(lat1),
                (lat2 - lat1) * _M_PER_DEG_LAT,
            )) % 360.0
            return lat, lon, heading
        remaining -= seg
    lat, lon = corridor[-1]
    plat, plon = corridor[-2]
    heading = math.degrees(math.atan2(
        (lon - plon) * _m_per_deg_lon(plat), (lat - plat) * _M_PER_DEG_LAT,
    )) % 360.0
    return lat, lon, heading


def match_fix(
    latitude: float,
    longitude: float,
    route_name: str | None,
    *,
    max_snap_m: float = MAX_SNAP_M,
) -> dict[str, Any]:
    """Map-match one recorded fix. Never invents: if no corridor is known or
    the fix is beyond `max_snap_m`, the raw fix is returned with
    ``map_matched=False`` and the distance to the corridor (or None)."""
    corridor = corridor_for(route_name)
    if corridor is None:
        return {
            "latitude": latitude,
            "longitude": longitude,
            "map_matched": False,
            "snap_distance_m": None,
            "recorded_latitude": latitude,
            "recorded_longitude": longitude,
        }
    snapped = snap_to_corridor(latitude, longitude, corridor)
    if snapped["distance_m"] <= max_snap_m:
        return {
            "latitude": snapped["latitude"],
            "longitude": snapped["longitude"],
            "map_matched": True,
            "snap_distance_m": round(snapped["distance_m"], 1),
            "along_m": round(snapped["along_m"], 1),
            "recorded_latitude": latitude,
            "recorded_longitude": longitude,
        }
    return {
        "latitude": latitude,
        "longitude": longitude,
        "map_matched": False,
        "snap_distance_m": round(snapped["distance_m"], 1),
        "recorded_latitude": latitude,
        "recorded_longitude": longitude,
    }

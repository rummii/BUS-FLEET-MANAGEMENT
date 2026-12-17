from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any, Iterable
from uuid import uuid4

# ---------- shared primitives ----------

CURRENCY = "USD"
MONEY_MINOR = int

STOPOVER_TYPES = {
    "possible_passenger_stop",
    "passenger_stop_confirmed",
    "scheduled_stop",
    "route_terminal",
    "traffic_congestion",
    "traffic_signal",
    "accident",
    "roadblock",
    "inspection",
    "fuel",
    "maintenance",
    "conductor_break",
    "meal",
    "off_route",
    "scheduled_break",
    "unknown",
}

COMPONENT_TYPES = {
    "engine",
    "transmission",
    "clutch",
    "differential",
    "oil",
    "oil_filter",
    "air_filter",
    "fuel_filter",
    "coolant",
    "thermostat",
    "belt",
    "hose",
    "battery",
    "suspension",
    "shock",
    "steering",
    "brake",
    "brake_pad",
    "brake_rotor",
    "brake_disc",
    "brake_caliper",
    "brake_fluid",
    "tire",
    "wheel_alignment",
    "wheel_balance",
    "exhaust",
    "spark_plug",
    "injector",
    "turbo",
    "safety",
    "body",
    "electrical",
    "hvac",
    "inspection",
    "registration",
    "insurance",
    "other",
}

MECHANICAL_SERVICE_TYPES = {
    "inspect",
    "adjust",
    "clean",
    "replace",
    "repair",
    "rotate",
    "calibrate",
    "test",
    "overhaul",
    "service",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str | None = None) -> str:
    value = str(uuid4())
    return f"{prefix}-{value}" if prefix else value


def normalize_alias(value: str) -> str:
    value = value.strip().casefold()
    value = re.sub(r"\s+", " ", value)
    return value


def normalize_bus_number(value: str) -> str:
    value = normalize_alias(value)
    value = re.sub(r"[\s._-]+", "", value)
    return value


def is_minor_unit(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def require_minor_unit(value: Any, name: str = "amount_minor") -> int:
    if not is_minor_unit(value):
        raise ValueError(f"{name} must be a non-negative integer number of minor units")
    return value


def require_non_negative_int(value: Any, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def parse_timestamp(value: str) -> datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance between two WGS84 points in meters."""
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


# Usable fixes for a distance estimate. A fix with a huge reported accuracy (or none at
# all being reliable) still contributes, but is counted separately so a report can warn.
GPS_LOW_ACCURACY_METERS = 100.0


def gps_trace_summary(locations: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Distance + coverage from an ordered GPS trace.

    GPS is the authoritative distance source for a trip. The sandbox uses straight-line
    haversine between consecutive fixes: no road map matching, no outlier removal beyond
    skipping fixes without usable coordinates. A single fix cannot prove movement, so
    one point yields an unknown distance rather than a zero.
    """
    usable: list[tuple[str | None, float, float, float | None]] = []
    skipped = 0
    for sample in locations:
        try:
            latitude = float(sample["latitude"])
            longitude = float(sample["longitude"])
        except (KeyError, TypeError, ValueError):
            skipped += 1
            continue
        if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
            skipped += 1
            continue
        accuracy = sample.get("accuracy_meters")
        usable.append((sample.get("timestamp"), latitude, longitude, accuracy))

    summary: dict[str, Any] = {
        "method": "gps_straight_line_haversine",
        "distance_km": None,
        "point_count": len(usable),
        "skipped_point_count": skipped,
        "low_accuracy_point_count": sum(
            1 for _, _, _, accuracy in usable
            if accuracy is None or float(accuracy) > GPS_LOW_ACCURACY_METERS
        ),
        "first_fix_at": usable[0][0] if usable else None,
        "last_fix_at": usable[-1][0] if usable else None,
        "span_seconds": None,
        "largest_gap_seconds": None,
    }

    timestamps: list[datetime] = []
    for timestamp, _, _, _ in usable:
        if not timestamp:
            continue
        try:
            timestamps.append(parse_timestamp(str(timestamp)))
        except ValueError:
            continue
    if len(timestamps) >= 2:
        ordered = sorted(timestamps)
        summary["span_seconds"] = max(0.0, (ordered[-1] - ordered[0]).total_seconds())
        gaps = [
            (later - earlier).total_seconds()
            for earlier, later in zip(ordered, ordered[1:])
        ]
        summary["largest_gap_seconds"] = max(gaps) if gaps else None

    if len(usable) < 2:
        return summary

    total_m = 0.0
    previous = usable[0]
    for current in usable[1:]:
        total_m += haversine_m(previous[1], previous[2], current[1], current[2])
        previous = current
    summary["distance_km"] = total_m / 1000.0
    return summary


# ---------- stopover analysis ----------

def valid_location(sample: dict[str, Any]) -> bool:
    try:
        lat = float(sample["latitude"])
        lon = float(sample["longitude"])
        timestamp = sample.get("timestamp") or sample.get("occurred_at")
        parse_timestamp(str(timestamp))
    except (KeyError, TypeError, ValueError):
        return False
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return False
    accuracy = sample.get("accuracy_meters")
    if accuracy is not None:
        try:
            if float(accuracy) < 0:
                return False
        except (TypeError, ValueError):
            return False
    return True


def detect_stopovers(
    events: Iterable[dict[str, Any]],
    *,
    trip_id: str,
    vehicle_id: str,
    min_duration_seconds: int = 10,
    stop_radius_meters: float = 30.0,
    stop_speed_meters_per_second: float = 1.0,
    max_location_accuracy_meters: float | None = 100.0,
    source: str = "gps",
) -> list[dict[str, Any]]:
    """Detect candidate halts using displacement + optional speed + dwell.

    This is intentionally a transparent prototype detector, not proof that a
    passenger stop occurred. Events are not altered; output type is unknown.
    """
    valid: list[dict[str, Any]] = []
    for event in events:
        if not valid_location(event):
            continue
        accuracy = event.get("accuracy_meters")
        if (
            max_location_accuracy_meters is not None
            and accuracy is not None
            and float(accuracy) > max_location_accuracy_meters
        ):
            # Poor fixes are retained raw but omitted from automatic dwell
            # detection; conductor-added stops remain possible.
            continue
        copied = dict(event)
        copied["_timestamp"] = parse_timestamp(str(event.get("timestamp") or event.get("occurred_at")))
        copied["_latitude"] = float(event["latitude"])
        copied["_longitude"] = float(event["longitude"])
        valid.append(copied)
    valid.sort(key=lambda e: e["_timestamp"])

    candidates: list[dict[str, Any]] = []
    i = 0
    n = len(valid)
    while i < n - 1:
        anchor = valid[i]
        j = i + 1
        max_displacement = 0.0
        while j < n:
            current = valid[j]
            displacement = haversine_m(
                anchor["_latitude"], anchor["_longitude"], current["_latitude"], current["_longitude"]
            )
            speed = current.get("speed_meters_per_second", current.get("speed"))
            speed_ok = speed is not None and _safe_float(speed, default=999.0) <= stop_speed_meters_per_second
            displacement_ok = displacement <= stop_radius_meters
            if not displacement_ok and not speed_ok:
                break
            max_displacement = max(max_displacement, displacement)
            j += 1

        if j > i + 1:
            cluster = valid[i:j]
            start = anchor["_timestamp"]
            end = cluster[-1]["_timestamp"]
            duration = max(0, int((end - start).total_seconds()))
            if duration >= min_duration_seconds:
                lat_values = [p["_latitude"] for p in cluster]
                lon_values = [p["_longitude"] for p in cluster]
                accuracy_values = [_safe_float(p.get("accuracy_meters"), 0.0) for p in cluster if p.get("accuracy_meters") is not None]
                center_lat = _median(lat_values)
                center_lon = _median(lon_values)
                accuracy = _median(accuracy_values) if accuracy_values else None
                candidates.append(
                    {
                        "stopover_id": new_id("stopover"),
                        "trip_id": trip_id,
                        "vehicle_id": vehicle_id,
                        "start_time": start.isoformat(),
                        "end_time": end.isoformat(),
                        "duration_seconds": duration,
                        "latitude": center_lat,
                        "longitude": center_lon,
                        "accuracy_meters": accuracy,
                        "max_displacement_meters": max_displacement,
                        "stopover_type": "unknown",
                        "type_confidence": 0.0,
                        "location_confidence": 0.8 if accuracy is not None and accuracy <= 30 else 0.4,
                        "source": source,
                        "detection_status": "candidate",
                        "evidence_ids": [str(p.get("event_id") or p.get("id") or "") for p in cluster if p.get("event_id") or p.get("id")],
                        "unknowns": ["reason", "boarding", "alighting", "payment", "conductor_confirmation"],
                    }
                )
                i = j
                continue
        i += 1
    return candidates


def _safe_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def reconcile_stopover(stopover: dict[str, Any], *, capacity: int | None = None, stopover_id: str | None = None) -> dict[str, Any]:
    """Return deterministic checks; never invent or silently correct source data."""
    issues: list[str] = []
    unknowns: list[str] = []
    source_disagreement: list[str] = []

    boarding = stopover.get("boarding")
    alighting = stopover.get("alighting")
    occupancy_before = stopover.get("occupancy_before")
    occupancy_after = stopover.get("occupancy_after")
    paying = stopover.get("paying")
    free = stopover.get("free")
    rejected = stopover.get("rejected")
    revenue = stopover.get("revenue_minor")
    revenue_recorded = bool(stopover.get("revenue_recorded", revenue is not None))
    counts_recorded = bool(stopover.get("counts_recorded", boarding is not None or alighting is not None))

    b = boarding or 0
    a = alighting or 0
    before = occupancy_before or 0
    after = occupancy_after or 0
    p = paying or 0
    f = free or 0
    rej = rejected or 0

    for name, value in {
        "boarding": boarding,
        "alighting": alighting,
        "occupancy_before": occupancy_before,
        "occupancy_after": occupancy_after,
        "paying": paying,
        "free": free,
        "rejected": rejected,
    }.items():
        if value is None:
            unknowns.append(name)
        elif not isinstance(value, int) or value < 0:
            issues.append(f"invalid_{name}")

    if counts_recorded:
        expected_after = before + b - a
        if occupancy_after is None:
            unknowns.append("occupancy_after_missing")
        elif occupancy_after != expected_after:
            issues.append("occupancy_mismatch")
        if expected_after < 0:
            issues.append("negative_occupancy")
        if after < 0:
            issues.append("negative_occupancy_reported")
        if capacity is not None and (before > capacity or after > capacity):
            issues.append("capacity_overflow")
        if capacity is not None and (before + b - a) > capacity:
            issues.append("capacity_overflow")
            issues.append("capacity_exceeded_transiently_or_reported")
        if paying is not None or free is not None or rejected is not None:
            if p + f + rej > b:
                issues.append("paying_free_rejected_split_mismatch")
        if paying is not None and paying > b:
            issues.append("paying_greater_than_boarding")
        if paying is not None and paying > 0:
            if not revenue_recorded:
                unknowns.append("revenue_for_paying")
            elif revenue == 0:
                issues.append("paying_without_revenue")
        if revenue_recorded and revenue:
            if paying == 0:
                issues.append("revenue_without_paying")
            if stopover.get("payment_type", "unknown") == "unknown":
                unknowns.append("payment_type")
    else:
        unknowns.extend(["boarding", "alighting", "occupancy", "paying_free_rejected", "revenue"])

    if revenue is None:
        unknowns.append("revenue_minor")
    elif not is_minor_unit(revenue):
        issues.append("invalid_revenue_minor")

    # Source-specific independently reported values are preserved, not added.
    if boarding is not None:
        if stopover.get("sensor_boarding") is not None and stopover.get("sensor_boarding") != boarding:
            source_disagreement.append("conductor_vs_sensor_boarding")
        if stopover.get("cctv_boarding") is not None and stopover.get("cctv_boarding") != boarding:
            source_disagreement.append("conductor_vs_cctv_boarding")
    if alighting is not None:
        if stopover.get("sensor_alighting") is not None and stopover.get("sensor_alighting") != alighting:
            source_disagreement.append("conductor_vs_sensor_alighting")
        if stopover.get("cctv_alighting") is not None and stopover.get("cctv_alighting") != alighting:
            source_disagreement.append("conductor_vs_cctv_alighting")
    evidence_ids = stopover.get("evidence_ids") or []
    if not evidence_ids:
        unknowns.append("no_evidence")
    if not stopover.get("conductor_confirmed", stopover.get("detection_status") == "conductor_confirmed"):
        unknowns.append("conductor_confirmation")
    if stopover.get("revenue_recorded") and not stopover.get("revenue_verified", False):
        unknowns.append("revenue_not_independently_verified")

    return {
        "stopover_id": stopover_id or stopover.get("stopover_id"),
        "trip_id": stopover.get("trip_id"),
        "occupancy_formula": "occupancy_after = occupancy_before + boarding - alighting",
        "occupancy_after_calculated": before + b - a if counts_recorded else None,
        "occupancy_after_reported": occupancy_after,
        "issues": sorted(set(issues)),
        "mismatch_flags": sorted(set(issues + source_disagreement)),
        "source_disagreement": sorted(set(source_disagreement)),
        "unknowns": sorted(set(unknowns)),
        "evidence_ids": evidence_ids,
        "confidence": stopover.get("confidence", stopover.get("type_confidence", 0.0)),
        "value_type": "measured_conductor_reported_inferred_or_unknown",
        "human_review_required": bool(issues or source_disagreement or unknowns),
    }


def aggregate_trip(stopovers: list[dict[str, Any]], *, capacity: int | None = None) -> dict[str, Any]:
    reconciliations = [reconcile_stopover(s, capacity=capacity, stopover_id=s.get("stopover_id")) for s in stopovers]
    totals = {
        "stopover_count": len(stopovers),
        "confirmed_passenger_stopover_count": sum(1 for s in stopovers if s.get("stopover_type") == "passenger_stop_confirmed"),
        "boarding_total": _sum_known(s.get("boarding") for s in stopovers),
        "alighting_total": _sum_known(s.get("alighting") for s in stopovers),
        "paying_total": _sum_known(s.get("paying") for s in stopovers),
        "free_total": _sum_known(s.get("free") for s in stopovers),
        "revenue_minor_total": _sum_known(s.get("revenue_minor") for s in stopovers),
        "revenue_recorded_stopovers": sum(1 for s in stopovers if s.get("revenue_recorded") or s.get("revenue_minor") is not None),
        "counts_recorded_stopovers": sum(1 for s in stopovers if s.get("counts_recorded") or s.get("boarding") is not None or s.get("alighting") is not None),
    }
    issues = sorted({issue for r in reconciliations for issue in r["issues"]})
    mismatches = sorted({m for r in reconciliations for m in r["mismatch_flags"]})
    source_disagreement = sorted({m for r in reconciliations for m in r["source_disagreement"]})
    unknowns = sorted({u for r in reconciliations for u in r["unknowns"]})
    return {
        "totals": totals,
        "issues": issues,
        "mismatch_flags": mismatches,
        "source_disagreement": source_disagreement,
        "unknowns": unknowns,
        "stopover_reconciliation": reconciliations,
        "source_disagreement_preserved": True,
        "no_double_counting": True,
        "unknown_not_zero": True,
    }


def _sum_known(values: Iterable[Any]) -> int | None:
    known = [v for v in values if isinstance(v, int) and not isinstance(v, bool) and v >= 0]
    if not known:
        return None
    return sum(known)


def cluster_informal_stops(stopovers: list[dict[str, Any]], *, radius_meters: float = 50.0) -> list[dict[str, Any]]:
    clusters: list[dict[str, Any]] = []
    for stop in stopovers:
        if stop.get("latitude") is None or stop.get("longitude") is None:
            continue
        lat = float(stop["latitude"])
        lon = float(stop["longitude"])
        matched = None
        for cluster in clusters:
            if haversine_m(lat, lon, cluster["latitude"], cluster["longitude"]) <= radius_meters:
                matched = cluster
                break
        if matched is None:
            clusters.append(
                {
                    "location_id": new_id("informal-stop"),
                    "latitude": lat,
                    "longitude": lon,
                    "frequency": 1,
                    "total_duration_seconds": int(stop.get("duration_seconds") or 0),
                    "average_duration_seconds": int(stop.get("duration_seconds") or 0),
                    "stopover_ids": [stop.get("stopover_id")],
                    "trip_ids": [stop.get("trip_id")] if stop.get("trip_id") else [],
                    "human_name": None,
                    "suggested_name": stop.get("location_name"),
                    "approval_status": "unreviewed",
                }
            )
        else:
            matched["frequency"] += 1
            matched["total_duration_seconds"] += int(stop.get("duration_seconds") or 0)
            matched["average_duration_seconds"] = matched["total_duration_seconds"] // matched["frequency"]
            matched["stopover_ids"].append(stop.get("stopover_id"))
            if stop.get("trip_id") and stop.get("trip_id") not in matched["trip_ids"]:
                matched["trip_ids"].append(stop.get("trip_id"))
    return sorted(clusters, key=lambda c: c["frequency"], reverse=True)


# ---------- trip efficiency + conditional cost ----------

def calculate_trip_cost(data: dict[str, Any]) -> dict[str, Any]:
    """Separate estimated + actual + allocated + verified cost; integer minor units."""
    currency = data.get("currency", CURRENCY)
    unknowns: list[str] = []
    estimated_components = [
        "estimated_fuel_cost_minor",
        "estimated_tire_wear_cost_minor",
        "estimated_brake_wear_cost_minor",
        "estimated_mechanical_cost_minor",
        "estimated_maintenance_accrual_minor",
        "estimated_conductor_cost_minor",
        "estimated_driver_cost_minor",
        "estimated_parts_cost_minor",
        "estimated_labor_cost_minor",
        "estimated_other_cost_minor",
    ]
    allocated_components = [
        "depreciation_allocation_minor",
        "insurance_allocation_minor",
        "overhead_allocation_minor",
        "maintenance_allocation_minor",
    ]
    actual_direct_components = [
        "actual_fuel_cost_minor",
        "actual_tire_cost_minor",
        "actual_brake_cost_minor",
        "actual_mechanical_cost_minor",
        "actual_maintenance_cost_minor",
        "actual_conductor_cost_minor",
        "actual_driver_cost_minor",
        "actual_parts_cost_minor",
        "actual_labor_cost_minor",
        "actual_other_cost_minor",
    ]

    def total(components: list[str], prefix_unknown: bool = False) -> tuple[int, list[str]]:
        amount = 0
        missing: list[str] = []
        for component in components:
            value = data.get(component)
            if value is None:
                missing.append(component)
            else:
                require_minor_unit(value, component)
                amount += value
        return amount, missing

    estimated_direct, missing_estimated = total(estimated_components)
    allocated, missing_allocated = total(allocated_components)
    actual_direct, missing_actual = total(actual_direct_components)
    unknowns.extend("unknown_" + m for m in missing_estimated + missing_allocated + missing_actual if data.get("include_unknowns", False))

    estimated_marginal = estimated_direct
    estimated_fully_allocated = estimated_direct + allocated
    actual_allocated = actual_direct + allocated if any(data.get(k) is not None for k in actual_direct_components + allocated_components) else None

    revenue = data.get("revenue_minor")
    if revenue is not None:
        require_minor_unit(revenue, "revenue_minor")
    paying = data.get("paying_count")
    boarded = data.get("boarded_count")
    distance_km = _optional_positive_number(data.get("distance_km"), "distance_km")
    duration_hours = _optional_positive_number(data.get("duration_hours"), "duration_hours")

    estimated_profit = revenue - estimated_fully_allocated if revenue is not None else None
    actual_profit = revenue - actual_allocated if revenue is not None and actual_allocated is not None else None

    output = {
        "currency": currency,
        "value_type": "estimated_conditional_and_actual_separate",
        "estimated_marginal_cost_minor": estimated_marginal,
        "estimated_fully_allocated_cost_minor": estimated_fully_allocated,
        "estimated_cost_minor": estimated_fully_allocated,
        "actual_direct_cost_minor": actual_direct if any(data.get(k) is not None for k in actual_direct_components) else None,
        "actual_allocated_cost_minor": actual_allocated,
        "actual_verified_cost_minor": data.get("actual_verified_cost_minor"),
        "revenue_minor": revenue,
        "revenue_status": data.get("revenue_status", "unknown" if revenue is None else "conductor_reported"),
        "estimated_profit_minor": estimated_profit,
        "actual_profit_minor": actual_profit,
        "margin_percentage": _percentage(actual_profit if actual_profit is not None else estimated_profit, revenue),
        "cost_per_km_minor": _safe_div(estimated_fully_allocated, distance_km, multiplier=1),
        "actual_cost_per_km_minor": _safe_div(actual_allocated, distance_km, multiplier=1) if actual_allocated is not None else None,
        "cost_per_hour_minor": _safe_div(estimated_fully_allocated, duration_hours, multiplier=1),
        "cost_per_boarded_passenger_minor": _safe_div(estimated_fully_allocated, boarded, multiplier=1),
        "cost_per_paying_passenger_minor": _safe_div(estimated_fully_allocated, paying, multiplier=1),
        "revenue_per_km_minor": _safe_div(revenue, distance_km, multiplier=1),
        "fuel_used_estimated": data.get("fuel_used_estimated"),
        "fuel_used_measured": data.get("fuel_used_measured"),
        "fuel_used_actual": data.get("fuel_used_actual"),
        "fuel_efficiency": data.get("fuel_efficiency"),
        "idle_minutes": data.get("idle_minutes"),
        "stopover_minutes": data.get("stopover_minutes"),
        "conditional": True,
        "estimated_components": estimated_components,
        "allocated_components": allocated_components,
        "actual_components": actual_direct_components,
        "unknowns": sorted(set(unknowns + _cost_unknowns(data))),
        "mismatch_flags": data.get("mismatch_flags", []),
        "evidence_ids": data.get("evidence_ids", []),
        "confidence": data.get("confidence", 0.0),
    }

    if data.get("actual_verified_cost_minor") is not None:
        require_minor_unit(data["actual_verified_cost_minor"], "actual_verified_cost_minor")
    return output


def _cost_unknowns(data: dict[str, Any]) -> list[str]:
    unknowns: list[str] = []
    for name in ["distance_km", "duration_hours", "revenue_minor", "paying_count", "boarded_count"]:
        if data.get(name) is None:
            unknowns.append(name)
    if not any(data.get(k) is not None for k in ["fuel_used_estimated", "fuel_used_measured", "fuel_used_actual", "estimated_fuel_cost_minor", "actual_fuel_cost_minor"]):
        unknowns.append("fuel_consumption_and_cost")
    return unknowns


def _optional_positive_number(value: Any, name: str) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be numeric")
    if number < 0 or math.isnan(number) or math.isinf(number):
        raise ValueError(f"{name} must be a finite non-negative number")
    return number


def _safe_div(numerator: int | float | None, denominator: int | float | None, *, multiplier: int = 1) -> int | None:
    if numerator is None or denominator in (None, 0):
        return None
    result = numerator / denominator * multiplier
    if isinstance(numerator, int) and isinstance(multiplier, int):
        return int(round(result))
    return result  # type: ignore[return-value]


def _percentage(numerator: int | None, denominator: int | None) -> float | None:
    if numerator is None or denominator in (None, 0):
        return None
    return numerator / denominator * 100


def reconcile_fuel(
    *,
    opening_level: float | None = None,
    purchased_added: float | None = None,
    closing_level: float | None = None,
    other_withdrawals: float | None = None,
    measured_consumed: float | None = None,
    actual_cost_minor: int | None = None,
    estimated_cost_minor: int | None = None,
) -> dict[str, Any]:
    """Conditional fuel reconciliation; unknown values remain unknown."""
    unknowns: list[str] = []
    inferred_consumed = None
    if all(v is not None for v in [opening_level, purchased_added, closing_level]):
        inferred_consumed = (opening_level or 0) + (purchased_added or 0) - (closing_level or 0) - (other_withdrawals or 0)
    else:
        unknowns.append("tank_level_reconciliation_incomplete")
    variance = inferred_consumed - measured_consumed if inferred_consumed is not None and measured_consumed is not None else None
    if variance is None:
        unknowns.append("measured_consumed_or_variance_unknown")
    if actual_cost_minor is not None:
        require_minor_unit(actual_cost_minor, "actual_cost_minor")
    if estimated_cost_minor is not None:
        require_minor_unit(estimated_cost_minor, "estimated_cost_minor")
    return {
        "formula": "opening + purchased_added - closing - other_withdrawals = consumed",
        "inferred_consumed": inferred_consumed,
        "measured_consumed": measured_consumed,
        "variance": variance,
        "actual_cost_minor": actual_cost_minor,
        "estimated_cost_minor": estimated_cost_minor,
        "cost_variance_minor": actual_cost_minor - estimated_cost_minor if actual_cost_minor is not None and estimated_cost_minor is not None else None,
        "unknowns": unknowns,
        "conditional": True,
    }


# ---------- maintenance ----------

def service_due(
    component: dict[str, Any],
    *,
    current_odometer: float | None = None,
    current_engine_hours: float | None = None,
    current_date: str | None = None,
    lead_km: float = 0.0,
    lead_days: int = 0,
    lead_hours: float = 0.0,
) -> dict[str, Any]:
    """Conditional reminder. Never certifies condition + remaining life + safety."""
    unknowns: list[str] = []
    evidence: list[str] = []
    due_reasons: list[str] = []
    overdue_reasons: list[str] = []
    due_soon_reasons: list[str] = []
    safety_critical = bool(component.get("safety_critical") or component.get("priority") == "safety_critical")

    if component.get("inspection_required"):
        due_reasons.append("inspection_required")
        evidence.append("operator_or_mechanic_flag")
    if component.get("condition_status") in {"failed", "unsafe", "damaged", "needs_repair", "inspection_failed", "unknown_safety"}:
        due_reasons.append("condition_requires_inspection")
        evidence.append("condition_status")
    if component.get("condition_value") is not None and component.get("condition_threshold") is not None:
        try:
            if float(component["condition_value"]) >= float(component["condition_threshold"]):
                due_reasons.append("condition_threshold")
                evidence.append("condition_measurement")
        except (TypeError, ValueError):
            unknowns.append("condition_value_or_threshold_invalid")

    km_remaining = None
    next_due_odometer = component.get("next_due_odometer", component.get("next_due_km"))
    if next_due_odometer is not None:
        if current_odometer is None:
            unknowns.append("current_odometer")
        else:
            km_remaining = float(next_due_odometer) - current_odometer
            if km_remaining < 0:
                overdue_reasons.append("km_interval")
                evidence.append("odometer")
            elif km_remaining == 0 or km_remaining <= lead_km:
                due_reasons.append("km_interval")
                evidence.append("odometer")
            elif km_remaining <= lead_km + max(lead_km, 100.0):
                due_soon_reasons.append("km_interval")
                evidence.append("odometer")
    elif component.get("service_interval_km") is not None:
        unknowns.append("next_due_odometer_or_last_service_odometer")
    else:
        unknowns.append("km_interval_not_configured")

    hours_remaining = None
    next_due_hours = component.get("next_due_engine_hours")
    if next_due_hours is not None:
        if current_engine_hours is None:
            unknowns.append("current_engine_hours")
        else:
            hours_remaining = float(next_due_hours) - current_engine_hours
            if hours_remaining < 0:
                overdue_reasons.append("hours_interval")
                evidence.append("engine_hours")
            elif hours_remaining == 0 or hours_remaining <= lead_hours:
                due_reasons.append("hours_interval")
                evidence.append("engine_hours")
            elif hours_remaining <= lead_hours + max(lead_hours, 5.0):
                due_soon_reasons.append("hours_interval")
                evidence.append("engine_hours")
    else:
        unknowns.append("hours_interval_not_configured")

    days_remaining = None
    next_due_at = component.get("next_due_at")
    if next_due_at:
        if not current_date:
            unknowns.append("current_date")
        else:
            try:
                days_remaining = (parse_timestamp(next_due_at).date() - parse_timestamp(current_date).date()).days
            except (TypeError, ValueError):
                unknowns.append("next_due_at_invalid")
            if days_remaining is not None:
                if days_remaining < 0:
                    overdue_reasons.append("calendar_interval")
                    evidence.append("calendar")
                elif days_remaining == 0 or days_remaining <= lead_days:
                    due_reasons.append("calendar_interval")
                    evidence.append("calendar")
                elif days_remaining <= lead_days + 7:
                    due_soon_reasons.append("calendar_interval")
                    evidence.append("calendar")
    else:
        unknowns.append("calendar_interval_not_configured")

    if overdue_reasons:
        due_status = "overdue_safety_check" if safety_critical else "overdue"
    elif due_reasons:
        due_status = "inspection_required" if component.get("inspection_required") else "due"
    elif due_soon_reasons:
        due_status = "due_soon"
    elif unknowns and not evidence:
        due_status = "unknown"
    else:
        due_status = "ok"

    recommended_action = component.get("recommended_action")
    if not recommended_action:
        if due_status in {"overdue", "overdue_safety_check", "due", "due_soon", "inspection_required"}:
            recommended_action = "schedule_qualified_inspection_or_service"
        elif due_status == "unknown":
            recommended_action = "obtain_verified_condition_and_service_history"
        else:
            recommended_action = "continue_monitoring"

    return {
        "component_id": component.get("component_id"),
        "component_type": component.get("component_type"),
        "vehicle_id": component.get("vehicle_id"),
        "service_name": component.get("service_name") or component.get("name") or component.get("component_type"),
        "due_status": due_status,
        "due_reasons": sorted(set(due_reasons)),
        "overdue_reasons": sorted(set(overdue_reasons)),
        "due_soon_reasons": sorted(set(due_soon_reasons)),
        "km_remaining": km_remaining,
        "hours_remaining": hours_remaining,
        "days_remaining": days_remaining,
        "priority": component.get("priority", "routine"),
        "safety_critical": safety_critical,
        "recommended_action": recommended_action,
        "confidence": component.get("confidence", 0.0 if unknowns else 0.7),
        "conditional": True,
        "evidence": sorted(set(evidence + list(component.get("evidence_ids") or []))),
        "unknowns": sorted(set(unknowns)),
        "not_mechanical_certification": True,
    }


def conditional_remaining_life(
    component: dict[str, Any],
    *,
    current_odometer: float | None = None,
    expected_life_km: float | None = None,
    verified_measurement: bool = False,
    source: str = "unknown",
) -> dict[str, Any]:
    """Conservative conditional estimate; no claim of actual wear/tread/pad mm."""
    km_since = None
    if current_odometer is not None and component.get("installation_odometer") is not None:
        km_since = max(0.0, current_odometer - float(component["installation_odometer"]))
    remaining = None
    if km_since is not None and expected_life_km:
        remaining = max(0.0, expected_life_km - km_since)
    return {
        "component_id": component.get("component_id"),
        "component_type": component.get("component_type"),
        "value_type": "conditional_estimate",
        "remaining_life_km_conditional": remaining,
        "remaining_life_days_conditional": None,
        "current_tread_depth_measured": component.get("current_tread_depth") if verified_measurement else None,
        "current_pad_thickness_measured": component.get("current_pad_thickness") if verified_measurement else None,
        "confidence": 0.5 if remaining is not None else 0.0,
        "source": source,
        "unknowns": [] if remaining is not None and verified_measurement else ["actual_measured_condition", "calibration", "inspection", "remaining_life_uncertain"],
        "safety": "inspection_required_before_reliance; not certification; not replacement authorization",
    }


# ---------- accounting ----------

def check_ledger_balance(lines: list[dict[str, Any]], *, currency: str = CURRENCY) -> dict[str, Any]:
    issues: list[str] = []
    debit_total = 0
    credit_total = 0
    if not lines:
        issues.append("no_lines")
    for index, line in enumerate(lines):
        debit = line.get("debit_minor", 0)
        credit = line.get("credit_minor", 0)
        if not is_minor_unit(debit) or not is_minor_unit(credit):
            issues.append(f"line_{index}_amounts_must_be_non_negative_integer_minor_units")
            continue
        if debit > 0 and credit > 0:
            issues.append(f"line_{index}_debit_and_credit_both_positive")
        if debit == 0 and credit == 0:
            issues.append(f"line_{index}_no_amount")
        if not line.get("account"):
            issues.append(f"line_{index}_missing_account")
        line_currency = line.get("currency", currency)
        if line_currency != currency:
            issues.append(f"line_{index}_currency_mismatch")
        debit_total += debit
        credit_total += credit
    if debit_total != credit_total:
        issues.append("unbalanced_debit_credit")
    if debit_total == 0 and credit_total == 0:
        issues.append("zero_amount")
    return {
        "balanced": not issues,
        "debit_total_minor": debit_total,
        "credit_total_minor": credit_total,
        "variance_minor": debit_total - credit_total,
        "currency": currency,
        "issues": sorted(set(issues)),
    }


def reverse_journal_lines(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    reversed_lines = []
    for line in lines:
        reversed_lines.append(
            {
                **line,
                "debit_minor": line.get("credit_minor", 0),
                "credit_minor": line.get("debit_minor", 0),
            }
        )
    return reversed_lines


def invoice_checks(invoice: dict[str, Any], *, existing_invoices: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    issues: list[str] = []
    unknowns: list[str] = []
    amount = invoice.get("amount_minor", 0)
    tax = invoice.get("tax_minor", 0)
    discount = invoice.get("discount_minor", 0)
    total = invoice.get("total_minor")
    for name, value in {"amount_minor": amount, "tax_minor": tax, "discount_minor": discount}.items():
        if not is_minor_unit(value):
            issues.append(f"invalid_{name}")
    if total is None:
        unknowns.append("total_minor")
    elif not is_minor_unit(total):
        issues.append("invalid_total_minor")
    elif is_minor_unit(amount) and is_minor_unit(tax) and is_minor_unit(discount):
        expected_total = amount + tax - discount
        if total != expected_total:
            issues.append("invoice_total_mismatch")
    if not invoice.get("vendor"):
        issues.append("missing_vendor")
    if not invoice.get("invoice_number"):
        issues.append("missing_invoice_number")
    if not invoice.get("invoice_date"):
        issues.append("missing_invoice_date")
    if not invoice.get("source_document") and not invoice.get("receipt_reference"):
        unknowns.append("receipt_or_source_document")
    if invoice.get("payment_status", "unpaid") not in {"unpaid", "paid", "partial", "disputed", "refunded"}:
        issues.append("invalid_payment_status")

    vendor_key = normalize_alias(str(invoice.get("vendor", "")))
    invoice_key = normalize_alias(str(invoice.get("invoice_number", "")))
    for existing in existing_invoices or []:
        if existing.get("invoice_id") == invoice.get("invoice_id"):
            continue
        if normalize_alias(str(existing.get("vendor", ""))) == vendor_key and normalize_alias(str(existing.get("invoice_number", ""))) == invoice_key:
            issues.append("duplicate_invoice_vendor_number")
            break

    return {
        "issues": sorted(set(issues)),
        "unknowns": sorted(set(unknowns)),
        "total_check": {"amount + tax - discount = total": amount + tax - discount == total if total is not None else None},
        "human_verification_required": True,
        "ai_cannot_verify_payment_or_truth": True,
    }

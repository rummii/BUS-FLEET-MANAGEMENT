"""Human-readable report shaping for the sandbox.

Purpose: turn stored records into labelled, unit-bearing display values plus
plain-language findings, so a reviewer never has to read raw field names.

Honesty rules enforced here:

- A missing measurement is reported as "Not recorded", never as zero.
- GPS is the only authoritative distance source; a manual odometer pair is shown as a
  cross-check and labelled as such.
- Implausible records (for example a trip that lasts under a minute) are flagged instead
  of being presented as a real trip.
- Every finding states what is unknown and what it prevents, not just a field name.
- All nested records (accounts, trip reconciliations, etc.) are also human-readable.

Production still needs: operator-declared timezone + currency, localisation, and a
signed/immutable report snapshot.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .ai import DISCLAIMER
from .domain import parse_timestamp
from .store import (
    BUS_TYPES,
    MAINTENANCE_PLAN_TYPES,
    REMINDER_STATUSES,
    REMINDER_TYPES,
)

NOT_RECORDED = "Not recorded"

STATUS_OK = "ok"
STATUS_UNKNOWN = "unknown"
STATUS_WARNING = "warning"
STATUS_CRITICAL = "critical"

SEVERITY_INFO = "info"
SEVERITY_WARNING = "warning"
SEVERITY_CRITICAL = "critical"

BUS_TYPE_LABELS = {
    "minibus": "Minibus",
    "standard": "Standard bus",
    "coach": "Coach",
    "double_decker": "Double-decker",
    "electric": "Electric bus",
    "hybrid": "Hybrid bus",
}

TRIP_STATUS_LABELS = {
    "active": "In progress",
    "completed": "Completed",
    "cancelled": "Cancelled",
}

# Tokens emitted by reconciliation that are worth spelling out for a reviewer.
UNKNOWN_LABELS = {
    "boarding": "passengers boarding",
    "alighting": "passengers alighting",
    "occupancy": "occupancy",
    "occupancy_before": "occupancy before a stopover",
    "occupancy_after": "occupancy after a stopover",
    "paying": "paying passengers",
    "free": "free passengers",
    "revenue": "cash revenue",
    "revenue_minor": "cash revenue",
    "conductor_confirmation": "conductor confirmation",
    "rejected": "rejected stopovers",
    "paying_free_rejected": "paying/free split of rejected stopovers",
    "no_evidence": "evidence for a stopover",
    "odometer": "odometer reading",
    "distance": "trip distance",
    "distance_source": "distance source",
    "gps_point_count": "GPS fixes",
    "gps_coverage_ratio": "GPS coverage",
    "gps_largest_gap_seconds": "largest GPS gap",
    "odometer_cross_check_km": "odometer cross-check",
    "duration_seconds": "trip duration",
    "boarding_total": "boarded passengers",
    "alighting_total": "alighted passengers",
    "paying_total": "paying passengers",
    "free_total": "free passengers",
    "stopover_count": "stopovers",
    "stopover_minutes": "stopover minutes",
    "capacity": "seat capacity",
    "revenue_minor": "cash revenue",
    "estimated_cost_minor": "estimated cost",
    "actual_verified_cost_minor": "actual verified cost",
    "estimated_profit_minor": "estimated profit",
    "actual_profit_minor": "actual profit",
    "margin_percentage": "profit margin",
    "cost_per_km_minor": "cost per kilometer",
    "cost_per_hour_minor": "cost per hour",
    "odometer_cross_check": "odometer cross-check",
    "fuel_used_estimated": "estimated fuel used",
    "fuel_used_measured": "measured fuel used",
    "fuel_used_actual": "actual fuel used",
    "idle_minutes": "idle minutes",
    "stopover_minutes": "stopover minutes",
    "paying_count": "paying passengers",
    "free_count": "free passengers",
    "remittance_variance": "remittance variance",
    "remittance_match": "remittance match",
    "cash_collected_vs_remitted_variance": "cash collected vs remitted variance",
    "unverified_source": "unverified source",
    "unverified_source_records": "unverified source records",
    "conductor_revenue": "conductor-reported revenue",
    "payment": "payment verification",
    "payment_type": "payment type",
    "allocation": "cost allocation",
    "period": "accounting period",
    "external_accounting": "external accounting review",
    "savings_baseline": "verified savings baseline",
    "fuel": "fuel records",
    "tire": "tire records",
    "brake": "brake records",
    "mechanical": "mechanical records",
    "condition": "condition data",
    "occupancy_after_missing": "occupancy after stopover",
    "occupancy_mismatch": "occupancy mismatch",
    "negative_occupancy": "negative passenger occupancy",
    "negative_occupancy_reported": "negative reported occupancy",
    "capacity_overflow": "seat capacity overflow",
    "capacity_exceeded_transiently_or_reported": "reported capacity exceeded",
    "paying_free_rejected_split_mismatch": "paying/free/rejected passenger split mismatch",
    "paying_greater_than_boarding": "paying passengers exceed boarded passengers",
    "paying_without_revenue": "paying passengers without revenue",
    "revenue_without_paying": "revenue without paying passengers",
    "revenue_for_paying": "revenue for paying passengers",
    "conductor_vs_sensor_boarding": "conductor vs sensor boarding",
    "conductor_vs_cctv_boarding": "conductor vs CCTV boarding",
    "conductor_vs_sensor_alighting": "conductor vs sensor alighting",
    "conductor_vs_cctv_alighting": "conductor vs CCTV alighting",
    "revenue_not_independently_verified": "revenue not independently verified",
    "invalid_revenue_minor": "invalid cash revenue",
    "verified_not_posted_or_reconciled": "verified invoice not yet posted or reconciled",
    "inspection_required": "inspection required",
    "condition_requires_inspection": "condition requires inspection",
    "condition_threshold": "condition threshold reached",
    "km_interval": "kilometre interval",
    "hours_interval": "engine-hours interval",
    "calendar_interval": "calendar interval",
    "operator_or_mechanic_flag": "operator or mechanic flag",
    "condition_status": "condition status",
    "condition_measurement": "condition measurement",
    "engine_hours": "engine hours",
    "calendar": "calendar date",
    "schedule_qualified_inspection_or_service": "schedule qualified inspection or service",
    "obtain_verified_condition_and_service_history": "obtain verified condition and service history",
    "continue_monitoring": "continue monitoring",
    "calendar_interval_not_configured": "calendar interval not configured",
    "next_due_at_invalid": "next due date not in a readable date format",
    "hours_interval_not_configured": "engine-hours interval not configured",
    "km_interval_not_configured": "kilometre interval not configured",
    "next_due_odometer_or_last_service_odometer": "next-due or last-service odometer",
    "current_odometer": "current odometer",
    "current_engine_hours": "current engine hours",
    "current_date": "current date",
    "condition_value_or_threshold_invalid": "condition value or threshold invalid",
}


def _item(
    label: str,
    value: Any,
    display: str,
    *,
    status: str = STATUS_OK,
    hint: str | None = None,
) -> dict[str, Any]:
    return {"label": label, "value": value, "display": display, "status": status, "hint": hint}


def format_datetime(value: str | None) -> str:
    """Render a stored UTC timestamp as `12 Dec 2026, 4:11 PM UTC`."""
    if not value:
        return NOT_RECORDED
    try:
        parsed = parse_timestamp(str(value))
    except ValueError:
        return NOT_RECORDED
    hour = parsed.hour % 12 or 12
    meridiem = "AM" if parsed.hour < 12 else "PM"
    return f"{parsed.day} {parsed.strftime('%b %Y')}, {hour}:{parsed.minute:02d} {meridiem} UTC"


def format_duration(seconds: float | int | None) -> str:
    if seconds is None:
        return NOT_RECORDED
    total = float(seconds)
    if total < 1:
        return f"{total:.1f} s"
    if total < 60:
        return f"{int(round(total))} s"
    whole = int(round(total))
    minutes, secs = divmod(whole, 60)
    if minutes < 60:
        return f"{minutes} min {secs} s" if secs else f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"


def format_km(km: float | None) -> str:
    if km is None:
        return NOT_RECORDED
    return f"{float(km):,.1f} km"


def format_count(value: int | None) -> str:
    if value is None:
        return NOT_RECORDED
    return str(int(value))


def format_money(minor: int | None, currency: str) -> str:
    if minor is None:
        return NOT_RECORDED
    return f"{currency} {int(minor) / 100:,.2f}"


def format_percent(ratio: float | None) -> str:
    if ratio is None:
        return NOT_RECORDED
    return f"{float(ratio) * 100:.0f}%"


def humanise_unknown(token: Any) -> str:
    text = str(token) if token is not None else ""
    if text in UNKNOWN_LABELS:
        return UNKNOWN_LABELS[text]
    if text in {"", "unknown", "None"}:
        return NOT_RECORDED
    cleaned = text.replace("_", " ").strip()
    return cleaned or NOT_RECORDED


def humanise_list(tokens: list[Any]) -> str:
    labels = list(dict.fromkeys(humanise_unknown(token) for token in tokens))
    if not labels:
        return ""
    if len(labels) == 1:
        return labels[0]
    return ", ".join(labels[:-1]) + " and " + labels[-1]


def humanise_tokens(tokens: list[Any] | None) -> list[str]:
    """Translate machine flag tokens into plain-language labels."""
    return sorted({humanise_unknown(token) for token in (tokens or [])})


def _yes_no(value: Any) -> str:
    return "Yes" if value else "No"


# ============================================================================
# Trip Detail report (human-readable)
# ============================================================================

def build_trip_report(
    trip: dict[str, Any],
    efficiency: dict[str, Any],
    reconciliation: dict[str, Any],
    *,
    currency: str = "PHP",
    vehicle: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Human-readable trip report with labelled sections and plain-language findings."""
    generated_at = trip.get("started_at") or efficiency.get("generated_at") or datetime.now(timezone.utc).isoformat()
    totals = reconciliation.get("totals") or {}
    unknowns = list(reconciliation.get("unknowns") or [])
    mismatch_flags = list(reconciliation.get("mismatch_flags") or [])
    issues = list(reconciliation.get("issues") or [])

    status_key = str(trip.get("status") or "active")
    status_label = TRIP_STATUS_LABELS.get(status_key, status_key.replace("_", " ").capitalize())
    duration_seconds = efficiency.get("duration_seconds")
    distance_km = efficiency.get("distance_km")
    distance_source = efficiency.get("distance_source") or "unknown"
    odometer_km = efficiency.get("odometer_cross_check_km")
    gps_points = int(efficiency.get("gps_point_count") or 0)
    coverage = efficiency.get("gps_coverage_ratio")
    largest_gap = efficiency.get("gps_largest_gap_seconds")
    capacity = efficiency.get("capacity")
    revenue_minor = efficiency.get("revenue_minor")

    bus_number = (vehicle or {}).get("bus_number")
    plate_number = (vehicle or {}).get("plate_number")
    bus_display = bus_number or efficiency.get("vehicle_id") or NOT_RECORDED
    bus_hint_parts = [
        part
        for part in (
            plate_number and f"Plate {plate_number}",
            f"System ID {efficiency.get('vehicle_id')}",
        )
        if part
    ]
    bus_hint = " · ".join(bus_hint_parts) if bus_hint_parts else None

    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    if duration_seconds is not None and duration_seconds < 60:
        finding(
            SEVERITY_WARNING,
            "implausible_duration",
            f"This record lasts {format_duration(duration_seconds)}. That is far too short "
            "to be a real provincial trip, so treat it as a test or seed record.",
        )
    if status_key == "active":
        finding(
            SEVERITY_INFO,
            "trip_open",
            "The trip has not been ended, so duration, distance and cash are still provisional.",
        )
    if distance_km is None and gps_points == 0:
        finding(
            SEVERITY_WARNING,
            "no_gps_trace",
            "No GPS fixes were recorded for this trip, so distance, speed and cost per km "
            "cannot be calculated.",
        )
    elif distance_km is None:
        finding(
            SEVERITY_WARNING,
            "single_gps_fix",
            "Only one GPS fix was recorded. One fix proves a position, not movement, so "
            "distance stays unknown.",
        )
    elif coverage is not None and coverage < 0.5:
        finding(
            SEVERITY_WARNING,
            "sparse_gps_trace",
            f"The GPS trace covers {format_percent(coverage)} of the trip window, so the "
            "measured distance is a lower bound rather than the full route.",
        )
    if odometer_km is not None:
        finding(
            SEVERITY_INFO,
            "odometer_cross_check",
            f"An odometer difference of {format_km(odometer_km)} was supplied manually. It is "
            "shown as a cross-check only; GPS remains the distance source of record.",
        )
    if largest_gap is not None and largest_gap > 600:
        finding(
            SEVERITY_WARNING,
            "gps_gap",
            f"The largest gap between GPS fixes is {format_duration(largest_gap)}. Distance "
            "travelled inside that gap is missed.",
        )
    if totals.get("boarding_total") is None or totals.get("alighting_total") is None:
        finding(
            SEVERITY_WARNING,
            "missing_headcount",
            "Boarding and alighting counts were not recorded, so occupancy and seat capacity "
            "cannot be verified for this trip.",
        )
    if revenue_minor is None:
        finding(
            SEVERITY_WARNING,
            "missing_revenue",
            "No cash revenue was recorded, so a remittance cannot be reconciled against this trip.",
        )
    if mismatch_flags:
        finding(
            SEVERITY_CRITICAL,
            "reconciliation_mismatch",
            "Reconciliation mismatches were detected: " + humanise_list(mismatch_flags) + ".",
        )
    if issues:
        finding(
            SEVERITY_WARNING,
            "data_issues",
            "Data issues were detected: " + humanise_list(issues) + ".",
        )
    if unknowns:
        finding(
            SEVERITY_INFO,
            "unknown_fields",
            f"{len(set(unknowns))} fields are unknown for this trip "
            f"({humanise_list(unknowns)}). Unknown is not zero.",
        )
    if not findings:
        finding(SEVERITY_INFO, "clean", "No data problems were detected for this trip.")

    headline_parts = [
        trip.get("route_name") or "Unnamed route",
        status_label,
        format_duration(duration_seconds),
        format_km(distance_km) + " by GPS" if distance_km is not None else "distance not recorded",
    ]

    sections = [
        {
            "id": "trip",
            "title": "Trip",
            "items": [
                _item("Route", trip.get("route_name"), trip.get("route_name") or NOT_RECORDED,
                      status=STATUS_OK if trip.get("route_name") else STATUS_UNKNOWN),
                _item("Province", trip.get("province"), trip.get("province") or NOT_RECORDED,
                      status=STATUS_OK if trip.get("province") else STATUS_UNKNOWN),
                _item("Status", status_key, status_label),
                _item("Bus", efficiency.get("vehicle_id"), bus_display, hint=bus_hint),
                _item("Conductor", trip.get("conductor_id"), trip.get("conductor_id") or NOT_RECORDED,
                      status=STATUS_OK if trip.get("conductor_id") else STATUS_UNKNOWN),
                _item("Driver", trip.get("driver_id"), trip.get("driver_id") or NOT_RECORDED,
                      status=STATUS_OK if trip.get("driver_id") else STATUS_UNKNOWN,
                      hint=None if trip.get("driver_id") else "No driver was named for this trip."),
                _item("Started", trip.get("started_at"), format_datetime(trip.get("started_at"))),
                _item("Ended", trip.get("ended_at"), format_datetime(trip.get("ended_at")),
                      status=STATUS_OK if trip.get("ended_at") else STATUS_UNKNOWN),
                _item("Duration", duration_seconds, format_duration(duration_seconds),
                      status=STATUS_OK if duration_seconds is not None else STATUS_UNKNOWN),
            ],
        },
        {
            "id": "distance",
            "title": "Distance and GPS",
            "items": [
                _item(
                    "Distance source",
                    distance_source,
                    "GPS trace" if distance_source == "gps" else NOT_RECORDED,
                    status=STATUS_OK if distance_source == "gps" else STATUS_UNKNOWN,
                    hint=None if distance_source == "gps"
                    else "GPS is the only trusted distance source; nothing usable was recorded.",
                ),
                _item("Distance", distance_km, format_km(distance_km),
                      status=STATUS_OK if distance_km is not None else STATUS_UNKNOWN),
                _item("GPS fixes", gps_points, format_count(gps_points),
                      status=STATUS_OK if gps_points >= 2 else STATUS_UNKNOWN),
                _item("GPS coverage", coverage, format_percent(coverage),
                      status=STATUS_OK if (coverage or 0) >= 0.5 else STATUS_UNKNOWN,
                      hint="Share of the trip window covered by the GPS trace."),
                _item("Largest GPS gap", largest_gap, format_duration(largest_gap),
                      status=STATUS_OK if largest_gap is not None else STATUS_UNKNOWN),
                _item("Odometer cross-check", odometer_km, format_km(odometer_km),
                      status=STATUS_WARNING if odometer_km is not None else STATUS_UNKNOWN,
                      hint="Manually supplied, not used as the distance source."),
            ],
        },
        {
            "id": "passengers",
            "title": "Passengers and cash",
            "items": [
                _item("Seat capacity", capacity, format_count(capacity),
                      status=STATUS_OK if capacity is not None else STATUS_UNKNOWN),
                _item("Occupancy at start", trip.get("occupancy_start"), format_count(trip.get("occupancy_start"))),
                _item("Occupancy at end", trip.get("occupancy_end"), format_count(trip.get("occupancy_end")),
                      status=STATUS_OK if trip.get("occupancy_end") is not None else STATUS_UNKNOWN),
                _item("Boarded", totals.get("boarding_total"), format_count(totals.get("boarding_total")),
                      status=STATUS_OK if totals.get("boarding_total") is not None else STATUS_UNKNOWN),
                _item("Alighted", totals.get("alighting_total"), format_count(totals.get("alighting_total")),
                      status=STATUS_OK if totals.get("alighting_total") is not None else STATUS_UNKNOWN),
                _item("Paying passengers", totals.get("paying_total"), format_count(totals.get("paying_total")),
                      status=STATUS_OK if totals.get("paying_total") is not None else STATUS_UNKNOWN),
                _item("Free passengers", totals.get("free_total"), format_count(totals.get("free_total")),
                      status=STATUS_OK if totals.get("free_total") is not None else STATUS_UNKNOWN),
                _item("Cash revenue", revenue_minor, format_money(revenue_minor, currency),
                      status=STATUS_OK if revenue_minor is not None else STATUS_UNKNOWN),
                _item("Stopovers", totals.get("stopover_count"), format_count(totals.get("stopover_count"))),
                _item("Review required", reconciliation.get("human_review_required"),
                      "Yes" if reconciliation.get("human_review_required") else "No",
                      status=STATUS_WARNING if reconciliation.get("human_review_required") else STATUS_OK),
            ],
        },
    ]

    return {
        "trip_id": trip.get("trip_id"),
        "generated_at": generated_at,
        "headline": " · ".join(headline_parts),
        "status": {"key": status_key, "label": status_label},
        "sections": sections,
        "findings": findings,
        "unknowns": humanise_tokens(unknowns),
        "mismatch_flags": humanise_tokens(mismatch_flags),
        "currency": currency,
        "notes": [
            "Times are shown in UTC. Production should localise to the operator's declared timezone.",
            f"Amounts are shown in {currency}. Production should take currency from the operator's accounting policy.",
            "Straight-line GPS distance, not road map matching. Treat it as a lower bound when coverage is sparse.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
        "raw": {"trip": trip, "efficiency": efficiency, "reconciliation": reconciliation},
    }


# ============================================================================
# Trip reconciliation report (human-readable)
# ============================================================================

def _plain_value(value: Any) -> str:
    """Render a stored correction value without JSON punctuation."""
    if value is None:
        return NOT_RECORDED
    if isinstance(value, str):
        try:
            import json

            parsed = json.loads(value)
        except (TypeError, ValueError):
            return value
        if isinstance(parsed, (str, int, float, bool)) or parsed is None:
            return NOT_RECORDED if parsed is None else str(parsed)
        return ", ".join(f"{humanise_unknown(k)}: {_plain_value(v)}" for k, v in parsed.items()) if isinstance(parsed, dict) else str(parsed)
    return str(value)


def build_trip_reconciliation_report(
    reconciliation: dict[str, Any],
    *,
    currency: str = "PHP",
) -> dict[str, Any]:
    """Human-readable shaping of trip_reconciliation() output."""
    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    totals = reconciliation.get("totals") or {}
    conductor_revenue = reconciliation.get("conductor_reported_revenue_minor")
    remitted = reconciliation.get("remitted_cash_minor")
    revenue_variance = reconciliation.get("revenue_variance_minor")
    revenue_status = reconciliation.get("revenue_status")
    human_review_required = reconciliation.get("human_review_required", False)
    issues = list(reconciliation.get("issues", []))
    unknowns = list(reconciliation.get("unknowns", []))
    mismatch_flags = list(reconciliation.get("mismatch_flags", []))
    source_disagreement = list(reconciliation.get("source_disagreement", []))
    stopover_reconciliations = list(reconciliation.get("stopover_reconciliation") or [])
    corrections = list(reconciliation.get("corrections") or [])

    route = reconciliation.get("route") or NOT_RECORDED
    bus = reconciliation.get("vehicle_id") or NOT_RECORDED
    conductor = reconciliation.get("conductor_id") or NOT_RECORDED
    capacity = reconciliation.get("capacity")

    if revenue_variance is not None and revenue_variance != 0:
        finding(
            SEVERITY_WARNING,
            "revenue_variance",
            f"Cash variance of {format_money(revenue_variance, currency)}: conductor-reported "
            f"revenue ({format_money(conductor_revenue, currency)}) minus remitted cash "
            f"({format_money(remitted, currency)}).",
        )
    if conductor_revenue is None:
        finding(
            SEVERITY_WARNING,
            "missing_revenue",
            "No conductor-reported revenue was recorded, so remittance cannot be reconciled.",
        )
    if totals.get("boarding_total") is None or totals.get("alighting_total") is None:
        finding(
            SEVERITY_WARNING,
            "missing_headcount",
            "Boarding and alighting counts were not recorded.",
        )
    if human_review_required or issues or mismatch_flags or source_disagreement:
        finding(
            SEVERITY_WARNING,
            "human_review_required",
            "Human review is required for this trip.",
        )
    if not findings:
        finding(SEVERITY_INFO, "clean", "No data problems were detected.")

    sections = [
        {
            "id": "trip",
            "title": "Trip",
            "items": [
                _item("Route", route, route),
                _item("Bus", bus, bus),
                _item("Conductor", conductor, conductor),
                _item("Capacity", capacity, format_count(capacity)),
            ],
        },
        {
            "id": "passengers",
            "title": "Passengers",
            "items": [
                _item("Boarded", totals.get("boarding_total"), format_count(totals.get("boarding_total")),
                      status=STATUS_OK if totals.get("boarding_total") is not None else STATUS_UNKNOWN),
                _item("Alighted", totals.get("alighting_total"), format_count(totals.get("alighting_total")),
                      status=STATUS_OK if totals.get("alighting_total") is not None else STATUS_UNKNOWN),
                _item("Paying passengers", totals.get("paying_total"), format_count(totals.get("paying_total")),
                      status=STATUS_OK if totals.get("paying_total") is not None else STATUS_UNKNOWN),
                _item("Free passengers", totals.get("free_total"), format_count(totals.get("free_total")),
                      status=STATUS_OK if totals.get("free_total") is not None else STATUS_UNKNOWN),
            ],
        },
        {
            "id": "cash",
            "title": "Cash and Revenue",
            "items": [
                _item("Conductor-reported revenue", conductor_revenue,
                      format_money(conductor_revenue, currency),
                      status=STATUS_OK if conductor_revenue is not None else STATUS_UNKNOWN),
                _item("Cash remitted", remitted,
                      format_money(remitted, currency),
                      status=STATUS_OK if remitted is not None else STATUS_UNKNOWN),
                _item("Revenue variance", revenue_variance,
                      format_money(revenue_variance, currency),
                      status=STATUS_OK if revenue_variance is not None else STATUS_UNKNOWN,
                      hint="Conductor-reported revenue minus remitted cash."),
                _item("Revenue status", revenue_status,
                      humanise_unknown(revenue_status) if revenue_status else NOT_RECORDED,
                      hint="Conductor-reported revenue is not independently verified."),
            ],
        },
        {
            "id": "review",
            "title": "Review Signals",
            "items": [
                _item("Issues", humanise_tokens(issues), humanise_list(issues) or "None recorded",
                      status=STATUS_WARNING if issues else STATUS_OK),
                _item("Source disagreements", humanise_tokens(source_disagreement),
                      humanise_list(source_disagreement) or "None recorded",
                      status=STATUS_WARNING if source_disagreement else STATUS_OK),
                _item("Mismatch flags", humanise_tokens(mismatch_flags),
                      humanise_list(mismatch_flags) or "None recorded",
                      status=STATUS_WARNING if mismatch_flags else STATUS_OK),
                _item("Unknown fields", humanise_tokens(unknowns),
                      humanise_list(unknowns) or "None recorded",
                      status=STATUS_UNKNOWN if unknowns else STATUS_OK,
                      hint="Unknown is not zero: a blank value means the measurement was not recorded."),
                _item("Corrections recorded", len(corrections), format_count(len(corrections))),
                _item("Human review required", human_review_required,
                      _yes_no(human_review_required),
                      status=STATUS_WARNING if human_review_required else STATUS_OK),
            ],
        },
    ]

    if stopover_reconciliations:
        stopover_items: list[dict[str, Any]] = []
        for index, stopover in enumerate(stopover_reconciliations, start=1):
            sid = stopover.get("stopover_id") or f"Stopover {index}"
            prefix = f"Stopover {index} ({sid})"
            s_issues = list(stopover.get("issues") or [])
            s_disagreements = list(stopover.get("source_disagreement") or [])
            s_unknowns = list(stopover.get("unknowns") or [])
            evidence_ids = list(stopover.get("evidence_ids") or [])
            review = bool(stopover.get("human_review_required"))
            stopover_items.extend(
                [
                    _item(f"{prefix} — Issues", humanise_tokens(s_issues), humanise_list(s_issues) or "None recorded",
                          status=STATUS_WARNING if s_issues else STATUS_OK),
                    _item(f"{prefix} — Source disagreements", humanise_tokens(s_disagreements),
                          humanise_list(s_disagreements) or "None recorded",
                          status=STATUS_WARNING if s_disagreements else STATUS_OK),
                    _item(f"{prefix} — Unknown fields", humanise_tokens(s_unknowns),
                          humanise_list(s_unknowns) or "None recorded",
                          status=STATUS_UNKNOWN if s_unknowns else STATUS_OK),
                    _item(f"{prefix} — Calculated occupancy after stop", stopover.get("occupancy_after_calculated"),
                          format_count(stopover.get("occupancy_after_calculated")),
                          status=STATUS_OK if stopover.get("occupancy_after_calculated") is not None else STATUS_UNKNOWN),
                    _item(f"{prefix} — Reported occupancy after stop", stopover.get("occupancy_after_reported"),
                          format_count(stopover.get("occupancy_after_reported")),
                          status=STATUS_OK if stopover.get("occupancy_after_reported") is not None else STATUS_UNKNOWN),
                    _item(f"{prefix} — Evidence files", len(evidence_ids), format_count(len(evidence_ids))),
                    _item(f"{prefix} — Confidence", stopover.get("confidence"),
                          format_percent(stopover.get("confidence")),
                          status=STATUS_OK if stopover.get("confidence") is not None else STATUS_UNKNOWN),
                    _item(f"{prefix} — Human review required", review, _yes_no(review),
                          status=STATUS_WARNING if review else STATUS_OK),
                ]
            )
        sections.append(
            {
                "id": "stopover_reconciliations",
                "title": "Stopover Reconciliations",
                "items": stopover_items,
            }
        )
    else:
        sections.append(
            {
                "id": "stopover_reconciliations",
                "title": "Stopover Reconciliations",
                "items": [_item("Stopovers recorded", 0, "0")],
            }
        )

    if corrections:
        correction_items: list[dict[str, Any]] = []
        for index, correction in enumerate(corrections, start=1):
            field = humanise_unknown(correction.get("field_name"))
            original = _plain_value(correction.get("original_value_json"))
            corrected = _plain_value(correction.get("corrected_value_json"))
            reason = correction.get("reason") or NOT_RECORDED
            actor = correction.get("actor_id") or NOT_RECORDED
            approved_by = correction.get("approved_by") or NOT_RECORDED
            correction_items.append(
                _item(
                    f"Correction {index} — {field}",
                    {"original": original, "corrected": corrected},
                    f"{original} → {corrected}",
                    hint=f"Reason: {reason}. Recorded by {actor}; approved by {approved_by}.",
                )
            )
        sections.append(
            {
                "id": "corrections",
                "title": "Corrections",
                "items": correction_items,
            }
        )

    return {
        "trip_id": reconciliation.get("trip_id"),
        "headline": f"{route} · Reconciliation",
        "sections": sections,
        "findings": findings,
        "unknowns": humanise_tokens(unknowns),
        "mismatch_flags": humanise_tokens(mismatch_flags),
        "currency": currency,
        "notes": [
            "Revenue is conductor-reported and not independently verified unless stated.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
        "raw": reconciliation,
    }


# ============================================================================
# Trip efficiency report (human-readable)
# ============================================================================

def build_trip_efficiency_report(
    efficiency: dict[str, Any],
    *,
    currency: str = "PHP",
) -> dict[str, Any]:
    """Human-readable shaping of trip_efficiency() output.

    Labels raw efficiency fields with plain-language units and findings.
    """
    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    route = efficiency.get("route") or NOT_RECORDED
    vehicle_id = efficiency.get("vehicle_id") or NOT_RECORDED
    conductor_id = efficiency.get("conductor_id") or NOT_RECORDED
    distance_km = efficiency.get("distance_km")
    distance_source = efficiency.get("distance_source") or "unknown"
    duration_seconds = efficiency.get("duration_seconds")
    gps_points = int(efficiency.get("gps_point_count") or 0)
    coverage = efficiency.get("gps_coverage_ratio")
    largest_gap = efficiency.get("gps_largest_gap_seconds")
    odometer_km = efficiency.get("odometer_cross_check_km")
    boarding_total = efficiency.get("boarding_total")
    alighting_total = efficiency.get("alighting_total")
    paying_count = efficiency.get("paying_count")
    free_count = efficiency.get("free_count")
    revenue_minor = efficiency.get("revenue_minor")
    capacity = efficiency.get("capacity")
    occupancy_start = efficiency.get("occupancy_start")
    occupancy_end = efficiency.get("occupancy_end")
    unknowns = list(efficiency.get("unknowns") or [])
    mismatch_flags = list(efficiency.get("mismatch_flags") or [])

    if duration_seconds is not None and duration_seconds < 60:
        finding(
            SEVERITY_WARNING,
            "implausible_duration",
            f"This record lasts {format_duration(duration_seconds)}. That is far too short "
            "to be a real provincial trip, so treat it as a test or seed record.",
        )
    if distance_km is None and gps_points == 0:
        finding(
            SEVERITY_WARNING,
            "no_gps_trace",
            "No GPS fixes were recorded for this trip, so distance, speed and cost per km "
            "cannot be calculated.",
        )
    elif distance_km is None:
        finding(
            SEVERITY_WARNING,
            "single_gps_fix",
            "Only one GPS fix was recorded. One fix proves a position, not movement, so "
            "distance stays unknown.",
        )
    elif coverage is not None and coverage < 0.5:
        finding(
            SEVERITY_WARNING,
            "sparse_gps_trace",
            f"The GPS trace covers {format_percent(coverage)} of the trip window, so the "
            "measured distance is a lower bound rather than the full route.",
        )
    if odometer_km is not None:
        finding(
            SEVERITY_INFO,
            "odometer_cross_check",
            f"An odometer difference of {format_km(odometer_km)} was supplied manually. It is "
            "shown as a cross-check only; GPS remains the distance source of record.",
        )
    if largest_gap is not None and largest_gap > 600:
        finding(
            SEVERITY_WARNING,
            "gps_gap",
            f"The largest gap between GPS fixes is {format_duration(largest_gap)}. Distance "
            "travelled inside that gap is missed.",
        )
    if boarding_total is None or alighting_total is None:
        finding(
            SEVERITY_WARNING,
            "missing_headcount",
            "Boarding and alighting counts were not recorded, so occupancy and seat capacity "
            "cannot be verified for this trip.",
        )
    if revenue_minor is None:
        finding(
            SEVERITY_WARNING,
            "missing_revenue",
            "No cash revenue was recorded, so a remittance cannot be reconciled against this trip.",
        )
    if mismatch_flags:
        finding(
            SEVERITY_CRITICAL,
            "reconciliation_mismatch",
            "Reconciliation mismatches were detected: " + humanise_list(mismatch_flags) + ".",
        )
    if unknowns:
        finding(
            SEVERITY_INFO,
            "unknown_fields",
            f"{len(set(unknowns))} fields are unknown for this trip "
            f"({humanise_list(unknowns)}). Unknown is not zero.",
        )
    if not findings:
        finding(SEVERITY_INFO, "clean", "No data problems were detected for this trip.")

    headline_parts = [
        route,
        "Trip Efficiency",
        format_duration(duration_seconds),
        format_km(distance_km) + " by GPS" if distance_km is not None else "distance not recorded",
    ]

    sections = [
        {
            "id": "trip",
            "title": "Trip",
            "items": [
                _item("Route", route, route),
                _item("Bus", vehicle_id, vehicle_id),
                _item("Conductor", conductor_id, conductor_id),
                _item("Started", efficiency.get("trip_started_at"), format_datetime(efficiency.get("trip_started_at"))),
                _item("Duration", duration_seconds, format_duration(duration_seconds),
                      status=STATUS_OK if duration_seconds is not None else STATUS_UNKNOWN),
                _item("Conditional", None, "Yes" if efficiency.get("conditional") else "No"),
            ],
        },
        {
            "id": "distance",
            "title": "Distance and GPS",
            "items": [
                _item(
                    "Distance source",
                    distance_source,
                    "GPS trace" if distance_source == "gps" else NOT_RECORDED,
                    status=STATUS_OK if distance_source == "gps" else STATUS_UNKNOWN,
                    hint=None if distance_source == "gps"
                    else "GPS is the only trusted distance source; nothing usable was recorded.",
                ),
                _item("Distance", distance_km, format_km(distance_km),
                      status=STATUS_OK if distance_km is not None else STATUS_UNKNOWN),
                _item("GPS fixes", gps_points, format_count(gps_points),
                      status=STATUS_OK if gps_points >= 2 else STATUS_UNKNOWN),
                _item("GPS coverage", coverage, format_percent(coverage),
                      status=STATUS_OK if (coverage or 0) >= 0.5 else STATUS_UNKNOWN,
                      hint="Share of the trip window covered by the GPS trace."),
                _item("Largest GPS gap", largest_gap, format_duration(largest_gap),
                      status=STATUS_OK if largest_gap is not None else STATUS_UNKNOWN),
                _item("Odometer cross-check", odometer_km, format_km(odometer_km),
                      status=STATUS_WARNING if odometer_km is not None else STATUS_UNKNOWN,
                      hint="Manually supplied, not used as the distance source."),
            ],
        },
        {
            "id": "passengers",
            "title": "Passengers and cash",
            "items": [
                _item("Seat capacity", capacity, format_count(capacity),
                      status=STATUS_OK if capacity is not None else STATUS_UNKNOWN),
                _item("Occupancy at start", occupancy_start, format_count(occupancy_start)),
                _item("Occupancy at end", occupancy_end, format_count(occupancy_end),
                      status=STATUS_OK if occupancy_end is not None else STATUS_UNKNOWN),
                _item("Boarded", boarding_total, format_count(boarding_total),
                      status=STATUS_OK if boarding_total is not None else STATUS_UNKNOWN),
                _item("Alighted", alighting_total, format_count(alighting_total),
                      status=STATUS_OK if alighting_total is not None else STATUS_UNKNOWN),
                _item("Paying passengers", paying_count, format_count(paying_count),
                      status=STATUS_OK if paying_count is not None else STATUS_UNKNOWN),
                _item("Free passengers", free_count, format_count(free_count),
                      status=STATUS_OK if free_count is not None else STATUS_UNKNOWN),
                _item("Cash revenue", revenue_minor, format_money(revenue_minor, currency),
                      status=STATUS_OK if revenue_minor is not None else STATUS_UNKNOWN),
            ],
        },
    ]

    return {
        "trip_id": efficiency.get("trip_id"),
        "headline": " · ".join(headline_parts),
        "sections": sections,
        "findings": findings,
        "unknowns": humanise_tokens(unknowns),
        "mismatch_flags": humanise_tokens(mismatch_flags),
        "currency": currency,
        "notes": [
            "Straight-line GPS distance, not road map matching. Treat it as a lower bound when coverage is sparse.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
        "raw": efficiency,
    }


# ============================================================================
# Fleet efficiency report (human-readable)
# ============================================================================

def build_fleet_efficiency_report(
    fleet_data: dict[str, Any],
    *,
    currency: str = "PHP",
    include_raw: bool = False,
) -> dict[str, Any]:
    """Human-readable shaping of fleet_efficiency() output.

    Fleet-wide reports stay aggregate-only by default: per-trip rows are not
    embedded, and the raw source dataset is opt-in via ``include_raw``.
    """
    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    period_days = fleet_data.get("period_days", 30)
    trip_count = fleet_data.get("trip_count", 0)
    totals = fleet_data.get("totals") or {}
    verified_fuel = fleet_data.get("verified_fuel_expense_minor")
    verified_maintenance = fleet_data.get("verified_maintenance_expense_minor")
    verified_invoices = fleet_data.get("verified_invoice_total_minor")
    unknowns = list(fleet_data.get("unknowns", []))
    mismatch_flags = list(fleet_data.get("mismatch_flags", []))

    if mismatch_flags:
        finding(
            SEVERITY_WARNING,
            "mismatch_flags",
            f"{len(mismatch_flags)} reconciliation mismatch flag(s) detected across trips.",
        )
    if unknowns:
        finding(
            SEVERITY_INFO,
            "unknown_fields",
            f"{len(unknowns)} field(s) unknown across the fleet: " + humanise_list(unknowns) + ".",
        )
    if not findings:
        finding(SEVERITY_INFO, "clean", "No data problems were detected across the fleet.")

    def fleet_item(label: str, value: Any, display: str, *, hint: str | None = None) -> dict[str, Any]:
        return _item(
            label,
            value,
            display,
            status=STATUS_OK if value is not None else STATUS_UNKNOWN,
            hint=hint,
        )

    sections = [
        {
            "id": "summary",
            "title": "Fleet Summary",
            "items": [
                fleet_item("Period", f"{period_days} days", f"{period_days} days"),
                fleet_item("Completed trips", trip_count, format_count(trip_count)),
                fleet_item("Total distance", totals.get("distance_km"), format_km(totals.get("distance_km")),
                           hint="GPS remains the only distance source of record."),
                fleet_item("Total idle minutes", totals.get("idle_minutes"), format_count(totals.get("idle_minutes"))),
                fleet_item("Total stopovers", totals.get("stopover_count"), format_count(totals.get("stopover_count"))),
                fleet_item("Total boarded", totals.get("boarding_total"), format_count(totals.get("boarding_total"))),
                fleet_item("Total alighted", totals.get("alighting_total"), format_count(totals.get("alighting_total"))),
                fleet_item("Total revenue", totals.get("revenue_minor"), format_money(totals.get("revenue_minor"), currency)),
            ],
        },
        {
            "id": "verified_expenses",
            "title": "Verified Expenses",
            "items": [
                fleet_item("Verified fuel expense", verified_fuel,
                           format_money(verified_fuel, currency)),
                fleet_item("Verified maintenance expense", verified_maintenance,
                           format_money(verified_maintenance, currency)),
                fleet_item("Verified invoice total", verified_invoices,
                           format_money(verified_invoices, currency)),
            ],
        },
    ]

    report = {
        "period_days": period_days,
        "headline": f"Fleet Efficiency — {period_days} Days",
        "sections": sections,
        "findings": findings,
        "unknowns": humanise_tokens(unknowns),
        "mismatch_flags": humanise_tokens(mismatch_flags),
        "currency": currency,
        "notes": [
            "Distance is straight-line GPS, not road map matching.",
            "Fleet summary only; inspect a single trip for per-trip details.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
    }
    if include_raw:
        report["raw"] = fleet_data
    return report


# ============================================================================
# Maintenance exceptions report (human-readable)
# ============================================================================

MAINTENANCE_COMPONENT_LABELS = {
    "tire": "Tire",
    "brake_pad": "Brake pad",
    "brake_rotor": "Brake rotor",
    "brake_disc": "Brake disc",
    "brake_caliper": "Brake caliper",
    "brake_fluid": "Brake fluid",
    "engine": "Engine",
    "oil": "Oil",
    "oil_filter": "Oil filter",
    "air_filter": "Air filter",
    "fuel_filter": "Fuel filter",
    "transmission": "Transmission",
    "clutch": "Clutch",
    "suspension": "Suspension",
    "steering": "Steering",
    "battery": "Battery",
    "belt": "Belt",
    "hose": "Hose",
    "wheel_alignment": "Wheel alignment",
    "inspection": "Inspection",
    "other": "Other",
}

MAINTENANCE_DUE_STATUS_LABELS = {
    "overdue": "Overdue",
    "overdue_safety_check": "Overdue — safety check required",
    "due": "Due now",
    "due_soon": "Due soon",
    "inspection_required": "Inspection required",
    "ok": "OK",
    "unknown": "Not recorded",
}

MAINTENANCE_PRIORITY_LABELS = {
    "routine": "Routine",
    "critical": "Critical",
    "safety_critical": "Safety critical",
}


def _sentence_label(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def _remaining_display(value: float | None, unit: str, *, decimals: int = 1) -> tuple[str, str]:
    if value is None:
        return NOT_RECORDED, STATUS_UNKNOWN
    amount = float(value)
    if amount < 0:
        return f"Overdue by {abs(amount):,.{decimals}f} {unit}", STATUS_CRITICAL
    if amount == 0:
        return "Due now", STATUS_CRITICAL
    return f"{amount:,.{decimals}f} {unit} remaining", STATUS_WARNING


ATTENTION_DUE_STATUS_RANK = {
    "overdue_safety_check": 0,
    "overdue": 1,
    "due": 2,
    "inspection_required": 3,
    "due_soon": 4,
    "unknown": 5,
    "ok": 6,
}


def _attention_due_label(due_status: str) -> str:
    return MAINTENANCE_DUE_STATUS_LABELS.get(
        due_status, _sentence_label(humanise_unknown(due_status))
    )


def _attention_is_critical(due_status: str, safety_critical: bool) -> bool:
    return due_status in {"overdue", "overdue_safety_check"} or (
        safety_critical and due_status != "ok"
    )


def _attention_component_title(item: dict[str, Any], index: int) -> str:
    component_type = str(item.get("component_type") or "")
    component_label = MAINTENANCE_COMPONENT_LABELS.get(
        component_type, _sentence_label(humanise_unknown(component_type))
    )
    return item.get("service_name") or component_label or f"Component {index}"


def _maintenance_attention_items(item: dict[str, Any], index: int) -> list[dict[str, Any]]:
    due_status = str(item.get("due_status") or "unknown")
    due_label = _attention_due_label(due_status)
    priority = str(item.get("priority") or "routine")
    priority_label = MAINTENANCE_PRIORITY_LABELS.get(
        priority, _sentence_label(humanise_unknown(priority))
    )
    safety_critical = bool(item.get("safety_critical"))
    status_tone = STATUS_CRITICAL if _attention_is_critical(due_status, safety_critical) else STATUS_WARNING
    due_reasons = list(item.get("due_reasons") or [])
    overdue_reasons = list(item.get("overdue_reasons") or [])
    due_soon_reasons = list(item.get("due_soon_reasons") or [])
    unknowns = list(item.get("unknowns") or [])
    evidence = list(item.get("evidence") or [])
    component_type = str(item.get("component_type") or "")
    component_label = MAINTENANCE_COMPONENT_LABELS.get(
        component_type, _sentence_label(humanise_unknown(component_type))
    )
    action_token = str(item.get("recommended_action") or "")
    action_label = _sentence_label(humanise_unknown(action_token)) if action_token else NOT_RECORDED
    confidence = item.get("confidence")

    km_display, km_status = _remaining_display(item.get("km_remaining"), "km")
    hours_display, hours_status = _remaining_display(item.get("hours_remaining"), "hours")
    days_value = item.get("days_remaining")
    if days_value is None:
        days_display, days_status = NOT_RECORDED, STATUS_UNKNOWN
    else:
        days_display, days_status = _remaining_display(days_value, "days", decimals=0)

    def reason_display(tokens: list[str]) -> str:
        text = humanise_list(tokens)
        return _sentence_label(text) if text else "None recorded"

    return [
        _item("Component", component_type, component_label),
        _item("Due status", due_status, due_label, status=status_tone,
              hint="Conditional reminder only — not a mechanical certification."),
        _item("Priority", priority, priority_label,
              status=STATUS_WARNING if priority in {"critical", "safety_critical"} else STATUS_OK),
        _item("Safety critical", safety_critical, _yes_no(safety_critical),
              status=STATUS_WARNING if safety_critical else STATUS_OK),
        _item("Due now because", humanise_tokens(due_reasons), reason_display(due_reasons),
              status=STATUS_WARNING if due_reasons else STATUS_OK),
        _item("Overdue because", humanise_tokens(overdue_reasons), reason_display(overdue_reasons),
              status=STATUS_CRITICAL if overdue_reasons else STATUS_OK),
        _item("Due soon because", humanise_tokens(due_soon_reasons), reason_display(due_soon_reasons),
              status=STATUS_WARNING if due_soon_reasons else STATUS_OK),
        _item("Distance remaining", item.get("km_remaining"), km_display, status=km_status),
        _item("Engine hours remaining", item.get("hours_remaining"), hours_display, status=hours_status),
        _item("Days remaining", days_value, days_display, status=days_status),
        _item("Recommended action", action_token, action_label,
              status=STATUS_WARNING if due_status not in {"ok", "unknown"} else STATUS_UNKNOWN,
              hint="Action requires qualified inspection and mechanic approval."),
        _item("Evidence", humanise_tokens(evidence),
              _sentence_label(humanise_list(evidence)) if evidence else "None recorded",
              status=STATUS_OK),
        _item("Unknown fields", humanise_tokens(unknowns),
              _sentence_label(humanise_list(unknowns)) if unknowns else "None recorded",
              status=STATUS_UNKNOWN if unknowns else STATUS_OK,
              hint="Unknown is not zero: a blank item means the measurement was not recorded."),
        _item("Confidence", confidence, format_percent(confidence),
              status=STATUS_UNKNOWN if not confidence else STATUS_OK,
              hint="Confidence in the reminder basis, not proof of component condition."),
        _item("Component ID", item.get("component_id"), item.get("component_id") or NOT_RECORDED),
    ]


def _maintenance_vehicle_section(
    vehicle_id: str | None,
    components: list[tuple[int, dict[str, Any]]],
    *,
    index: int,
) -> dict[str, Any]:
    """One collapsible bus row; its components are nested inside the dropdown."""
    count = len(components)
    safety_count = sum(1 for _, item in components if item.get("safety_critical"))
    statuses = [str(item.get("due_status") or "unknown") for _, item in components]
    worst_status = min(statuses, key=lambda s: ATTENTION_DUE_STATUS_RANK.get(s, 5))
    worst_label = _attention_due_label(worst_status)
    critical = any(
        _attention_is_critical(str(item.get("due_status") or "unknown"), bool(item.get("safety_critical")))
        for _, item in components
    )
    actions: list[str] = []
    for _, item in components:
        token = str(item.get("recommended_action") or "")
        if token:
            label = _sentence_label(humanise_unknown(token))
            if label not in actions:
                actions.append(label)
    noun = "component" if count == 1 else "components"
    verb = "needs" if count == 1 else "need"
    badge = f"{safety_count} safety-critical · {worst_label}" if safety_count else worst_label
    children = []
    for component_index, item in components:
        due_status = str(item.get("due_status") or "unknown")
        component_critical = _attention_is_critical(due_status, bool(item.get("safety_critical")))
        children.append(
            {
                "id": f"component_{item.get('component_id') or component_index}",
                "title": f"{_attention_component_title(item, component_index)} — {_attention_due_label(due_status)}",
                "status": STATUS_CRITICAL if component_critical else STATUS_WARNING,
                "items": _maintenance_attention_items(item, component_index),
            }
        )
    return {
        "id": f"attention_vehicle_{vehicle_id or index}",
        "title": f"{vehicle_id or NOT_RECORDED} — {count} {noun} {verb} attention",
        "collapsible": True,
        "status": STATUS_CRITICAL if critical else STATUS_WARNING,
        "badge": badge,
        "items": [
            _item("Vehicle", vehicle_id, vehicle_id or NOT_RECORDED),
            _item("Components needing attention", count, format_count(count),
                  status=STATUS_WARNING),
            _item("Safety-critical components", safety_count, format_count(safety_count),
                  status=STATUS_WARNING if safety_count else STATUS_OK),
            _item("Worst due status", worst_status, worst_label,
                  status=STATUS_CRITICAL if critical else STATUS_WARNING),
            _item("Recommended actions", humanise_tokens(actions),
                  "; ".join(actions) if actions else NOT_RECORDED,
                  status=STATUS_WARNING if actions else STATUS_UNKNOWN),
        ],
        "children": children,
    }


def build_maintenance_exceptions_report(
    data: dict[str, Any],
    *,
    currency: str = "PHP",
    attention_limit: int = 50,
    attention_offset: int = 0,
    include_raw: bool = False,
) -> dict[str, Any]:
    """Human-readable shaping of maintenance attention + reconciliation exceptions.

    Attention is grouped by bus and paged by bus (default 50 buses per page).
    Each bus is a collapsible dropdown containing its component details. Raw
    records are opt-in so the report stays bounded as the fleet grows.
    """
    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    attention = list(data.get("maintenance_attention") or [])
    total_components = len(attention)
    limit = max(1, min(int(attention_limit), 100))
    offset = max(0, int(attention_offset))

    grouped: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for index, item in enumerate(attention, start=1):
        vehicle_key = str(item.get("vehicle_id") or NOT_RECORDED)
        grouped.setdefault(vehicle_key, []).append((index, item))

    def vehicle_sort_key(pair: tuple[str, list[tuple[int, dict[str, Any]]]]) -> tuple[int, int, str]:
        vehicle_key, components = pair
        critical = any(
            _attention_is_critical(
                str(item.get("due_status") or "unknown"),
                bool(item.get("safety_critical")),
            )
            for _, item in components
        )
        safety = any(bool(item.get("safety_critical")) for _, item in components)
        return (0 if critical else 1, 0 if safety else 1, vehicle_key)

    vehicles = sorted(grouped.items(), key=vehicle_sort_key)
    total_vehicles = len(vehicles)
    vehicle_page = vehicles[offset : offset + limit]

    reconciliation = data.get("reconciliation") or {}
    human_review_required = bool(data.get("human_review_required"))
    trial = reconciliation.get("trial_balance") or {}
    invoice_issues = list(reconciliation.get("invoice_issues") or [])
    trip_exception_count = reconciliation.get("trip_reconciliation_exception_count")
    verified_fuel_count = reconciliation.get("verified_fuel_record_count")

    unknowns_raw: set[str] = set()
    safety_count = 0
    critical_count = 0
    for item in attention:
        unknowns_raw.update(str(token) for token in (item.get("unknowns") or []))
        if item.get("safety_critical"):
            safety_count += 1
        if _attention_is_critical(str(item.get("due_status") or "unknown"), bool(item.get("safety_critical"))):
            critical_count += 1
    unknowns_raw.update(str(token) for token in (reconciliation.get("unknowns") or []))

    if total_vehicles:
        bus_noun = "bus" if total_vehicles == 1 else "buses"
        bus_verb = "requires" if total_vehicles == 1 else "require"
        component_noun = "component" if total_components == 1 else "components"
        message = (
            f"{total_vehicles} {bus_noun} {bus_verb} maintenance attention across "
            f"{total_components} {component_noun}"
        )
        if safety_count:
            message += f" ({safety_count} safety-critical)"
        message += ". Expand a bus below for details."
        finding(
            SEVERITY_CRITICAL if critical_count else SEVERITY_WARNING,
            "maintenance_attention",
            message,
        )

    balanced = bool(trial.get("balanced"))
    if not balanced:
        finding(
            SEVERITY_CRITICAL,
            "unbalanced_ledger",
            "Trial balance is not balanced: total debits do not equal total credits.",
        )
    if invoice_issues:
        finding(
            SEVERITY_WARNING,
            "unverified_invoices",
            f"{len(invoice_issues)} verified invoice(s) are not yet posted to the ledger.",
        )
    if trip_exception_count:
        finding(
            SEVERITY_WARNING,
            "trip_exceptions",
            f"{trip_exception_count} trip(s) are flagged for human review in reconciliation.",
        )
    if human_review_required:
        finding(
            SEVERITY_WARNING,
            "human_review_required",
            "Human review is required before exceptions are cleared.",
        )
    if not attention and not findings:
        finding(SEVERITY_INFO, "clean", "No maintenance or reconciliation exceptions were recorded.")

    if total_vehicles:
        page_start = offset + 1 if vehicle_page else 0
        page_end = offset + len(vehicle_page)
        shown_display = (
            f"{page_start}–{page_end} of {total_vehicles}"
            if vehicle_page
            else f"No buses at offset {offset} of {total_vehicles}"
        )
    else:
        shown_display = "0 of 0"

    show_status = STATUS_WARNING if vehicle_page else STATUS_OK
    sections: list[dict[str, Any]] = [
        {
            "id": "attention_summary",
            "title": "Attention Summary",
            "items": [
                _item("Buses requiring attention", total_vehicles, format_count(total_vehicles),
                      status=STATUS_WARNING if total_vehicles else STATUS_OK),
                _item("Components requiring attention", total_components, format_count(total_components),
                      status=STATUS_WARNING if total_components else STATUS_OK),
                _item("Safety-critical components", safety_count, format_count(safety_count),
                      status=STATUS_WARNING if safety_count else STATUS_OK),
                _item("Buses shown", len(vehicle_page), shown_display,
                      status=show_status,
                      hint="Paged by bus; expand a bus below to see its components."),
                _item("Human review required", human_review_required, _yes_no(human_review_required),
                      status=STATUS_WARNING if human_review_required else STATUS_OK),
            ],
        }
    ]

    for index, (vehicle_key, components) in enumerate(vehicle_page, start=offset + 1):
        sections.append(
            _maintenance_vehicle_section(
                None if vehicle_key == NOT_RECORDED else vehicle_key,
                components,
                index=index,
            )
        )

    sections.append(
        {
            "id": "financial_reconciliation",
            "title": "Financial Reconciliation",
            "items": [
                _item("Trial balance", balanced, "Balanced" if balanced else "Not balanced",
                      status=STATUS_OK if balanced else STATUS_CRITICAL),
                _item("Total debits", trial.get("total_debit_minor"),
                      format_money(trial.get("total_debit_minor"), currency),
                      status=STATUS_OK if trial.get("total_debit_minor") is not None else STATUS_UNKNOWN),
                _item("Total credits", trial.get("total_credit_minor"),
                      format_money(trial.get("total_credit_minor"), currency),
                      status=STATUS_OK if trial.get("total_credit_minor") is not None else STATUS_UNKNOWN),
                _item("Unposted verified invoices", len(invoice_issues), format_count(len(invoice_issues)),
                      status=STATUS_WARNING if invoice_issues else STATUS_OK),
                _item("Trips requiring review", trip_exception_count, format_count(trip_exception_count),
                      status=STATUS_WARNING if trip_exception_count else STATUS_OK),
                _item("Verified fuel records awaiting review", verified_fuel_count,
                      format_count(verified_fuel_count),
                      status=STATUS_OK if verified_fuel_count == 0 else STATUS_WARNING,
                      hint="Fuel records are not posted until reviewed."),
                _item("Human review required", human_review_required, _yes_no(human_review_required),
                      status=STATUS_WARNING if human_review_required else STATUS_OK),
            ],
        }
    )

    if total_vehicles == 1:
        component_noun = "component" if total_components == 1 else "components"
        headline = (
            f"Maintenance Exceptions — 1 bus needs attention ({total_components} {component_noun})"
        )
    elif total_vehicles:
        headline = (
            f"Maintenance Exceptions — {total_vehicles} buses need attention "
            f"({total_components} components)"
        )
    else:
        headline = "Maintenance Exceptions — no maintenance items need attention"

    report = {
        "headline": headline,
        "sections": sections,
        "findings": findings,
        "unknowns": humanise_tokens(sorted(unknowns_raw)),
        "mismatch_flags": [],
        "currency": currency,
        "notes": [
            "Conditional reminders only: they do not certify mechanical condition, safety, or replacement.",
            "Qualified inspection, verified evidence, and mechanic approval are required before acting.",
            "Fleet report lists buses with attention items; expand a bus for component details. Raw records are opt-in only.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
    }
    if include_raw:
        report["raw"] = data
    return report


# ============================================================================
# Reconciliation report (human-readable)
# ============================================================================

def _account_line_items(trial: dict[str, Any], currency: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for account in trial.get("accounts") or []:
        name = humanise_unknown(account.get("account") or "Unknown account")
        debit = account.get("debit_minor")
        credit = account.get("credit_minor")
        balance = account.get("balance_minor")
        items.append(
            _item(
                f"Account · {name}",
                balance,
                format_money(balance, currency),
                hint=f"Debits {format_money(debit, currency)} · Credits {format_money(credit, currency)}",
            )
        )
    if not items:
        items.append(_item("Accounts", None, "No journal lines recorded yet", status=STATUS_UNKNOWN))
    return items


def _trip_reconciliation_items(trip: dict[str, Any], currency: str) -> list[dict[str, Any]]:
    totals = trip.get("totals") or {}
    revenue_minor = trip.get("conductor_reported_revenue_minor")
    remitted = trip.get("remitted_cash_minor")
    variance = trip.get("revenue_variance_minor")
    revenue_status = trip.get("revenue_status")
    human_review = bool(trip.get("human_review_required"))
    issues = list(trip.get("issues") or [])
    disagreements = list(trip.get("source_disagreement") or [])
    mismatches = list(trip.get("mismatch_flags") or [])
    unknowns = list(trip.get("unknowns") or [])
    corrections = list(trip.get("corrections") or [])

    items = [
        _item("Vehicle", trip.get("vehicle_id"), trip.get("vehicle_id") or NOT_RECORDED),
        _item("Conductor", trip.get("conductor_id"), trip.get("conductor_id") or NOT_RECORDED),
        _item("Capacity", trip.get("capacity"), format_count(trip.get("capacity"))),
        _item("Boarded", totals.get("boarding_total"), format_count(totals.get("boarding_total")),
              status=STATUS_OK if totals.get("boarding_total") is not None else STATUS_UNKNOWN),
        _item("Alighted", totals.get("alighting_total"), format_count(totals.get("alighting_total")),
              status=STATUS_OK if totals.get("alighting_total") is not None else STATUS_UNKNOWN),
        _item("Paying passengers", totals.get("paying_total"), format_count(totals.get("paying_total")),
              status=STATUS_OK if totals.get("paying_total") is not None else STATUS_UNKNOWN),
        _item("Free passengers", totals.get("free_total"), format_count(totals.get("free_total")),
              status=STATUS_OK if totals.get("free_total") is not None else STATUS_UNKNOWN),
        _item("Conductor-reported revenue", revenue_minor, format_money(revenue_minor, currency),
              status=STATUS_OK if revenue_minor is not None else STATUS_UNKNOWN),
        _item("Cash remitted", remitted, format_money(remitted, currency),
              status=STATUS_OK if remitted is not None else STATUS_UNKNOWN),
        _item("Revenue variance", variance, format_money(variance, currency),
              status=STATUS_OK if variance is not None else STATUS_UNKNOWN,
              hint="Conductor-reported revenue minus remitted cash."),
        _item("Revenue status", revenue_status,
              humanise_unknown(revenue_status) if revenue_status else NOT_RECORDED),
        _item("Issues", humanise_tokens(issues), humanise_list(issues) or "None recorded",
              status=STATUS_WARNING if issues else STATUS_OK),
        _item("Source disagreements", humanise_tokens(disagreements), humanise_list(disagreements) or "None recorded",
              status=STATUS_WARNING if disagreements else STATUS_OK),
        _item("Mismatch flags", humanise_tokens(mismatches), humanise_list(mismatches) or "None recorded",
              status=STATUS_WARNING if mismatches else STATUS_OK),
        _item("Unknown fields", humanise_tokens(unknowns), humanise_list(unknowns) or "None recorded",
              status=STATUS_UNKNOWN if unknowns else STATUS_OK,
              hint="Unknown is not zero: a blank value means the measurement was not recorded."),
        _item("Corrections recorded", len(corrections), format_count(len(corrections))),
        _item("Human review required", human_review, _yes_no(human_review),
              status=STATUS_WARNING if human_review else STATUS_OK),
    ]

    for index, stopover in enumerate(trip.get("stopover_reconciliation") or [], start=1):
        sid = stopover.get("stopover_id") or f"Stopover {index}"
        prefix = f"Stopover {index} ({sid})"
        s_issues = list(stopover.get("issues") or [])
        s_disagreements = list(stopover.get("source_disagreement") or [])
        s_unknowns = list(stopover.get("unknowns") or [])
        evidence_ids = list(stopover.get("evidence_ids") or [])
        review = bool(stopover.get("human_review_required"))
        items.extend(
            [
                _item(f"{prefix} — Issues", humanise_tokens(s_issues),
                      humanise_list(s_issues) or "None recorded",
                      status=STATUS_WARNING if s_issues else STATUS_OK),
                _item(f"{prefix} — Source disagreements", humanise_tokens(s_disagreements),
                      humanise_list(s_disagreements) or "None recorded",
                      status=STATUS_WARNING if s_disagreements else STATUS_OK),
                _item(f"{prefix} — Unknown fields", humanise_tokens(s_unknowns),
                      humanise_list(s_unknowns) or "None recorded",
                      status=STATUS_UNKNOWN if s_unknowns else STATUS_OK),
                _item(f"{prefix} — Calculated occupancy after stop",
                      stopover.get("occupancy_after_calculated"),
                      format_count(stopover.get("occupancy_after_calculated")),
                      status=STATUS_OK if stopover.get("occupancy_after_calculated") is not None else STATUS_UNKNOWN),
                _item(f"{prefix} — Reported occupancy after stop",
                      stopover.get("occupancy_after_reported"),
                      format_count(stopover.get("occupancy_after_reported")),
                      status=STATUS_OK if stopover.get("occupancy_after_reported") is not None else STATUS_UNKNOWN),
                _item(f"{prefix} — Evidence files", len(evidence_ids), format_count(len(evidence_ids))),
                _item(f"{prefix} — Confidence", stopover.get("confidence"),
                      format_percent(stopover.get("confidence")),
                      status=STATUS_OK if stopover.get("confidence") is not None else STATUS_UNKNOWN),
                _item(f"{prefix} — Human review required", review, _yes_no(review),
                      status=STATUS_WARNING if review else STATUS_OK),
            ]
        )
    return items


def build_reconciliation_report(
    reconciliation: dict[str, Any],
    *,
    currency: str = "PHP",
    trip_limit: int = 10,
    trip_offset: int = 0,
    flagged_only: bool = False,
    include_raw: bool = False,
) -> dict[str, Any]:
    """Human-readable shaping of store.reconciliation() output.

    Fleet reconciliation can span hundreds of buses and thousands of trips, so
    per-trip sections are paged (default 10) and raw records are opt-in.
    """
    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    trial = reconciliation.get("trial_balance") or {}
    invoice_issues = list(reconciliation.get("invoice_issues") or [])
    trip_reconciliations = list(reconciliation.get("trip_reconciliation") or [])
    filtered_trips = (
        [trip for trip in trip_reconciliations if trip.get("human_review_required")]
        if flagged_only
        else trip_reconciliations
    )
    limit = max(1, min(int(trip_limit), 100))
    offset = max(0, int(trip_offset))
    trip_page = filtered_trips[offset : offset + limit]
    verified_fuel_count = reconciliation.get("verified_fuel_record_count")
    exception_count = reconciliation.get("trip_reconciliation_exception_count", 0)
    human_review_required = reconciliation.get("human_review_required", False)
    unknowns = list(reconciliation.get("unknowns") or [])

    if not trial.get("balanced", False):
        finding(
            SEVERITY_CRITICAL,
            "unbalanced_ledger",
            "Trial balance is not balanced: total debits do not equal total credits.",
        )
    if invoice_issues:
        finding(
            SEVERITY_WARNING,
            "unverified_invoices",
            f"{len(invoice_issues)} invoice(s) are verified but not yet posted to the ledger.",
        )
    if exception_count > 0:
        finding(
            SEVERITY_WARNING,
            "trip_exceptions",
            f"{exception_count} trip(s) require human review.",
        )
    if human_review_required:
        finding(
            SEVERITY_WARNING,
            "human_review_required",
            "Human review is required for reconciliation.",
        )
    if not findings:
        finding(SEVERITY_INFO, "clean", "No reconciliation problems were detected.")

    invoice_items = [
        _item("Unposted verified invoices", len(invoice_issues), format_count(len(invoice_issues))),
    ]
    for index, issue in enumerate(invoice_issues, start=1):
        invoice_id = issue.get("invoice_id") or f"Invoice {index}"
        issue_label = humanise_unknown(issue.get("issue"))
        total = issue.get("total_minor")
        invoice_items.append(
            _item(
                f"Invoice {invoice_id}",
                issue_label,
                issue_label.title(),
                status=STATUS_WARNING,
                hint=f"Total {format_money(total, currency)}",
            )
        )

    if filtered_trips:
        page_start = offset + 1 if trip_page else 0
        page_end = offset + len(trip_page)
        trip_shown_display = (
            f"{page_start}–{page_end} of {len(filtered_trips)}"
            if trip_page
            else f"No trips at offset {offset} of {len(filtered_trips)}"
        )
    else:
        trip_shown_display = "0 of 0"

    trip_exception_items = [
        _item("Trips recorded", len(trip_reconciliations), format_count(len(trip_reconciliations))),
        _item("Trips requiring review", exception_count, format_count(exception_count)),
        _item("Verified fuel records awaiting review", verified_fuel_count,
              format_count(verified_fuel_count),
              status=STATUS_OK if verified_fuel_count == 0 else STATUS_WARNING,
              hint="Fuel records are not posted to the ledger until reviewed."),
        _item("Human review required", human_review_required, _yes_no(human_review_required),
              status=STATUS_WARNING if human_review_required else STATUS_OK),
        _item("Trip details shown", len(trip_page), trip_shown_display,
              status=STATUS_WARNING if trip_page else STATUS_OK,
              hint="Paged; request the next page for more trips, or open one trip report for full detail."),
    ]
    if flagged_only:
        trip_exception_items.append(_item("Flagged trips only", True, "Yes"))

    sections = [
        {
            "id": "trial_balance",
            "title": "Trial Balance",
            "items": [
                _item("Balanced", trial.get("balanced"), _yes_no(trial.get("balanced")),
                      status=STATUS_OK if trial.get("balanced") else STATUS_CRITICAL),
                _item("Total debits", trial.get("total_debit_minor"), format_money(trial.get("total_debit_minor"), currency)),
                _item("Total credits", trial.get("total_credit_minor"), format_money(trial.get("total_credit_minor"), currency)),
            ],
        },
        {
            "id": "accounts",
            "title": "Account Lines",
            "items": _account_line_items(trial, currency),
        },
        {
            "id": "invoice_issues",
            "title": "Invoice Issues",
            "items": invoice_items,
        },
        {
            "id": "trip_exceptions",
            "title": "Trip Exceptions",
            "items": trip_exception_items,
        },
    ]

    for index, trip in enumerate(trip_page, start=offset + 1):
        trip_id = trip.get("trip_id") or f"Unknown trip {index}"
        sections.append(
            {
                "id": f"trip_{trip_id}",
                "title": f"Trip {trip_id}",
                "items": _trip_reconciliation_items(trip, currency),
            }
        )

    if not trip_reconciliations:
        sections.append(
            {
                "id": "trip_details",
                "title": "Trip Details",
                "items": [_item("Trips recorded", 0, "0")],
            }
        )

    report = {
        "headline": "Reconciliation Summary",
        "sections": sections,
        "findings": findings,
        "unknowns": humanise_tokens(unknowns),
        "currency": currency,
        "notes": [
            "Revenue is conductor-reported and not independently verified unless stated.",
            "Paged report: request the next page to inspect more trips, or ask for review cases only; raw records are requested explicitly only.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
    }
    if include_raw:
        report["raw"] = reconciliation
    return report


# ============================================================================
# Trip cost report (human-readable)
# ============================================================================

def build_trip_cost_report(
    cost: dict[str, Any],
    *,
    currency: str = "PHP",
) -> dict[str, Any]:
    """Human-readable shaping of trip_cost() output."""
    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    revenue = cost.get("revenue_minor")
    estimated_cost = cost.get("estimated_cost_minor")
    actual_verified_cost = cost.get("actual_verified_cost_minor")
    estimated_profit = cost.get("estimated_profit_minor")
    actual_profit = cost.get("actual_profit_minor")
    margin = cost.get("margin_percentage")
    cost_per_km = cost.get("cost_per_km_minor")
    cost_per_hour = cost.get("cost_per_hour_minor")
    distance_km = cost.get("distance_km")
    duration_hours = cost.get("duration_hours")

    if revenue is None:
        finding(
            SEVERITY_WARNING,
            "missing_revenue",
            "No revenue was recorded, so profit and margin cannot be calculated.",
        )
    if estimated_cost is None:
        finding(
            SEVERITY_WARNING,
            "missing_cost",
            "No estimated cost was recorded, so profit and margin cannot be calculated.",
        )
    if actual_verified_cost is None:
        finding(
            SEVERITY_INFO,
            "no_actual_cost",
            "No actual verified cost was recorded. Actual profit and margin cannot be calculated.",
        )

    sections = [
        {
            "id": "cost",
            "title": "Trip Cost",
            "items": [
                _item("Revenue", revenue, format_money(revenue, currency),
                      status=STATUS_OK if revenue is not None else STATUS_UNKNOWN),
                _item("Estimated cost", estimated_cost, format_money(estimated_cost, currency),
                      status=STATUS_OK if estimated_cost is not None else STATUS_UNKNOWN),
                _item("Actual verified cost", actual_verified_cost, format_money(actual_verified_cost, currency),
                      status=STATUS_OK if actual_verified_cost is not None else STATUS_UNKNOWN),
                _item("Estimated profit", estimated_profit, format_money(estimated_profit, currency),
                      status=STATUS_OK if estimated_profit is not None else STATUS_UNKNOWN),
                _item("Actual profit", actual_profit, format_money(actual_profit, currency),
                      status=STATUS_OK if actual_profit is not None else STATUS_UNKNOWN),
                _item("Margin", margin, format_percent(margin),
                      status=STATUS_OK if margin is not None else STATUS_UNKNOWN),
                _item("Cost per km", cost_per_km, format_money(cost_per_km, currency)),
                _item("Cost per hour", cost_per_hour, format_money(cost_per_hour, currency)),
            ],
        },
    ]

    return {
        "trip_id": cost.get("trip_id"),
        "headline": f"Trip Cost — {cost.get('trip_id', 'Unknown')}",
        "sections": sections,
        "findings": findings,
        "unknowns": humanise_tokens(cost.get("unknowns")),
        "currency": currency,
        "notes": [
            "Estimated and actual costs are kept separate; actual verified cost requires backend verification.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
        "raw": cost,
    }


# ============================================================================
# Trial balance report (human-readable)
# ============================================================================

def build_trial_balance_report(
    trial: dict[str, Any],
    *,
    currency: str = "PHP",
) -> dict[str, Any]:
    """Human-readable shaping of store.trial_balance() output."""
    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    balanced = trial.get("balanced", False)
    total_debit = trial.get("total_debit_minor")
    total_credit = trial.get("total_credit_minor")
    accounts = trial.get("accounts", [])

    if not balanced:
        finding(
            SEVERITY_CRITICAL,
            "unbalanced_ledger",
            "Trial balance is not balanced: total debits do not equal total credits.",
        )
    if not findings:
        finding(SEVERITY_INFO, "clean", "Trial balance is balanced.")

    sections = [
        {
            "id": "trial_balance",
            "title": "Trial Balance",
            "items": [
                _item("Balanced", balanced, "Yes" if balanced else "No",
                      status=STATUS_OK if balanced else STATUS_CRITICAL),
                _item("Total debits", total_debit, format_money(total_debit, currency)),
                _item("Total credits", total_credit, format_money(total_credit, currency)),
            ],
        },
        {
            "id": "accounts",
            "title": "Account Lines",
            "items": _account_line_items(trial, currency),
        },
    ]

    return {
        "headline": "Trial Balance",
        "sections": sections,
        "findings": findings,
        "currency": currency,
        "notes": [
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
        "raw": trial,
    }


# ============================================================================
# Financial controls report (human-readable)
# ============================================================================

def build_financial_controls_report(
    controls: dict[str, Any],
    *,
    currency: str = "PHP",
    include_raw: bool = False,
) -> dict[str, Any]:
    """Human-readable shaping of financial_controls endpoint output.

    This is a fleet-level summary. Per-trip reconciliation is paged separately
    (``/v1/accounting/reconciliation``) and raw records are opt-in.
    """
    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    reconciliation = controls.get("reconciliation", {})
    trial_balance = controls.get("trial_balance", {})
    controls_dict = controls.get("controls", {})
    invoice_issues = list(reconciliation.get("invoice_issues") or [])
    trip_reconciliations = list(reconciliation.get("trip_reconciliation") or [])
    unknowns = list(reconciliation.get("unknowns") or [])

    human_review_required = reconciliation.get("human_review_required", False)
    trial_balanced = trial_balance.get("balanced", False)

    if human_review_required:
        finding(
            SEVERITY_WARNING,
            "human_review_required",
            "Human review is required for financial controls.",
        )
    if not trial_balanced:
        finding(
            SEVERITY_CRITICAL,
            "unbalanced_ledger",
            "Trial balance is not balanced.",
        )
    if invoice_issues:
        finding(
            SEVERITY_WARNING,
            "unverified_invoices",
            f"{len(invoice_issues)} invoice(s) are verified but not yet posted to the ledger.",
        )
    if not findings:
        finding(SEVERITY_INFO, "clean", "No financial control problems were detected.")

    sections = [
        {
            "id": "trial_balance",
            "title": "Trial Balance",
            "items": [
                _item("Balanced", trial_balanced, _yes_no(trial_balanced),
                      status=STATUS_OK if trial_balanced else STATUS_CRITICAL),
                _item("Total debits", trial_balance.get("total_debit_minor"), format_money(trial_balance.get("total_debit_minor"), currency)),
                _item("Total credits", trial_balance.get("total_credit_minor"), format_money(trial_balance.get("total_credit_minor"), currency)),
            ],
        },
        {
            "id": "accounts",
            "title": "Account Lines",
            "items": _account_line_items(trial_balance, currency),
        },
        {
            "id": "controls",
            "title": "Financial Controls",
            "items": [
                _item("Integer minor units", controls_dict.get("integer_minor_units"), _yes_no(controls_dict.get("integer_minor_units"))),
                _item("Balanced double entry", controls_dict.get("balanced_double_entry"), _yes_no(controls_dict.get("balanced_double_entry"))),
                _item("Immutable posted", controls_dict.get("immutable_posted"), _yes_no(controls_dict.get("immutable_posted"))),
                _item("Reversal not edit", controls_dict.get("reversal_not_edit"), _yes_no(controls_dict.get("reversal_not_edit"))),
                _item("Source idempotency", controls_dict.get("source_idempotency"), _yes_no(controls_dict.get("source_idempotency"))),
                _item("Approval required", controls_dict.get("approval"), _yes_no(controls_dict.get("approval"))),
                _item("Separation of duties", controls_dict.get("separation_of_duties"), _yes_no(controls_dict.get("separation_of_duties"))),
                _item("Duplicate invoice checks", controls_dict.get("duplicate_invoice_checks"), _yes_no(controls_dict.get("duplicate_invoice_checks"))),
                _item("Variance checks", controls_dict.get("variance_checks"), _yes_no(controls_dict.get("variance_checks"))),
                _item("Period checks", controls_dict.get("period_checks"), _yes_no(controls_dict.get("period_checks"))),
                _item("AI cannot post or approve", controls_dict.get("AI_cannot_post_or_approve"), _yes_no(controls_dict.get("AI_cannot_post_or_approve"))),
                _item("Tenant object permissions (production required)",
                      controls_dict.get("tenant_object_permissions_production_required"),
                      _yes_no(controls_dict.get("tenant_object_permissions_production_required"))),
                _item("Human review", controls_dict.get("human_review"), _yes_no(controls_dict.get("human_review"))),
            ],
        },
        {
            "id": "reconciliation",
            "title": "Reconciliation",
            "items": [
                _item("Trip reconciliations recorded", len(trip_reconciliations),
                      format_count(len(trip_reconciliations))),
                _item("Trip exceptions", reconciliation.get("trip_reconciliation_exception_count"),
                      format_count(reconciliation.get("trip_reconciliation_exception_count")),
                      status=STATUS_WARNING
                      if reconciliation.get("trip_reconciliation_exception_count")
                      else STATUS_OK,
                      hint="Per-trip detail is paged separately in Accounting Reconciliation."),
                _item("Unposted verified invoices", len(invoice_issues), format_count(len(invoice_issues)),
                      status=STATUS_WARNING if invoice_issues else STATUS_OK),
                _item("Verified fuel records awaiting review", reconciliation.get("verified_fuel_record_count"),
                      format_count(reconciliation.get("verified_fuel_record_count"))),
                _item("Unknown fields", humanise_tokens(unknowns), humanise_list(unknowns) or "None recorded",
                      status=STATUS_UNKNOWN if unknowns else STATUS_OK,
                      hint="Unknown is not zero: a blank value means the measurement was not recorded."),
                _item("Human review required", human_review_required, _yes_no(human_review_required),
                      status=STATUS_WARNING if human_review_required else STATUS_OK),
            ],
        },
    ]

    report = {
        "headline": "Financial Controls",
        "sections": sections,
        "findings": findings,
        "unknowns": humanise_tokens(unknowns),
        "currency": currency,
        "notes": [
            "This report is assistive: AI cannot post journals, approve payments, or certify records.",
            "Fleet summary only: per-trip rows are paged in Accounting Reconciliation; raw records are opt-in only.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
    }
    if include_raw:
        report["raw"] = controls
    return report


# ============================================================================
# Maintenance schedule report (human-readable)
# ============================================================================

def build_maintenance_schedule_report(
    plan: dict[str, Any],
    *,
    currency: str = "PHP",
) -> dict[str, Any]:
    """Human-readable maintenance schedule report for a vehicle's plan.

    This is a conditional projection: it recommends service intervals based on
    the onboarding log, but a qualified mechanic must review and approve before
    any work is ordered.
    """
    bus_type = plan.get("bus_type")
    current_odometer = plan.get("current_odometer_km")
    current_engine_hours = plan.get("current_engine_hours")
    last_service_at = plan.get("last_service_at")
    last_service_odometer = plan.get("last_service_odometer_km")

    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    finding(
        SEVERITY_INFO,
        "maintenance_plan_conditional",
        "This is an assistive maintenance schedule produced from the onboarding log. "
        "It recommends service intervals but cannot certify or approve any work. "
        "A qualified mechanic must review and approve before any service is ordered.",
    )
    finding(
        SEVERITY_INFO,
        "maintenance_plan_not_verified",
        "All intervals below are conditional recommendations based on the operator "
        "intervals entered at onboarding. They are not verified against actual vehicle condition.",
    )

    # Build per-item recommendations
    section_items = []

    for mtype in ["oil_change", "service", "tire_rotation", "brake_inspection", "full_inspection"]:
        interval_field = {
            "oil_change": "oil_change_interval_km",
            "service": "service_interval_km",
            "tire_rotation": "tire_rotation_interval_km",
            "brake_inspection": "brake_inspection_interval_km",
            "full_inspection": "service_interval_km",
        }[mtype]
        due_field = {
            "oil_change": "next_oil_change_due_km",
            "service": "next_service_due_km",
            "tire_rotation": "next_tire_rotation_due_km",
            "brake_inspection": "next_brake_inspection_due_km",
            "full_inspection": "next_service_due_km",
        }[mtype]

        label = {
            "oil_change": "Oil change",
            "service": "General service",
            "tire_rotation": "Tire rotation",
            "brake_inspection": "Brake inspection",
            "full_inspection": "Full inspection",
        }[mtype]

        interval_km = plan.get(interval_field)
        due_km = plan.get(due_field)

        if interval_km is None:
            section_items.append(
                _item(
                    label,
                    None,
                    NOT_RECORDED,
                    status=STATUS_UNKNOWN,
                    hint=f"No {label.lower()} interval was entered at onboarding.",
                )
            )
            finding(
                SEVERITY_INFO,
                f"missing_{mtype}_interval",
                f"No {label.lower()} interval was recorded. Set one at onboarding to enable reminders.",
            )
        else:
            km_remaining = None
            if due_km is not None and current_odometer is not None:
                km_remaining = max(0.0, due_km - current_odometer)
            elif due_km is not None:
                km_remaining = due_km

            if km_remaining is not None:
                if km_remaining == 0:
                    display = "Due now"
                    status = STATUS_CRITICAL
                elif km_remaining <= 500:
                    display = f"{km_remaining:,.0f} km remaining"
                    status = STATUS_WARNING
                elif km_remaining <= 1000:
                    display = f"{km_remaining:,.0f} km remaining"
                    status = STATUS_WARNING
                else:
                    display = f"{km_remaining:,.0f} km remaining"
                    status = STATUS_OK
            else:
                display = f"Due at {interval_km:,.0f} km interval"
                status = STATUS_OK

            section_items.append(
                _item(
                    label,
                    interval_km,
                    display,
                    status=status,
                    hint=f"Next due: {display}" if km_remaining is not None else None,
                )
            )

    # Summary section
    total_items = len(section_items)
    critical_items = sum(1 for i in section_items if i["status"] == STATUS_CRITICAL)
    warning_items = sum(1 for i in section_items if i["status"] == STATUS_WARNING)

    summary_message = (
        f"{total_items} service types configured. "
        f"{critical_items} due now, {warning_items} due soon."
        if critical_items or warning_items
        else f"{total_items} service types configured. All within interval."
    )

    headline_parts = [
        BUS_TYPE_LABELS.get(bus_type, str(bus_type or "Bus").replace("_", " ").title()),
        "Maintenance Schedule",
        f"{current_odometer:,.0f} km" if current_odometer is not None else "odometer not recorded",
        "Assistive draft",
    ]

    return {
        "plan_id": plan.get("plan_id"),
        "vehicle_id": plan.get("vehicle_id"),
        "bus_type": bus_type,
        "bus_type_label": BUS_TYPE_LABELS.get(bus_type, str(bus_type or NOT_RECORDED).replace("_", " ").title()),
        "generated_at": plan.get("updated_at") or plan.get("created_at"),
        "currency": currency,
        "headline": " · ".join(headline_parts),
        "summary": {
            "total_service_types": total_items,
            "due_now": critical_items,
            "due_soon": warning_items,
            "summary_message": summary_message,
        },
        "current_odometer_km": current_odometer,
        "current_engine_hours": current_engine_hours,
        "last_service_at": last_service_at,
        "last_service_odometer_km": last_service_odometer,
        "sections": [
            {
                "id": "maintenance_schedule",
                "title": "Maintenance Schedule",
                "items": section_items,
            }
        ],
        "findings": findings,
        "notes": [
            "This is an assistive maintenance schedule only: it recommends intervals but cannot verify, approve, or certify any work.",
            "Times and amounts are shown in the operator's declared units. Production should localise to the operator's timezone and currency.",
            "Odometer-based intervals are estimates. Production should integrate with OBD/CAN-bus telemetry for condition-based triggers.",
            "Unknown is not zero: a blank value means the measurement was not recorded at onboarding.",
            "A qualified mechanic must review and approve before any service is ordered.",
        ],
        "disclaimer": DISCLAIMER,
        "raw": plan,
    }


# ============================================================================
# Service reminder report (human-readable)
# ============================================================================

def build_maintenance_reminder_report(
    reminders: list[dict[str, Any]],
    *,
    currency: str = "PHP",
) -> dict[str, Any]:
    """Human-readable reminder report for upcoming service reminders across a fleet or vehicle."""
    pending = [r for r in reminders if r.get("status") == "pending"]
    overdue = [r for r in reminders if r.get("status") == "overdue"]
    acknowledged = [r for r in reminders if r.get("status") == "acknowledged"]
    completed = [r for r in reminders if r.get("status") == "completed"]

    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    finding(
        SEVERITY_INFO,
        "reminder_report_conditional",
        "These are conditional reminders based on the maintenance plan on file. "
        "They are not verified service records. A qualified mechanic must confirm each item.",
    )

    if overdue:
        finding(
            SEVERITY_CRITICAL,
            "overdue_reminders",
            f"{len(overdue)} reminder(s) are overdue and should be addressed promptly.",
        )
    if pending:
        finding(
            SEVERITY_INFO,
            "pending_reminders",
            f"{len(pending)} reminder(s) are pending.",
        )

    items = []
    for r in sorted(reminders, key=lambda r: (r.get("due_odometer_km") or 0, r.get("due_date") or "")):
        km_remaining = r.get("km_remaining")
        if km_remaining is not None:
            if km_remaining == 0:
                display = "Due now"
                status = STATUS_CRITICAL
            elif km_remaining <= 500:
                display = f"{km_remaining:,.0f} km remaining"
                status = STATUS_WARNING
            elif km_remaining <= 1000:
                display = f"{km_remaining:,.0f} km remaining"
                status = STATUS_WARNING
            else:
                display = f"{km_remaining:,.0f} km remaining"
                status = STATUS_OK
        else:
            display = NOT_RECORDED
            status = STATUS_UNKNOWN

        items.append(
            {
                "reminder_id": r.get("reminder_id"),
                "reminder_type": r.get("reminder_type"),
                "description": r.get("description"),
                "due_odometer_km": r.get("due_odometer_km"),
                "due_date": r.get("due_date"),
                "km_remaining": km_remaining,
                "display": display,
                "status": status,
                "vehicle_id": r.get("vehicle_id"),
            }
        )

    return {
        "total_reminders": len(reminders),
        "pending": len(pending),
        "overdue": len(overdue),
        "acknowledged": len(acknowledged),
        "completed": len(completed),
        "currency": currency,
        "items": items,
        "findings": findings,
        "notes": [
            "Reminders are condition-based on the maintenance plan on file.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
            "A qualified mechanic must review and acknowledge each reminder before work is ordered.",
        ],
        "raw": reminders,
    }


# ============================================================================
# Unified trip report (human-readable)
# ============================================================================

def build_unified_trip_report(
    unified: dict[str, Any],
    *,
    currency: str = "PHP",
) -> dict[str, Any]:
    """Human-readable shaping of unified_trip_report() output.

    Combines trip, reconciliation, efficiency, cost, checkpoints and stopovers
    into one labelled report.
    """
    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    reconciliation = unified.get("reconciliation") or {}
    efficiency = unified.get("efficiency") or {}
    cost = unified.get("trip_cost") or {}
    totals = reconciliation.get("totals") or {}

    trip_id = unified.get("trip_id") or NOT_RECORDED
    route = unified.get("route_name") or efficiency.get("route") or NOT_RECORDED
    vehicle_id = unified.get("vehicle_id") or efficiency.get("vehicle_id") or NOT_RECORDED
    conductor_id = unified.get("conductor_id") or NOT_RECORDED
    trip_status = unified.get("trip_status") or "active"
    status_label = TRIP_STATUS_LABELS.get(trip_status, str(trip_status).replace("_", " ").title())
    duration_seconds = efficiency.get("duration_seconds")
    distance_km = efficiency.get("distance_km")
    gps_points = int(efficiency.get("gps_point_count") or 0)
    coverage = efficiency.get("gps_coverage_ratio")
    largest_gap = efficiency.get("gps_largest_gap_seconds")
    odometer_km = efficiency.get("odometer_cross_check_km")
    revenue_minor = unified.get("revenue_minor_total")
    if revenue_minor is None:
        revenue_minor = reconciliation.get("conductor_reported_revenue_minor")
    if revenue_minor is None:
        revenue_minor = efficiency.get("revenue_minor")
    remitted = unified.get("remitted_cash_minor")
    revenue_variance = unified.get("revenue_variance_minor")
    cash_variance = unified.get("cash_collected_vs_remitted_variance_minor")
    revenue_status = unified.get("revenue_status") or reconciliation.get("revenue_status")
    human_review_required = bool(unified.get("human_review_required"))
    issues = list(unified.get("issues") or [])
    source_disagreement = list(unified.get("source_disagreement") or [])
    mismatch_flags = list(unified.get("mismatch_flags") or [])
    unknowns = list(
        set(
            list(unified.get("unknowns") or [])
            + list(reconciliation.get("unknowns") or [])
            + list(efficiency.get("unknowns") or [])
            + list(cost.get("unknowns") or [])
        )
    )

    if trip_status == "active":
        finding(
            SEVERITY_INFO,
            "trip_open",
            "The trip has not been ended, so duration, distance and cash are still provisional.",
        )
    if duration_seconds is not None and duration_seconds < 60:
        finding(
            SEVERITY_WARNING,
            "implausible_duration",
            f"This record lasts {format_duration(duration_seconds)}. That is far too short "
            "to be a real provincial trip, so treat it as a test or seed record.",
        )
    if distance_km is None and gps_points == 0:
        finding(
            SEVERITY_WARNING,
            "no_gps_trace",
            "No GPS fixes were recorded for this trip, so distance, speed and cost per km "
            "cannot be calculated.",
        )
    elif distance_km is None:
        finding(
            SEVERITY_WARNING,
            "single_gps_fix",
            "Only one GPS fix was recorded. One fix proves a position, not movement, so "
            "distance stays unknown.",
        )
    elif coverage is not None and coverage < 0.5:
        finding(
            SEVERITY_WARNING,
            "sparse_gps_trace",
            f"The GPS trace covers {format_percent(coverage)} of the trip window, so the "
            "measured distance is a lower bound rather than the full route.",
        )
    if odometer_km is not None:
        finding(
            SEVERITY_INFO,
            "odometer_cross_check",
            f"An odometer difference of {format_km(odometer_km)} was supplied manually. It is "
            "shown as a cross-check only; GPS remains the distance source of record.",
        )
    if totals.get("boarding_total") is None or totals.get("alighting_total") is None:
        finding(
            SEVERITY_WARNING,
            "missing_headcount",
            "Boarding and alighting counts were not recorded, so occupancy cannot be verified.",
        )
    if revenue_minor is None:
        finding(
            SEVERITY_WARNING,
            "missing_revenue",
            "No cash revenue was recorded, so a remittance cannot be reconciled against this trip.",
        )
    if issues or source_disagreement or mismatch_flags:
        finding(
            SEVERITY_WARNING,
            "reconciliation_issues",
            "Reconciliation issues were detected: "
            + humanise_list(list(dict.fromkeys(issues + source_disagreement + mismatch_flags)))
            + ".",
        )
    if unknowns:
        finding(
            SEVERITY_INFO,
            "unknown_fields",
            f"{len(set(unknowns))} fields are unknown for this trip "
            f"({humanise_list(unknowns)}). Unknown is not zero.",
        )
    if human_review_required:
        finding(
            SEVERITY_WARNING,
            "human_review_required",
            "Human review is required before this trip is treated as final.",
        )
    if not findings:
        finding(SEVERITY_INFO, "clean", "No data problems were detected for this trip.")

    headline_parts = [
        route,
        status_label,
        format_duration(duration_seconds),
        format_km(distance_km) + " by GPS" if distance_km is not None else "distance not recorded",
        "Unified Trip Report",
    ]

    sections = [
        {
            "id": "trip",
            "title": "Trip",
            "items": [
                _item("Route", route, route),
                _item("Bus", vehicle_id, unified.get("bus_number") or vehicle_id),
                _item("Conductor", conductor_id, conductor_id),
                _item("Status", trip_status, status_label),
                _item("Mode", unified.get("mode"),
                      humanise_unknown(unified.get("mode")) if unified.get("mode") else NOT_RECORDED),
                _item("Started", unified.get("trip_started_at"), format_datetime(unified.get("trip_started_at"))),
                _item("Ended", unified.get("trip_ended_at"), format_datetime(unified.get("trip_ended_at")),
                      status=STATUS_OK if unified.get("trip_ended_at") else STATUS_UNKNOWN),
                _item("Duration", duration_seconds, format_duration(duration_seconds),
                      status=STATUS_OK if duration_seconds is not None else STATUS_UNKNOWN),
                _item("Seat capacity", unified.get("capacity"), format_count(unified.get("capacity"))),
            ],
        },
        {
            "id": "distance",
            "title": "Distance and GPS",
            "items": [
                _item(
                    "Distance source",
                    efficiency.get("distance_source") or "unknown",
                    "GPS trace" if efficiency.get("distance_source") == "gps" else NOT_RECORDED,
                    status=STATUS_OK if efficiency.get("distance_source") == "gps" else STATUS_UNKNOWN,
                    hint=None if efficiency.get("distance_source") == "gps"
                    else "GPS is the only trusted distance source; nothing usable was recorded.",
                ),
                _item("Distance", distance_km, format_km(distance_km),
                      status=STATUS_OK if distance_km is not None else STATUS_UNKNOWN),
                _item("GPS fixes", gps_points, format_count(gps_points),
                      status=STATUS_OK if gps_points >= 2 else STATUS_UNKNOWN),
                _item("GPS coverage", coverage, format_percent(coverage),
                      status=STATUS_OK if (coverage or 0) >= 0.5 else STATUS_UNKNOWN,
                      hint="Share of the trip window covered by the GPS trace."),
                _item("Largest GPS gap", largest_gap, format_duration(largest_gap),
                      status=STATUS_OK if largest_gap is not None else STATUS_UNKNOWN),
                _item("Odometer cross-check", odometer_km, format_km(odometer_km),
                      status=STATUS_WARNING if odometer_km is not None else STATUS_UNKNOWN,
                      hint="Manually supplied, not used as the distance source."),
            ],
        },
        {
            "id": "passengers",
            "title": "Passengers and cash",
            "items": [
                _item("Boarded", totals.get("boarding_total"), format_count(totals.get("boarding_total")),
                      status=STATUS_OK if totals.get("boarding_total") is not None else STATUS_UNKNOWN),
                _item("Alighted", totals.get("alighting_total"), format_count(totals.get("alighting_total")),
                      status=STATUS_OK if totals.get("alighting_total") is not None else STATUS_UNKNOWN),
                _item("Paying passengers", unified.get("paying_total"), format_count(unified.get("paying_total")),
                      status=STATUS_OK if unified.get("paying_total") is not None else STATUS_UNKNOWN),
                _item("Free passengers", unified.get("free_total"), format_count(unified.get("free_total")),
                      status=STATUS_OK if unified.get("free_total") is not None else STATUS_UNKNOWN),
                _item("Rejected entries", unified.get("rejected_total"), format_count(unified.get("rejected_total"))),
                _item("Stopovers", unified.get("stopover_count"), format_count(unified.get("stopover_count"))),
                _item("Conductor-reported revenue", revenue_minor, format_money(revenue_minor, currency),
                      status=STATUS_OK if revenue_minor is not None else STATUS_UNKNOWN),
                _item("Cash collected", unified.get("conductor_collected_cash_total_minor"),
                      format_money(unified.get("conductor_collected_cash_total_minor"), currency),
                      status=STATUS_OK if unified.get("conductor_collected_cash_total_minor") is not None else STATUS_UNKNOWN),
                _item("Cash remitted", remitted, format_money(remitted, currency),
                      status=STATUS_OK if remitted is not None else STATUS_UNKNOWN),
                _item("Revenue variance", revenue_variance, format_money(revenue_variance, currency),
                      hint="Conductor-reported revenue minus remitted cash."),
                _item("Cash collected vs remitted variance", cash_variance,
                      format_money(cash_variance, currency),
                      hint="Collected cash minus remitted cash."),
                _item("Revenue status", revenue_status,
                      humanise_unknown(revenue_status) if revenue_status else NOT_RECORDED),
            ],
        },
        {
            "id": "cost",
            "title": "Trip Cost",
            "items": [
                _item("Estimated cost", cost.get("estimated_cost_minor"),
                      format_money(cost.get("estimated_cost_minor"), currency),
                      status=STATUS_OK if cost.get("estimated_cost_minor") is not None else STATUS_UNKNOWN),
                _item("Actual verified cost", cost.get("actual_verified_cost_minor"),
                      format_money(cost.get("actual_verified_cost_minor"), currency),
                      status=STATUS_OK if cost.get("actual_verified_cost_minor") is not None else STATUS_UNKNOWN),
                _item("Revenue", cost.get("revenue_minor"), format_money(cost.get("revenue_minor"), currency),
                      status=STATUS_OK if cost.get("revenue_minor") is not None else STATUS_UNKNOWN),
                _item("Estimated profit", cost.get("estimated_profit_minor"),
                      format_money(cost.get("estimated_profit_minor"), currency),
                      status=STATUS_OK if cost.get("estimated_profit_minor") is not None else STATUS_UNKNOWN),
                _item("Actual profit", cost.get("actual_profit_minor"),
                      format_money(cost.get("actual_profit_minor"), currency),
                      status=STATUS_OK if cost.get("actual_profit_minor") is not None else STATUS_UNKNOWN),
                _item("Margin", cost.get("margin_percentage"), format_percent(cost.get("margin_percentage")),
                      status=STATUS_OK if cost.get("margin_percentage") is not None else STATUS_UNKNOWN),
                _item("Cost per km", cost.get("cost_per_km_minor"),
                      format_money(cost.get("cost_per_km_minor"), currency),
                      hint="Estimated fully allocated cost divided by GPS distance."),
                _item("Cost per hour", cost.get("cost_per_hour_minor"),
                      format_money(cost.get("cost_per_hour_minor"), currency)),
            ],
        },
        {
            "id": "review",
            "title": "Review Signals",
            "items": [
                _item("Issues", humanise_tokens(issues), humanise_list(issues) or "None recorded",
                      status=STATUS_WARNING if issues else STATUS_OK),
                _item("Source disagreements", humanise_tokens(source_disagreement),
                      humanise_list(source_disagreement) or "None recorded",
                      status=STATUS_WARNING if source_disagreement else STATUS_OK),
                _item("Mismatch flags", humanise_tokens(mismatch_flags), humanise_list(mismatch_flags) or "None recorded",
                      status=STATUS_WARNING if mismatch_flags else STATUS_OK),
                _item("Unknown fields", humanise_tokens(unknowns), humanise_list(unknowns) or "None recorded",
                      status=STATUS_UNKNOWN if unknowns else STATUS_OK,
                      hint="Unknown is not zero: a blank value means the measurement was not recorded."),
                _item("Receipts issued", unified.get("receipt_count"), format_count(unified.get("receipt_count"))),
                _item("Cash collections", unified.get("collection_count"), format_count(unified.get("collection_count"))),
                _item("Human review required", human_review_required, _yes_no(human_review_required),
                      status=STATUS_WARNING if human_review_required else STATUS_OK),
            ],
        },
    ]

    stopover_items: list[dict[str, Any]] = []
    for index, stopover in enumerate(unified.get("stopovers") or [], start=1):
        sid = stopover.get("stopover_id") or f"Stopover {index}"
        prefix = f"Stopover {index} ({sid})"
        confirmed = stopover.get("conductor_confirmed")
        stopover_items.extend(
            [
                _item(f"{prefix} — Boarded", stopover.get("boarding"), format_count(stopover.get("boarding"))),
                _item(f"{prefix} — Alighted", stopover.get("alighting"), format_count(stopover.get("alighting"))),
                _item(f"{prefix} — Paying passengers", stopover.get("paying"), format_count(stopover.get("paying"))),
                _item(f"{prefix} — Free passengers", stopover.get("free"), format_count(stopover.get("free"))),
                _item(f"{prefix} — Revenue", stopover.get("revenue_minor"),
                      format_money(stopover.get("revenue_minor"), currency)),
                _item(f"{prefix} — Conductor confirmed", confirmed,
                      "Not recorded" if confirmed is None else _yes_no(confirmed)),
            ]
        )
    if stopover_items:
        sections.append(
            {
                "id": "stopovers",
                "title": "Stopovers",
                "items": stopover_items,
            }
        )

    return {
        "trip_id": trip_id,
        "headline": " · ".join(headline_parts),
        "sections": sections,
        "findings": findings,
        "unknowns": humanise_tokens(unknowns),
        "mismatch_flags": humanise_tokens(mismatch_flags),
        "currency": currency,
        "notes": [
            "This is a unified view combining trip, efficiency, cost, and reconciliation data.",
            "Distance is straight-line GPS, not road map matching.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
        "raw": unified,
    }


# ============================================================================
# AI trip report (human-readable)
# ============================================================================

AI_REPORT_STATUS_LABELS = {
    "draft": "Draft — assistive AI, not verified",
    "needs_review": "Draft — assistive AI, awaiting review",
    "corrected_draft": "Corrected draft — awaiting re-review",
    "final": "Final — human reviewed and approved",
}

REVENUE_STATUS_LABELS = {
    "unknown": NOT_RECORDED,
    "conductor_reported": "Conductor reported",
    "conductor_reported_not_independently_verified": "Conductor reported — not independently verified",
}

MODE_LABELS = {
    "ProvincialFlagStopMode": "Provincial flag-stop (walk-on; no reservation required)",
    "ScheduledReservationMode": "Scheduled reservation (conditional)",
}

FUEL_LABELS = {
    "estimated": "Estimated fuel used",
    "measured": "Measured fuel used",
    "actual": "Actual fuel used",
}


def _money(value: Any, currency: str) -> str:
    if value is None:
        return NOT_RECORDED
    return format_money(int(value), currency)


def _stopover_location(stopover: dict[str, Any]) -> str:
    location = stopover.get("location") or {}
    lat = location.get("latitude")
    lon = location.get("longitude")
    if lat is None or lon is None:
        return NOT_RECORDED
    text = f"{float(lat):.6f}, {float(lon):.6f}"
    accuracy = location.get("accuracy_meters")
    if accuracy is not None:
        text += f" (±{float(accuracy):.0f} m)"
    if location.get("name"):
        text += f" — {location['name']}"
    return text


def build_ai_trip_report(
    report: dict[str, Any],
    *,
    currency: str = "PHP",
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Human-readable shaping of an assistive AI trip report draft.

    The AI report stays a draft: findings are causes to investigate, not
    conclusions; unknown stays unknown and is never shown as zero.
    """
    generated_at = generated_at or report.get("generated_at") or datetime.now(timezone.utc).isoformat()
    efficiency = report.get("efficiency") or {}
    reconciliation = report.get("reconciliation") or {}
    cost = report.get("trip_cost") or {}
    fuel = report.get("fuel") or {}
    totals = reconciliation.get("totals") or {}

    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    finding(
        SEVERITY_INFO,
        "ai_assistive_draft",
        "This is an assistive AI draft produced from backend reads and deterministic "
        "checks, not a verified record. A qualified human plus backend evidence, "
        "reconciliation, and approval is required before any accounting, payment, "
        "safety, or mechanical decision.",
    )
    finding(
        SEVERITY_INFO,
        "report_conditional",
        "This report is conditional: every flagged item below is a cause to "
        "investigate, not a conclusion.",
    )

    review_status = str(report.get("review", {}).get("status") or "draft")
    finding(
        SEVERITY_INFO,
        "review_status",
        f"Review status: {AI_REPORT_STATUS_LABELS.get(review_status, review_status)}.",
    )

    contradictions = sorted(set(report.get("contradictions") or []))
    unknowns = sorted(set(report.get("unknowns") or []))
    conditional_causes = report.get("conditional_causes") or []
    recommendations = report.get("recommendations") or []
    audit_questions = report.get("audit_questions") or []

    if contradictions:
        finding(
            SEVERITY_CRITICAL,
            "source_disagreement",
            "Source disagreement or mismatch detected: " + humanise_list(contradictions) + ".",
        )
    if unknowns:
        finding(
            SEVERITY_WARNING,
            "unknown_fields",
            f"{len(unknowns)} fields are unknown for this trip ({humanise_list(unknowns)}). "
            "Unknown is not zero.",
        )
    if cost.get("revenue_minor") is None and reconciliation.get("conductor_reported_revenue_minor") is None:
        finding(
            SEVERITY_WARNING,
            "missing_revenue",
            "No cash revenue was recorded, so a remittance cannot be reconciled against this trip.",
        )
    if totals.get("boarding_total") is None or totals.get("alighting_total") is None:
        finding(
            SEVERITY_WARNING,
            "missing_headcount",
            "Boarding and alighting counts were not recorded, so occupancy cannot be verified.",
        )
    evidence = report.get("evidence") or {}
    if not evidence.get("ids"):
        finding(
            SEVERITY_WARNING,
            "no_evidence",
            "No source evidence events were listed for this trip.",
        )

    # GPS / distance findings mirror the trip report rules.
    distance_km = efficiency.get("distance_km")
    gps_points = int(efficiency.get("gps_point_count") or 0)
    coverage = efficiency.get("gps_coverage_ratio")
    largest_gap = efficiency.get("gps_largest_gap_seconds")
    odometer_km = efficiency.get("odometer_cross_check_km")
    duration_seconds = efficiency.get("duration_seconds")

    if duration_seconds is not None and duration_seconds < 60:
        finding(
            SEVERITY_WARNING,
            "implausible_duration",
            f"This record lasts {format_duration(duration_seconds)}. That is far too short "
            "to be a real provincial trip, so treat it as a test or seed record.",
        )
    if distance_km is None and gps_points == 0:
        finding(
            SEVERITY_WARNING,
            "no_gps_trace",
            "No GPS fixes were recorded for this trip, so distance, speed and cost per km "
            "cannot be calculated.",
        )
    elif distance_km is None:
        finding(
            SEVERITY_WARNING,
            "single_gps_fix",
            "Only one GPS fix was recorded. One fix proves a position, not movement, so "
            "distance stays unknown.",
        )
    elif coverage is not None and coverage < 0.5:
        finding(
            SEVERITY_WARNING,
            "sparse_gps_trace",
            f"The GPS trace covers {format_percent(coverage)} of the trip window, so the "
            "measured distance is a lower bound rather than the full route.",
        )
    if odometer_km is not None:
        finding(
            SEVERITY_INFO,
            "odometer_cross_check",
            f"An odometer difference of {format_km(odometer_km)} was supplied manually. It is "
            "shown as a cross-check only; GPS remains the distance source of record.",
        )
    if largest_gap is not None and largest_gap > 600:
        finding(
            SEVERITY_WARNING,
            "gps_gap",
            f"The largest gap between GPS fixes is {format_duration(largest_gap)}. Distance "
            "travelled inside that gap is missed.",
        )
    if not findings:
        finding(SEVERITY_INFO, "clean", "No data problems were detected in this AI draft.")

    headline_parts = [
        efficiency.get("route") or report.get("route_name") or "Unnamed route",
        "Provincial Flag-Stop Audit",
        format_duration(duration_seconds),
        format_km(distance_km) + " by GPS" if distance_km is not None else "distance not recorded",
        "AI draft",
    ]

    mode_label = MODE_LABELS.get(report.get("mode"), str(report.get("mode") or "").replace("_", " ").strip() or NOT_RECORDED)
    revenue_status_label = REVENUE_STATUS_LABELS.get(
        reconciliation.get("revenue_status"),
        str(reconciliation.get("revenue_status") or "").replace("_", " ").strip() or NOT_RECORDED,
    )

    sections = [
        {
            "id": "trip",
            "title": "Trip",
            "items": [
                _item("Report type", report.get("report_type"), str(report.get("report_type") or "").replace("_", " ").title() or NOT_RECORDED),
                _item("AI provider", report.get("provider") or report.get("provenance", {}).get("model_version"), report.get("provider") or report.get("provenance", {}).get("model_version") or NOT_RECORDED),
                _item("Trip ID", report.get("trip_id"), report.get("trip_id") or NOT_RECORDED),
                _item("Bus", efficiency.get("vehicle_id"), report.get("bus_number") or NOT_RECORDED),
                _item("Conductor", report.get("conductor_id"), report.get("conductor_id") or NOT_RECORDED),
                _item("Route", efficiency.get("route"), efficiency.get("route") or NOT_RECORDED),
                _item("Mode", report.get("mode"), mode_label),
                _item("Status", review_status, AI_REPORT_STATUS_LABELS.get(review_status, review_status)),
                _item("Started", report.get("trip_started_at"), format_datetime(report.get("trip_started_at"))),
                _item("Ended", report.get("trip_ended_at"), format_datetime(report.get("trip_ended_at")),
                      status=STATUS_OK if report.get("trip_ended_at") else STATUS_UNKNOWN),
                _item("Duration", duration_seconds, format_duration(duration_seconds),
                      status=STATUS_OK if duration_seconds is not None else STATUS_UNKNOWN),
                _item("Conditional", None, "Yes" if report.get("conditional") else "No"),
                _item("Generated", report.get("generated_at"), format_datetime(report.get("generated_at"))),
            ],
        },
        {
            "id": "distance",
            "title": "Distance and GPS",
            "items": [
                _item(
                    "Distance source",
                    efficiency.get("distance_source") or "unknown",
                    "GPS trace" if efficiency.get("distance_source") == "gps" else NOT_RECORDED,
                    status=STATUS_OK if efficiency.get("distance_source") == "gps" else STATUS_UNKNOWN,
                    hint=None if efficiency.get("distance_source") == "gps"
                    else "GPS is the only trusted distance source; nothing usable was recorded.",
                ),
                _item("Distance", distance_km, format_km(distance_km),
                      status=STATUS_OK if distance_km is not None else STATUS_UNKNOWN),
                _item("GPS fixes", gps_points, format_count(gps_points),
                      status=STATUS_OK if gps_points >= 2 else STATUS_UNKNOWN),
                _item("GPS coverage", coverage, format_percent(coverage),
                      status=STATUS_OK if (coverage or 0) >= 0.5 else STATUS_UNKNOWN,
                      hint="Share of the trip window covered by the GPS trace."),
                _item("Largest GPS gap", largest_gap, format_duration(largest_gap),
                      status=STATUS_OK if largest_gap is not None else STATUS_UNKNOWN),
                _item("Odometer cross-check", odometer_km, format_km(odometer_km),
                      status=STATUS_WARNING if odometer_km is not None else STATUS_UNKNOWN,
                      hint="Manually supplied, not used as the distance source."),
            ],
        },
        {
            "id": "passengers",
            "title": "Passengers and cash",
            "items": [
                _item("Boarded", totals.get("boarding_total"), format_count(totals.get("boarding_total")),
                      status=STATUS_OK if totals.get("boarding_total") is not None else STATUS_UNKNOWN),
                _item("Alighted", totals.get("alighting_total"), format_count(totals.get("alighting_total")),
                      status=STATUS_OK if totals.get("alighting_total") is not None else STATUS_UNKNOWN),
                _item("Paying passengers", totals.get("paying_total"), format_count(totals.get("paying_total")),
                      status=STATUS_OK if totals.get("paying_total") is not None else STATUS_UNKNOWN),
                _item("Free passengers", totals.get("free_total"), format_count(totals.get("free_total")),
                      status=STATUS_OK if totals.get("free_total") is not None else STATUS_UNKNOWN),
                _item("Cash revenue (conductor reported)", reconciliation.get("conductor_reported_revenue_minor"),
                      _money(reconciliation.get("conductor_reported_revenue_minor"), currency),
                      status=STATUS_OK if reconciliation.get("conductor_reported_revenue_minor") is not None else STATUS_UNKNOWN),
                _item("Cash remitted", reconciliation.get("remitted_cash_minor"),
                      _money(reconciliation.get("remitted_cash_minor"), currency),
                      status=STATUS_OK if reconciliation.get("remitted_cash_minor") is not None else STATUS_UNKNOWN),
                _item("Revenue variance", reconciliation.get("revenue_variance_minor"),
                      _money(reconciliation.get("revenue_variance_minor"), currency),
                      hint="Conductor-reported revenue minus remitted cash; blank if either side is not recorded."),
                _item("Revenue status", reconciliation.get("revenue_status"), revenue_status_label),
                _item("Stopovers", totals.get("stopover_count"), format_count(totals.get("stopover_count"))),
            ],
        },
        {
            "id": "cost",
            "title": "Trip cost",
            "items": [
                _item("Estimated cost", cost.get("estimated_cost_minor"), _money(cost.get("estimated_cost_minor"), currency),
                      status=STATUS_OK if cost.get("estimated_cost_minor") is not None else STATUS_UNKNOWN),
                _item("Actual verified cost", cost.get("actual_verified_cost_minor"), _money(cost.get("actual_verified_cost_minor"), currency),
                      status=STATUS_OK if cost.get("actual_verified_cost_minor") is not None else STATUS_UNKNOWN),
                _item("Revenue", cost.get("revenue_minor"), _money(cost.get("revenue_minor"), currency),
                      status=STATUS_OK if cost.get("revenue_minor") is not None else STATUS_UNKNOWN),
                _item("Estimated profit", cost.get("estimated_profit_minor"), _money(cost.get("estimated_profit_minor"), currency),
                      status=STATUS_OK if cost.get("estimated_profit_minor") is not None else STATUS_UNKNOWN),
                _item("Actual profit", cost.get("actual_profit_minor"), _money(cost.get("actual_profit_minor"), currency),
                      status=STATUS_OK if cost.get("actual_profit_minor") is not None else STATUS_UNKNOWN),
                _item("Margin", cost.get("margin_percentage"), format_percent(cost.get("margin_percentage")),
                      status=STATUS_OK if cost.get("margin_percentage") is not None else STATUS_UNKNOWN),
                _item("Cost per km", cost.get("cost_per_km_minor"), _money(cost.get("cost_per_km_minor"), currency),
                      hint="Estimated fully allocated cost divided by GPS distance."),
                _item("Cost per hour", cost.get("cost_per_hour_minor"), _money(cost.get("cost_per_hour_minor"), currency)),
                _item("Fuel used (estimated)", fuel.get("estimated"), format_count(fuel.get("estimated")),
                      hint="Fuel quantity unit is not verified; not a verified consumption figure."),
                _item("Fuel used (measured)", fuel.get("measured"), format_count(fuel.get("measured")),
                      hint="Fuel quantity unit is not verified; not a verified consumption figure."),
                _item("Fuel used (actual)", fuel.get("actual"), format_count(fuel.get("actual")),
                      hint="Fuel quantity unit is not verified; not a verified consumption figure."),
                _item("Idle minutes", cost.get("idle_minutes"), format_count(cost.get("idle_minutes"))),
                _item("Stopover minutes", cost.get("stopover_minutes"), format_count(cost.get("stopover_minutes"))),
            ],
        },
        {
            "id": "controls",
            "title": "Financial controls",
            "items": [
                _item("Revenue verified", reconciliation.get("revenue_verified"), "No", status=STATUS_UNKNOWN),
                _item("Payment verified", reconciliation.get("payment_verified"), "No", status=STATUS_UNKNOWN),
                _item("Invoice verified", reconciliation.get("invoice_verified"), "No", status=STATUS_UNKNOWN),
                _item("Ledger posted by AI", reconciliation.get("ledger_posted_by_AI"), "No"),
                _item("Approval required", reconciliation.get("approval_required"), "Yes"),
                _item("No double counting", reconciliation.get("no_double_counting"), "Yes"),
                _item("Revenue status", reconciliation.get("revenue_status"), revenue_status_label),
            ],
        },
    ]

    stopovers = []
    for stopover in report.get("stopovers") or []:
        conductor = stopover.get("conductor_reported") or {}
        stopover_review = stopover.get("review_status") or "needs review"
        stopovers.append({
            "sequence": stopover.get("sequence"),
            "started": stopover.get("start_time"),
            "ended": stopover.get("end_time"),
            "duration": stopover.get("duration_seconds"),
            "location": _stopover_location(stopover),
            "boarding": conductor.get("boarding"),
            "alighting": conductor.get("alighting"),
            "paying": conductor.get("paying"),
            "free": conductor.get("free"),
            "revenue": _money(conductor.get("revenue_minor"), currency) if conductor.get("revenue_minor") is not None else NOT_RECORDED,
            "confirmed": "Yes" if stopover.get("conductor_confirmed") else ("No" if stopover.get("conductor_confirmed") is False else NOT_RECORDED),
            "conditional": "Yes" if stopover.get("conditional") else "No",
            "evidence_count": len(stopover.get("evidence_ids") or []),
            "review_status": humanise_unknown(stopover_review),
        })

    readable_causes = [
        {
            **cause,
            "flag": humanise_unknown(cause.get("flag")),
        }
        if isinstance(cause, dict)
        else cause
        for cause in conditional_causes
    ]
    readable_recommendations = [
        {
            **recommendation,
            "action": humanise_unknown(recommendation.get("action"))
            if isinstance(recommendation, dict)
            else humanise_unknown(recommendation),
        }
        for recommendation in recommendations
    ]
    all_raw_tokens = contradictions + unknowns

    def humanise_text(text: Any) -> str:
        result = str(text)
        for token in sorted(all_raw_tokens, key=len, reverse=True):
            label = humanise_unknown(token)
            if token and token != label:
                result = result.replace(token, label)
        return result

    readable_questions = [humanise_text(question) for question in audit_questions]

    return {
        "trip_id": report.get("trip_id"),
        "report_id": report.get("report_id"),
        "version": report.get("version"),
        "generated_at": generated_at,
        "headline": " · ".join(headline_parts),
        "status": {"key": review_status, "label": AI_REPORT_STATUS_LABELS.get(review_status, review_status)},
        "currency": currency,
        "sections": sections,
        "stopovers": stopovers,
        "findings": findings,
        "recommendations": readable_recommendations,
        "audit_questions": readable_questions,
        "conditional_causes": readable_causes,
        "unknowns": humanise_tokens(unknowns),
        "contradictions": humanise_tokens(contradictions),
        "conditional": bool(report.get("conditional")),
        "evidence": {
            "ids": evidence.get("ids") or [],
            "verified_count": len(evidence.get("verified_event_ids") or []),
            "status": evidence.get("status") or "no evidence",
        },
        "review": {
            "status": review_status,
            "reviewed_by": report.get("review", {}).get("reviewed_by") or NOT_RECORDED,
            "reviewed_at": report.get("review", {}).get("reviewed_at") or NOT_RECORDED,
            "corrections_count": len(report.get("review", {}).get("corrections") or []),
        },
        "disclaimer": DISCLAIMER,
        "notes": [
            "This is an assistive AI draft only: it can flag, explain, and recommend; it cannot verify, approve, or certify.",
            "Times are shown in UTC. Production should localise to the operator's declared timezone.",
            f"Amounts are shown in {currency}. Production should take currency from the operator's accounting policy.",
            "Straight-line GPS distance, not road map matching. Treat it as a lower bound when coverage is sparse.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
        "raw": report,
    }


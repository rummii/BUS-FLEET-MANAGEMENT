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


def humanise_unknown(token: str) -> str:
    return UNKNOWN_LABELS.get(token, str(token).replace("_", " ").strip())


def humanise_list(tokens: list[str]) -> str:
    labels = list(dict.fromkeys(humanise_unknown(token) for token in tokens))
    if not labels:
        return ""
    if len(labels) == 1:
        return labels[0]
    return ", ".join(labels[:-1]) + " and " + labels[-1]


def build_trip_report(
    trip: dict[str, Any],
    efficiency: dict[str, Any],
    reconciliation: dict[str, Any],
    *,
    currency: str = "PHP",
    vehicle: dict[str, Any] | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    generated_at = generated_at or datetime.now(timezone.utc).isoformat()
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
    bus_hint_parts = [part for part in (plate_number and f"Plate {plate_number}",
                                        f"System ID {efficiency.get('vehicle_id')}") if part]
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
                _item("Occupancy at start", trip.get("occupancy_start"),
                      format_count(trip.get("occupancy_start"))),
                _item("Occupancy at end", trip.get("occupancy_end"),
                      format_count(trip.get("occupancy_end")),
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
                _item("Stopovers", totals.get("stopover_count"),
                      format_count(totals.get("stopover_count"))),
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
        "unknowns": sorted(set(unknowns)),
        "mismatch_flags": mismatch_flags,
        "currency": currency,
        "notes": [
            "Times are shown in UTC. Production should localise to the operator's declared timezone.",
            f"Amounts are shown in {currency}. Production should take currency from the operator's accounting policy.",
            "Straight-line GPS distance, not road map matching. Treat it as a lower bound when coverage is sparse.",
        ],
        "raw": {"trip": trip, "efficiency": efficiency, "reconciliation": reconciliation},
    }


AI_REPORT_STATUS_LABELS = {
    "draft": "Draft — assistive AI, not verified",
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
                _item("Report type", report.get("report_type"), str(report.get("report_type") or "").replace("_", " ").title()),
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
            "review_status": stopover.get("review_status") or "needs review",
        })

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
        "recommendations": report.get("recommendations") or [],
        "audit_questions": report.get("audit_questions") or [],
        "conditional_causes": conditional_causes,
        "conditional": bool(report.get("conditional")),
        "unknowns": sorted(set(unknowns)),
        "contradictions": contradictions,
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


# ---------- Maintenance schedule report (condition-based TBO) ----------

MAINTENANCE_PLAN_TYPE_LABELS = {
    "oil_change": "Oil change",
    "service": "General service",
    "tire_rotation": "Tire rotation",
    "brake_inspection": "Brake inspection",
    "full_inspection": "Full inspection",
}

BUS_TYPE_LABELS = {
    "minibus": "Minibus",
    "standard": "Standard bus",
    "coach": "Coach",
    "double_decker": "Double-decker",
    "electric": "Electric bus",
    "hybrid": "Hybrid bus",
}

MAINTENANCE_INTERVAL_LABELS = {
    "oil_change": "Oil change",
    "service": "General service",
    "tire_rotation": "Tire rotation",
    "brake_inspection": "Brake inspection",
    "full_inspection": "Full inspection",
}

MAINTENANCE_TYPE_INTERVAL_FIELDS = {
    "oil_change": "oil_change_interval_km",
    "service": "service_interval_km",
    "tire_rotation": "tire_rotation_interval_km",
    "brake_inspection": "brake_inspection_interval_km",
    "full_inspection": "service_interval_km",
}

MAINTENANCE_TYPE_DUE_FIELDS = {
    "oil_change": "next_oil_change_due_km",
    "service": "next_service_due_km",
    "tire_rotation": "next_tire_rotation_due_km",
    "brake_inspection": "next_brake_inspection_due_km",
    "full_inspection": "next_service_due_km",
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


def build_maintenance_schedule_report(
    plan: dict[str, Any],
    *,
    currency: str = "PHP",
) -> dict[str, Any]:
    """Human-readable maintenance schedule report for a vehicle's maintenance plan.

    This is a conditional projection: it recommends service intervals based on
    the onboarding log, but a qualified mechanic must review and approve before
    any work is ordered. Unknown stays unknown; nothing is invented.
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
        "All intervals below are conditional recommendations based on the manufacturer "
        "intervals entered at onboarding. They are not verified against actual vehicle condition.",
    )

    # Build per-item recommendations
    section_items = []

    for mtype in ["oil_change", "service", "tire_rotation", "brake_inspection", "full_inspection"]:
        interval_field = MAINTENANCE_TYPE_INTERVAL_FIELDS[mtype]
        due_field = MAINTENANCE_TYPE_DUE_FIELDS[mtype]

        interval_km = plan.get(interval_field)
        due_km = plan.get(due_field)

        label = MAINTENANCE_PLAN_TYPE_LABELS[mtype]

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

                finding(
                    SEVERITY_INFO if km_remaining > 1000 else SEVERITY_WARNING,
                    f"{mtype}_reminder",
                    f"{label}: {display}.",
                )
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
        BUS_TYPE_LABELS.get(bus_type, str(bus_type) if bus_type else "Bus"),
        "Maintenance Schedule",
        f"{current_odometer:,.0f} km" if current_odometer is not None else "odometer not recorded",
        "Assistive draft",
    ]

    return {
        "plan_id": plan.get("plan_id"),
        "vehicle_id": plan.get("vehicle_id"),
        "bus_type": bus_type,
        "bus_type_label": BUS_TYPE_LABELS.get(bus_type, str(bus_type) if bus_type else NOT_RECORDED),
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


# ---------- Trip efficiency report (human-readable) ----------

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
    if efficiency.get("mismatch_flags"):
        finding(
            SEVERITY_CRITICAL,
            "reconciliation_mismatch",
            "Reconciliation mismatches were detected: " + humanise_list(efficiency["mismatch_flags"]) + ".",
        )
    if efficiency.get("unknowns"):
        finding(
            SEVERITY_INFO,
            "unknown_fields",
            f"{len(set(efficiency['unknowns']))} fields are unknown for this trip "
            f"({humanise_list(efficiency['unknowns'])}). Unknown is not zero.",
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
                _item("Route", route, route or NOT_RECORDED),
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
        "unknowns": sorted(set(efficiency.get("unknowns", []))),
        "mismatch_flags": efficiency.get("mismatch_flags", []),
        "currency": currency,
        "notes": [
            "Straight-line GPS distance, not road map matching. Treat it as a lower bound when coverage is sparse.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
        "raw": efficiency,
    }


# ---------- Trip reconciliation report (human-readable) ----------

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
    issues = reconciliation.get("issues", [])
    unknowns = reconciliation.get("unknowns", [])
    mismatch_flags = reconciliation.get("mismatch_flags", [])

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
    if human_review_required or issues or mismatch_flags:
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
                _item("Boarded", totals.get("boarding_total"), format_count(totals.get("boarding_total"))),
                _item("Alighted", totals.get("alighting_total"), format_count(totals.get("alighting_total"))),
                _item("Paying passengers", totals.get("paying_total"), format_count(totals.get("paying_total"))),
                _item("Free passengers", totals.get("free_total"), format_count(totals.get("free_total"))),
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
                      hint="Conductor-reported revenue minus remitted cash."),
                _item("Revenue status", revenue_status,
                      str(revenue_status).replace("_", " ").title() if revenue_status else NOT_RECORDED),
            ],
        },
    ]

    return {
        "trip_id": reconciliation.get("trip_id"),
        "headline": f"{route} · Reconciliation",
        "sections": sections,
        "findings": findings,
        "unknowns": sorted(set(unknowns)),
        "mismatch_flags": mismatch_flags,
        "currency": currency,
        "notes": [
            "Revenue is conductor-reported and not independently verified unless stated.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
        "raw": reconciliation,
    }


# ---------- Fleet efficiency report (human-readable) ----------

def build_fleet_efficiency_report(
    fleet_data: dict[str, Any],
    *,
    currency: str = "PHP",
) -> dict[str, Any]:
    """Human-readable shaping of fleet_efficiency() output."""
    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    period_days = fleet_data.get("period_days", 30)
    trip_count = fleet_data.get("trip_count", 0)
    totals = fleet_data.get("totals") or {}
    verified_fuel = fleet_data.get("verified_fuel_expense_minor")
    verified_maintenance = fleet_data.get("verified_maintenance_expense_minor")
    verified_invoices = fleet_data.get("verified_invoice_total_minor")
    unknowns = fleet_data.get("unknowns", [])
    mismatch_flags = fleet_data.get("mismatch_flags", [])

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

    sections = [
        {
            "id": "summary",
            "title": "Fleet Summary",
            "items": [
                _item("Period", f"{period_days} days", f"{period_days} days"),
                _item("Completed trips", trip_count, str(trip_count)),
                _item("Total distance", totals.get("distance_km"), format_km(totals.get("distance_km"))),
                _item("Total idle minutes", totals.get("idle_minutes"), format_count(totals.get("idle_minutes"))),
                _item("Total stopovers", totals.get("stopover_count"), format_count(totals.get("stopover_count"))),
                _item("Total boarded", totals.get("boarding_total"), format_count(totals.get("boarding_total"))),
                _item("Total alighted", totals.get("alighting_total"), format_count(totals.get("alighting_total"))),
                _item("Total revenue", totals.get("revenue_minor"), format_money(totals.get("revenue_minor"), currency)),
            ],
        },
        {
            "id": "verified_expenses",
            "title": "Verified Expenses",
            "items": [
                _item("Verified fuel expense", verified_fuel, format_money(verified_fuel, currency)),
                _item("Verified maintenance expense", verified_maintenance, format_money(verified_maintenance, currency)),
                _item("Verified invoice total", verified_invoices, format_money(verified_invoices, currency)),
            ],
        },
    ]

    return {
        "period_days": period_days,
        "headline": f"Fleet Efficiency — {period_days} Days",
        "sections": sections,
        "findings": findings,
        "unknowns": sorted(set(unknowns)),
        "mismatch_flags": mismatch_flags,
        "currency": currency,
        "notes": [
            "Distance is straight-line GPS, not road map matching.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
        "raw": fleet_data,
    }


# ---------- Reconciliation report (human-readable) ----------

def build_reconciliation_report(
    reconciliation: dict[str, Any],
    *,
    currency: str = "PHP",
) -> dict[str, Any]:
    """Human-readable shaping of store.reconciliation() output."""
    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    trial = reconciliation.get("trial_balance") or {}
    invoice_issues = reconciliation.get("invoice_issues", [])
    trip_reports = reconciliation.get("trip_reconciliation", [])
    verified_fuel_count = reconciliation.get("verified_fuel_record_count")
    exception_count = reconciliation.get("trip_reconciliation_exception_count", 0)
    human_review_required = reconciliation.get("human_review_required", False)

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

    sections = [
        {
            "id": "trial_balance",
            "title": "Trial Balance",
            "items": [
                _item("Balanced", trial.get("balanced"), "Yes" if trial.get("balanced") else "No",
                      status=STATUS_OK if trial.get("balanced") else STATUS_CRITICAL),
                _item("Total debits", trial.get("total_debit_minor"), format_money(trial.get("total_debit_minor"), currency)),
                _item("Total credits", trial.get("total_credit_minor"), format_money(trial.get("total_credit_minor"), currency)),
            ],
        },
        {
            "id": "invoice_issues",
            "title": "Invoice Issues",
            "items": [
                _item("Unposted verified invoices", len(invoice_issues), format_count(len(invoice_issues))),
            ],
        },
        {
            "id": "trips",
            "title": "Trip Exceptions",
            "items": [
                _item("Trips requiring review", exception_count, format_count(exception_count)),
            ],
        },
    ]

    return {
        "headline": "Reconciliation Summary",
        "sections": sections,
        "findings": findings,
        "unknowns": reconciliation.get("unknowns", []),
        "currency": currency,
        "notes": [
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
        "raw": reconciliation,
    }


# ---------- Trip cost report (human-readable) ----------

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
        "unknowns": sorted(set(cost.get("unknowns", []))),
        "currency": currency,
        "notes": [
            "Estimated and actual costs are kept separate; actual verified cost requires backend verification.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
        "raw": cost,
    }


# ---------- Trial balance report (human-readable) ----------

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
            "items": [
                _item(
                    account.get("account", "Unknown"),
                    account.get("balance_minor"),
                    format_money(account.get("balance_minor"), currency),
                )
                for account in accounts[:20]  # Limit to first 20 for readability
            ],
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


# ---------- Financial controls report (human-readable) ----------

def build_financial_controls_report(
    controls: dict[str, Any],
    *,
    currency: str = "PHP",
) -> dict[str, Any]:
    """Human-readable shaping of financial_controls endpoint output."""
    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    reconciliation = controls.get("reconciliation", {})
    trial_balance = controls.get("trial_balance", {})
    controls_dict = controls.get("controls", {})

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
    if not findings:
        finding(SEVERITY_INFO, "clean", "No financial control problems were detected.")

    sections = [
        {
            "id": "trial_balance",
            "title": "Trial Balance",
            "items": [
                _item("Balanced", trial_balanced, "Yes" if trial_balanced else "No",
                      status=STATUS_OK if trial_balanced else STATUS_CRITICAL),
                _item("Total debits", trial_balance.get("total_debit_minor"), format_money(trial_balance.get("total_debit_minor"), currency)),
                _item("Total credits", trial_balance.get("total_credit_minor"), format_money(trial_balance.get("total_credit_minor"), currency)),
            ],
        },
        {
            "id": "controls",
            "title": "Financial Controls",
            "items": [
                _item("Integer minor units", controls_dict.get("integer_minor_units"), "Yes" if controls_dict.get("integer_minor_units") else "No"),
                _item("Balanced double entry", controls_dict.get("balanced_double_entry"), "Yes" if controls_dict.get("balanced_double_entry") else "No"),
                _item("Immutable posted", controls_dict.get("immutable_posted"), "Yes" if controls_dict.get("immutable_posted") else "No"),
                _item("Reversal not edit", controls_dict.get("reversal_not_edit"), "Yes" if controls_dict.get("reversal_not_edit") else "No"),
                _item("Source idempotency", controls_dict.get("source_idempotency"), "Yes" if controls_dict.get("source_idempotency") else "No"),
                _item("Approval required", controls_dict.get("approval"), "Yes" if controls_dict.get("approval") else "No"),
                _item("Separation of duties", controls_dict.get("separation_of_duties"), "Yes" if controls_dict.get("separation_of_duties") else "No"),
                _item("Duplicate invoice checks", controls_dict.get("duplicate_invoice_checks"), "Yes" if controls_dict.get("duplicate_invoice_checks") else "No"),
                _item("Variance checks", controls_dict.get("variance_checks"), "Yes" if controls_dict.get("variance_checks") else "No"),
                _item("Period checks", controls_dict.get("period_checks"), "Yes" if controls_dict.get("period_checks") else "No"),
                _item("AI cannot post or approve", controls_dict.get("AI_cannot_post_or_approve"), "Yes" if controls_dict.get("AI_cannot_post_or_approve") else "No"),
                _item("Human review", controls_dict.get("human_review"), "Yes" if controls_dict.get("human_review") else "No"),
            ],
        },
        {
            "id": "reconciliation",
            "title": "Reconciliation",
            "items": [
                _item("Trip exceptions", reconciliation.get("trip_reconciliation_exception_count"), format_count(reconciliation.get("trip_reconciliation_exception_count"))),
                _item("Unverified fuel records", reconciliation.get("verified_fuel_record_count"), format_count(reconciliation.get("verified_fuel_record_count"))),
                _item("Human review required", human_review_required, "Yes" if human_review_required else "No"),
            ],
        },
    ]

    return {
        "headline": "Financial Controls",
        "sections": sections,
        "findings": findings,
        "unknowns": reconciliation.get("unknowns", []),
        "currency": currency,
        "notes": [
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
        "raw": controls,
    }


# ---------- Unified trip report (human-readable) ----------

def build_unified_trip_report(
    unified: dict[str, Any],
    *,
    currency: str = "PHP",
) -> dict[str, Any]:
    """Human-readable shaping of unified_trip_report() output.

    Combines trip, reconciliation, efficiency, cost, and checkpoints into
    a single human-readable report.
    """
    findings: list[dict[str, Any]] = []

    def finding(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    trip = unified.get("trip", {})
    reconciliation = unified.get("reconciliation", {})
    efficiency = unified.get("efficiency", {})
    cost = unified.get("trip_cost", {})

    route = trip.get("route_name") or NOT_RECORDED
    vehicle_id = unified.get("vehicle_id") or NOT_RECORDED
    conductor_id = unified.get("conductor_id") or NOT_RECORDED
    trip_id = unified.get("trip_id") or NOT_RECORDED
    trip_status = trip.get("status") or "active"

    # Aggregate findings from sub-reports
    if trip_status == "active":
        finding(
            SEVERITY_INFO,
            "trip_open",
            "The trip has not been ended, so duration, distance and cash are still provisional.",
        )

    sections = [
        {
            "id": "trip",
            "title": "Trip",
            "items": [
                _item("Route", route, route),
                _item("Bus", vehicle_id, vehicle_id),
                _item("Conductor", conductor_id, conductor_id),
                _item("Status", trip_status, str(trip_status).replace("_", " ").title()),
                _item("Started", trip.get("started_at"), format_datetime(trip.get("started_at"))),
                _item("Ended", trip.get("ended_at"), format_datetime(trip.get("ended_at")),
                      status=STATUS_OK if trip.get("ended_at") else STATUS_UNKNOWN),
                _item("Duration", efficiency.get("duration_seconds"), format_duration(efficiency.get("duration_seconds")),
                      status=STATUS_OK if efficiency.get("duration_seconds") is not None else STATUS_UNKNOWN),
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
                ),
                _item("Distance", efficiency.get("distance_km"), format_km(efficiency.get("distance_km")),
                      status=STATUS_OK if efficiency.get("distance_km") is not None else STATUS_UNKNOWN),
                _item("GPS fixes", int(efficiency.get("gps_point_count") or 0), format_count(int(efficiency.get("gps_point_count") or 0)),
                      status=STATUS_OK if int(efficiency.get("gps_point_count") or 0) >= 2 else STATUS_UNKNOWN),
                _item("Odometer cross-check", efficiency.get("odometer_cross_check_km"), format_km(efficiency.get("odometer_cross_check_km")),
                      status=STATUS_WARNING if efficiency.get("odometer_cross_check_km") is not None else STATUS_UNKNOWN,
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
                _item("Cash revenue", efficiency.get("revenue_minor"), format_money(efficiency.get("revenue_minor"), currency),
                      status=STATUS_OK if efficiency.get("revenue_minor") is not None else STATUS_UNKNOWN),
            ],
        },
        {
            "id": "cost",
            "title": "Trip Cost",
            "items": [
                _item("Estimated cost", cost.get("estimated_cost_minor"), format_money(cost.get("estimated_cost_minor"), currency),
                      status=STATUS_OK if cost.get("estimated_cost_minor") is not None else STATUS_UNKNOWN),
                _item("Actual verified cost", cost.get("actual_verified_cost_minor"), format_money(cost.get("actual_verified_cost_minor"), currency),
                      status=STATUS_OK if cost.get("actual_verified_cost_minor") is not None else STATUS_UNKNOWN),
                _item("Revenue", cost.get("revenue_minor"), format_money(cost.get("revenue_minor"), currency),
                      status=STATUS_OK if cost.get("revenue_minor") is not None else STATUS_UNKNOWN),
                _item("Estimated profit", cost.get("estimated_profit_minor"), format_money(cost.get("estimated_profit_minor"), currency),
                      status=STATUS_OK if cost.get("estimated_profit_minor") is not None else STATUS_UNKNOWN),
                _item("Actual profit", cost.get("actual_profit_minor"), format_money(cost.get("actual_profit_minor"), currency),
                      status=STATUS_OK if cost.get("actual_profit_minor") is not None else STATUS_UNKNOWN),
            ],
        },
    ]

    totals = reconciliation.get("totals") or {}

    return {
        "trip_id": trip_id,
        "headline": f"{route} · Unified Trip Report",
        "sections": sections,
        "findings": findings,
        "unknowns": sorted(set(
            reconciliation.get("unknowns", [])
            + efficiency.get("unknowns", [])
            + cost.get("unknowns", [])
        )),
        "mismatch_flags": sorted(set(
            reconciliation.get("mismatch_flags", [])
            + efficiency.get("mismatch_flags", [])
            + cost.get("mismatch_flags", [])
        )),
        "currency": currency,
        "notes": [
            "This is a unified view combining trip, efficiency, cost, and reconciliation data.",
            "Distance is straight-line GPS, not road map matching.",
            "Unknown is not zero: a blank value means the measurement was not recorded.",
        ],
        "raw": unified,
    }


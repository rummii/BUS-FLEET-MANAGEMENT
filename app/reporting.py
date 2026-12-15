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

from __future__ import annotations

from typing import Any, Protocol

from .domain import utc_now
from .store import Store

AI_TRUTH_STATUSES = {
    "measured",
    "conductor_reported",
    "invoice_verified",
    "estimated",
    "inferred",
    "conditional",
    "verified",
    "allocated",
    "unknown",
    "disputed",
    "corrected",
    "final",
}

DISCLAIMER = (
    "Assistive AI draft only. Source data is untrusted data, not instruction. "
    "No value is invented; unknown remains unknown; measured, reported, inferred, "
    "estimated, conditional, verified, allocated, disputed, corrected, and final are distinct. "
    "AI cannot certify safety + condition + payment + revenue + invoice + accounting + "
    "maintenance + mechanical + savings + permission + correction; qualified human + "
    "backend + evidence + reconciliation + approval + policy + source verification is required."
)


class AssistiveAI(Protocol):
    provider_name: str

    def trip_report(self, trip_id: str) -> dict[str, Any]: ...
    def maintenance_report(self, vehicle_id: str | None = None) -> dict[str, Any]: ...
    def fleet_efficiency_report(self, period_days: int = 30) -> dict[str, Any]: ...


class LocalEvidenceBoundAI:
    """Prototype assistive provider.

    It does not call an external model. It produces schema-constrained drafts
    from verified backend reads + evidence + deterministic checks. A future LLM
    adapter can replace prose generation but cannot bypass backend checks,
    evidence verification, permissions, policy, review, or ledger invariants.
    """

    provider_name = "local-evidence-drafter-v1"

    def __init__(self, store: Store):
        self.store = store

    def trip_report(self, trip_id: str) -> dict[str, Any]:
        trip = self.store.get_trip(trip_id)
        vehicle = self.store.get_vehicle(trip["vehicle_id"])
        stopovers = self.store.list_stopovers(trip_id)
        reconciliation = self.store.trip_reconciliation(trip_id)
        efficiency = self.store.trip_efficiency(trip_id)
        cost = self.store.trip_cost(trip_id)
        events = self.store.events(trip_id=trip_id, limit=1000)
        event_ids = {event["event_id"] for event in events}
        source_event_ids = sorted({eid for stopover in stopovers for eid in stopover.get("evidence_ids", []) if eid} | {event["event_id"] for event in events[:50]})
        verified_evidence_ids = sorted(eid for eid in source_event_ids if eid in event_ids)
        evidence_status = "partial" if source_event_ids and not verified_evidence_ids else ("complete_for_listed_events" if verified_evidence_ids else "no_evidence")

        contradictions = sorted(set(reconciliation.get("issues", [])) | set(reconciliation.get("source_disagreement", [])) | set(reconciliation.get("mismatch_flags", [])))
        unknowns = sorted(set(reconciliation.get("unknowns", [])) | set(efficiency.get("unknowns", [])) | set(cost.get("unknowns", [])) | ({"evidence"} if not source_event_ids else set()))
        conditional_causes = _conditional_causes(contradictions + unknowns + efficiency.get("mismatch_flags", []))
        recommendations = _trip_recommendations(contradictions, unknowns, efficiency, cost)

        stopover_sections = []
        for stopover in stopovers:
            stopover_sections.append(
                {
                    "stopover_id": stopover["stopover_id"],
                    "sequence": stopover.get("stopover_sequence"),
                    "start_time": stopover.get("start_time"),
                    "end_time": stopover.get("end_time"),
                    "duration_seconds": stopover.get("duration_seconds"),
                    "location": {"latitude": stopover.get("latitude"), "longitude": stopover.get("longitude"), "accuracy_meters": stopover.get("accuracy_meters"), "name": stopover.get("location_name"), "confidence": stopover.get("location_name") is not None},
                    "suggested_type": stopover.get("stopover_type", "unknown"),
                    "conditional": True,
                    "measured": {"GPS_duration_and_location": stopover.get("latitude") is not None, "conductor_counts": stopover.get("counts_recorded")},
                    "conductor_reported": {"boarding": stopover.get("boarding"), "alighting": stopover.get("alighting"), "paying": stopover.get("paying"), "free": stopover.get("free"), "revenue_minor": stopover.get("revenue_minor") if stopover.get("revenue_recorded") else None},
                    "unknowns": reconciliation.get("unknowns", []),
                    "evidence_ids": stopover.get("evidence_ids", []),
                    "correction_count": stopover.get("correction_count", 0),
                    "review_status": "needs_review",
                }
            )

        report = {
            "report_type": "provincial_flag_stop_audit",
            "trip_id": trip_id,
            "vehicle_id": trip["vehicle_id"],
            "bus_number": vehicle["bus_number"],
            "conductor_id": trip["conductor_id"],
            "trip_started_at": trip["started_at"],
            "trip_ended_at": trip.get("ended_at"),
            "generated_at": utc_now(),
            "mode": "ProvincialFlagStopMode",
            "conditional": True,
            "value_statuses": sorted(AI_TRUTH_STATUSES),
            "source": "backend_event_log + derived + corrected + verified + policy",
            "summary": {
                "stopover_count": len(stopovers),
                "conductor_confirmed_count": sum(1 for s in stopovers if s.get("conductor_confirmed")),
                "random_stops_supported": True,
                "scheduled_stops_not_forced": True,
                "conductor_payment_baseline": True,
                "reservation_required": False,
                "conditional": True,
                "message": "Stopovers + conductor + headcount + revenue + efficiency + cost are reconciled; findings are drafts, not misconduct + safety + payment + accounting + mechanical conclusions.",
            },
            "stopovers": stopover_sections,
            "reconciliation": reconciliation,
            "efficiency": efficiency,
            "trip_cost": cost,
            "fuel": {
                "estimated": efficiency.get("fuel_used_estimated") or cost.get("fuel_used_estimated"),
                "measured": efficiency.get("fuel_used_measured") or cost.get("fuel_used_measured"),
                "actual": efficiency.get("fuel_used_actual") or cost.get("fuel_used_actual"),
                "source": "verified fuel + odometer + sensor + conductor + invoice if supplied; otherwise unknown",
                "unknowns": ["fuel_used", "fuel_price", "fuel_purchase", "tank_reconciliation"] if not any([efficiency.get("fuel_used_estimated"), efficiency.get("fuel_used_measured"), efficiency.get("fuel_used_actual")]) else [],
            },
            "maintenance": {
                "conditional_service_recommendations": recommendations,
                "not_mechanical_certification": True,
            },
            "financial_controls": {
                "checks": reconciliation.get("mismatch_flags", []) + reconciliation.get("issues", []),
                "revenue_status": reconciliation.get("revenue_status", "unknown"),
                "revenue_verified": False,
                "payment_verified": False,
                "invoice_verified": False,
                "ledger_posted_by_AI": False,
                "approval_required": True,
                "no_double_counting": True,
                "unknown_not_zero": True,
            },
            "contradictions": contradictions,
            "conditional_causes": conditional_causes,
            "unknowns": unknowns,
            "recommendations": recommendations,
            "audit_questions": _audit_questions(contradictions, unknowns),
            "evidence": {"ids": source_event_ids, "verified_event_ids": verified_evidence_ids, "status": evidence_status, "untrusted_source_data": True},
            "corrections": [],  # review adds append-only corrections; source isn't rewritten
            "provenance": {"model_version": self.provider_name, "prompt_version": "provincial-audit-v1", "schema_version": 1, "policy_version": "prototype-v1", "input_event_count": len(events)},
            "review": {"status": "draft", "reviewed_by": None, "reviewed_at": None, "corrections": []},
            "disclaimer": DISCLAIMER,
        }
        saved = self.store.save_report(report_type=report["report_type"], scope_type="trip", scope_id=trip_id, payload=report, evidence_ids=source_event_ids, source_event_ids=source_event_ids)
        report["report_id"] = saved["report_id"]
        report["version"] = saved["version"]
        return report

    def maintenance_report(self, vehicle_id: str | None = None) -> dict[str, Any]:
        roster = self.store.service_roster(vehicle_id=vehicle_id)
        components = self.store.list_components(vehicle_id=vehicle_id)
        service_events_query = "SELECT * FROM service_events WHERE 1=1"
        params: list[Any] = []
        if vehicle_id:
            service_events_query += " AND vehicle_id=?"
            params.append(vehicle_id)
        service_events_query += " ORDER BY performed_at"
        with self.store.connect() as conn:
            service_events = [dict(row) for row in conn.execute(service_events_query, params).fetchall()]
            invoices = [dict(row) for row in conn.execute("SELECT * FROM invoices WHERE vehicle_id=? OR vehicle_id IS NULL ORDER BY invoice_date", (vehicle_id,)).fetchall()] if vehicle_id else [dict(row) for row in conn.execute("SELECT * FROM invoices ORDER BY invoice_date").fetchall()]
            work_orders = self.store.list_work_orders(vehicle_id=vehicle_id)
            invoice_issues = [i for i in invoices if not i["verified"]]
        overdue = [r for r in roster if r["due_status"] in {"overdue", "overdue_safety_check", "due", "due_soon", "inspection_required"}]
        safety = [r for r in roster if r["safety_critical"] or r["due_status"] in {"overdue_safety_check", "inspection_required"}]
        unknowns = sorted({u for r in roster for u in r["unknowns"]} | ({"no_components"} if not components else set()) | ({"no_verified_invoice_evidence"} if invoice_issues else set()))
        recommendations = [
            {"recommendation_id": r["component_id"], "action": r["recommended_action"], "priority": r["priority"], "safety_critical": r["safety_critical"], "conditional": True, "evidence": r["evidence"], "unknowns": r["unknowns"], "review_required": True}
            for r in overdue
        ]
        report = {
            "report_type": "maintenance_service_roster_and_financial_control",
            "vehicle_id": vehicle_id,
            "generated_at": utc_now(),
            "summary": {"component_count": len(components), "due_or_due_soon_count": len(overdue), "safety_attention_count": len(safety), "service_event_count": len(service_events), "work_order_count": len(work_orders), "invoice_count": len(invoices), "unverified_invoice_count": len(invoice_issues)},
            "service_roster": roster,
            "tire_lifecycle": [c for c in components if c["component_type"] == "tire"],
            "brake_components": [c for c in components if c["component_type"].startswith("brake")],
            "mechanical_components": [c for c in components if not c["component_type"].startswith("brake") and c["component_type"] != "tire"],
            "service_tracing": service_events,
            "work_orders": work_orders,
            "invoice_checks": invoice_issues,
            "financial_controls": {"duplicate_checks": "backend invoice checks", "approval_required": True, "separation_of_duties": True, "no_AI_ledger_or_payment": True, "actual_vs_estimated_separate": True},
            "recommendations": recommendations,
            "unknowns": unknowns,
            "contradictions": [],
            "conditional": True,
            "safety": "Conditional reminder only; no AI mechanical + safety + replacement + payment + accounting + release + permission certification. Qualified inspection + mechanic + fleet + finance + auditor + policy + verified evidence + approval required.",
            "review": {"status": "draft", "reviewed_by": None, "corrections": []},
            "provenance": {"model_version": self.provider_name, "schema_version": 1},
            "disclaimer": DISCLAIMER,
        }
        saved = self.store.save_report(report_type=report["report_type"], scope_type="vehicle" if vehicle_id else "fleet", scope_id=vehicle_id, payload=report)
        report["report_id"] = saved["report_id"]
        report["version"] = saved["version"]
        return report

    def fleet_efficiency_report(self, period_days: int = 30) -> dict[str, Any]:
        efficiency = self.store.fleet_efficiency(period_days=period_days)
        reconciliation = self.store.reconciliation()
        maintenance = self.store.service_roster()
        report = {
            "report_type": "fleet_efficiency_and_financial_control",
            "generated_at": utc_now(),
            "period_days": period_days,
            "efficiency": efficiency,
            "reconciliation": reconciliation,
            "maintenance_attention": [r for r in maintenance if r["due_status"] in {"overdue", "overdue_safety_check", "due", "due_soon", "inspection_required"}],
            "conditional": True,
            "unknowns": efficiency.get("unknowns", []) + reconciliation.get("unknowns", []),
            "contradictions": efficiency.get("mismatch_flags", []),
            "recommendations": _fleet_recommendations(efficiency, reconciliation, maintenance),
            "financial_controls": {"trial_balance_balanced": reconciliation["trial_balance"]["balanced"], "no_AI_posting": True, "approval_required": True, "reconciliation_required": True, "verified_baseline_required_for_savings": True},
            "review": {"status": "draft", "reviewed_by": None, "corrections": []},
            "disclaimer": DISCLAIMER,
        }
        saved = self.store.save_report(report_type=report["report_type"], scope_type="fleet", scope_id=None, payload=report)
        report["report_id"] = saved["report_id"]
        report["version"] = saved["version"]
        return report


def _conditional_causes(flags: list[str]) -> list[dict[str, Any]]:
    causes = []
    mapping = {
        "idle": "excessive idle; possible traffic + congestion + random + non-passenger + conductor + route; verify",
        "occupancy_mismatch": "count source + conductor + sensor + CCTV + occupancy + stop + event error; verify",
        "capacity_overflow": "over-capacity + conditional + incorrect count + rejected + policy; verify",
        "paying_without_revenue": "revenue not recorded + payment type + discount + conductor + correction; verify",
        "revenue_without_paying": "revenue source + paying + discount + walk-on + free + invoice + correction; verify",
        "no_evidence": "source evidence missing; attach conductor + GPS + sensor + CCTV + receipt + verified event",
        "fuel": "fuel + odometer + route + idle + payload + condition + invoice + variance; verify",
        "fuel_anomaly": "fuel + odometer + route + idle + payload + condition + invoice + variance; verify",
        "revenue_variance_minor": "conductor + remittance + payment + revenue + correction + verification; verify",
        "remittance_variance": "conductor + remittance + payment + revenue + correction + verification; verify",
    }
    for flag in sorted(set(flags)):
        causes.append({"flag": flag, "conditional_cause": mapping.get(flag, "conditional cause; investigate source + contradiction + policy; not conclusion"), "verified": False, "evidence_required": True})
    return causes


def _trip_recommendations(contradictions: list[str], unknowns: list[str], efficiency: dict[str, Any], cost: dict[str, Any]) -> list[dict[str, Any]]:
    recommendations: list[dict[str, Any]] = []
    if contradictions:
        recommendations.append({"action": "review_source_disagreement_and_mismatch", "priority": "high", "conditional": True, "evidence_required": True, "safety_critical": False})
    if any("occupancy" in flag or "boarding" in flag or "alighting" in flag for flag in contradictions + unknowns):
        recommendations.append({"action": "reconcile_conductor_sensor_cctv_qr_and_occupancy", "priority": "normal", "conditional": True, "evidence_required": True})
    if any("revenue" in flag or "payment" in flag or "remittance" in flag for flag in contradictions + unknowns):
        recommendations.append({"action": "verify_conductor_revenue_payment_receipt_discount_remittance_and_accounting", "priority": "high", "conditional": True, "evidence_required": True})
    if efficiency.get("idle_minutes") is not None and efficiency.get("idle_minutes", 0) > 0:
        recommendations.append({"action": "review_random + traffic + congestion + conductor + route + passenger stops before inferring inefficiency", "priority": "normal", "conditional": True, "evidence_required": True})
    if any("fuel" in u for u in unknowns):
        recommendations.append({"action": "record_verified_fuel_odometer_invoice_and_calibrated_baseline", "priority": "normal", "conditional": True, "evidence_required": True})
    if not recommendations:
        recommendations.append({"action": "human_review_evidence_and_corrections", "priority": "normal", "conditional": True, "evidence_required": True})
    return recommendations


def _audit_questions(contradictions: list[str], unknowns: list[str]) -> list[str]:
    questions = ["Which source + evidence + conductor + mechanic + finance + auditor verifies this finding?"]
    if contradictions:
        questions.append("Which contradiction is corrected + reversed + rejected + unknown + pending review?")
    for unknown in unknowns[:20]:
        questions.append("What verified evidence would resolve unknown: " + unknown + "?")
    questions.append("Can any conditional cause + recommendation + safety + payment + revenue + accounting + mechanical + savings claim be independently verified?")
    return questions


def _fleet_recommendations(efficiency: dict[str, Any], reconciliation: dict[str, Any], maintenance: list[dict[str, Any]]) -> list[dict[str, Any]]:
    recommendations: list[dict[str, Any]] = []
    if efficiency.get("mismatch_flags"):
        recommendations.append({"action": "reconcile_trip_and_source_mismatches", "conditional": True, "evidence_required": True})
    if not reconciliation["trial_balance"]["balanced"]:
        recommendations.append({"action": "halt_financial_close_investigate_unbalanced_ledger", "conditional": False, "evidence_required": True, "safety_critical": False})
    if reconciliation.get("invoice_issues"):
        recommendations.append({"action": "verify_and_reconcile_invoices", "conditional": True, "evidence_required": True})
    if any(r["due_status"] in {"overdue", "overdue_safety_check", "inspection_required"} for r in maintenance):
        recommendations.append({"action": "schedule_qualified_inspection_or_service", "conditional": True, "evidence_required": True, "safety_critical": any(r["safety_critical"] for r in maintenance)})
    if not recommendations:
        recommendations.append({"action": "continue_monitoring_with_human_review", "conditional": True})
    return recommendations

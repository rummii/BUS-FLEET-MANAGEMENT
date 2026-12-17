from __future__ import annotations

from app.reporting import (
    build_financial_controls_report,
    build_fleet_efficiency_report,
    build_maintenance_exceptions_report,
    build_reconciliation_report,
)


def _attention(index: int) -> dict:
    return {
        "component_id": f"component-{index}",
        "component_type": "brake_pad",
        "vehicle_id": f"vehicle-{index}",
        "service_name": f"Brake pad {index}",
        "due_status": "inspection_required",
        "due_reasons": ["inspection_required"],
        "overdue_reasons": [],
        "due_soon_reasons": [],
        "km_remaining": None,
        "hours_remaining": None,
        "days_remaining": None,
        "priority": "routine",
        "safety_critical": index % 2 == 0,
        "recommended_action": "schedule_qualified_inspection_or_service",
        "confidence": 0,
        "conditional": True,
        "evidence": ["operator_or_mechanic_flag"],
        "unknowns": ["km_interval_not_configured"],
        "not_mechanical_certification": True,
    }


def _trip_reconciliation(index: int) -> dict:
    return {
        "trip_id": f"trip-{index}",
        "human_review_required": index % 2 == 0,
        "unknowns": ["conductor_revenue"],
    }


def test_fleet_reports_stay_bounded_and_omit_raw_by_default() -> None:
    attention = [_attention(i) for i in range(250)]
    reconciliation = {
        "trial_balance": {
            "accounts": [],
            "total_debit_minor": 100,
            "total_credit_minor": 100,
            "balanced": True,
            "currency": "USD",
        },
        "invoice_issues": [],
        "trip_reconciliation_exception_count": 125,
        "trip_reconciliation": [_trip_reconciliation(i) for i in range(1000)],
        "verified_fuel_record_count": 0,
        "unknowns": ["conductor_revenue"],
        "human_review_required": True,
        "no_silent_correction": True,
    }

    exceptions = build_maintenance_exceptions_report(
        {
            "maintenance_attention": attention,
            "reconciliation": reconciliation,
            "human_review_required": True,
        }
    )
    assert "raw" not in exceptions
    assert len(exceptions["sections"]) == 1 + 50 + 1
    assert any("250 buses require maintenance attention" in f["message"] for f in exceptions["findings"])
    assert any(
        i["label"] == "Buses shown" and i["display"] == "1–50 of 250"
        for s in exceptions["sections"]
        for i in s["items"]
    )
    bus_sections = [s for s in exceptions["sections"] if s.get("collapsible")]
    assert len(bus_sections) == 50
    assert all(s["title"].endswith("1 component needs attention") for s in bus_sections)
    assert all(len(s["children"]) == 1 for s in bus_sections)

    page_two = build_maintenance_exceptions_report(
        {
            "maintenance_attention": attention,
            "reconciliation": reconciliation,
            "human_review_required": True,
        },
        attention_limit=10,
        attention_offset=50,
    )
    page_two_buses = [s for s in page_two["sections"] if s.get("collapsible")]
    assert len(page_two_buses) == 10
    assert not ({s["title"] for s in bus_sections} & {s["title"] for s in page_two_buses})

    first_component = _attention(1)
    second_component = dict(_attention(2), vehicle_id=first_component["vehicle_id"])
    grouped = build_maintenance_exceptions_report(
        {
            "maintenance_attention": [first_component, second_component],
            "reconciliation": reconciliation,
            "human_review_required": True,
        }
    )
    grouped_buses = [s for s in grouped["sections"] if s.get("collapsible")]
    assert len(grouped_buses) == 1
    assert grouped_buses[0]["collapsible"] is True
    assert grouped_buses[0]["title"].endswith("2 components need attention")
    assert len(grouped_buses[0]["children"]) == 2

    reconciliation_report = build_reconciliation_report(reconciliation)
    assert "raw" not in reconciliation_report
    assert len(reconciliation_report["sections"]) == 4 + 10
    assert any(
        i["label"] == "Trips requiring review" and i["display"] == "125"
        for s in reconciliation_report["sections"]
        for i in s["items"]
    )
    flagged = build_reconciliation_report(
        reconciliation, trip_limit=5, flagged_only=True
    )
    assert len(flagged["sections"]) == 4 + 5
    assert any(
        i["label"] == "Trips requiring review" for s in flagged["sections"] for i in s["items"]
    )

    controls = build_financial_controls_report(
        {
            "reconciliation": reconciliation,
            "trial_balance": reconciliation["trial_balance"],
            "controls": {},
        }
    )
    assert "raw" not in controls
    assert len(controls["sections"]) < 12

    efficiency = build_fleet_efficiency_report(
        {
            "period_days": 30,
            "trip_count": 1000,
            "trips": [_trip_reconciliation(i) for i in range(1000)],
            "totals": {"distance_km": None},
            "unknowns": ["distance"],
            "mismatch_flags": [],
        }
    )
    assert "raw" not in efficiency
    assert "trips" not in efficiency

    with_raw = build_maintenance_exceptions_report(
        {
            "maintenance_attention": attention[:2],
            "reconciliation": reconciliation,
            "human_review_required": True,
        },
        include_raw=True,
    )
    assert len(with_raw["raw"]["maintenance_attention"]) == 2

from __future__ import annotations

import pytest

from app.domain import (
    aggregate_trip,
    calculate_trip_cost,
    check_ledger_balance,
    conditional_remaining_life,
    detect_stopovers,
    invoice_checks,
    reconcile_fuel,
    reconcile_stopover,
    require_minor_unit,
    reverse_journal_lines,
    service_due,
)


def test_stopover_occupancy_and_unknown_not_zero() -> None:
    stopover = {
        "boarding": 3,
        "alighting": 1,
        "occupancy_before": 4,
        "occupancy_after": 6,
        "paying": 2,
        "revenue_minor": None,
        "counts_recorded": True,
    }
    result = reconcile_stopover(stopover, capacity=30)
    assert result["occupancy_after_calculated"] == 6
    assert result["occupancy_after_reported"] == 6
    assert result["issues"] == []
    assert "revenue_minor" in result["unknowns"]
    assert result["unknowns"] != []
    assert result["human_review_required"] is True

    empty = reconcile_stopover({}, capacity=30)
    assert empty["occupancy_after_calculated"] is None
    assert empty["unknowns"]
    assert empty["occupancy_after_reported"] is None


def test_stopover_mismatch_capacity_source_disagreement_and_no_double_count() -> None:
    stopover = {
        "boarding": 4,
        "alighting": 1,
        "occupancy_before": 28,
        "occupancy_after": 29,  # actual calculation is 31
        "paying": 2,
        "free": 1,
        "rejected": 2,
        "revenue_minor": 100,
        "payment_type": "cash",
        "sensor_boarding": 3,
        "cctv_alighting": 2,
        "counts_recorded": True,
    }
    result = reconcile_stopover(stopover, capacity=30)
    assert "occupancy_mismatch" in result["issues"]
    assert "capacity_overflow" in result["issues"]
    assert "paying_free_rejected_split_mismatch" in result["issues"]
    assert "conductor_vs_sensor_boarding" in result["source_disagreement"]
    assert "conductor_vs_cctv_alighting" in result["source_disagreement"]
    assert len(result["source_disagreement"]) == len(set(result["source_disagreement"]))


def test_aggregate_trip_preserves_source_and_unknown() -> None:
    result = aggregate_trip(
        [
            {"stopover_id": "a", "boarding": 1, "alighting": 0, "revenue_minor": 100, "sensor_boarding": 2},
            {"stopover_id": "b", "boarding": None, "alighting": None},
        ]
    )
    assert result["totals"]["boarding_total"] == 1
    assert result["totals"]["alighting_total"] == 0
    assert result["totals"]["revenue_minor_total"] == 100
    assert result["source_disagreement"]
    assert result["no_double_counting"] is True
    assert result["unknown_not_zero"] is True
    assert result["unknowns"]  # unknown in another stopover remains explicitly listed
    assert result["totals"]["counts_recorded_stopovers"] == 1


def test_random_stopover_detector_finds_dwell_not_scheduled_and_rejects_bad_gps() -> None:
    base = "2026-12-08T12:00:00Z"
    events = [
        {"event_id": "0", "timestamp": base, "latitude": 1.0, "longitude": 1.0, "accuracy_meters": 10, "speed_meters_per_second": 0},
        {"event_id": "1", "timestamp": "2026-12-08T12:00:05Z", "latitude": 1.000001, "longitude": 1.000001, "accuracy_meters": 10, "speed_meters_per_second": 0},
        {"event_id": "2", "timestamp": "2026-12-08T12:00:12Z", "latitude": 1.000002, "longitude": 1.000002, "accuracy_meters": 10, "speed_meters_per_second": 0},
        {"event_id": "3", "timestamp": "2026-12-08T12:00:13Z", "latitude": 1.001, "longitude": 1.001, "accuracy_meters": 10, "speed_meters_per_second": 10},
        {"event_id": "4", "timestamp": "2026-12-08T12:00:20Z", "latitude": 1.002, "longitude": 1.002, "accuracy_meters": 10, "speed_meters_per_second": 10},
        {"event_id": "bad", "timestamp": "not-a-time", "latitude": 999, "longitude": 999},
    ]
    stops = detect_stopovers(events, trip_id="trip", vehicle_id="vehicle", min_duration_seconds=10, stop_radius_meters=50)
    assert len(stops) == 1
    stop = stops[0]
    assert stop["stopover_type"] == "unknown"  # no invented passenger + reason
    assert stop["trip_id"] == "trip"
    assert stop["duration_seconds"] >= 10
    assert stop["latitude"] == pytest.approx(1.000001, abs=1e-5)
    assert set(stop["unknowns"]) >= {"boarding", "alighting", "payment"}
    assert not any(key in stop for key in ["revenue", "revenue_minor", "payment_amount"])


def test_money_must_be_integer_minor_units() -> None:
    assert require_minor_unit(100, "amount") == 100
    for bad in [1.5, -1, "100", True, None]:
        with pytest.raises(ValueError):
            require_minor_unit(bad, "amount")


def test_trip_cost_estimated_actual_allocated_verified_profit_variance_and_unknown() -> None:
    data = {
        "distance_km": 10,
        "duration_hours": 1,
        "revenue_minor": 1000,
        "revenue_status": "conductor_reported",
        "paying_count": 5,
        "boarded_count": 6,
        "estimated_fuel_cost_minor": 200,
        "estimated_tire_wear_cost_minor": 50,
        "estimated_brake_wear_cost_minor": 50,
        "estimated_maintenance_accrual_minor": 100,
        "depreciation_allocation_minor": 100,
        "actual_fuel_cost_minor": 180,
        "actual_maintenance_cost_minor": 90,
    }
    result = calculate_trip_cost(data)
    assert result["estimated_marginal_cost_minor"] == 400
    assert result["estimated_fully_allocated_cost_minor"] == 500
    assert result["actual_direct_cost_minor"] == 270
    assert result["actual_allocated_cost_minor"] == 370
    assert result["estimated_profit_minor"] == 500
    assert result["actual_profit_minor"] == 630
    assert result["margin_percentage"] == 63.0
    assert result["revenue_status"] == "conductor_reported"
    assert result["cost_per_km_minor"] == 50
    assert result["cost_per_hour_minor"] == 500
    assert result["cost_per_paying_passenger_minor"] == 100
    assert result["conditional"] is True

    with pytest.raises(ValueError):
        calculate_trip_cost({"estimated_fuel_cost_minor": 1.5})


def test_fuel_reconciliation_conditional_and_unknown() -> None:
    result = reconcile_fuel(opening_level=10, purchased_added=5, closing_level=8, measured_consumed=7)
    assert result["inferred_consumed"] == 7
    assert result["variance"] == 0
    partial = reconcile_fuel(opening_level=10)
    assert partial["inferred_consumed"] is None
    assert partial["variance"] is None
    assert partial["unknowns"]


def test_service_due_calendar_km_overdue_safety_and_unknown() -> None:
    overdue = service_due({"component_id": "t", "component_type": "tire", "next_due_odometer": 900}, current_odometer=1000, current_date="2026-12-08")
    assert overdue["due_status"] in {"overdue", "overdue_safety_check"}
    assert overdue["km_remaining"] == -100

    due = service_due({"component_id": "b", "component_type": "brake_pad", "safety_critical": True, "next_due_at": "2026-12-01"}, current_date="2026-12-08")
    assert due["due_status"] == "overdue_safety_check"
    assert due["safety_critical"] is True

    unknown = service_due({"component_id": "x", "component_type": "engine"}, current_date="2026-12-08")
    assert unknown["due_status"] == "unknown"
    assert unknown["unknowns"]
    assert unknown["not_mechanical_certification"] is True


def test_conditional_remaining_life_never_claims_actual_tread_or_pad() -> None:
    result = conditional_remaining_life({"component_type": "tire", "installation_odometer": 100}, current_odometer=1100, expected_life_km=5000, verified_measurement=False)
    assert result["value_type"] == "conditional_estimate"
    assert result["current_tread_depth_measured"] is None
    assert result["current_pad_thickness_measured"] is None
    assert result["unknowns"]
    assert result["safety"].startswith("inspection_required")


def test_double_entry_balance_reversal_and_invoice_checks() -> None:
    lines = [
        {"account": "maintenance_expense", "debit_minor": 100},
        {"account": "accounts_payable", "credit_minor": 100},
    ]
    assert check_ledger_balance(lines)["balanced"] is True
    assert check_ledger_balance(lines + [{"account": "cash", "debit_minor": 1, "credit_minor": 0}])["balanced"] is False
    reversed_lines = reverse_journal_lines(lines)
    assert reversed_lines[0]["credit_minor"] == 100
    assert reversed_lines[1]["debit_minor"] == 100
    assert check_ledger_balance(reversed_lines)["balanced"] is True

    invoice = {"vendor": "Shop", "invoice_number": "I-1", "invoice_date": "2026-12-08", "amount_minor": 90, "tax_minor": 10, "discount_minor": 0, "total_minor": 100}
    assert invoice_checks(invoice)["issues"] == []
    duplicate = invoice_checks(invoice, existing_invoices=[{**invoice, "invoice_id": "other"}])
    assert "duplicate_invoice_vendor_number" in duplicate["issues"]
    wrong_total = invoice_checks({**invoice, "total_minor": 101})
    assert "invoice_total_mismatch" in wrong_total["issues"]

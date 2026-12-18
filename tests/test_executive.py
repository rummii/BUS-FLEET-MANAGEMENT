from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.executive import ExecutiveAssistant
from app.store import Store


def fresh_store(tmp_path: Path) -> Store:
    return Store(tmp_path / "test.db")


def test_routes_today_uses_live_data_and_cites_tools(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    vehicle = store.register_vehicle(bus_number="EXEC-1", capacity=30)
    store.start_trip(vehicle_id=vehicle["vehicle_id"], conductor_id="c")
    result = ExecutiveAssistant(store).ask("What is the status of routes today?")
    assert result["intent"] == "routes_today"
    assert "active trip" in result["answer"]
    assert result["evidence"]["tools"] == ["read_only.routes_today"]
    assert result["evidence"]["counts"]["active_trips"] == 1
    assert result["read_only"] is True
    assert result["not_decisions"] is True


def test_revenue_reports_not_recorded_instead_of_zero(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    result = ExecutiveAssistant(store).ask("How much revenue did we record?")
    assert result["intent"] == "revenue"
    joined = " ".join(result["lines"]).lower()
    assert "none recorded" in joined
    assert "not zero" in joined


def test_maintenance_question_reads_roster(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    vehicle = store.register_vehicle(bus_number="EXEC-2")
    store.register_component(
        vehicle_id=vehicle["vehicle_id"],
        component_type="brake_pad",
        inspection_required=True,
        safety_critical=True,
    )
    result = ExecutiveAssistant(store).ask("Any overdue maintenance?")
    assert result["intent"] == "maintenance"
    assert result["evidence"]["counts"]["components"] == 1


def test_finance_question_reads_trial_balance(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    result = ExecutiveAssistant(store).ask("Are the books balanced?")
    assert result["intent"] == "finance"
    assert any("Trial balance" in line for line in result["lines"])


def test_unknown_question_stays_honest(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    result = ExecutiveAssistant(store).ask("Who will win the election?")
    assert result["intent"] == "help"
    assert result["evidence"]["tools"] == []
    assert "question_topic_not_recognized" in result["unknowns"]
    assert result["confidence"] < 0.5


def test_empty_question_rejected(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    with pytest.raises(ValueError, match="question required"):
        ExecutiveAssistant(store).ask("   ")


def test_executive_ask_role_gating_and_answer() -> None:
    client = TestClient(main.app)
    forbidden = client.post(
        "/v1/executive/ask",
        json={"question": "status of routes"},
        headers={"X-Role": "viewer", "X-Actor": "viewer-test"},
    )
    assert forbidden.status_code == 403

    allowed = client.post(
        "/v1/executive/ask",
        json={"question": "What is the status of routes today?"},
        headers={"X-Role": "ceo", "X-Actor": "ceo-test"},
    )
    assert allowed.status_code == 200
    body = allowed.json()
    assert body["read_only"] is True
    assert body["intent"] == "routes_today"

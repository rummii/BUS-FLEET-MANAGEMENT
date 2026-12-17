from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.domain import service_due
from app.schemas import ComponentIn, ServiceIn


def test_component_rejects_location_text_in_date_fields() -> None:
    with pytest.raises(ValidationError) as error:
        ComponentIn(
            vehicle_id="vehicle-1",
            component_type="battery",
            installed_at="Main depot",
            next_due_at="Main depot",
        )
    messages = " ".join(item["msg"] for item in error.value.errors())
    assert "Installed on must be a date or ISO timestamp" in messages
    assert "Next due on must be a date or ISO timestamp" in messages

    with pytest.raises(ValidationError):
        ServiceIn(vehicle_id="vehicle-1", next_due_at="Main depot")


def test_component_accepts_date_only_and_iso_timestamps() -> None:
    component = ComponentIn(
        vehicle_id="vehicle-1",
        component_type="battery",
        installed_at="2026-12-17",
        next_due_at="2027-01-16T08:00:00Z",
    )
    assert component.installed_at == "2026-12-17"
    assert component.next_due_at == "2027-01-16T08:00:00Z"


def test_service_due_marks_unreadable_saved_date_as_unknown() -> None:
    result = service_due(
        {
            "component_id": "component-1",
            "component_type": "battery",
            "vehicle_id": "vehicle-1",
            "next_due_at": "Main depot",
        },
        current_date="2026-12-17T00:00:00Z",
    )
    assert "next_due_at_invalid" in result["unknowns"]
    assert result["days_remaining"] is None
    assert result["due_status"] == "unknown"

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main
from app.store import Store


def test_api_actor_cannot_spoof_reviewer_or_accounting_actor(tmp_path: Path) -> None:
    main.store = Store(tmp_path / "actor.db")
    client = TestClient(main.app, raise_server_exceptions=True)

    vehicle = client.post("/v1/vehicles", json={"bus_number": "ACTOR-1"}, headers={"X-Role": "fleet_manager", "X-Actor": "fleet"}).json()
    trip = client.post("/v1/trips", json={"vehicle_id": vehicle["vehicle_id"]}, headers={"X-Role": "conductor", "X-Actor": "conductor-test"}).json()
    report = client.post(f"/v1/trips/{trip['trip_id']}/ai-report", json={}, headers={"X-Role": "conductor", "X-Actor": "conductor-test"}).json()
    reviewed = client.post(
        f"/v1/ai/reports/{report['report_id']}/review",
        json={"action": "accept", "reviewer": "spoofed-auditor", "corrections": [], "note": "test"},
        headers={"X-Role": "auditor", "X-Actor": "real-auditor"},
    ).json()
    assert reviewed["reviewed_by"] == "real-auditor"
    assert reviewed["reviewed_by"] != "spoofed-auditor"

    journal = client.post(
        "/v1/accounting/journals",
        json={
            "source_type": "test",
            "source_id": "actor-test",
            "event_type": "test.posted",
            "created_by": "spoofed-finance",
            "lines": [{"account": "cash", "debit_minor": 1}, {"account": "passenger_revenue", "credit_minor": 1}],
        },
        headers={"X-Role": "finance", "X-Actor": "real-finance"},
    ).json()
    assert journal["created_by"] == "real-finance"

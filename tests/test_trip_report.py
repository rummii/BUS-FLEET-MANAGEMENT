from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main
from app.domain import gps_trace_summary
from app.reporting import (
    build_trip_report,
    format_datetime,
    format_duration,
    format_km,
    format_money,
    format_percent,
)
from app.store import Store

ROOT = Path(__file__).resolve().parents[1]
HEADERS = {"X-Role": "admin", "X-Actor": "report-test"}


def client_for(tmp_path: Path) -> TestClient:
    main.store = Store(tmp_path / "report.db")
    return TestClient(main.app, raise_server_exceptions=True)


def _section(report: dict, section_id: str) -> dict:
    return next(section for section in report["sections"] if section["id"] == section_id)


def _item(report: dict, section_id: str, label: str) -> dict:
    return next(item for item in _section(report, section_id)["items"] if item["label"] == label)


# ---------- formatters ----------


def test_formatters_are_human_readable() -> None:
    assert format_datetime(None) == "Not recorded"
    assert format_datetime("2026-12-12T08:11:28.562795+00:00") == "12 Dec 2026, 8:11 AM UTC"
    assert format_datetime("2026-12-12T16:05:00+00:00") == "12 Dec 2026, 4:05 PM UTC"
    assert format_duration(None) == "Not recorded"
    assert format_duration(0.27) == "0.3 s"
    assert format_duration(42) == "42 s"
    assert format_duration(190) == "3 min 10 s"
    assert format_duration(11400) == "3 h 10 min"
    assert format_km(None) == "Not recorded"
    assert format_km(12.34) == "12.3 km"
    assert format_money(None, "PHP") == "Not recorded"
    assert format_money(160000, "PHP") == "PHP 1,600.00"
    assert format_percent(None) == "Not recorded"
    assert format_percent(0.42) == "42%"


# ---------- GPS trace ----------


def test_gps_trace_needs_two_fixes_to_claim_distance() -> None:
    alone = gps_trace_summary(
        [{"latitude": 14.6, "longitude": 121.0, "timestamp": "2026-12-12T08:00:00Z"}]
    )
    assert alone["point_count"] == 1
    assert alone["distance_km"] is None
    assert alone["span_seconds"] is None


def test_gps_trace_distance_and_coverage() -> None:
    trace = gps_trace_summary(
        [
            {"latitude": 14.6000, "longitude": 121.0000, "timestamp": "2026-12-12T08:00:00Z", "accuracy_meters": 5},
            {"latitude": 14.6090, "longitude": 121.0000, "timestamp": "2026-12-12T08:10:00Z", "accuracy_meters": 5},
            {"latitude": 14.6180, "longitude": 121.0000, "timestamp": "2026-12-12T08:40:00Z", "accuracy_meters": 250},
        ]
    )
    assert trace["point_count"] == 3
    assert trace["distance_km"] is not None
    assert 1.9 < trace["distance_km"] < 2.1
    assert trace["span_seconds"] == 2400
    assert trace["largest_gap_seconds"] == 1800
    assert trace["low_accuracy_point_count"] == 1
    assert trace["skipped_point_count"] == 0


def test_gps_trace_skips_unusable_samples() -> None:
    summary = gps_trace_summary(
        [
            {"latitude": None, "longitude": 121.0},
            {"latitude": 14.6, "longitude": 121.0},
            {"latitude": 200.0, "longitude": 121.0},
        ]
    )
    assert summary["point_count"] == 1
    assert summary["skipped_point_count"] == 2


# ---------- report shape ----------


def test_report_reads_as_labelled_sentences_not_raw_fields(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    bus = client.post(
        "/v1/vehicles", json={"bus_number": "RPT-1", "capacity": 30}, headers=HEADERS
    ).json()
    trip = client.post(
        "/v1/trips",
        json={"vehicle_id": bus["vehicle_id"], "conductor_id": "conductor-1", "route_name": "PITEX-LEGAZPI"},
        headers=HEADERS,
    ).json()
    ended = client.post(
        f"/v1/trips/{trip['trip_id']}/end", json={"occupancy_end": 0}, headers=HEADERS
    )
    assert ended.status_code == 200, ended.text

    report = client.get(f"/v1/trips/{trip['trip_id']}/report").json()

    assert report["trip_id"] == trip["trip_id"]
    assert "PITEX-LEGAZPI" in report["headline"]
    for section in report["sections"]:
        assert section["title"]
        for item in section["items"]:
            assert item["label"]
            assert isinstance(item["display"], str) and item["display"]
            assert item["status"] in {"ok", "unknown", "warning", "critical"}

    distance = _item(report, "distance", "Distance")
    assert distance["display"] == "Not recorded"
    assert distance["status"] == "unknown"

    odometer = _item(report, "distance", "Odometer cross-check")
    assert odometer["display"] == "Not recorded"

    codes = {finding["code"] for finding in report["findings"]}
    assert "no_gps_trace" in codes
    assert "implausible_duration" in codes
    assert "missing_revenue" in codes

    # Raw machine records are still available, behind the technical-details toggle.
    assert report["raw"]["trip"]["trip_id"] == trip["trip_id"]
    assert report["raw"]["efficiency"]["distance_km"] is None


def test_report_uses_gps_distance_and_flags_sparse_coverage(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    bus = client.post(
        "/v1/vehicles", json={"bus_number": "RPT-2", "capacity": 30}, headers=HEADERS
    ).json()
    trip = client.post(
        "/v1/trips",
        json={"vehicle_id": bus["vehicle_id"], "conductor_id": "conductor-1", "route_name": "LEGAZPI-SORSOGON"},
        headers=HEADERS,
    ).json()

    for index, (lat, timestamp) in enumerate(
        [
            (14.6000, "2026-12-12T08:00:00Z"),
            (14.6090, "2026-12-12T08:10:00Z"),
            (14.6180, "2026-12-12T08:20:00Z"),
        ]
    ):
        response = client.post(
            "/v1/device/location",
            json={
                "event_id": f"evt-{index}",
                "vehicle_id": bus["vehicle_id"],
                "trip_id": trip["trip_id"],
                "latitude": lat,
                "longitude": 121.0,
                "timestamp": timestamp,
                "source": "android_phone",
            },
            headers=HEADERS,
        )
        assert response.status_code == 200, response.text

    ended = client.post(
        f"/v1/trips/{trip['trip_id']}/end", json={"occupancy_end": 0}, headers=HEADERS
    )
    assert ended.status_code == 200, ended.text

    efficiency = client.get(f"/v1/efficiency/trips/{trip['trip_id']}").json()
    assert efficiency["raw"]["distance_source"] == "gps"
    assert efficiency["raw"]["distance_km"] is not None

    report = client.get(f"/v1/trips/{trip['trip_id']}/report").json()
    distance = _item(report, "distance", "Distance")
    assert distance["status"] == "ok"
    assert distance["display"].endswith("km")
    assert _item(report, "distance", "Distance source")["display"] == "GPS trace"

    codes = {finding["code"] for finding in report["findings"]}
    assert "no_gps_trace" not in codes


def test_manual_odometer_is_cross_check_only() -> None:
    trip = {
        "trip_id": "trip-x",
        "vehicle_id": "vehicle-x",
        "conductor_id": "conductor-1",
        "route_name": "PITEX-LEGAZPI",
        "status": "completed",
        "started_at": "2026-12-12T08:00:00+00:00",
        "ended_at": "2026-12-12T11:00:00+00:00",
        "occupancy_start": 0,
        "occupancy_end": 0,
    }
    efficiency = {
        "vehicle_id": "vehicle-x",
        "capacity": 30,
        "distance_km": None,
        "distance_source": "unknown",
        "odometer_cross_check_km": 112.4,
        "gps_point_count": 0,
        "gps_coverage_ratio": None,
        "gps_largest_gap_seconds": None,
        "duration_seconds": 10800,
        "revenue_minor": None,
    }
    reconciliation = {
        "totals": {"stopover_count": 0, "boarding_total": None, "alighting_total": None,
                   "paying_total": None, "free_total": None},
        "unknowns": ["boarding", "revenue"],
        "mismatch_flags": [],
        "issues": [],
        "human_review_required": True,
    }

    report = build_trip_report(trip, efficiency, reconciliation, currency="PHP")

    odometer = _item(report, "distance", "Odometer cross-check")
    assert odometer["display"] == "112.4 km"
    assert odometer["status"] == "warning"
    assert "not used as the distance source" in odometer["hint"]
    assert _item(report, "distance", "Distance")["status"] == "unknown"

    messages = " ".join(finding["message"] for finding in report["findings"])
    assert "GPS remains the distance source of record" in messages
    assert "implausible_duration" not in {f["code"] for f in report["findings"]}


def test_admin_trip_detail_uses_the_report_endpoint() -> None:
    app_js = (ROOT / "apps" / "admin" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "apps" / "admin" / "index.html").read_text(encoding="utf-8")

    assert "/report'" in app_js
    assert "renderTripReport" in app_js
    assert "Technical details (raw records)" in app_js
    assert "Not recorded" in html

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main
from app.store import Store

HEADERS = {"X-Role": "fleet_manager", "X-Actor": "cctv-test"}


def client_for(tmp_path: Path) -> TestClient:
    main.store = Store(tmp_path / "cctv.db")
    return TestClient(main.app, raise_server_exceptions=True)


def _bus(client: TestClient) -> dict:
    return client.post("/v1/vehicles", json={"bus_number": "CCTV-1", "capacity": 40}, headers=HEADERS).json()


def _trip(client: TestClient, vehicle_id: str) -> dict:
    return client.post(
        "/v1/trips",
        json={"vehicle_id": vehicle_id, "conductor_id": "c", "route_name": "EDSA Cubao to Legazpi"},
        headers=HEADERS,
    ).json()


def test_nvr_register_list_get_and_status(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    bus = _bus(client)

    nvr = client.post(
        "/v1/nvr",
        json={
            "name": "Main NVR",
            "vehicle_id": bus["vehicle_id"],
            "make": "NVR-Make",
            "model": "NVR-Model",
            "serial_number": "SN-123",
            "ip_address": "10.0.0.10",
            "port": 80,
            "rtsp_port": 554,
            "onvif_port": 8080,
            "storage_path": "/nvr/storage",
            "retention_days": 30,
            "storage_total_gb": 2000.0,
            "storage_used_gb": 450.0,
            "status": "online",
            "firmware_version": "1.2.3",
        },
        headers=HEADERS,
    ).json()
    assert nvr["nvr_id"].startswith("nvr-")
    assert nvr["name"] == "Main NVR"
    assert nvr["status"] == "online"
    assert nvr["vehicle_id"] == bus["vehicle_id"]
    assert nvr["retention_days"] == 30

    listed = client.get("/v1/nvr?status=online", headers=HEADERS).json()
    assert any(n["nvr_id"] == nvr["nvr_id"] for n in listed)

    listed_v = client.get(f"/v1/nvr?vehicle_id={bus['vehicle_id']}", headers=HEADERS).json()
    assert any(n["nvr_id"] == nvr["nvr_id"] for n in listed_v)

    got = client.get(f"/v1/nvr/{nvr['nvr_id']}", headers=HEADERS).json()
    assert got["nvr_id"] == nvr["nvr_id"]

    updated = client.patch(
        f"/v1/nvr/{nvr['nvr_id']}/status", json={"status": "degraded"}, headers=HEADERS
    ).json()
    assert updated["status"] == "degraded"

    # Invalid status rejected at schema level.
    bad = client.patch(
        f"/v1/nvr/{nvr['nvr_id']}/status", json={"status": "exploding"}, headers=HEADERS
    )
    assert bad.status_code == 422


def test_camera_register_list_get_and_status(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    bus = _bus(client)
    nvr = client.post("/v1/nvr", json={"name": "NVR", "vehicle_id": bus["vehicle_id"]}, headers=HEADERS).json()

    camera = client.post(
        "/v1/nvr/cameras",
        json={
            "nvr_id": nvr["nvr_id"],
            "vehicle_id": bus["vehicle_id"],
            "name": "Doorway Camera",
            "position": "doorway",
            "direction": "in",
            "rtsp_url": "rtsp://10.0.0.10:554/stream1",
            "stream_type": "rtsp",
            "resolution": "1920x1080",
            "fps": 15.0,
            "analytics_enabled": True,
            "confidence_threshold": 0.8,
            "status": "active",
        },
        headers=HEADERS,
    ).json()
    assert camera["camera_id"].startswith("camera-")
    assert camera["nvr_id"] == nvr["nvr_id"]
    assert camera["position"] == "doorway"
    assert camera["direction"] == "in"
    assert camera["status"] == "active"
    assert camera["analytics_enabled"] in (1, True)

    listed = client.get(f"/v1/nvr/cameras?nvr_id={nvr['nvr_id']}", headers=HEADERS).json()
    assert any(c["camera_id"] == camera["camera_id"] for c in listed)

    listed_v = client.get(f"/v1/nvr/cameras?vehicle_id={bus['vehicle_id']}", headers=HEADERS).json()
    assert any(c["camera_id"] == camera["camera_id"] for c in listed_v)

    got = client.get(f"/v1/nvr/cameras/{camera['camera_id']}", headers=HEADERS).json()
    assert got["camera_id"] == camera["camera_id"]

    updated = client.patch(
        f"/v1/nvr/cameras/{camera['camera_id']}/status",
        json={"status": "offline"},
        headers=HEADERS,
    ).json()
    assert updated["status"] == "offline"

    # Invalid position rejected at schema level.
    bad = client.post(
        "/v1/nvr/cameras",
        json={"nvr_id": nvr["nvr_id"], "vehicle_id": bus["vehicle_id"], "name": "X", "position": "roof"},
        headers=HEADERS,
    )
    assert bad.status_code == 422


def test_camera_register_standalone_without_nvr(tmp_path: Path) -> None:
    # Camera-first: a PoE camera can register standalone without an NVR.
    client = client_for(tmp_path)
    bus = _bus(client)

    camera = client.post(
        "/v1/nvr/cameras",
        json={
            "vehicle_id": bus["vehicle_id"],
            "name": "Standalone Doorway Camera",
            "position": "doorway",
            "direction": "in",
            "analytics_enabled": True,
            "status": "active",
        },
        headers=HEADERS,
    ).json()
    assert camera["camera_id"].startswith("camera-")
    assert camera["nvr_id"] is None
    assert camera["vehicle_id"] == bus["vehicle_id"]
    assert camera["status"] == "active"

    listed = client.get(f"/v1/nvr/cameras?vehicle_id={bus['vehicle_id']}", headers=HEADERS).json()
    assert any(c["camera_id"] == camera["camera_id"] for c in listed)

    # A standalone camera can still record a CCTV headcount.
    trip = _trip(client, bus["vehicle_id"])
    recorded = client.post(
        f"/v1/trips/{trip['trip_id']}/cctv-headcount",
        json={
            "camera_id": camera["camera_id"],
            "vehicle_id": bus["vehicle_id"],
            "boarding_count": 2,
            "alighting_count": 0,
        },
        headers=HEADERS,
    ).json()
    assert recorded["source"] == "cctv"
    assert recorded["camera_id"] == camera["camera_id"]


def test_cctv_headcount_adapter_records_source_cctv(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    bus = _bus(client)
    trip = _trip(client, bus["vehicle_id"])
    nvr = client.post("/v1/nvr", json={"name": "NVR", "vehicle_id": bus["vehicle_id"]}, headers=HEADERS).json()
    camera = client.post(
        "/v1/nvr/cameras",
        json={
            "nvr_id": nvr["nvr_id"],
            "vehicle_id": bus["vehicle_id"],
            "name": "Doorway Camera",
            "position": "doorway",
            "direction": "in",
        },
        headers=HEADERS,
    ).json()

    recorded = client.post(
        f"/v1/trips/{trip['trip_id']}/cctv-headcount",
        json={
            "camera_id": camera["camera_id"],
            "vehicle_id": bus["vehicle_id"],
            "boarding_count": 3,
            "alighting_count": 1,
            "confidence": 0.9,
        },
        headers=HEADERS,
    ).json()
    assert recorded["apc_count_id"].startswith("apc-")
    assert recorded["source"] == "cctv"
    assert recorded["camera_id"] == camera["camera_id"]
    assert recorded["position"] == "doorway"
    assert recorded["direction"] == "in"
    assert recorded["boarding_count"] == 3
    assert recorded["alighting_count"] == 1
    assert recorded["confidence"] == 0.9
    assert recorded["conditional"] is True

    counts = client.get(f"/v1/trips/{trip['trip_id']}/apc-counts", headers=HEADERS).json()
    cctv_counts = [c for c in counts["apc_counts"] if c["source"] == "cctv"]
    assert len(cctv_counts) == 1
    assert cctv_counts[0]["camera_id"] == camera["camera_id"]


def test_cctv_headcount_validation(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    bus = _bus(client)
    trip = _trip(client, bus["vehicle_id"])
    nvr = client.post("/v1/nvr", json={"name": "NVR", "vehicle_id": bus["vehicle_id"]}, headers=HEADERS).json()
    camera = client.post(
        "/v1/nvr/cameras",
        json={"nvr_id": nvr["nvr_id"], "vehicle_id": bus["vehicle_id"], "name": "Cam", "position": "doorway"},
        headers=HEADERS,
    ).json()

    # Unknown camera -> 404.
    unknown = client.post(
        f"/v1/trips/{trip['trip_id']}/cctv-headcount",
        json={"camera_id": "camera-does-not-exist", "vehicle_id": bus["vehicle_id"], "boarding_count": 1},
        headers=HEADERS,
    )
    assert unknown.status_code == 404, unknown.text

    # Negative count -> 422.
    negative = client.post(
        f"/v1/trips/{trip['trip_id']}/cctv-headcount",
        json={"camera_id": camera["camera_id"], "vehicle_id": bus["vehicle_id"], "boarding_count": -1},
        headers=HEADERS,
    )
    assert negative.status_code == 422, negative.text

    # Inactive camera -> 400.
    inactive = client.post(
        "/v1/nvr/cameras",
        json={"nvr_id": nvr["nvr_id"], "vehicle_id": bus["vehicle_id"], "name": "Inactive", "position": "exit"},
        headers=HEADERS,
    ).json()
    client.patch(f"/v1/nvr/cameras/{inactive['camera_id']}/status", json={"status": "offline"}, headers=HEADERS)
    off = client.post(
        f"/v1/trips/{trip['trip_id']}/cctv-headcount",
        json={"camera_id": inactive["camera_id"], "vehicle_id": bus["vehicle_id"], "boarding_count": 1},
        headers=HEADERS,
    )
    assert off.status_code == 422, off.text


def test_cctv_headcount_requires_management_role(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    bus = _bus(client)
    trip = _trip(client, bus["vehicle_id"])
    nvr = client.post("/v1/nvr", json={"name": "NVR", "vehicle_id": bus["vehicle_id"]}, headers=HEADERS).json()
    camera = client.post(
        "/v1/nvr/cameras",
        json={"nvr_id": nvr["nvr_id"], "vehicle_id": bus["vehicle_id"], "name": "Cam", "position": "doorway"},
        headers=HEADERS,
    ).json()

    forbidden = client.post(
        f"/v1/trips/{trip['trip_id']}/cctv-headcount",
        json={"camera_id": camera["camera_id"], "vehicle_id": bus["vehicle_id"], "boarding_count": 1},
        headers={"X-Role": "customer", "X-Actor": "customer-test"},
    )
    assert forbidden.status_code == 403

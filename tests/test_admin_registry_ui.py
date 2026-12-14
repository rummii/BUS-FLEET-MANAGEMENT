from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main

ROOT = Path(__file__).resolve().parents[1]


def test_admin_registry_markup_and_controller_are_wired() -> None:
    html = (ROOT / "apps" / "admin" / "index.html").read_text(encoding="utf-8")
    app_js = (ROOT / "apps" / "admin" / "app.js").read_text(encoding="utf-8")

    assert 'id="section-registry"' in html
    assert 'data-section="section-registry"' in html

    for element_id in (
        "buses-list",
        "staff-list",
        "scheduled-list",
        "assignments-list",
        "bus-form",
        "staff-form",
        "scheduled-form",
        "assignment-form",
    ):
        assert f'id="{element_id}"' in html, element_id

    assert "registerSection('section-registry', initRegistry)" in app_js
    assert "function initRegistry()" in app_js
    for endpoint in ("/v1/vehicles", "/v1/staff", "/v1/scheduled/trips", "/v1/assignments"):
        assert endpoint in app_js, endpoint


def test_sandbox_app_assets_are_not_heuristically_cached() -> None:
    client = TestClient(main.app)
    for path in ("/admin/", "/admin/app.js", "/admin/styles.css"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.headers.get("cache-control", "").startswith("no-store"), path

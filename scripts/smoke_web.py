"""One-by-one sandbox smoke checks for requested pages + static assets + API health."""
from __future__ import annotations

import httpx

BASE = "http://127.0.0.1:8000"
CHECKS = [
    ("Customer", "/customer/", ["Find a bus by number", "tracking-form", "Pay sandbox + issue QR ticket", "Booking management", "booking-origin", "booking-date"], "Book Bus Tickets Online"),
    ("Conductor", "/conductor/", ["Stopover Type", "stopover-type-form", "pending-stopovers", "checkpoint-form", "cp-total-onboard", "Issue Walk-On Ticket", "ticket-issuance-form"], "Conductor · Onboard App"),
    ("Separate Maintenance Tablet", "/maintenance/", ["Fleet Efficiency &amp; Financial Control", "Separate maintenance-department tablet", "service-roster", "invoice"], "Maintenance · Fleet Efficiency &amp; Financial Control"),
    ("Operator / Admin", "/admin/", ["Accounting", "Fleet", "reconciliation", "audit"], "Admin · Bus Fleet Audit Dashboard"),
    ("OpenAPI docs", "/docs", ["swagger-ui", "openapi"], "Swagger UI"),
]

failed = False
with httpx.Client(timeout=10, follow_redirects=True) as client:
    for name, path, markers, title_fragment in CHECKS:
        print(f"\n=== {name}: {BASE + path} ===")
        try:
            response = client.get(BASE + path)
            print("status:", response.status_code, "content-type:", response.headers.get("content-type"), "bytes:", len(response.content))
            print("title/fragment:", title_fragment if title_fragment.lower() in response.text.lower() or title_fragment.replace("&amp;", "&").lower() in response.text.lower() else "NOT FOUND")
            app_js = ""
            if name != "OpenAPI docs":
                app_js_response = client.get(BASE + path + "app.js")
                app_js = app_js_response.text if app_js_response.status_code == 200 else ""
            combined_source = response.text + app_js
            missing = [marker for marker in markers if marker not in combined_source]
            print("missing markers:", missing or "none")
            ok = response.status_code == 200 and not missing
            if name == "OpenAPI docs":
                schema = client.get(BASE + "/openapi.json")
                print("openapi status:", schema.status_code, "paths:", len(schema.json().get("paths", {})) if schema.status_code == 200 else "n/a")
                ok = ok and schema.status_code == 200
            if response.status_code == 200 and name != "OpenAPI docs":
                # Static assets served alongside page.
                for asset in ["app.js", "styles.css"]:
                    asset_url = BASE + path + asset
                    asset_response = client.get(asset_url)
                    print(asset, asset_response.status_code, len(asset_response.content))
                    ok = ok and asset_response.status_code == 200
            print("RESULT:", "PASS" if ok else "FAIL")
            failed = failed or not ok
        except Exception as error:
            failed = True
            print("RESULT: FAIL", error)

if failed:
    raise SystemExit(1)

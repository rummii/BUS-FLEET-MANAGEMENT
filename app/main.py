from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .ai import LocalEvidenceBoundAI
from .domain import detect_stopovers, utc_now
from .executive import ExecutiveAssistant
from .telegram import TelegramBridge, TelegramPoller
from .reporting import (
    build_financial_controls_report,
    build_fleet_efficiency_report,
    build_maintenance_exceptions_report,
    build_maintenance_reminder_report,
    build_maintenance_schedule_report,
    build_reconciliation_report,
    build_trip_cost_report,
    build_trip_efficiency_report,
    build_trip_reconciliation_report,
    build_trial_balance_report,
    build_unified_trip_report,
)
from .schemas import *
from .store import (
    CONDUCTOR_ROLES,
    FINANCE_ROLES,
    MAINTENANCE_ROLES,
    Store,
    new_id,
)

APP_ROOT = Path(__file__).resolve().parents[1]
SANDBOX_ROOT = APP_ROOT

app = FastAPI(
    title="Bus Fleet Prototype Sandbox API",
    version="0.1.0",
    description="Provincial flag-stop + fleet + conductor + electronic head count + stopover + tracking + efficiency + maintenance + financial + conditional assistive AI. Sandbox only.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8000", "http://localhost:8000", "http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next: Any) -> Response:
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


@app.middleware("http")
async def sandbox_app_assets_no_store(request: Request, call_next: Any) -> Response:
    """Keep sandbox HTML/JS/CSS fresh so a cached app.js cannot run against newer HTML.

    Production builds should serve hashed, immutable frontend assets instead.
    """
    response = await call_next(request)
    if os.getenv("BUS_FLEET_ENV", "sandbox") == "sandbox" and request.url.path.startswith(
        ("/customer", "/conductor", "/maintenance", "/admin")
    ):
        response.headers["Cache-Control"] = "no-store, max-age=0"
    return response


store = Store(os.getenv("BUS_FLEET_DB", str(APP_ROOT / "sandbox.db")))
realtime_connections: set[WebSocket] = set()


async def realtime_broadcast(event: dict[str, Any]) -> None:
    """Prototype in-process fanout. Replace with Redis/Kafka + shared fanout for multi-instance."""
    stale: list[WebSocket] = []
    message = event
    for connection in list(realtime_connections):
        try:
            await connection.send_json(message)
        except Exception:
            stale.append(connection)
    for connection in stale:
        realtime_connections.discard(connection)


@app.websocket("/v1/realtime")
async def realtime(websocket: WebSocket) -> None:
    """Versioned realtime contract. Production requires OIDC + per-channel + object + tenant + vehicle + trip + field permissions."""
    await websocket.accept()
    realtime_connections.add(websocket)
    await websocket.send_json({"event_type": "connection.ready", "event_version": 1, "occurred_at": utc_now(), "source": "backend", "payload": {"mode": "sandbox", "auth": "not_production", "unknown_not_zero": True}})
    try:
        while True:
            # Clients may send ping + subscription requests; source events enter through authenticated API adapters.
            message = await websocket.receive_json()
            if message.get("type") == "ping":
                await websocket.send_json({"event_type": "pong", "occurred_at": utc_now(), "source": "backend", "payload": {}})
            elif message.get("type") == "subscribe":
                await websocket.send_json({"event_type": "subscription.acknowledged", "occurred_at": utc_now(), "source": "backend", "payload": {"requested": message.get("events", []), "server_filtering": "production_required"}})
    except WebSocketDisconnect:
        realtime_connections.discard(websocket)
    except Exception:
        realtime_connections.discard(websocket)
        raise


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> Any:
    accepts_html = "text/html" in request.headers.get("accept", "")
    if exc.status_code == 404 and request.url.path.startswith("/customer") and accepts_html:
        return FileResponse(APP_ROOT / "apps" / "customer" / "404.html", status_code=404)
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)


@app.exception_handler(KeyError)
async def key_error_handler(_request: Request, exc: KeyError) -> Any:
    raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc


@app.exception_handler(ValueError)
async def value_error_handler(_request: Request, exc: ValueError) -> Any:
    raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.exception_handler(RuntimeError)
async def runtime_error_handler(_request: Request, exc: RuntimeError) -> Any:
    raise HTTPException(status_code=409, detail=str(exc)) from exc


# ---------- identity + authorization (sandbox; production requires OIDC) ----------

def actor(request: Request) -> str:
    return request.headers.get("x-actor") or request.headers.get("x-user") or "sandbox-user"


def role(request: Request) -> str:
    return request.headers.get("x-role", "viewer").strip().lower()


def require_role(request: Request, allowed: set[str], *, admin_override: bool = True) -> str:
    current = role(request)
    permitted = set(allowed)
    if admin_override:
        permitted.add("admin")
    if current not in permitted:
        raise HTTPException(status_code=403, detail="insufficient_role")
    return actor(request)


# ---------- God's Eye View transit API adapter ----------
# The GEV transit layer expects two endpoints:
#   GET /api/transit/feeds        → { feeds: [{id, name, operator}, ...] }
#   GET /api/transit/vehicles/{feedId} → { vehicles: [{id, lat, lon, bearing, ...}, ...] }
# We adapt the existing store GPS data so the globe can display live bus positions
# without any extra data pipeline — the proxy just reads from the same SQLite store.

def _feed_slug(route_name: str) -> str:
    slug = "".join(ch if ch.isalnum() else "-" for ch in route_name.lower())
    return "-".join(part for part in slug.split("-") if part)[:64] or "route"


# GEV feed ids must match /^[a-z0-9][a-z0-9-]{1,63}$/ (transitFeeds.js); route
# names with spaces are carried as the feed/vehicle `name` and `routeId` label.
GEV_FLEET_FEED_ID = "bus-fleet-ph"


@app.get("/api/transit/feeds", include_in_schema=False)
def transit_feeds() -> dict[str, Any]:
    """GEV-shape catalog: one feed per route plus the fleet-wide feed.

    Shape follows GEV's `publicTransitCatalog`/`transitFeedFromCatalog`
    contract (id, name, operator, region, center, loadRadiusKm, license...),
    so a GEV build can ingest this catalog directly.
    """
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT DISTINCT route_name FROM scheduled_trips WHERE route_name IS NOT NULL"
        ).fetchall()
    feeds: list[dict[str, Any]] = [
        {
            "id": _feed_slug(row[0]),
            "name": row[0],
            "operator": "Provincial Transport",
            "region": "Bicol / NCR, Philippines",
            "center": {"lat": 13.62, "lon": 123.19},
            "loadRadiusKm": 450,
            "license": "Sandbox synthetic data",
            "licenseUrl": "https://app.godseyeview.ai/",
            "attribution": "Provincial Transport (sandbox)",
            "defaultMode": "bus",
            "sourceUrl": "http://127.0.0.1:8000/api/transit/vehicles/fleet",
        }
        for row in rows
    ]
    feeds.insert(0, {
        "id": GEV_FLEET_FEED_ID,
        "name": "Provincial Bus Fleet (sandbox)",
        "operator": "Provincial Transport",
        "region": "Bicol / NCR, Philippines",
        "center": {"lat": 13.62, "lon": 123.19},
        "loadRadiusKm": 450,
        "license": "Sandbox synthetic data",
        "licenseUrl": "https://app.godseyeview.ai/",
        "attribution": "Provincial Transport (sandbox)",
        "defaultMode": "bus",
        "sourceUrl": "http://127.0.0.1:8000/api/transit/vehicles/fleet",
    })
    return {"feeds": feeds}


@app.get("/api/transit/vehicles/{feed_id}", include_in_schema=False)
def transit_vehicles(feed_id: str) -> dict[str, Any]:
    """GEV snapshot shape for one feed (route slug, route name, or 'fleet').

    Vehicles without a recorded fix are NOT drawn (GEV needs numeric
    lat/lon); they are counted in `unknowns` instead of being given an
    invented point. Recorded fixes are map-matched to the route corridor
    (see app.routemap) and labelled; the raw fix is kept alongside.
    """
    import time as _time

    from .routemap import match_fix

    with store.connect() as conn:
        known = conn.execute(
            "SELECT DISTINCT route_name FROM scheduled_trips WHERE route_name IS NOT NULL"
        ).fetchall()
        route_by_slug = {_feed_slug(r[0]): r[0] for r in known}
        route_name: str | None = None
        if feed_id not in (GEV_FLEET_FEED_ID, "fleet"):
            route_name = route_by_slug.get(feed_id) or (feed_id if feed_id in route_by_slug.values() else None)
            if route_name is None and feed_id not in route_by_slug:
                # Accept a raw route name too (URL-decoded by FastAPI).
                route_name = feed_id if any(r[0] == feed_id for r in known) else None
                if route_name is None:
                    raise HTTPException(status_code=404, detail="unknown transit feed")
        if route_name is None:
            rows = conn.execute(
                """
                SELECT t.trip_id, t.vehicle_id, t.route_name,
                       v.bus_number, v.plate_number,
                       l.latitude, l.longitude,
                       l.speed_meters_per_second, l.heading_degrees,
                       l.timestamp AS location_at, l.accuracy_meters
                FROM trips t
                LEFT JOIN vehicles v ON v.vehicle_id = t.vehicle_id
                LEFT JOIN vehicle_current_location l ON l.vehicle_id = t.vehicle_id
                WHERE t.status='active'
                ORDER BY t.started_at DESC
                """
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT t.trip_id, t.vehicle_id, t.route_name,
                       v.bus_number, v.plate_number,
                       l.latitude, l.longitude,
                       l.speed_meters_per_second, l.heading_degrees,
                       l.timestamp AS location_at, l.accuracy_meters
                FROM trips t
                LEFT JOIN vehicles v ON v.vehicle_id = t.vehicle_id
                LEFT JOIN vehicle_current_location l ON l.vehicle_id = t.vehicle_id
                WHERE t.route_name = ? AND t.status='active'
                ORDER BY t.started_at DESC
                """,
                (route_name,),
            ).fetchall()

    vehicles: list[dict[str, Any]] = []
    unknowns: list[str] = []
    seen_vehicles: set[str] = set()
    for row in rows:
        vehicle_id = row["vehicle_id"] or row["trip_id"]
        if vehicle_id in seen_vehicles:
            continue  # one marker per vehicle, even if an old trip row lingers
        seen_vehicles.add(vehicle_id)
        lat, lon = row["latitude"], row["longitude"]
        label = row["bus_number"] or row["plate_number"] or vehicle_id
        if lat is None or lon is None:
            unknowns.append(f"location_not_recorded: {label}")
            continue
        matched = match_fix(float(lat), float(lon), row["route_name"])
        ts_epoch: int | None = None
        if row["location_at"]:
            try:
                from .domain import parse_timestamp

                ts_epoch = int(parse_timestamp(str(row["location_at"])).timestamp())
            except Exception:
                ts_epoch = None
        vehicles.append({
            "id": vehicle_id,
            "label": label,
            "lat": matched["latitude"],
            "lon": matched["longitude"],
            "bearing": row["heading_degrees"],
            "routeId": row["route_name"],
            "tripId": row["trip_id"],
            "routeType": 3,  # GTFS basic type 3 = bus
            "speedMps": row["speed_meters_per_second"],
            "timestamp": ts_epoch,
            "timestampSource": "vehicle",
            "positionSource": "gps",
            "mapMatched": matched["map_matched"],
            "snapDistanceM": matched["snap_distance_m"],
            "recordedLat": matched["recorded_latitude"],
            "recordedLon": matched["recorded_longitude"],
            "accuracyM": row["accuracy_meters"],
        })

    now_ms = int(_time.time() * 1000)
    return {
        "feedId": feed_id,
        "name": route_name or "Provincial Bus Fleet (sandbox)",
        "fetchedAt": now_ms,
        "feedTimestamp": max((v["timestamp"] for v in vehicles if v["timestamp"]), default=None),
        "version": "sandbox-1",
        "entityCount": len(vehicles) + len(unknowns),
        "truncated": False,
        "count": len(vehicles),
        "vehicles": vehicles,
        "unknowns": unknowns,
        "unknownCount": len(unknowns),
    }


# ---------- root + health + contracts ----------

@app.get("/", response_class=HTMLResponse)
def root() -> str:
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Bus Fleet Prototype Sandbox — Demo</title>
<style>
  :root { color-scheme: light; }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: system-ui, -apple-system, 'Segoe UI', sans-serif; background: #f5f7fb; color: #172033; }
  main { max-width: 960px; margin: 0 auto; padding: 48px 20px 64px; }
  .eyebrow { margin: 0 0 8px; font-size: 13px; font-weight: 600; letter-spacing: .08em; text-transform: uppercase; color: #175cd3; }
  h1 { margin: 0 0 10px; font-size: clamp(28px, 4vw, 40px); line-height: 1.15; }
  .lead { margin: 0 0 28px; max-width: 640px; color: #475467; font-size: 17px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 16px; }
  a.card { display: block; padding: 20px; border: 1px solid #d7deea; border-radius: 14px; background: #fff; color: inherit; text-decoration: none; box-shadow: 0 1px 2px rgba(16,24,40,.04); transition: border-color .15s, box-shadow .15s; }
  a.card:hover, a.card:focus-visible { border-color: #175cd3; box-shadow: 0 6px 18px rgba(23,92,211,.14); }
  .card h2 { margin: 0 0 6px; font-size: 18px; }
  .card p { margin: 0; color: #475467; font-size: 14px; line-height: 1.5; }
  .note { margin-top: 28px; padding: 14px 16px; border: 1px solid #f3dfae; border-radius: 12px; background: #fffaf0; color: #7a5200; font-size: 14px; }
  .fine { margin-top: 16px; color: #667085; font-size: 13px; }
</style></head>
<body><main>
  <p class="eyebrow">Demo environment · synthetic data</p>
  <h1>Bus Fleet Prototype Sandbox</h1>
  <p class="lead">Everything is clickable for a client walkthrough: search routes, book a seat, pay in sandbox, get a QR ticket, and watch buses move live on every seeded route.</p>
  <div class="grid">
    <a class="card" href="/customer/"><h2>Customer app</h2><p>Search routes, choose a seat, sandbox pay, QR ticket, print ticket, manage bookings, and track a live bus by number.</p></a>
    <a class="card" href="/admin/"><h2>Operator dashboard</h2><p>Live fleet map, active trips, departure board, revenue, registry, and reports. Sandbox login: any username and password works.</p></a>
    <a class="card" href="/conductor/"><h2>Conductor app</h2><p>Scan tickets, record stopovers, count passengers, and remit cash. Separate mobile-shaped sandbox tool.</p></a>
    <a class="card" href="/maintenance/"><h2>Maintenance tablet</h2><p>Vehicle maintenance, work orders, and parts checklist in a tablet-shaped sandbox view.</p></a>
    <a class="card" href="/docs"><h2>API docs</h2><p>OpenAPI reference for every sandbox endpoint behind the demo screens.</p></a>
  </div>
  <p class="note">Demo buses: PROV-101 to PROV-106. All trips, payments, positions, and names are synthetic. Live positions are clearly-labelled simulated GPS points for display — no real vehicles, no real payments, no production connection.</p>
  <p class="fine">Conditional + evidence + review + verification required in production. See <a href="/health">/health</a> for service status.</p>
</main></body></html>
    """


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=204)


@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "mode": "sandbox", "time": utc_now(), "production": False, "version": app.version}


@app.get("/v1/routes")
def list_routes() -> dict[str, Any]:
    """Synthetic demo route catalogue with corridor polylines (for the web map/tracking)."""
    from .routemap import DEMO_ROUTES, corridor_for, corridor_length_m

    routes = []
    for route in DEMO_ROUTES:
        corridor = corridor_for(route["route_name"]) or []
        routes.append(
            {
                **route,
                "distance_km": round(corridor_length_m(corridor) / 1000.0, 1) if corridor else None,
                "points": [[lat, lon] for lat, lon in corridor],
            }
        )
    return {"routes": routes, "value_type": "synthetic demo routes", "production": False}


@app.get("/v1/system/info")
def system_info() -> dict[str, Any]:
    return {
        "name": "Bus Fleet Prototype Sandbox",
        "version": app.version,
        "mode": "sandbox",
        "operating_modes": ["ProvincialFlagStopMode", "ScheduledReservationMode_conditional"],
        "conductor_payment_baseline": True,
        "random_stops": True,
        "designated_stops_required": False,
        "advance_reservation_required": False,
        "ai_provider": "local-evidence-drafter-v1",
        "ai_assistive_only": True,
        "source_of_truth": "backend + immutable event log + verified source + correction + reconciliation",
        "unknown_not_zero": True,
        "estimated_not_actual": True,
        "human_review_required": True,
        "production_deployment": False,
    }


# ---------- vehicles + tracking ----------

@app.post("/v1/vehicles")
def register_vehicle(payload: VehicleIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.register_vehicle(**payload.model_dump(), actor=user)


@app.get("/v1/vehicles")
def list_vehicles() -> list[dict[str, Any]]:
    return store.list_vehicles()


@app.get("/v1/vehicles/{vehicle_id}")
def get_vehicle(vehicle_id: str) -> dict[str, Any]:
    return store.get_vehicle(vehicle_id)


@app.post("/v1/vehicles/{vehicle_id}/status")
def set_vehicle_status(vehicle_id: str, payload: VehicleStatusIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.set_vehicle_status(vehicle_id, payload.status, actor=user)


# ---------- registry: staff + assignments ----------

@app.post("/v1/staff")
def register_staff(payload: StaffIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.register_staff(**payload.model_dump(), actor=user)


@app.get("/v1/staff")
def list_staff(role: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    return store.list_staff(role=role, status=status)


@app.get("/v1/staff/{staff_id}")
def get_staff(staff_id: str) -> dict[str, Any]:
    return store.get_staff(staff_id)


@app.post("/v1/staff/{staff_id}/status")
def set_staff_status(staff_id: str, payload: StaffStatusIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.set_staff_status(staff_id, payload.status, actor=user)


@app.post("/v1/assignments")
def create_assignment(payload: AssignmentIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.create_assignment(**payload.model_dump(), actor=user)


@app.get("/v1/assignments")
def list_assignments(trip_id: str | None = None, vehicle_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    return store.list_assignments(trip_id=trip_id, vehicle_id=vehicle_id, status=status)


@app.get("/v1/assignments/{assignment_id}")
def get_assignment(assignment_id: str) -> dict[str, Any]:
    return store.get_assignment(assignment_id)


@app.post("/v1/assignments/{assignment_id}/release")
def release_assignment(assignment_id: str, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.release_assignment(assignment_id, actor=user)


# ---------- registry: staff certifications ----------

@app.post("/v1/staff/{staff_id}/certifications")
def add_staff_certification(staff_id: str, payload: StaffCertIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.add_staff_certification(staff_id=staff_id, actor=user, **payload.model_dump())


@app.get("/v1/staff/{staff_id}/certifications")
def list_staff_certifications(
    staff_id: str, cert_type: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    return store.list_staff_certifications(staff_id=staff_id, cert_type=cert_type, status=status)


@app.get("/v1/staff/{staff_id}/certifications/{cert_id}")
def get_staff_certification(staff_id: str, cert_id: str) -> dict[str, Any]:
    return store.get_staff_certification(cert_id)


@app.patch("/v1/staff/{staff_id}/certifications/{cert_id}/status")
def set_staff_certification_status(
    staff_id: str, cert_id: str, payload: StaffCertStatusIn, request: Request
) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.set_staff_certification_status(cert_id, payload.status, actor=user)


# ---------- registry: trip crew ----------

@app.post("/v1/trips/{trip_id}/crew")
def assign_crew(trip_id: str, payload: CrewAssignIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.assign_crew(trip_id=trip_id, actor=user, **payload.model_dump())


@app.get("/v1/trips/{trip_id}/crew")
def list_trip_crew(
    trip_id: str,
    staff_id: str | None = None,
    position: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    return store.list_trip_crew(trip_id=trip_id, staff_id=staff_id, position=position, status=status)


@app.get("/v1/trips/{trip_id}/crew/{crew_id}")
def get_trip_crew(trip_id: str, crew_id: str) -> dict[str, Any]:
    return store.get_trip_crew(crew_id)


@app.patch("/v1/trips/{trip_id}/crew/{crew_id}")
def update_trip_crew(trip_id: str, crew_id: str, payload: CrewUpdateIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.update_trip_crew(crew_id, actor=user, **payload.model_dump(exclude_unset=True))


@app.post("/v1/trips/{trip_id}/crew/{crew_id}/check-in")
def crew_check_in(trip_id: str, crew_id: str, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.crew_check_in(crew_id, actor=user)


@app.post("/v1/trips/{trip_id}/crew/{crew_id}/check-out")
def crew_check_out(trip_id: str, crew_id: str, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.crew_check_out(crew_id, actor=user)


@app.patch("/v1/trips/{trip_id}/crew/{crew_id}/release")
def release_crew(trip_id: str, crew_id: str, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.release_crew(crew_id, actor=user)


# ---------- registry: crew availability ----------

@app.post("/v1/crew/availability")
def create_crew_availability(payload: CrewAvailabilityIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.create_crew_availability(actor=user, **payload.model_dump())


@app.get("/v1/crew/availability")
def list_crew_availability(
    staff_id: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    return store.list_crew_availability(staff_id=staff_id, status=status)


@app.post("/v1/devices")
def register_device(payload: BusDeviceIn, request: Request) -> dict[str, Any]:
    """Provision the fixed onboard computer or the conductor PDA for a bus."""
    require_role(request, {"fleet_manager", "operator", "admin"})
    try:
        return store.register_bus_device(**payload.model_dump())
    except KeyError:
        raise HTTPException(status_code=404, detail="vehicle not found")
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@app.get("/v1/devices")
def list_devices(request: Request, vehicle_id: str | None = None, role: str | None = None) -> list[dict[str, Any]]:
    require_role(request, {"conductor", "driver", "fleet_manager", "device", "operator", "admin", "viewer"})
    return store.list_bus_devices(vehicle_id=vehicle_id, role=role)


@app.post("/v1/devices/{device_id}/heartbeat")
def device_heartbeat(device_id: str, payload: DeviceHeartbeatIn, request: Request) -> dict[str, Any]:
    require_role(request, {"conductor", "driver", "fleet_manager", "device", "operator", "admin"})
    updated = store.touch_bus_device(device_id, **payload.model_dump())
    if updated is None:
        raise HTTPException(status_code=404, detail="device not found or revoked")
    return updated


@app.post("/v1/devices/{device_id}/revoke")
def revoke_device(device_id: str, request: Request) -> dict[str, Any]:
    require_role(request, {"fleet_manager", "operator", "admin"})
    updated = store.revoke_bus_device(device_id)
    if updated is None:
        raise HTTPException(status_code=404, detail="device not found")
    return updated


@app.post("/v1/device/location")
async def device_location(payload: LocationIn, request: Request) -> dict[str, Any]:
    require_role(request, {"conductor", "driver", "fleet_manager", "device", "operator", "admin"})
    if payload.device_id:
        device = store.get_bus_device(payload.device_id)
        if device is not None:
            if device["status"] != "active":
                raise HTTPException(status_code=403, detail="device_revoked")
            if device["vehicle_id"] != payload.vehicle_id:
                raise HTTPException(status_code=403, detail="device_vehicle_mismatch")
            if device["role"] == "conductor_pda":
                # ADR-0018 exception: a conductor PDA may report its OWN
                # position (clearly labelled, proximity-checked against the
                # bus) — it just never becomes the bus's position.
                try:
                    result = store.record_conductor_location(**payload.model_dump())
                except ValueError as error:
                    raise HTTPException(status_code=422, detail=str(error))
                # Deliberately NOT broadcast on /v1/realtime: conductor PDA
                # positions are admin-only (admin map polls the admin-only
                # lookup endpoints above). Customer apps never receive them.
                return result
    data = payload.model_dump()
    inserted, event_id = store.record_location(**data)
    if inserted:
        await realtime_broadcast(
            {
                "event_id": event_id,
                "event_type": "vehicle.location",
                "event_version": 1,
                "occurred_at": data.get("timestamp") or utc_now(),
                "received_at": data.get("received_at") or utc_now(),
                "source": data.get("source") or "android_phone",
                "vehicle_id": payload.vehicle_id,
                "trip_id": payload.trip_id,
                "payload": {
                    "latitude": payload.latitude,
                    "longitude": payload.longitude,
                    "accuracy_meters": payload.accuracy_meters,
                    "speed_meters_per_second": payload.speed_meters_per_second,
                    "heading_degrees": payload.heading_degrees,
                    "odometer": payload.odometer,
                    "sequence": payload.sequence,
                },
            }
        )
    return {
        "inserted": inserted,
        "event_id": event_id,
        "duplicate": not inserted,
        "device_id": payload.device_id,
        "device_role": "onboard_computer" if payload.device_id else None,
        "position_kind": "vehicle",
    }


@app.get("/v1/devices/{device_id}/location")
def device_latest_location(device_id: str, request: Request) -> dict[str, Any]:
    """Admin lost-device lookup: a PDA's own latest fix (or None), never invented.

    Conductor PDA positions are strictly admin-only: never exposed to the
    customer app/website, never broadcast on the realtime channel.
    """
    require_role(request, {"conductor", "driver", "fleet_manager", "device", "operator", "admin", "viewer"})
    device = store.get_bus_device(device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="device not found")
    if device["role"] == "conductor_pda":
        require_role(request, {"admin"})
    if device["role"] == "conductor_pda":
        latest = store.latest_conductor_location(device_id)
        return {
            "device_id": device_id,
            "device_role": "conductor_pda",
            "vehicle_id": device["vehicle_id"],
            "position_kind": "conductor",
            "latest_location": latest,
            "unknowns": [] if latest else ["conductor_location_not_recorded"],
        }
    # Onboard computer: its position IS the vehicle's recorded position.
    with store.connect() as conn:
        row = conn.execute(
            "SELECT latitude, longitude, timestamp, accuracy_meters, speed_meters_per_second, heading_degrees "
            "FROM vehicle_current_location WHERE vehicle_id=?",
            (device["vehicle_id"],),
        ).fetchone()
    latest = dict(row) if row else None
    return {
        "device_id": device_id,
        "device_role": "onboard_computer",
        "vehicle_id": device["vehicle_id"],
        "position_kind": "vehicle",
        "latest_location": latest,
        "unknowns": [] if latest else ["vehicle_location_not_recorded"],
    }


@app.get("/v1/conductor-devices/locations")
def conductor_device_locations(request: Request, vehicle_id: str | None = None) -> list[dict[str, Any]]:
    """Latest fix per active conductor PDA — admin-only misplaced/lost-device view."""
    require_role(request, {"admin"})
    return store.latest_conductor_locations(vehicle_id=vehicle_id)


@app.post("/v1/device/events")
def device_events(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    """Open-ended versioned peripheral event intake; unknown types retained raw."""
    require_role(request, {"conductor", "driver", "mechanic", "fleet_manager", "device", "operator", "admin"})
    event_type = str(payload.get("event_type") or payload.get("type") or "device.event")
    inserted, event_id = store.append_event(
        event_type,
        payload=payload.get("payload") if isinstance(payload.get("payload"), dict) else payload,
        raw=payload,
        event_id=payload.get("event_id"),
        occurred_at=payload.get("occurred_at") or payload.get("timestamp"),
        received_at=payload.get("received_at"),
        source=str(payload.get("source") or "peripheral"),
        vehicle_id=payload.get("vehicle_id"),
        trip_id=payload.get("trip_id"),
        stopover_id=payload.get("stopover_id"),
        correlation_id=payload.get("correlation_id"),
        causation_id=payload.get("causation_id"),
        actor_type="device",
        actor_id=str(payload.get("device_id") or payload.get("sensor_id") or "peripheral"),
        event_version=int(payload.get("event_version", 1)),
    )
    return {"inserted": inserted, "event_id": event_id, "duplicate": not inserted}


@app.get("/v1/buses/{bus_number}/location")
def bus_location_by_number(bus_number: str, stale_after_seconds: int = 60) -> dict[str, Any]:
    return store.vehicle_location_by_number(bus_number, stale_after_seconds=stale_after_seconds)


@app.get("/v1/buses/{bus_number}/trip")
def bus_trip_by_number(bus_number: str) -> dict[str, Any]:
    vehicle = store.find_vehicle_by_number(bus_number)
    if not vehicle:
        return {"query": bus_number, "tracking_status": "not_found", "trip": None}
    trips = store.list_trips(vehicle_id=vehicle["vehicle_id"], status="active")
    return {"query": bus_number, "vehicle_id": vehicle["vehicle_id"], "bus_number": vehicle["bus_number"], "trip": trips[0] if trips else None, "tracking_status": "on_trip" if trips else "no_active_trip"}


@app.get("/v1/buses/{bus_number}/stream")
def bus_stream_by_number(bus_number: str) -> dict[str, Any]:
    """Realtime-ready contract. WebSocket `/v1/realtime` contract documented in docs."""
    return {"query": bus_number, "stream_type": "websocket", "websocket_path": "/v1/realtime", "current": store.vehicle_location_by_number(bus_number), "note": "Sandbox provides in-process live fanout + current snapshot; production requires per-channel + object + vehicle + trip + tenant permissions + shared multi-instance fanout."}


@app.get("/v1/vehicles/{vehicle_id}/location")
def vehicle_location(vehicle_id: str, stale_after_seconds: int = 60) -> dict[str, Any]:
    return store.vehicle_location(vehicle_id, stale_after_seconds=stale_after_seconds)


@app.get("/v1/vehicles/{vehicle_id}/history")
def vehicle_history(vehicle_id: str, limit: int = 100) -> list[dict[str, Any]]:
    return store.location_history(vehicle_id, limit=limit)


@app.get("/v1/trips/{trip_id}/location-history")
def trip_location_history(trip_id: str, limit: int = 1000) -> list[dict[str, Any]]:
    return store.trip_location_history(trip_id, limit=limit)


# ---------- provincial trip + random stopover + conductor + headcount + revenue ----------

@app.post("/v1/trips")
def start_trip(payload: TripStartIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES)
    return store.start_trip(**payload.model_dump(), actor=user)


@app.get("/v1/trips")
def list_trips(vehicle_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    return store.list_trips(vehicle_id=vehicle_id, status=status)


@app.get("/v1/trips/{trip_id}")
def get_trip(trip_id: str) -> dict[str, Any]:
    return store.get_trip(trip_id)


@app.post("/v1/trips/{trip_id}/end")
def end_trip(trip_id: str, payload: TripEndIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES)
    return store.end_trip(trip_id, **payload.model_dump(), actor=user)


@app.post("/v1/trips/{trip_id}/stopovers")
async def add_stopover(trip_id: str, payload: StopoverIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES)
    result = store.add_stopover(trip_id, **payload.model_dump(), actor=user)
    await realtime_broadcast({"event_id": new_id("realtime-stopover"), "event_type": "stopover.updated", "event_version": 1, "occurred_at": result["start_time"], "received_at": utc_now(), "source": result.get("source", "conductor"), "vehicle_id": result["vehicle_id"], "trip_id": trip_id, "stopover_id": result["stopover_id"], "payload": result})
    if any(result.get(field) is not None for field in ["boarding", "alighting", "occupancy_before", "occupancy_after", "paying", "free", "revenue_minor"]):
        await realtime_broadcast({"event_id": new_id("realtime-headcount"), "event_type": "headcount.updated", "event_version": 1, "occurred_at": result["start_time"], "received_at": utc_now(), "source": result.get("source", "conductor"), "vehicle_id": result["vehicle_id"], "trip_id": trip_id, "stopover_id": result["stopover_id"], "payload": result})
    return result


@app.get("/v1/trips/{trip_id}/stopovers")
def list_stopovers(trip_id: str) -> list[dict[str, Any]]:
    return store.list_stopovers(trip_id)


@app.post("/v1/trips/{trip_id}/stopovers/detect")
def detect_trip_stopovers(trip_id: str, request: Request, payload: StopoverDetectIn | None = None) -> dict[str, Any]:
    """Detect candidates from raw GPS; does not infer passengers + payment + reason."""
    trip = store.get_trip(trip_id)
    payload = payload or StopoverDetectIn()
    location_events = store.trip_location_history(trip_id, limit=5000)
    source_events = [
        {**event, "timestamp": event["timestamp"], "latitude": event["latitude"], "longitude": event["longitude"], "accuracy_meters": event.get("accuracy_meters"), "speed_meters_per_second": event.get("speed_meters_per_second"), "event_id": event["event_id"]}
        for event in location_events
    ]
    candidates = detect_stopovers(
        source_events,
        trip_id=trip_id,
        vehicle_id=trip["vehicle_id"],
        min_duration_seconds=payload.min_duration_seconds,
        stop_radius_meters=payload.stop_radius_meters,
        stop_speed_meters_per_second=payload.stop_speed_meters_per_second,
        source=payload.source,
    )
    created = []
    for candidate in candidates:
        created.append(
            store.add_stopover(
                trip_id,
                start_time=candidate["start_time"],
                end_time=candidate["end_time"],
                duration_seconds=candidate["duration_seconds"],
                latitude=candidate["latitude"],
                longitude=candidate["longitude"],
                accuracy_meters=candidate.get("accuracy_meters"),
                stopover_type="unknown",
                evidence_ids=candidate.get("evidence_ids", []),
                source="gps_ai" if payload.source == "gps" else payload.source,
                conductor_confirmed=False,
                stopover_id=candidate["stopover_id"],
            )
        )
    return {"trip_id": trip_id, "candidate_count": len(candidates), "created_count": len(created), "created": created, "conditional": True, "unknowns": ["passenger_activity", "reason", "revenue", "conductor_confirmation"], "note": "GPS halt candidates only; conductor/sensor/CCTV/payment + human review required."}


@app.get("/v1/stopovers/{stopover_id}")
def get_stopover(stopover_id: str) -> dict[str, Any]:
    return store.get_stopover(stopover_id)


@app.post("/v1/stopovers/{stopover_id}/correct")
def correct_stopover(stopover_id: str, payload: CorrectionIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES | {"auditor"})
    return store.correct_stopover(stopover_id, **payload.model_dump(), actor=user)


@app.get("/v1/trips/{trip_id}/reconciliation")
def trip_reconciliation(trip_id: str, currency: str = "PHP") -> dict[str, Any]:
    return build_trip_reconciliation_report(store.trip_reconciliation(trip_id), currency=currency)


@app.get("/v1/trips/{trip_id}/report")
def trip_report(trip_id: str, currency: str = "PHP") -> dict[str, Any]:
    """Human-readable trip report; `raw` keeps the machine records for audit.

    Sandbox read endpoint, matching the other trip read routes. Production requires OIDC,
    operator-scoped access, and a signed immutable report snapshot.
    """
    return store.trip_report(trip_id, currency=currency)


@app.post("/v1/trips/{trip_id}/remittance")
def trip_remittance(trip_id: str, payload: ConductorRemittanceIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES | {"finance"})
    return store.remittance(trip_id=trip_id, **payload.model_dump(exclude={"trip_id"}), actor=user)


@app.post("/v1/conductor/remittances")
def conductor_remittance(payload: ConductorRemittanceIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES | {"finance"})
    return store.remittance(**payload.model_dump(), actor=user)


@app.post("/v1/conductor/walk-on")
def conductor_walk_on(trip_id: str, payload: ConductorWalkOnIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES)
    return store.record_walk_on(trip_id=trip_id, paying=payload.paying, revenue_minor=payload.revenue_minor, actor=user)


@app.post("/v1/trips/{trip_id}/conductor/walk-on-payment")
def conductor_walk_on_payment(trip_id: str, payload: WalkOnPaymentIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES)
    return store.record_walk_on_payment(
        trip_id=trip_id,
        conductor_id=user,
        paying=payload.paying,
        revenue_minor=payload.revenue_minor,
        currency=payload.currency,
        payment_type=payload.payment_type,
        fare_source=payload.fare_source,
        suggested_fare_minor=payload.suggested_fare_minor,
        agreed_fare_minor=payload.agreed_fare_minor,
        free=payload.free,
        rejected=payload.rejected,
        receipt_reference=payload.receipt_reference,
        latitude=payload.latitude,
        longitude=payload.longitude,
        accuracy_meters=payload.accuracy_meters,
        evidence_ids=payload.evidence_ids,
        actor=user,
    )


@app.post("/v1/trips/{trip_id}/occupancy-checkpoint")
def occupancy_checkpoint(trip_id: str, payload: OccupancyCheckpointIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES)
    return store.add_occupancy_checkpoint(
        trip_id=trip_id,
        total_onboard=payload.total_onboard,
        checkpoint_name=payload.checkpoint_name,
        latitude=payload.latitude,
        longitude=payload.longitude,
        accuracy_meters=payload.accuracy_meters,
        evidence_ids=payload.evidence_ids,
        actor=user,
    )


@app.get("/v1/trips/{trip_id}/occupancy-checkpoints")
def list_occupancy_checkpoints(trip_id: str) -> dict[str, Any]:
    checkpoints = store.list_occupancy_checkpoints(trip_id)
    return {"trip_id": trip_id, "checkpoints": checkpoints, "count": len(checkpoints)}


@app.post("/v1/trips/{trip_id}/schedule-checkpoints")
def schedule_checkpoints(trip_id: str, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES | {"fleet_manager", "admin"})
    return store.schedule_checkpoints_for_trip(trip_id=trip_id)


@app.get("/v1/trips/{trip_id}/pending-checkpoints")
def pending_checkpoints(trip_id: str) -> dict[str, Any]:
    schedules = store.get_pending_checkpoints(trip_id)
    return {"trip_id": trip_id, "pending_checkpoints": schedules, "count": len(schedules)}


@app.post("/v1/checkpoints/{schedule_id}/total-onboard")
def input_checkpoint_total_onboard(
    schedule_id: str,
    payload: CheckpointInputIn,
    request: Request,
) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES)
    return store.input_checkpoint_total_onboard(
        schedule_id=schedule_id,
        total_onboard=payload.total_onboard,
        conductor_id=user,
    )


@app.post("/v1/trips/{trip_id}/issue-onboarding-ticket")
def issue_onboarding_ticket(
    trip_id: str,
    payload: IssueOnboardingTicketIn,
    request: Request,
) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES)
    return store.issue_onboarding_ticket(
        trip_id=trip_id,
        conductor_id=user,
        ticket_id=payload.ticket_id,
        boarding_location_name=payload.boarding_location_name,
        latitude=payload.latitude,
        longitude=payload.longitude,
        accuracy_meters=payload.accuracy_meters,
        expires_in_minutes=payload.expires_in_minutes,
    )


@app.get("/v1/trips/{trip_id}/onboarding-tickets")
def list_onboarding_tickets(trip_id: str) -> dict[str, Any]:
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM onboarding_tickets WHERE trip_id=? ORDER BY boarding_timestamp",
            (trip_id,),
        ).fetchall()
    tickets = []
    for row in rows:
        tickets.append({
            "ticket_id": row["ticket_id"],
            "trip_id": row["trip_id"],
            "version": row["version"],
            "boarding_location_name": row["boarding_location_name"],
            "boarding_timestamp": row["boarding_timestamp"],
            "expires_at": row["expires_at"],
            "status": row["status"],
            "scanned_at": row["scanned_at"],
            "unknowns": [],
        })
    return {"trip_id": trip_id, "onboarding_tickets": tickets, "count": len(tickets)}


@app.post("/v1/stopovers/{stopover_id}/stopover-type")
def input_stopover_type(
    stopover_id: str,
    payload: StopoverTypeIn,
    request: Request,
) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES)
    return store.input_stopover_type(
        stopover_id=stopover_id,
        stopover_type=payload.stopover_type,
        note=payload.note,
        conductor_id=user,
    )


@app.post("/v1/trips/{trip_id}/auto-stopover")
def auto_detect_stopover(trip_id: str, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES | {"fleet_manager", "admin"})
    # Get current GPS location for the vehicle
    trip = store.get_trip(trip_id)
    with store.connect() as conn:
        gps = conn.execute(
            "SELECT * FROM vehicle_current_location WHERE vehicle_id=? ORDER BY updated_at DESC LIMIT 1",
            (trip["vehicle_id"],),
        ).fetchone()
    return store.auto_detect_stopover_from_gps(
        trip_id=trip_id,
        vehicle_id=trip["vehicle_id"],
        start_time=utc_now(),
        latitude=gps["latitude"] if gps else None,
        longitude=gps["longitude"] if gps else None,
        accuracy_meters=gps["accuracy_meters"] if gps else None,
        source="gps_auto",
    )


@app.get("/v1/trips/{trip_id}/pending-stopovers")
def pending_stopovers(trip_id: str) -> dict[str, Any]:
    stopovers = store.list_pending_stopover_types(trip_id)
    # Return only the fields the conductor needs to confirm type
    simplified = [
        {
            "stopover_id": s["stopover_id"],
            "start_time": s["start_time"],
            "duration_seconds": s["duration_seconds"],
            "latitude": s["latitude"],
            "longitude": s["longitude"],
            "location_name": s["location_name"],
            "stopover_type": s["stopover_type"],
            "detection_status": s["detection_status"],
        }
        for s in stopovers
    ]
    return {"trip_id": trip_id, "pending_stopovers": simplified, "count": len(simplified)}


@app.post("/v1/trips/{trip_id}/printable-receipt-qr")
def generate_printable_receipt_qr(trip_id: str, payload: PrintableReceiptQrIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES)
    return store.generate_printable_receipt_qr(
        trip_id=trip_id,
        conductor_id=user,
        ticket_id=payload.ticket_id,
        revenue_minor=payload.revenue_minor,
        currency=payload.currency,
        payment_type=payload.payment_type,
        receipt_reference=payload.receipt_reference,
        expires_in_minutes=payload.expires_in_minutes,
        actor=user,
    )


@app.get("/v1/trips/{trip_id}/printable-receipt-qr/{receipt_qr_id}")
def get_printable_receipt_qr(trip_id: str, receipt_qr_id: str) -> dict[str, Any]:
    with store.connect() as conn:
        row = conn.execute(
            "SELECT * FROM printable_receipt_qrs WHERE receipt_qr_id=? AND trip_id=?",
            (receipt_qr_id, trip_id),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="receipt QR not found")
    return {
        "receipt_qr_id": row["receipt_qr_id"],
        "receipt_id": row["receipt_id"],
        "trip_id": row["trip_id"],
        "version": row["version"],
        "random": row["random"],
        "signature": row["signature"],
        "issued_at": row["issued_at"],
        "expires_at": row["expires_at"],
        "status": row["status"],
        "currency": row["currency"],
        "revenue_minor": row["revenue_minor"],
        "payment_type": row["payment_type"],
    }


@app.post("/v1/trips/{trip_id}/verify-receipt-qr")
def verify_receipt_qr(trip_id: str, payload: VerifyReceiptQrIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES | {"auditor", "finance", "admin"})
    if payload.receipt_qr_id:
        result = store.verify_printable_receipt_qr(receipt_qr_id=payload.receipt_qr_id, signature=payload.signature)
    elif payload.receipt_id:
        result = store.verify_printable_receipt_qr(receipt_id=payload.receipt_id, signature=payload.signature)
    else:
        raise HTTPException(status_code=422, detail="receipt_qr_id or receipt_id required")
    # QR scan does not independently verify payment or revenue; record the scan event only
    store.append_event(
        "receipt.qr_scanned",
        payload={"receipt_qr_id": payload.receipt_qr_id, "receipt_id": payload.receipt_id, "result": result.get("result"), "accepted": result.get("accepted")},
        source="conductor",
        trip_id=trip_id,
        actor_type="user",
        actor_id=user,
    )
    return result


@app.get("/v1/trips/{trip_id}/full-report")
def full_trip_report(trip_id: str) -> dict[str, Any]:
    return build_unified_trip_report(store.unified_trip_report(trip_id))


# ---------- Fixed vehicle device: geofence (admin) ----------

@app.post("/v1/vehicles/{vehicle_id}/geofence")
def set_vehicle_geofence(vehicle_id: str, payload: VehicleGeofenceIn, request: Request) -> dict[str, Any]:
    user = require_role(request, FINANCE_ROLES | {"fleet_manager"})
    return store.set_vehicle_geofence(
        vehicle_id=vehicle_id,
        depot_latitude=payload.depot_latitude,
        depot_longitude=payload.depot_longitude,
        depot_radius_meters=payload.depot_radius_meters,
        geofence_name=payload.geofence_name,
        active=payload.active,
        admin_id=user,
    )


@app.get("/v1/vehicles/{vehicle_id}/geofence")
def get_vehicle_geofence_endpoint(vehicle_id: str) -> dict[str, Any] | None:
    return store.get_vehicle_geofence(vehicle_id)


# ---------- Fixed vehicle device: telemetry (GPS + ignition) ----------

@app.post("/v1/vehicles/{vehicle_id}/telemetry")
def record_vehicle_telemetry(vehicle_id: str, payload: VehicleTelemetryIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES | {"fleet_manager", "admin"})
    return store.record_vehicle_telemetry(
        vehicle_id=vehicle_id,
        latitude=payload.latitude,
        longitude=payload.longitude,
        accuracy_meters=payload.accuracy_meters,
        speed_meters_per_second=payload.speed_meters_per_second,
        heading_degrees=payload.heading_degrees,
        odometer=payload.odometer,
        engine_on=payload.engine_on,
        timestamp=payload.timestamp,
        event_id=payload.event_id,
        trip_id=payload.trip_id,
        source=payload.source,
        device_id=payload.device_id,
        raw=payload.raw,
    )


# ---------- Auto trip detection from geofence ----------

@app.post("/v1/trips/auto-detect")
def auto_detect_trip(
    vehicle_id: str,
    detection_type: str,
    trigger_reason: str,
    geofence_id: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    timestamp: str | None = None,
    request: Request = None,
) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES | {"fleet_manager", "admin"})
    return store.auto_detect_trip(
        vehicle_id=vehicle_id,
        detection_type=detection_type,
        trigger_reason=trigger_reason,
        geofence_id=geofence_id,
        latitude=latitude,
        longitude=longitude,
        timestamp=timestamp,
    )


@app.post("/v1/trips/auto-detect/{detection_id}/confirm")
def confirm_auto_trip(
    detection_id: str,
    trip_id: str,
    confirmed_by: str,
    request: Request,
) -> dict[str, Any]:
    user = require_role(request, FINANCE_ROLES | {"fleet_manager"})
    return store.confirm_auto_trip(
        detection_id=detection_id,
        trip_id=trip_id,
        confirmed_by=user,
    )


# ---------- APC / CCTV third-party sensor counts ----------

@app.post("/v1/trips/{trip_id}/apc-count")
def record_apc_count(trip_id: str, payload: ApcCountIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES | {"fleet_manager", "admin"})
    return store.record_apc_count(
        trip_id=trip_id,
        vehicle_id=payload.vehicle_id,
        stopover_id=payload.stopover_id,
        stop_sequence=payload.stop_sequence,
        stop_latitude=payload.stop_latitude,
        stop_longitude=payload.stop_longitude,
        boarding_count=payload.boarding_count,
        alighting_count=payload.alighting_count,
        timestamp=payload.timestamp,
        source=payload.source,
        sensor_id=payload.sensor_id,
        camera_id=payload.camera_id,
        confidence=payload.confidence,
        evidence_ids=payload.evidence_ids,
    )


@app.get("/v1/trips/{trip_id}/apc-counts")
def list_apc_counts_endpoint(trip_id: str) -> dict[str, Any]:
    counts = store.list_apc_counts(trip_id)
    return {"trip_id": trip_id, "apc_counts": counts, "count": len(counts)}


# ---------- NVR + camera registry + CCTV headcount adapter ----------

@app.post("/v1/nvr")
def register_nvr(payload: NvrIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.register_nvr(**payload.model_dump(), actor=user)


@app.get("/v1/nvr")
def list_nvrs(status: str | None = None, vehicle_id: str | None = None) -> list[dict[str, Any]]:
    return store.list_nvrs(status=status, vehicle_id=vehicle_id)


@app.post("/v1/nvr/cameras")
def register_camera(payload: CameraIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.register_camera(**payload.model_dump(), actor=user)


@app.get("/v1/nvr/cameras")
def list_cameras(
    nvr_id: str | None = None,
    vehicle_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    return store.list_cameras(nvr_id=nvr_id, vehicle_id=vehicle_id, status=status)


@app.get("/v1/nvr/cameras/{camera_id}")
def get_camera(camera_id: str) -> dict[str, Any]:
    return store.get_camera(camera_id)


@app.patch("/v1/nvr/cameras/{camera_id}/status")
def set_camera_status(camera_id: str, payload: CameraStatusIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.set_camera_status(camera_id, payload.status, actor=user)


@app.get("/v1/nvr/{nvr_id}")
def get_nvr(nvr_id: str) -> dict[str, Any]:
    return store.get_nvr(nvr_id)


@app.patch("/v1/nvr/{nvr_id}/status")
def set_nvr_status(nvr_id: str, payload: NvrStatusIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator"})
    return store.set_nvr_status(nvr_id, payload.status, actor=user)


@app.post("/v1/trips/{trip_id}/cctv-headcount")
def record_cctv_headcount(
    trip_id: str, payload: CctvHeadcountIn, request: Request
) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator", "conductor"})
    return store.record_cctv_headcount(trip_id=trip_id, actor=user, **payload.model_dump())


# ---------- Cash handover: conductor -> admin ----------

@app.post("/v1/trips/{trip_id}/cash-handover")
def record_cash_handover(trip_id: str, payload: CashHandoverIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES)
    return store.record_cash_handover(
        trip_id=trip_id,
        conductor_id=user,
        amount_minor=payload.amount_minor,
        currency=payload.currency,
        collected_by_conductor_minor=payload.collected_by_conductor_minor,
        agreed_by_admin_minor=payload.agreed_by_admin_minor,
        admin_id=payload.admin_id,
        handover_timestamp=payload.handover_timestamp,
        receipt_reference=payload.receipt_reference,
        evidence_ids=payload.evidence_ids,
        shortage_minor=payload.shortage_minor,
        overage_minor=payload.overage_minor,
        notes=payload.notes,
    )


@app.get("/v1/trips/{trip_id}/cash-handovers")
def list_cash_handovers_endpoint(trip_id: str) -> dict[str, Any]:
    handovers = store.list_cash_handovers(trip_id=trip_id)
    return {"trip_id": trip_id, "cash_handovers": handovers, "count": len(handovers)}


@app.get("/v1/conductor/cash-handovers")
def list_conductor_cash_handovers_endpoint(conductor_id: str | None = None) -> dict[str, Any]:
    handovers = store.list_cash_handovers(conductor_id=conductor_id)
    return {"cash_handovers": handovers, "count": len(handovers)}


# ---------- Admin: close trip (admin/auditor only) ----------

@app.post("/v1/admin/trips/{trip_id}/close")
def admin_close_trip(trip_id: str, payload: TripCloseIn, request: Request) -> dict[str, Any]:
    user = require_role(request, FINANCE_ROLES | {"fleet_manager"})
    return store.close_trip(
        trip_id=trip_id,
        admin_id=user,
        closing_reason=payload.closing_reason,
        final_revenue_minor=payload.final_revenue_minor,
        final_occupancy_end=payload.final_occupancy_end,
        evidence_ids=payload.evidence_ids,
        approval_notes=payload.approval_notes,
    )


# ---------- Admin: daily submission to accounting ----------

@app.post("/v1/admin/daily-submission")
def admin_daily_submission(payload: DailySubmissionIn, request: Request) -> dict[str, Any]:
    user = require_role(request, FINANCE_ROLES | {"fleet_manager"})
    return store.submit_daily(
        admin_id=user,
        submission_date=payload.submission_date,
        total_cash_minor=payload.total_cash_minor,
        total_trips=payload.total_trips,
        total_variance_minor=payload.total_variance_minor,
        evidence_ids=payload.evidence_ids,
        accounting_period=payload.accounting_period,
        notes=payload.notes,
    )


# ---------- Offline event sync ----------

@app.post("/v1/offline/queue")
def queue_offline_event(payload: OfflineEventIn, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES | {"fleet_manager", "admin"})
    return store.queue_offline_event(
        event_type=payload.event_type,
        payload=payload.payload,
        occurred_at=payload.occurred_at,
        source=payload.source,
        vehicle_id=payload.vehicle_id,
        trip_id=payload.trip_id,
        device_id=payload.device_id,
    )


@app.get("/v1/offline/unsynced")
def get_unsynced_offline_events(limit: int = 100) -> dict[str, Any]:
    events = store.get_unsynced_offline_events(limit=limit)
    return {"unsynced_events": events, "count": len(events)}


@app.post("/v1/offline/{queue_id}/synced")
def mark_offline_event_synced(queue_id: str) -> dict[str, Any]:
    synced = store.mark_offline_event_synced(queue_id)
    return {"queue_id": queue_id, "synced": synced}


@app.post("/v1/conductor/collections/post")
def post_conductor_collection(trip_id: str, conductor_id: str, amount_minor: int, request: Request) -> dict[str, Any]:
    user = require_role(request, CONDUCTOR_ROLES | {"finance"})
    return store.post_conductor_revenue(trip_id=trip_id, conductor_id=conductor_id, amount_minor=amount_minor, source_id=new_id("collection"), created_by=user)


@app.post("/v1/conductor/remittances/post")
def post_conductor_remittance(conductor_id: str, amount_minor: int, request: Request, trip_id: str | None = None) -> dict[str, Any]:
    user = require_role(request, FINANCE_ROLES | {"conductor", "fleet_manager"})
    return store.post_conductor_remittance(conductor_id=conductor_id, amount_minor=amount_minor, source_id=new_id("remittance"), created_by=user, trip_id=trip_id)


@app.get("/v1/informal-stops")
def informal_stops(radius_meters: float = 50.0) -> list[dict[str, Any]]:
    return store.informal_stops(radius_meters=radius_meters)


@app.get("/v1/electronic-headcount/trips/{trip_id}")
def electronic_headcount(trip_id: str) -> dict[str, Any]:
    return store.trip_reconciliation(trip_id)


# ---------- fleet efficiency + conditional trip cost + fuel + odometer ----------

@app.get("/v1/efficiency/trips/{trip_id}")
def trip_efficiency(trip_id: str, currency: str = "PHP") -> dict[str, Any]:
    return build_trip_efficiency_report(store.trip_efficiency(trip_id), currency=currency)


@app.get("/v1/efficiency/vehicles/{vehicle_id}")
def vehicle_efficiency(vehicle_id: str, currency: str = "PHP") -> list[dict[str, Any]]:
    trips = store.list_trips(vehicle_id=vehicle_id, status="completed")
    return [build_trip_efficiency_report(store.trip_efficiency(t["trip_id"]), currency=currency) for t in trips]


@app.get("/v1/efficiency/routes/{route_name}")
def route_efficiency(route_name: str, currency: str = "PHP") -> list[dict[str, Any]]:
    trips = [t for t in store.list_trips(status="completed") if (t.get("route_name") or "").casefold() == route_name.casefold()]
    return [build_trip_efficiency_report(store.trip_efficiency(t["trip_id"]), currency=currency) for t in trips]


@app.get("/v1/efficiency/reports")
def fleet_efficiency(period_days: int = 30, currency: str = "PHP", include_raw: bool = False) -> dict[str, Any]:
    return build_fleet_efficiency_report(
        store.fleet_efficiency(period_days=period_days),
        currency=currency,
        include_raw=include_raw,
    )


@app.post("/v1/efficiency/reconciliation/run")
def efficiency_reconciliation(
    request: Request,
    currency: str = "PHP",
    trip_limit: int = 10,
    trip_offset: int = 0,
    flagged_only: bool = False,
    include_raw: bool = False,
) -> dict[str, Any]:
    require_role(request, FINANCE_ROLES | {"fleet_manager", "auditor"})
    return build_reconciliation_report(
        store.reconciliation(),
        currency=currency,
        trip_limit=trip_limit,
        trip_offset=trip_offset,
        flagged_only=flagged_only,
        include_raw=include_raw,
    )


@app.post("/v1/efficiency/reports/draft")
def efficiency_report_draft(request: Request, period_days: int = 30) -> dict[str, Any]:
    return LocalEvidenceBoundAI(store).fleet_efficiency_report(period_days=period_days)


@app.get("/v1/trips/{trip_id}/cost")
def trip_cost(trip_id: str, currency: str = "PHP") -> dict[str, Any]:
    return build_trip_cost_report(store.trip_cost(trip_id), currency=currency)


@app.post("/v1/trips/{trip_id}/cost")
def trip_cost_with_overrides(trip_id: str, payload: TripCostIn, request: Request, currency: str = "PHP") -> dict[str, Any]:
    require_role(request, FINANCE_ROLES | {"fleet_manager", "conductor"})
    return build_trip_cost_report(store.trip_cost(trip_id, payload.data), currency=currency)


@app.post("/v1/trips/{trip_id}/cost/recalculate")
def trip_cost_recalculate(trip_id: str, request: Request, payload: TripCostIn | None = None, currency: str = "PHP") -> dict[str, Any]:
    require_role(request, FINANCE_ROLES | {"fleet_manager"})
    result = store.trip_cost(trip_id, (payload.data if payload else {}))
    store.audit("trip.cost_recalculated", actor=actor(request), payload={"trip_id": trip_id}, trip_id=trip_id)
    return build_trip_cost_report(result, currency=currency)


@app.post("/v1/fuel")
def record_fuel(payload: FuelIn, request: Request) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES | CONDUCTOR_ROLES)
    verified_by = actor(request) if payload.verified else None
    if payload.verified:
        require_role(request, FINANCE_ROLES | {"mechanic", "fleet_manager"})
    return store.record_fuel(**payload.model_dump(exclude={"verified"}), verified=payload.verified, verified_by=verified_by, actor=user)


@app.post("/v1/odometer")
def record_odometer(payload: OdometerIn, request: Request) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES | CONDUCTOR_ROLES)
    reading_id = new_id("odometer")
    timestamp = payload.timestamp or utc_now()
    with store._lock, store.connect() as conn:
        conn.execute(
            "INSERT INTO odometer_readings(reading_id,vehicle_id,trip_id,timestamp,odometer,engine_hours,source,verified,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (reading_id, payload.vehicle_id, payload.trip_id, timestamp, payload.odometer, payload.engine_hours, payload.source, int(payload.verified), utc_now()),
        )
    store.audit("vehicle.odometer_reading", actor=user, payload={"reading_id": reading_id, **payload.model_dump(exclude={"vehicle_id"})}, vehicle_id=payload.vehicle_id, trip_id=payload.trip_id)
    return {"reading_id": reading_id, **payload.model_dump()}


# ---------- separate maintenance + predictive + component + service + invoice + work-order + financial ----------

@app.get("/v1/maintenance/service-roster")
def service_roster(vehicle_id: str | None = None, current_date: str | None = None) -> list[dict[str, Any]]:
    return store.service_roster(vehicle_id=vehicle_id, current_date=current_date)


@app.get("/v1/maintenance/vehicles/{vehicle_id}")
def maintenance_vehicle(vehicle_id: str) -> dict[str, Any]:
    return {"vehicle": store.get_vehicle(vehicle_id), "service_roster": store.service_roster(vehicle_id=vehicle_id), "work_orders": store.list_work_orders(vehicle_id=vehicle_id), "efficiency": store.trip_efficiency(store.list_trips(vehicle_id=vehicle_id)[0]["trip_id"]) if store.list_trips(vehicle_id=vehicle_id) else None}


@app.get("/v1/maintenance/vehicles/{vehicle_id}/components")
def vehicle_components(vehicle_id: str) -> list[dict[str, Any]]:
    return store.list_components(vehicle_id=vehicle_id)


@app.post("/v1/maintenance/components")
def register_component(payload: ComponentIn, request: Request) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES)
    return store.register_component(**payload.model_dump(), actor=user)


@app.get("/v1/maintenance/components/{component_id}")
def get_component(component_id: str) -> dict[str, Any]:
    return store.get_component(component_id)


@app.get("/v1/maintenance/components/{component_id}/history")
def component_history(component_id: str) -> list[dict[str, Any]]:
    return store.component_history(component_id)


@app.get("/v1/maintenance/components/{component_id}/tire")
def tire_component(component_id: str) -> dict[str, Any]:
    component = store.get_component(component_id)
    if component["component_type"] != "tire":
        raise HTTPException(status_code=422, detail="not_a_tire_component")
    return {"component": component, "service_due": store.service_roster(vehicle_id=component["vehicle_id"]), "conditional_remaining_life": _conditional_life(component)}


@app.get("/v1/maintenance/components/{component_id}/brake")
def brake_component(component_id: str) -> dict[str, Any]:
    component = store.get_component(component_id)
    if not component["component_type"].startswith("brake"):
        raise HTTPException(status_code=422, detail="not_a_brake_component")
    return {"component": component, "service_due": store.service_roster(vehicle_id=component["vehicle_id"]), "conditional_remaining_life": _conditional_life(component)}


@app.get("/v1/maintenance/components/{component_id}/conditional-life")
def conditional_life(component_id: str) -> dict[str, Any]:
    return _conditional_life(store.get_component(component_id))


def _conditional_life(component: dict[str, Any]) -> dict[str, Any]:
    current_odometer = component.get("current_odometer") or component.get("last_service_odometer")
    km_since_installation = None
    if current_odometer is not None and component.get("installation_odometer") is not None:
        km_since_installation = max(0.0, float(current_odometer) - float(component["installation_odometer"]))
    remaining = None
    if km_since_installation is not None and component.get("expected_life_km"):
        remaining = max(0.0, float(component["expected_life_km"]) - km_since_installation)
    return {"value_type": "conditional_estimate", "remaining_life_km_conditional": remaining, "actual_measured_condition": None, "confidence": 0.5 if remaining is not None else 0.0, "unknowns": ["actual_tread_or_pad_thickness", "pressure", "damage", "calibration", "inspection", "load", "road", "safety"], "safety": "inspection_required; no certification + replacement + release"}


@app.post("/v1/maintenance/inspections")
def maintenance_inspection(payload: ServiceIn, request: Request) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES)
    return store.record_service(**payload.model_dump(exclude={"verified"}), verified=payload.verified, verified_by=actor(request) if payload.verified else None, actor=user, service_type="inspect")


@app.post("/v1/maintenance/service-events")
def maintenance_service(payload: ServiceIn, request: Request) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES)
    if payload.verified:
        require_role(request, MAINTENANCE_ROLES)
    return store.record_service(**payload.model_dump(exclude={"verified"}), verified=payload.verified, verified_by=actor(request) if payload.verified else None, actor=user)


@app.post("/v1/maintenance/tire-events")
def tire_event(payload: ServiceIn, request: Request) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES)
    return store.record_service(**payload.model_dump(exclude={"verified"}), verified=payload.verified, verified_by=actor(request) if payload.verified else None, actor=user)


@app.post("/v1/maintenance/brake-events")
def brake_event(payload: ServiceIn, request: Request) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES)
    return store.record_service(**payload.model_dump(exclude={"verified"}), verified=payload.verified, verified_by=actor(request) if payload.verified else None, actor=user)


@app.post("/v1/maintenance/fuel")
def maintenance_fuel(payload: FuelIn, request: Request) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES)
    return store.record_fuel(**payload.model_dump(exclude={"verified"}), verified=payload.verified, verified_by=actor(request) if payload.verified else None, actor=user)


@app.post("/v1/maintenance/odometer-readings")
def maintenance_odometer(payload: OdometerIn, request: Request) -> dict[str, Any]:
    return record_odometer(payload, request)


@app.post("/v1/maintenance/work-orders")
def create_work_order(payload: WorkOrderIn, request: Request) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES)
    data = payload.model_dump(exclude={"created_by"})
    return store.create_work_order(**data, created_by=user if payload.created_by == "mechanic-test" else payload.created_by, actor=user)


@app.get("/v1/maintenance/work-orders")
def list_work_orders(
    vehicle_id: str | None = None,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[dict[str, Any]]:
    return store.list_work_orders(vehicle_id=vehicle_id, status=status, limit=limit, offset=offset)


@app.get("/v1/maintenance/work-orders/{work_order_id}")
def get_work_order(work_order_id: str) -> dict[str, Any]:
    return store.get_work_order(work_order_id)


@app.patch("/v1/maintenance/work-orders/{work_order_id}")
def patch_work_order(work_order_id: str, payload: WorkOrderTransitionIn, request: Request, action: str = "approve") -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES)
    return store.transition_work_order(work_order_id, action=action, actor=user, approved_by=payload.approved_by, actual_cost_minor=payload.actual_cost_minor, invoice_id=payload.invoice_id, notes=payload.notes)


@app.post("/v1/maintenance/work-orders/{work_order_id}/approve")
def approve_work_order(work_order_id: str, request: Request, payload: WorkOrderTransitionIn | None = None) -> dict[str, Any]:
    req = request
    user = require_role(req, MAINTENANCE_ROLES)
    payload = payload or WorkOrderTransitionIn()
    return store.transition_work_order(work_order_id, action="approve", actor=user, approved_by=payload.approved_by, notes=payload.notes)


@app.post("/v1/maintenance/work-orders/{work_order_id}/start")
def start_work_order(work_order_id: str, request: Request) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES)
    return store.transition_work_order(work_order_id, action="start", actor=user)


@app.post("/v1/maintenance/work-orders/{work_order_id}/complete")
def complete_work_order(work_order_id: str, request: Request, payload: WorkOrderTransitionIn | None = None) -> dict[str, Any]:
    req = request
    user = require_role(req, MAINTENANCE_ROLES)
    payload = payload or WorkOrderTransitionIn()
    return store.transition_work_order(work_order_id, action="complete", actor=user, approved_by=payload.approved_by, actual_cost_minor=payload.actual_cost_minor, invoice_id=payload.invoice_id, notes=payload.notes)


@app.post("/v1/maintenance/work-orders/{work_order_id}/cancel")
def cancel_work_order(work_order_id: str, request: Request, payload: WorkOrderTransitionIn | None = None) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES)
    return store.transition_work_order(work_order_id, action="cancel", actor=user, notes=(payload.notes if payload else None))


@app.post("/v1/maintenance/work-orders/{work_order_id}/defer")
def defer_work_order(work_order_id: str, request: Request, payload: WorkOrderTransitionIn | None = None) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES)
    return store.transition_work_order(work_order_id, action="defer", actor=user, notes=(payload.notes if payload else None))


@app.post("/v1/maintenance/invoices")
def create_invoice(payload: InvoiceIn, request: Request) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES)
    return store.record_invoice(**payload.model_dump(), created_by=user)


@app.get("/v1/maintenance/invoices")
def list_invoices(
    vehicle_id: str | None = None,
    verified: bool | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[dict[str, Any]]:
    return store.list_invoices(vehicle_id=vehicle_id, verified=verified, limit=limit, offset=offset)


@app.post("/v1/maintenance/invoices/{invoice_id}/verify")
def verify_invoice(invoice_id: str, payload: InvoiceVerifyIn, request: Request) -> dict[str, Any]:
    require_role(request, FINANCE_ROLES | {"mechanic", "fleet_manager"})
    return store.verify_invoice(invoice_id, verified_by=payload.verified_by or actor(request), approved_by=payload.approved_by or actor(request), payment_status=payload.payment_status, reconciliation_status=payload.reconciliation_status)


@app.post("/v1/maintenance/invoices/{invoice_id}/dispute")
def dispute_invoice(invoice_id: str, request: Request, reason: str = "disputed") -> dict[str, Any]:
    user = require_role(request, FINANCE_ROLES | {"mechanic", "fleet_manager"})
    with store._lock, store.connect() as conn:
        conn.execute("UPDATE invoices SET payment_status='disputed',reconciliation_status='disputed' WHERE invoice_id=?", (invoice_id,))
    store.audit("maintenance.invoice_disputed", actor=user, payload={"invoice_id": invoice_id, "reason": reason})
    return {"invoice_id": invoice_id, "disputed": True, "reason": reason}


@app.post("/v1/maintenance/corrections")
def maintenance_correction(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES | {"auditor"})
    source_event_id = payload.get("correction_of") or payload.get("source_event_id") or payload.get("service_event_id")
    inserted, event_id = store.append_event("maintenance.correction_recorded", payload=payload, source="maintenance_tablet", actor_type="user", actor_id=user, causation_id=source_event_id, vehicle_id=payload.get("vehicle_id"), trip_id=payload.get("trip_id"))
    return {"event_id": event_id, "inserted": inserted, "original_preserved": True, "reason": payload.get("reason"), "correction_of": source_event_id}


@app.get("/v1/maintenance/exceptions")
def maintenance_exceptions(
    currency: str = "PHP",
    attention_limit: int = 50,
    attention_offset: int = 0,
    include_raw: bool = False,
) -> dict[str, Any]:
    roster_attention = [r for r in store.service_roster() if r["due_status"] in {"overdue", "overdue_safety_check", "due", "due_soon", "inspection_required"}]
    reconciliation = store.reconciliation()
    exceptions = {
        "maintenance_attention": roster_attention,
        "reconciliation": reconciliation,
        "human_review_required": bool(roster_attention or reconciliation["human_review_required"]),
    }
    return build_maintenance_exceptions_report(
        exceptions,
        currency=currency,
        attention_limit=attention_limit,
        attention_offset=attention_offset,
        include_raw=include_raw,
    )


# ---------- accounting + permissions + reconciliation + period + reversal ----------

@app.get("/v1/accounting/accounts")
def accounting_accounts() -> list[dict[str, Any]]:
    with store.connect() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM ledger_accounts ORDER BY account").fetchall()]


@app.post("/v1/accounting/journals")
def post_journal(payload: JournalIn, request: Request) -> dict[str, Any]:
    user = require_role(request, FINANCE_ROLES)
    data = payload.model_dump(exclude={"lines", "created_by"})
    return store.post_journal(**data, lines=[line.model_dump(exclude={"currency"}) for line in payload.lines], created_by=user)


@app.get("/v1/accounting/journals")
def list_journals(source_type: str | None = None, source_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    return store.list_journals(source_type=source_type, source_id=source_id, limit=limit)


@app.get("/v1/accounting/journals/{journal_id}")
def get_journal(journal_id: str) -> dict[str, Any]:
    return store.get_journal(journal_id)


@app.post("/v1/accounting/journals/{journal_id}/reverse")
def reverse_journal(journal_id: str, payload: ReverseJournalIn, request: Request) -> dict[str, Any]:
    require_role(request, FINANCE_ROLES)
    return store.reverse_journal(journal_id, reversal_reason=payload.reversal_reason, created_by=actor(request))


@app.get("/v1/accounting/trial-balance")
def trial_balance(currency: str = "PHP") -> dict[str, Any]:
    return build_trial_balance_report(store.trial_balance(), currency=currency)


@app.get("/v1/accounting/reconciliation")
def accounting_reconciliation(
    currency: str = "PHP",
    trip_limit: int = 10,
    trip_offset: int = 0,
    flagged_only: bool = False,
    include_raw: bool = False,
) -> dict[str, Any]:
    return build_reconciliation_report(
        store.reconciliation(),
        currency=currency,
        trip_limit=trip_limit,
        trip_offset=trip_offset,
        flagged_only=flagged_only,
        include_raw=include_raw,
    )


@app.post("/v1/accounting/invoices/{invoice_id}/post")
def post_verified_invoice(invoice_id: str, request: Request, account: str = "maintenance_expense") -> dict[str, Any]:
    user = require_role(request, FINANCE_ROLES)
    return store.post_verified_maintenance_invoice(invoice_id, created_by=user, account=account)


@app.get("/v1/financial-controls")
def financial_controls(currency: str = "PHP", include_raw: bool = False) -> dict[str, Any]:
    reconciliation = store.reconciliation()
    trial_balance = store.trial_balance()
    controls = {
        "reconciliation": reconciliation,
        "trial_balance": trial_balance,
        "controls": {
            "integer_minor_units": True,
            "balanced_double_entry": True,
            "immutable_posted": True,
            "reversal_not_edit": True,
            "source_idempotency": True,
            "approval": True,
            "separation_of_duties": True,
            "duplicate_invoice_checks": True,
            "variance_checks": True,
            "period_checks": True,
            "tenant_object_permissions_production_required": True,
            "AI_cannot_post_or_approve": True,
            "human_review": True,
        },
    }
    return build_financial_controls_report(controls, currency=currency, include_raw=include_raw)


# ---------- CEO chat assistant (read-only over live data) ----------

def _executive_llm() -> Any:
    """LLM adapter when configured; None keeps the local rules engine."""
    provider = os.getenv("BUS_FLEET_LLM_PROVIDER", "").strip().lower()
    if not provider:
        return None
    from .llm import OpenAICompatibleClient

    if provider == "ollama":
        return OpenAICompatibleClient(
            api_key=os.getenv("LLM_API_KEY", "ollama"),
            model=os.getenv("LLM_MODEL", "qwen2.5:1.5b"),
            base_url=os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1"),
        )
    if provider == "deepseek":
        api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        if not api_key:
            return None
        return OpenAICompatibleClient(
            api_key=api_key,
            model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
            base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        )
    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "").strip()
    if not api_key or not base_url:
        return None
    return OpenAICompatibleClient(
        api_key=api_key,
        model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
        base_url=base_url,
    )


@app.post("/v1/executive/ask")
def executive_ask(payload: ExecutiveAskIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"ceo", "executive", "fleet_manager", "finance", "auditor"})
    result = ExecutiveAssistant(store, llm=_executive_llm()).ask(payload.question)
    store.audit(
        "executive.question_answered",
        actor=user,
        payload={
            "intent": result["intent"],
            "question": payload.question[:300],
            "tools": result["evidence"]["tools"],
            "read_only": True,
        },
    )
    return result


# ---------- messaging channels (sandbox adapters for the CEO assistant) ----------

@app.post("/v1/channels/telegram/webhook")
def telegram_webhook(update: dict[str, Any], request: Request) -> dict[str, Any]:
    secret = os.getenv("TELEGRAM_WEBHOOK_SECRET")
    if secret and request.headers.get("x-telegram-bot-api-secret-token") != secret:
        raise HTTPException(status_code=403, detail="telegram_webhook_secret_invalid")
    token = os.getenv("TELEGRAM_BOT_TOKEN") or None
    allowed = {item.strip() for item in os.getenv("TELEGRAM_ALLOWED_CHAT_IDS", "").split(",") if item.strip()}
    return TelegramBridge(store, token=token, allowed_chat_ids=allowed, llm=_executive_llm()).handle_update(update)


@app.get("/v1/channels/telegram/status")
def telegram_status() -> dict[str, Any]:
    configured = bool(os.getenv("TELEGRAM_BOT_TOKEN"))
    return {
        "channel": "telegram",
        "configured": configured,
        "dry_run": not configured,
        "polling_enabled": os.getenv("TELEGRAM_POLLING", "").strip().lower() in {"1", "true", "yes"},
        "allowed_chat_ids_configured": bool(os.getenv("TELEGRAM_ALLOWED_CHAT_IDS")),
        "webhook_secret_configured": bool(os.getenv("TELEGRAM_WEBHOOK_SECRET")),
        "webhook_path": "/v1/channels/telegram/webhook",
        "token_value_returned": False,
    }


@app.on_event("startup")
def start_telegram_poller() -> None:
    """Long-poll Telegram when TELEGRAM_POLLING is on (no public URL needed)."""
    from .demo_seed import seed_demo_if_empty

    try:
        seed_demo_if_empty(store)
    except Exception as error:  # demo nicety; never block boot
        print(f"[demo-seed] skipped: {type(error).__name__}: {error}")
    try:
        from .demo_live import start_demo_live_simulator

        start_demo_live_simulator(store)
    except Exception as error:  # demo nicety; never block boot
        print(f"[demo-live] skipped: {type(error).__name__}: {error}")
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token or os.getenv("TELEGRAM_POLLING", "").strip().lower() not in {"1", "true", "yes"}:
        return
    allowed = {item.strip() for item in os.getenv("TELEGRAM_ALLOWED_CHAT_IDS", "").split(",") if item.strip()}
    bridge = TelegramBridge(store, token=token, allowed_chat_ids=allowed, llm=_executive_llm())
    poller = TelegramPoller(bridge)
    threading.Thread(target=poller.run_forever, daemon=True, name="telegram-poller").start()


# ---------- events + replay + audit ----------

@app.get("/v1/events")
def events(event_type: str | None = None, trip_id: str | None = None, vehicle_id: str | None = None, stopover_id: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
    return store.events(event_type=event_type, trip_id=trip_id, vehicle_id=vehicle_id, stopover_id=stopover_id, limit=limit)


@app.get("/v1/audit")
def audit(limit: int = 500) -> list[dict[str, Any]]:
    return [event for event in store.events(limit=limit) if event["source"] == "audit" or event["event_type"].startswith("audit.") or event["event_type"].endswith("corrected") or event["event_type"].endswith("cancelled") or event["event_type"].endswith("recorded")]


@app.post("/v1/events/{event_id}/processed/{consumer}")
def mark_processed(event_id: str, consumer: str, request: Request) -> dict[str, Any]:
    require_role(request, {"admin", "operator", "auditor"})
    return {"event_id": event_id, "consumer": consumer, "newly_processed": store.mark_processed(consumer, event_id)}


@app.get("/v1/events/contract")
def event_contract() -> dict[str, Any]:
    return {"event_version": 1, "envelope_required": ["event_id", "event_type", "event_version", "occurred_at", "received_at", "source", "payload"], "correction": "append-only correction + original + reason + evidence + actor + approval + version", "unknown_not_zero": True, "realtime": {"websocket_path": "/v1/realtime", "events": ["vehicle.location", "vehicle.status", "trip.updated", "stopover.candidate", "stopover.updated", "headcount.updated", "occupancy.updated", "trip.revenue", "trip.efficiency", "trip.cost", "maintenance.due", "maintenance.work_order", "maintenance.safety_hold", "finance.exception", "reconciliation.exception", "ai.report_ready", "booking.updated", "payment.updated"]}}


# ---------- conditional scheduled reservation + ticket + payment + booking + QR ----------

@app.post("/v1/scheduled/trips")
def create_scheduled_trip(payload: ScheduledTripIn, request: Request) -> dict[str, Any]:
    require_role(request, {"fleet_manager", "dispatcher", "operator", "admin"})
    return store.create_scheduled_trip(**payload.model_dump())


@app.get("/v1/scheduled/trips")
def list_scheduled_trips() -> list[dict[str, Any]]:
    return store.list_scheduled_trips()


@app.get("/v1/scheduled/search")
def scheduled_search(origin: str = "", destination: str = "", date: str | None = None, hide_fully_booked: bool = False) -> dict[str, Any]:
    trips = store.search_scheduled_trips(origin=origin, destination=destination, date=date, hide_fully_booked=hide_fully_booked)
    return {"origin": origin, "destination": destination, "date": (date or "")[:10], "trip_count": len(trips), "trips": trips, "hide_fully_booked": hide_fully_booked, "conditional": True, "value_type": "scheduled sandbox + server authoritative + verified policy pending"}


@app.get("/v1/scheduled/trips/{trip_id}/seats")
def scheduled_seats(trip_id: str) -> dict[str, Any]:
    return store.seat_availability(trip_id)


@app.get("/v1/scheduled/trips/{trip_id}/live-buses")
def scheduled_live_buses(trip_id: str) -> dict[str, Any]:
    return store.live_buses_for_scheduled_trip(trip_id)


@app.post("/v1/scheduled/reservations/hold")
def scheduled_hold(payload: ReservationIn, request: Request) -> dict[str, Any]:
    require_role(request, {"customer", "counter_agent", "conductor", "operator", "admin"})
    return store.hold_reservation(**payload.model_dump())


@app.get("/v1/scheduled/reservations/{reservation_id}")
def scheduled_reservation(reservation_id: str) -> dict[str, Any]:
    return store.reservation_with_ticket(reservation_id)


@app.post("/v1/scheduled/reservations/{reservation_id}/pay")
def scheduled_pay(reservation_id: str, payload: ReservationPayIn, request: Request) -> dict[str, Any]:
    require_role(request, {"customer", "counter_agent", "conductor", "operator", "admin"})
    return store.pay_reservation(reservation_id, **payload.model_dump())


@app.post("/v1/scheduled/reservations/{reservation_id}/checkout")
def scheduled_checkout(reservation_id: str, payload: ReservationPayIn, request: Request) -> dict[str, Any]:
    return scheduled_pay(reservation_id, payload, request)


@app.get("/v1/scheduled/bookings")
def scheduled_bookings(trip_id: str | None = None, customer_name: str | None = None) -> list[dict[str, Any]]:
    return store.list_reservations(trip_id=trip_id, customer_name=customer_name)


@app.get("/v1/scheduled/bookings/lookup")
def lookup_scheduled_bookings(q: str = "") -> list[dict[str, Any]]:
    """Customer-friendly booking lookup: short reference, ticket ID, passenger name, or contact."""
    return store.find_reservations(q)


@app.get("/v1/scheduled/bookings/{reservation_id}")
def scheduled_booking(reservation_id: str) -> dict[str, Any]:
    return store.reservation_with_ticket(reservation_id)


@app.get("/v1/scheduled/bookings/{reservation_id}/qr.svg")
def scheduled_booking_qr(reservation_id: str) -> Response:
    """Render the ticket credential as a QR code (SVG) for the customer's confirmation screen."""
    import io

    import segno

    booking = store.reservation_with_ticket(reservation_id)
    ticket = booking.get("ticket") or {}
    credential = ticket.get("credential")
    if not credential:
        raise HTTPException(status_code=404, detail="No ticket issued for this reservation")
    qr = segno.make(credential, error="m")
    buffer = io.BytesIO()
    qr.save(buffer, kind="svg", scale=6, border=2, dark="#101828", light="#ffffff", xmldecl=False)
    return Response(
        content=buffer.getvalue(),
        media_type="image/svg+xml",
        headers={"Cache-Control": "no-store"},
    )


@app.post("/v1/scheduled/bookings/{reservation_id}/cancel")
def scheduled_cancel(reservation_id: str, payload: CancelReservationIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"customer", "counter_agent", "conductor", "operator", "admin", "finance"})
    return store.cancel_reservation(reservation_id, reason=payload.reason, actor=user, refund=payload.refund)


@app.post("/v1/scheduled/bookings/{reservation_id}/reissue")
def scheduled_reissue(reservation_id: str, request: Request) -> dict[str, Any]:
    user = require_role(request, {"customer", "counter_agent", "conductor", "operator", "admin"})
    return store.reissue_ticket(reservation_id, actor=user)


@app.post("/v1/scheduled/bookings/{reservation_id}/no-show")
def scheduled_no_show(reservation_id: str, request: Request) -> dict[str, Any]:
    user = require_role(request, {"counter_agent", "conductor", "fleet_manager", "operator", "admin"})
    return store.mark_no_show(reservation_id, actor=user)


@app.post("/v1/ticket-scans")
def ticket_scan(payload: TicketScanIn, request: Request) -> dict[str, Any]:
    require_role(request, {"counter_agent", "conductor", "driver", "operator", "admin"})
    return store.scan_ticket(**payload.model_dump())


@app.post("/v1/scheduled/ticket-scans")
def scheduled_ticket_scan(payload: TicketScanIn, request: Request) -> dict[str, Any]:
    return ticket_scan(payload, request)


@app.get("/v1/scheduled/payment/contract")
def payment_contract() -> dict[str, Any]:
    return {"provider": "sandbox", "real_payment": False, "no_raw_card": True, "payment_reference_required_prefix": "sandbox-", "checks": ["verified_provider", "amount", "currency", "idempotency", "state", "reconciliation", "approval"], "conditional_scheduled_reservation_only": True, "note": "Sandbox adapter verifies a synthetic sandbox reference; no external payment gateway."}


# ---------- AI + versioned reports + human correction + approval ----------

@app.post("/v1/ai/assist")
def ai_assist(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    """Schema-constrained assistive dispatcher; source + evidence + review required."""
    kind = payload.get("kind") or payload.get("report_type") or "trip"
    if kind in {"maintenance", "maintenance_report", "service_roster"}:
        return LocalEvidenceBoundAI(store).maintenance_report(payload.get("vehicle_id"))
    if kind in {"fleet", "efficiency", "financial", "fleet_efficiency"}:
        return LocalEvidenceBoundAI(store).fleet_efficiency_report(int(payload.get("period_days", 30)))
    trip_id = payload.get("trip_id")
    if not trip_id:
        raise ValueError("trip_id required for trip assistance")
    return LocalEvidenceBoundAI(store).trip_report(trip_id)


@app.post("/v1/trips/{trip_id}/ai-report")
def trip_ai_report(trip_id: str, request: Request) -> dict[str, Any]:
    return LocalEvidenceBoundAI(store).trip_report(trip_id)


@app.get("/v1/trips/{trip_id}/ai-report/readable")
def trip_ai_report_readable(trip_id: str, currency: str = "PHP") -> dict[str, Any]:
    """Human-readable projection of the assistive AI trip draft; `raw` keeps the machine record for audit.

    Sandbox read endpoint, matching the other trip read routes. Production requires OIDC,
    operator-scoped access, and a signed immutable report snapshot.
    """
    from .reporting import build_ai_trip_report

    return build_ai_trip_report(LocalEvidenceBoundAI(store).trip_report(trip_id), currency=currency)


@app.post("/v1/trips/{trip_id}/audit-report/draft")
def trip_audit_report_draft(trip_id: str, request: Request) -> dict[str, Any]:
    return trip_ai_report(trip_id, request)


@app.get("/v1/trips/{trip_id}/audit-report")
def trip_audit_report(trip_id: str) -> dict[str, Any]:
    reports = store.list_reports(report_type="provincial_flag_stop_audit", scope_type="trip", scope_id=trip_id, limit=1)
    if reports:
        saved = reports[0]
        payload = saved.get("payload", {})
        return {
            **payload,
            "report_id": saved["report_id"],
            "version": saved["version"],
            "review_status": saved["review_status"],
            "reviewed_by": saved.get("reviewed_by"),
            "corrections": saved.get("corrections", []),
            "evidence": payload.get("evidence", saved.get("evidence", [])),
        }
    return LocalEvidenceBoundAI(store).trip_report(trip_id)


@app.post("/v1/ai/reports/draft")
def ai_report_draft(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    return ai_assist(payload, request)


@app.post("/v1/maintenance/ai-report")
def maintenance_ai_report(request: Request, vehicle_id: str | None = None) -> dict[str, Any]:
    return LocalEvidenceBoundAI(store).maintenance_report(vehicle_id)


@app.post("/v1/maintenance-tablet/ai-report")
def maintenance_tablet_ai_report(request: Request, vehicle_id: str | None = None) -> dict[str, Any]:
    return LocalEvidenceBoundAI(store).maintenance_report(vehicle_id)


@app.get("/v1/ai/reports/{report_id}")
def get_ai_report(report_id: str) -> dict[str, Any]:
    return store.get_report(report_id)


@app.post("/v1/ai/reports/{report_id}/review")
def review_ai_report(report_id: str, payload: ReportReviewIn, request: Request) -> dict[str, Any]:
    require_role(request, {"conductor", "mechanic", "fleet_manager", "finance", "auditor", "admin"})
    return store.review_report(report_id, action=payload.action, reviewer=actor(request), corrections=payload.corrections, note=payload.note)


@app.post("/v1/ai/reports/{report_id}/correct")
def correct_ai_report(report_id: str, payload: ReportReviewIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"conductor", "mechanic", "fleet_manager", "finance", "auditor", "admin"})
    return store.review_report(report_id, action="correct", reviewer=user, corrections=payload.corrections, note=payload.note)


@app.post("/v1/ai/reports/{report_id}/approve-final")
def approve_ai_report(report_id: str, payload: ReportReviewIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"mechanic", "fleet_manager", "finance", "auditor", "admin"})
    return store.review_report(report_id, action="approve_final", reviewer=user, corrections=payload.corrections, note=payload.note)


# ---------- signed immutable report snapshots ----------

@app.post("/v1/reports/{report_id}/snapshot")
def create_report_snapshot(report_id: str, payload: ReportSnapshotIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator", "auditor", "finance", "mechanic", "conductor"})
    return store.sign_report_snapshot(
        report_id=report_id,
        version=payload.version,
        signing_key_id=payload.signing_key_id,
        actor=actor(request),
    )


@app.get("/v1/reports/{report_id}/snapshot/{snapshot_id}/verify")
def verify_report_snapshot_endpoint(report_id: str, snapshot_id: str) -> dict[str, Any]:
    result = store.verify_report_snapshot(snapshot_id)
    if result["report_id"] != report_id:
        raise HTTPException(status_code=404, detail="snapshot does not belong to this report")
    return result


@app.get("/v1/reports/{report_id}/snapshots")
def list_report_snapshots_endpoint(report_id: str) -> dict[str, Any]:
    snapshots = store.list_report_snapshots(report_id)
    return {"report_id": report_id, "snapshots": snapshots, "count": len(snapshots)}


# ---------- Maintenance plan + reminders (condition-based TBO) ----------

@app.post("/v1/vehicles/{vehicle_id}/maintenance-plan")
def register_maintenance_plan(vehicle_id: str, payload: MaintenancePlanIn, request: Request) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator", "mechanic"})
    return store.register_maintenance_plan(vehicle_id=vehicle_id, actor=user, **payload.model_dump())


@app.get("/v1/vehicles/{vehicle_id}/maintenance-plan")
def get_maintenance_plan_endpoint(vehicle_id: str) -> dict[str, Any]:
    plans = store.list_maintenance_plans(vehicle_id=vehicle_id)
    if not plans:
        raise HTTPException(status_code=404, detail="no maintenance plan on file for this vehicle")
    return plans[0]


@app.get("/v1/vehicles/{vehicle_id}/maintenance-plans")
def list_maintenance_plans_endpoint(
    vehicle_id: str, status: str | None = None, bus_type: str | None = None
) -> list[dict[str, Any]]:
    return store.list_maintenance_plans(vehicle_id=vehicle_id, status=status, bus_type=bus_type)


@app.patch("/v1/maintenance-plans/{plan_id}")
def update_maintenance_plan_endpoint(
    plan_id: str, payload: MaintenancePlanUpdateIn, request: Request
) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator", "mechanic"})
    return store.update_maintenance_plan(plan_id, actor=user, **payload.model_dump(exclude_unset=True))


@app.post("/v1/vehicles/{vehicle_id}/maintenance-reminders")
def create_service_reminder_endpoint(
    vehicle_id: str, payload: ServiceReminderIn, request: Request
) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator", "mechanic"})
    return store.create_service_reminder(vehicle_id=vehicle_id, actor=user, **payload.model_dump())


@app.get("/v1/vehicles/{vehicle_id}/maintenance-reminders")
def list_service_reminders_endpoint(
    vehicle_id: str,
    status: str | None = None,
    reminder_type: str | None = None,
) -> list[dict[str, Any]]:
    return store.list_service_reminders(vehicle_id=vehicle_id, status=status, reminder_type=reminder_type)


@app.get("/v1/fleet/maintenance-reminders")
def list_fleet_service_reminders_endpoint(
    status: str | None = None,
    reminder_type: str | None = None,
) -> list[dict[str, Any]]:
    return store.list_service_reminders(status=status, reminder_type=reminder_type)


@app.get("/v1/maintenance-reminders/{reminder_id}")
def get_service_reminder_endpoint(reminder_id: str) -> dict[str, Any]:
    return store.get_service_reminder(reminder_id)


@app.patch("/v1/maintenance-reminders/{reminder_id}")
def update_service_reminder_endpoint(
    reminder_id: str, payload: ServiceReminderUpdateIn, request: Request
) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator", "mechanic"})
    return store.update_service_reminder(reminder_id, actor=user, **payload.model_dump(exclude_unset=True))


@app.post("/v1/vehicles/{vehicle_id}/maintenance-schedule-report")
def build_maintenance_schedule_report_endpoint(
    vehicle_id: str, payload: MaintenanceScheduleReportIn, request: Request
) -> dict[str, Any]:
    user = require_role(request, {"fleet_manager", "dispatcher", "admin", "operator", "mechanic"})
    return store.build_maintenance_schedule_report(plan_id=payload.plan_id, currency=payload.currency)


@app.post("/v1/maintenance/work-orders/{work_order_id}/schedule")
def schedule_work_order(work_order_id: str, request: Request) -> dict[str, Any]:
    user = require_role(request, MAINTENANCE_ROLES)
    # `approve` + `schedule` are separate transitions; caller can call both.
    return store.transition_work_order(work_order_id, action="schedule", actor=user)


# ---------- static separate applications ----------

for app_name, mount_path in [("customer", "/customer"), ("conductor", "/conductor"), ("maintenance", "/maintenance"), ("admin", "/admin"), ("executive", "/executive")]:
    directory = APP_ROOT / "apps" / app_name
    directory.mkdir(parents=True, exist_ok=True)
    app.mount(mount_path, StaticFiles(directory=directory, html=True), name=app_name)

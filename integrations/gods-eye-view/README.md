# God's Eye View integration (self-hosted, zero licence cost)

GEV is MIT-licensed open source (`github.com/bilawalsidhu/gods-eye-view`).
We run our own copy — no hosted account, no per-seat fees. The globe layer
draws our buses from this repo's own API.

## How it fits together

```
Flutter customer app ─┐
CEO Telegram assistant ─┼─► link to GEV (http://127.0.0.1:4173)
Marketing site ───────┘
                              │
GEV browser (localhost:4173)│  polls /api/transit/vehicles/bus-fleet-ph
        ▲                     │
GEV server proxy (patched) ───┘  fetches JSON (loopback only)
        │
Bus Fleet API (127.0.0.1:8000) ── GET /api/transit/vehicles/fleet
        │  reads trips + vehicle_current_location, map-matches fixes
        │  to the route corridor (app/routemap.py)
        ▼
sandbox.db (SQLite, synthetic data)
```

GEV normally only proxies GTFS-Realtime *protobuf* from registered https
feeds (`SECURITY.md`: "Transit fetches registered feeds only"). Our patch
(`gev-bus-fleet.patch`) adds:

1. A registry entry `bus-fleet-ph` in `src/data/transitFeeds.js`
   (center Naga City, 450 km radius, bus mode).
2. A loopback-only JSON branch in `src/sources/transitService.js`: if a
   feed declares `jsonUpstream` it must be `127.0.0.1`/`localhost`/`::1`;
   the already-decoded snapshot from our API is served in GEV's shape.

## Setup (Windows / PowerShell)

```powershell
# 1. Clone GEV + apply our patch + install deps (one-time)
powershell -File scripts/setup_gods_eye_view.ps1
#    -> clones to $env:TEMP\gods-eye-view (pass -Dir to choose), applies
#       integrations/gods-eye-view/gev-bus-fleet.patch, runs npm ci

# 2. Start the bus fleet API (terminal A)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3. Seed fresh on-road GPS (GEV drops fixes older than ~10 min)
python scripts/seed_live_gps.py

# 4. Start the globe (terminal B)
cd $env:TEMP\gods-eye-view
npm run dev        # http://localhost:4173

# 5. In the globe: Data Layers > Transit > enable the
#    "Provincial Bus Fleet (sandbox)" feed, zoom to Naga/Bicol.
#    Verify headlessly:
curl http://localhost:4173/api/transit/vehicles/bus-fleet-ph
```

Re-seed hourly for demos (`scripts/seed_live_gps.py`), or record real fixes
via `POST /v1/device/location` from a conductor phone.

## MCP (Claude / Codex / ChatGPT Desktop)

GEV ships an MCP stdio server (`server/mcp/stdio.js` in the clone). With
GEV running, register it — see `mcp.example.json` in this folder for the
exact JSON (adjust the absolute path to your clone). Then ask your agent:
"show me the bus fleet near Naga" and it can drive the globe.

## Cesium ion (optional, free tier)

The keyless baseline uses Esri satellite imagery + OSM — enough for the
demo. For photorealistic 3D cities: get a free Cesium ion *Community*
token (personal/non-commercial terms + quotas apply), then either paste
it in GEV's POWER UP panel or set `CESIUM_ION_TOKEN` in the clone's
`.env`. It is client-exposed by design — restrict it by HTTP referrer at
Cesium. No token is stored in this repo.

## Honesty notes

- Buses with no recorded fix are **not** drawn; our API counts them in
  `unknowns` instead of inventing a position.
- Map-matched positions are labelled (`mapMatched`, `snapDistanceM`);
  raw recorded coordinates are preserved (`recordedLat/recordedLon`)
  and never overwritten in the store.
- Sandbox data only; GEV itself warns it is not for operational/safety use.

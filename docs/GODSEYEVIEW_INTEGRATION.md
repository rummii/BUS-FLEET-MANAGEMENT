# God's Eye View integration — as built

Self-hosted GEV (MIT, `github.com/bilawalsidhu/gods-eye-view`) shows our
sandbox fleet on a photorealistic 3D globe at **zero licence cost**.
Full setup: `integrations/gods-eye-view/README.md`. Patch:
`integrations/gods-eye-view/gev-bus-fleet.patch`. One-command setup:
`scripts/setup_gods_eye_view.ps1`.

## What exists now (verified end-to-end)

| Piece | Where | Status |
|---|---|---|
| Map-matching | `app/routemap.py` — AH26 Cubao→Legazpi + Cubao→San Fernando corridors; snaps recorded fixes ≤2.5 km to the road, labels `mapMatched`/`snapDistanceM`, keeps raw coords | ✅ tested |
| Fresh GPS seeding | `scripts/seed_live_gps.py` — records on-road fixes ending now (GEV drops fixes >10 min old) | ✅ run |
| Our transit API | `GET /api/transit/feeds`, `GET /api/transit/vehicles/{bus-fleet-ph\|fleet\|route-slug}` in `app/main.py` — GEV snapshot shape; no-fix buses counted in `unknowns`, never placed | ✅ tested |
| GEV patch | Registry feed `bus-fleet-ph` + loopback-only JSON branch in the GEV proxy | ✅ curl-verified through GEV's own `/api/transit/vehicles/bus-fleet-ph` |
| Flutter | "View fleet on 3D globe" button in `bus_map.dart` (same host, port 4173) | ✅ analyze + widget tests |
| CEO assistant | Fleet/routes answers include the globe link (`BUS_FLEET_GEV_URL`); "where are the buses / live map" intents route there | ✅ tested |
| Marketing site | "Live fleet map" section linking the local globe | ✅ |
| MCP | GEV stdio server (`server/mcp/stdio.js`); config example in `integrations/gods-eye-view/mcp.example.json` | ✅ initialize + tools/list verified (33 tools) |
| Cesium ion 3D tiles | Optional free Community token via GEV POWER UP panel / `.env` — **not** included (no token in repo); keyless Esri/OSM baseline works | ⏸ optional |

## Run it

```powershell
powershell -File scripts/setup_gods_eye_view.ps1   # clone + patch + npm ci (once)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
python scripts/seed_live_gps.py                      # fresh on-road fixes
cd $env:TEMP\gods-eye-view; npm run dev              # http://localhost:4173
# Globe > Data Layers > Transit > "Provincial Bus Fleet (sandbox)"
```

## Known limits (honest)

- Corridors are approximate town-to-town polylines, not GTFS shapes or a
  routing-engine snap. Production: snap against the operator's shapes.
- GEV binds loopback by default; phone/site access beyond this machine
  needs the documented LAN opt-in (`--host 0.0.0.0`) on a trusted network.
- Sandbox synthetic data only. GEV itself is not for operational use.

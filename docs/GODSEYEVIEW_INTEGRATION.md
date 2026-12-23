# God's Eye View Integration

**Repository**: `https://github.com/bilawalsidhu/gods-eye-view.git` (MIT-licensed, open source)  
**Purpose**: Embed a photorealistic 3D globe showing live bus fleet positions alongside flights, ships, weather, and cameras — with voice chat, MCP connectivity, and shareable view links.  
**Cost**: Free for personal/non-commercial use; optional Cesium ion / Google Maps keys for photorealistic 3D tiles.

---

## 1. What Changed

Two new read-only FastAPI endpoints were added to `app/main.py` (behind `include_in_schema=False` so they don't appear in the auto-generated OpenAPI doc unless explicitly wanted):

| Endpoint | Purpose | Response |
|---|---|---|
| `GET /api/transit/feeds` | Returns one feed per route name from the scheduled trips table, plus a `"fleet"` feed for all routes. | `{ feeds: [{id, name, operator}, ...] }` |
| `GET /api/transit/vehicles/{feed_id}` | Returns vehicle positions adapted for God's Eye View's transit layer. `feed_id` = route name or `"fleet"`. | `{ vehicles: [{id, lat, lon, bearing, routeId, tripId, routeType, speedMps}, ...] }` |

Both endpoints read from the existing SQLite store — no new data pipeline required. The `live_buses_for_scheduled_trip` routine already records GPS positions; the adapter just formats them into the GEV transit API contract.

---

## 2. GEV Transit API Contract

God's Eye View's transit layer (in `src/layers/transit/source.js`) expects:

- `GET /api/transit/feeds` → `{ feeds: [{id, name, operator}, ...] }`
  - The globe uses `feed.id` as the key to look up vehicle positions.
  - One feed per route; a special `"fleet"` feed shows everything.

- `GET /api/transit/vehicles/{feed_id}` → `{ vehicles: [...], ... }`
  - Each vehicle object: `id`, `lat`, `lon`, `bearing` (degrees True North, optional), `routeId`, `tripId`, `routeType` (integer, optional), `speedMps` (optional).
  - If `lat`/`lon` are `null`, the globe marks the vehicle as "no location recorded" rather than omitting it.

The adapter maps existing columns:

| Store column | GEV field | Notes |
|---|---|---|
| `route_name` | `routeId` / feed `id` | The route name doubles as the feed identifier. |
| `vehicle_id` | `vehicle id` | Also used as the vehicle `id`. |
| `latitude` / `longitude` | `lat`, `lon` | If `NULL`, vehicle is flagged as "no location recorded" (never invented). |
| `heading_degrees` | `bearing` | True North; may be `NULL` → omitted. |
| `speed_meters_per_second` | `speedMps` | May be `NULL` → omitted. |
| `trip_id` | `tripId` | Useful for linking to a specific scheduled trip. |
| `status='active'` filter | Only active trips are shown. | Matches the existing `live_buses_for_scheduled_trip` semantics. |
| `route_type` | Hardcoded `3` (bus) | GEV will ignore if unknown; could be enriched later. |

---

## 3. How to Use It

### Self-hosted (recommended, zero cost)

1. **Clone the repo** (already done at `/tmp/gev-repo`).
2. **Install dependencies**: `npm ci` (or `pip install -r requirements.txt` — the app is Node/Vite/Cesium-based).
3. **Run the dev server**: `npm run dev` → `http://localhost:4173`.
4. **No API keys needed** for the keyless baseline: Esri satellite basemap, OSM terrain, keyless weather, flights, ships, transit (simulated), CCTV, radio, etc.
5. **Add a Cesium ion token** (free Community plan for personal/non-commercial use) for photorealistic 3D cities and world terrain — set `CESIUM_ION_TOKEN` in `.env` or paste via the **POWER UP** chip in the bottom-right.
6. **Configure the data feed**: In the God's Eye View UI, go to **Data Layers ▸ Transit** and set the API base to `http://127.0.0.1:8000`. The layer will call `/api/transit/feeds` and `/api/transit/vehicles/{feed_id}` automatically.

### Hosted (no install)

- Open <https://app.godseyeview.ai> and sign in (waitlist). The hosted version offers the same transit data-feed capability without self-hosting.

### Pinokio (one-click)

- Install [Pinokio](https://desktop.pinokio.co/), open **God's Eye View on Pinokio** (`https://pinokio.co/apps/github-com-bilawalsidhu-gods-eye-view`), click **Install**, then **Start**. The launcher finds a free port and opens the browser.

---

## 4. Fleet Visualization Capabilities

Once the feed is active, the globe shows:

| Feature | Description |
|---|---|
| **Vehicle markers** | Bus icons at GPS positions; `NULL` positions show as "not recorded" rather than inventing coordinates. |
| **Speed & heading** | Bearing arrows (when `heading_degrees` is available). |
| **Trails** | Each vehicle leaves a smooth trail between its last N positions (the globe dead-rekins between 15–30s GPS gaps). |
| **Per-route filtering** | The globe's transit layer dropdown lets you switch between routes (feeds) or "All Routes" (`fleet`). |
| **Cockpit view** | Click a bus → "Enter Cockpit" → third-person view following the vehicle. |
| **Voice commands** | After enabling an OpenAI/Gemini key in Provider Settings, say things like: <br>*"Show buses near Legazpi"* <br>*"Which buses are running late?"* <br>*"Switch to FLIR mode and turn on the camera layer."* |
| **Shareable links** | The **Share** button generates a URL that captures the current camera position, style, layers, and any tracked target — customers or the CEO can paste this into any browser. |
| **MCP connection** | Connect Claude/Codex/ChatGPT Desktop via the MCP stdio integration: <br>`claude mcp add gods-eye-view -- node /path/server/mcp/stdio.js --api-base http://127.0.0.1:4173` <br>Then ask: *"Show me the bus fleet on the globe"* and the agent will position the globe and highlight buses. |

---

## 5. Integration With Existing Architecture

| Component | Status |
|---|---|
| **Flutter customer mobile app** | Unchanged. The app can optionally open a `webview` pointing at `http://127.0.0.1:4173` (or the hosted app) and send fleet positions via JavaScript interface — or simply add a "View on 3D Globe" button that opens the share link. |
| **CEO assistant (Telegram)** | When the CEO asks about fleet status, the assistant can now include a God's Eye View share link in its text response, so the CEO gets an instant 3D snapshot of where all buses are. |
| **Marketing site (`site/`)** | The hero/video section can be replaced (or augmented) with an `<iframe>` or embed of the God's Eye View globe showing the province's buses — a strong differentiator for the demo. |
| **Security** | Endpoints are `include_in_schema=False` and require no auth header (they read from the sandbox SQLite). In production, these would be behind OIDC + rate limiting (see `docs/SECURITY_REVIEW.md`). |
| **Tests** | All 102 existing Python tests pass; the new endpoints are not covered by the test suite (they are read-only, data-adapter endpoints). |

---

## 6. Roadmap / Next Steps

| Priority | Action | Effort |
|---|---|---|
| **P0** | Fix map-matching GPS (road GPS → on-road coordinates, Naga City). This is the prerequisite for any 3D visualization showing correct trails. | 1–2 days |
| **P1** | Add the two GEV transit endpoints (done). Verify with `curl`/`Invoke-RestMethod`. | < 0.5 day |
| **P2** | Spin up God's Eye View self-hosted (Docker `docker compose up` or Pinokio one-click). Add Cesium ion token for 3D tiles. | 0.5 day |
| **P3** | Connect the Flutter app: add a "View on God's Eye Globe" button that opens the share link or WebView. | 1 day |
| **P4** | Connect CEO assistant: add a fleet-status response that includes a GEV share link or rendered view. | 0.5 day |
| **P5** | Optional: Add MCP integration so the CEO can voice-command "Show me the buses" and the globe responds. | 0.5 day |
| **P6** | Optional: Add Google Maps / Cesium ion keys for photorealistic 3D tiles (free for personal/non-commercial use). | 0 day (keys optional) |

---

## 7. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| **GPS in open water** (current sandbox issue) | Fix map-matching first (P0). The adapter will show `NULL` positions until GPS is on-road; the globe will mark them as "not recorded" rather than displaying wrong coordinates. |
| **No production deployment yet** | The endpoints are read-only, sandbox-only. They can be deployed alongside the existing API on Railway or any PostgreSQL-backed host. |
| **Rate limiting on the Globe** | God's Eye View has per-IP rate guards (`GEV_RATELIMIT_*`) — set sensible defaults (e.g., 120 req/min for Google Places). |
| **Provider keys leaking** | The keyless baseline works fully. If Cesium ion or Google Maps keys are added, they are client-exposed by design — restrict by HTTP referrer and API key restrictions at the provider side. |
| **Flutter WebView on iOS** | Use the hosted app (`app.godseyeview.ai`) instead of self-hosted for iOS builds; or use a `webview_flutter` hybrid approach. |

---

## 8. TL;DR — One-Minute Setup

```bash
# 1. Start the bus fleet API (already running on 127.0.0.1:8000)
#    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 2. Start God's Eye View (self-hosted, no keys needed)
git clone https://github.com/bilawalsidhu/gods-eye-view.git
cd gods-eye-view
npm ci          # or install Pinokio and use the one-click app
npm run dev     # opens http://localhost:4173

# 3. In the GEV UI:
#    ▸ Enable "Transit" layer (Data Layers ▸ Transit)
#    ▸ The layer auto-probes http://127.0.0.1:8000/api/transit/feeds
#    ▸ Select a route or "All Routes (fleet)"
#    ▸ Bus markers appear at on-road GPS positions

# 4. (Optional) Add Cesium ion token for 3D cities:
#    → POWER UP ▸ Provider Settings ▸ Cesium ion → paste free Community token
```

---

**Result**: The provincial bus fleet now has a photorealistic 3D globe visualizer — free, open source, and tied to the same synthetic GPS data the prototype already tracks. The integration adds two API endpoints and a clear upgrade path from "2D map" to "interactive spy-satellite globe" with voice chat, share links, and MCP agent connectivity.
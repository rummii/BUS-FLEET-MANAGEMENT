# ADR-0015 — Map-matching + operator timezone/currency localisation

**Status:** proposed — design only  
**Date:** 2026-12-16  

**Context:** The sandbox uses straight-line (haversine) GPS distance, UTC timestamps, and `PHP` currency by default. Production requires: road-distance via map-matching, operator-declared timezone for display, and operator-declared currency for accounting.

**Decision:** Keep sandbox haversine + UTC + `PHP` defaults. Add operator-level configuration for timezone, currency, and distance method, with map-matching deferred to an external provider adapter.

**Design:**

1. **Operator configuration:** New `operators` table with `operator_id`, `timezone` (IANA tz name, e.g. `Asia/Manila`), `currency` (ISO 4217, e.g. `PHP`), `distance_method` (`gps_straight_line` | `map_matched`), `map_provider` (optional). Trips and reports reference `operator_id`.

2. **Timezone display:** All stored timestamps remain UTC. Display layer converts to operator timezone using `pytz`/`zoneinfo`. Report notes already state: "Production should localise to the operator's declared timezone."

3. **Currency display:** All stored amounts remain in minor units of the stored currency. Report header shows operator currency. Notes already state: "Production should take currency from the operator's accounting policy."

4. **Distance method:**
   - `gps_straight_line` (sandbox default): haversine, lower bound, no map matching.
   - `map_matched` (production): GPS trace snapped to road network via external provider (Mapbox, Google Roads, OSRM, etc.). Returns road distance, not straight-line.
   - The `distance_source` / `distance_method` fields in `trip_efficiency` already expose this.

5. **Map-matching adapter:** `MapMatchingAdapter` interface with `match_trace(locations) -> {distance_km, polyline, confidence}`. Sandbox returns haversine distance. Production integrates external provider.

**Required changes:**

- `operators` table + `operator_id` on trips, vehicles, staff, reports.
- Report `notes` include operator timezone and currency.
- `format_datetime` accepts optional timezone parameter.
- `format_money` uses operator currency (already parameterized in `build_trip_report`).

**Sandbox behavior:** Unchanged — UTC, `PHP`, haversine. Operator config defaults to a single sandbox operator.

**Blocked until:** External map-matching provider selected and API keys available; operator onboarding flow built.

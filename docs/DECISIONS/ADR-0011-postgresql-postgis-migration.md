# ADR-0011 — PostgreSQL + PostGIS migration from SQLite

**Status:** proposed — design only (sandbox cannot test)  
**Date:** 2026-12-16  

**Context:** The sandbox runs on SQLite (single file, disposable, Git-ignored). Production requires PostgreSQL + PostGIS for: concurrent access, row-level locking (last-seat atomicity), geospatial queries (map-matching, GPS traces), and multi-tenant operator isolation.

**Decision:** Migrate the sandbox Store from SQLite to PostgreSQL + PostGIS for production, keeping SQLite as the local dev/test sandbox.

**Migration path:**

1. **Connection abstraction:** Add a `DatabaseAdapter` interface behind `Store`. SQLite adapter for sandbox, `psycopg2`/`psycopg` adapter for PostgreSQL production. The Store itself stays adapter-agnostic.
2. **Schema:** Keep the same table definitions. PostgreSQL equivalent types:
   - `TEXT` → `TEXT`
   - `INTEGER` → `INTEGER`
   - `REAL` → `DOUBLE PRECISION`
   - `latitude/longitude` → `geography(Point,4326)` column + PostGIS indexes for GPS traces and stopovers
   - `TIMESTAMP` → `TIMESTAMPTZ` (timezone-aware)
3. **Row-level locking:** Replace application-level `threading.RLock()` with PostgreSQL `SELECT ... FOR UPDATE` / `SERIALIZABLE` isolation for last-seat atomicity and double-booking prevention.
4. **Migrations:** Use additive migrations (like the existing `ensure_column` pattern) or a migration tool (Alembic/SQLAlchemy) for production schema versioning.
5. **Sandbox stays SQLite:** The sandbox remains SQLite for fast, disposable local testing. Production deploys PostgreSQL.

**Consequences:**
- Sandbox tests continue to run on SQLite (no PostgreSQL dependency in CI).
- Production code path is untested in this environment until Docker/PostgreSQL is available.
- Geospatial functions (`haversine`, distance, coverage) can leverage PostGIS `ST_Distance`, `ST_MakeLine`, `ST_Coverage` in production; sandbox keeps the Python haversine fallback.

**Blocked until:** Docker + PostgreSQL + PostGIS installed in this environment, or a production staging environment is provisioned.

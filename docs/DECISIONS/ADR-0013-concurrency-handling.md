# ADR-0013 — Concurrency handling

**Status:** proposed — design only  
**Date:** 2026-12-16  
**Supersedes:** Application-level `threading.RLock()` in SQLite Store

**Context:** The sandbox uses a single `threading.RLock()` in `Store` for all writes, plus SQLite's default locking. This is sufficient for single-process sandbox but inadequate for production: multi-instance deployments, concurrent seat holds, double-booking races, and distributed workers need database-level concurrency control.

**Decision:** Move concurrency control from application-level locks to PostgreSQL row-level locking and `SERIALIZABLE` isolation where needed, while keeping SQLite `threading.RLock()` for the sandbox.

**Concurrency primitives:**

1. **Last-seat atomicity (no overbooking):** `SELECT ... FOR UPDATE` on the seat row within a transaction; `SERIALIZABLE` isolation to prevent phantom reads. Only one transaction can hold the lock on a seat at a time.
2. **Double-booking prevention (assignments/crew):** `SELECT ... FOR UPDATE` on `trip_assignments` where `trip_id=? AND status IN ('assigned','active')`; abort if an active assignment exists.
3. **Optimistic locking for reports/versions:** `version` column with `WHERE version = expected_version` on updates (already used in `reports` table).
4. **Distributed workers:** PostgreSQL `LISTEN/NOTIFY` or advisory locks for cross-instance coordination (replaces in-process WebSocket broadcast).
5. **Sandbox:** Keep `threading.RLock()` — sufficient for single-process testing.

**Required changes:**

- `Store` methods that mutate shared state (reservations, assignments, crew check-in) accept an isolation level or lock hint.
- `create_reservation`: `BEGIN ISOLATION LEVEL SERIALIZABLE; SELECT seat FOR UPDATE; INSERT reservation; COMMIT;` on conflict → 409.
- `create_assignment`: `SELECT assignment_id FROM trip_assignments WHERE trip_id=? AND status IN ('assigned','active') FOR UPDATE;` → abort if exists.
- `assign_crew` / `crew_check_in`: similar row-level lock on `trip_crew` for the staff member's overlapping duty windows.

**Sandbox behavior:** Unchanged — `threading.RLock()` + SQLite. PostgreSQL path is code-prepared but untested.

**Blocked until:** PostgreSQL available for testing row-level locking and SERIALIZABLE isolation.

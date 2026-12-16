# ADR-0014 — Signed immutable report snapshots

**Status:** proposed — implementable in sandbox  
**Date:** 2026-12-16  

**Context:** Trip Detail and AI reports are generated on demand from live data. For audit, accounting, and legal purposes, reports need to be signed, immutable, and versioned snapshots that cannot be altered after generation.

**Decision:** Add signed immutable report snapshots to the existing `reports` table, with a cryptographic signature (HMAC-SHA256 with a sandbox secret; production uses a KMS/HSM-backed key).

**Design:**

1. **Snapshot generation:** When a report is generated (`GET /v1/trips/{trip_id}/report` or `GET /v1/trips/{trip_id}/ai-report/readable`), the backend:
   - Serializes the report payload to canonical JSON.
   - Computes `signature = HMAC-SHA256(secret, canonical_json)`.
   - Stores `signature`, `signed_at`, `signing_key_id` in the `reports` table.
   - Returns `snapshot_id`, `signature`, `signed_at` in the response.

2. **Immutability:** The `reports` table already has `journal_lines_no_update/no_delete` triggers. Add `reports_no_update/no_delete` triggers. Snapshots cannot be edited or deleted; corrections create a new version (existing `review_report` flow).

3. **Verification:** `GET /v1/ai/reports/{report_id}/verify` recomputes the HMAC and returns `valid: true/false`, plus `signed_at` and `signing_key_id`.

4. **Sandbox secret:** `BUS_FLEET_SANDBOX_TOKEN` (already used for QR secrets) reused as the HMAC key. Production: KMS/HSM-backed key with rotation.

5. **API endpoints:**
   - `POST /v1/reports/{report_id}/snapshot` — create a signed snapshot of an existing report version.
   - `GET /v1/reports/{report_id}/snapshot/{snapshot_id}/verify` — verify signature.
   - `GET /v1/reports/{report_id}/snapshots` — list all snapshots for a report.

**No changes to existing report endpoints** — snapshots are an opt-in layer on top.

**Production considerations:** Key rotation, KMS/HSM integration, signature algorithm agility (RSA/ECDSA), timestamp authority (RFC 3161) for legal non-repudiation.

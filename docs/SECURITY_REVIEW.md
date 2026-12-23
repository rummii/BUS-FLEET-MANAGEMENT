# Security review (sandbox)

Date: 2026-12-23 · Scope: the FastAPI backend (`app/`), the web apps under `apps/`, and the
sandbox payment adapter. Method: static review of the code plus read-mostly probes against the
local server on `127.0.0.1:8000` (no external systems were touched).

This is a sandbox built with synthetic data. The findings below separate "fine for the demo"
from "must change before real customers or real money".

## What holds up

- **SQL injection**: every user-supplied value reaches SQLite through bound parameters.
  Probes with `' OR '1'='1` and a `UNION SELECT` payload returned plain 404s; dynamic SQL only
  uses internal column lists.
- **Input validation**: Pydantic rejects negative seats, non-integers and missing fields (422).
- **CORS**: only the local dev origins are allowed; a foreign `Origin` gets no
  `Access-Control-Allow-Origin`.
- **Static files**: path-traversal attempts against the mounted apps return 404.
- **Ticket credentials**: HMAC-signed QR payloads, compared with `hmac.compare_digest`,
  version-checked, single-use.
- **Write endpoints** check roles (`insufficient_role` without a role), and approvals keep
  separation of duties (requester cannot approve).
- **Money trail**: payments post double-entry journal lines and audit events.

## Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| 1 | Critical (production) | Identity is just the `X-Role` / `X-Actor` headers - anyone can claim `admin`. Sandbox-only by design; the code says production requires OIDC. | Open - needs real auth |
| 2 | High (production) | Many read endpoints (e.g. `GET /v1/scheduled/bookings`, reservation by ID) need no auth and return customer data. Same root cause as #1. | Open |
| 3 | High | The ticket-signing secret falls back to `sandbox-only-qr-secret` when `BUS_FLEET_SANDBOX_TOKEN` is unset - in a real deployment that means forgeable tickets. | Open - set the env var |
| 4 | High | Payment race: the idempotency check ran outside the write transaction, so two concurrent payments with different keys could both write a payment + ticket for one reservation. | **Fixed** - state is re-checked inside `BEGIN IMMEDIATE`, and a provider reference can only be used once |
| 5 | Medium | `/docs` and `/openapi.json` are public (full API surface disclosure). | Open - consider disabling in production |
| 6 | Medium | No rate limiting or lockout on booking/payment endpoints. | Open |
| 7 | Low | Missing security headers. | **Fixed** - `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` |
| 8 | Low | `/v1/realtime` WebSocket accepts connections without auth. | Open |

## Payment adapter notes

The sandbox adapter only checks that the payment reference starts with `sandbox-` and that
amount/currency match the reservation. No money moves and no provider is contacted - that is
intentional for the demo. A production version must verify the payment server-side with a real
gateway (webhook + signature), never trust a client-supplied reference, and reconcile the
gateway settlement against the ledger.

# Production Design Plan — Remaining Items

Sandbox: `C:\Users\ahmad\Documents\bus-fleet-prototype-sandbox`, branch `main`

## Status of remaining items

| ID | Item | Feasible in sandbox? | Blocker |
|----|------|---------------------|---------|
| A | Condition-based maintenance plan + reminders | ✅ Implemented | None |
| B | PostgreSQL + PostGIS migration | Design + SQL prep only | Docker/PostgreSQL/psql not installed; can't test |
| C | OIDC / auth hardening | Design + code stub | No OIDC provider; production deployment not set up |
| D | Concurrency handling | Design + SQLite-safe code | Needs PostgreSQL row-level locking for full test |
| E | Signed immutable report snapshots | ✅ Implemented | None |
| F | Map-matching + operator TZ/currency | Design + code stub | External map providers + API keys |
| G | Real CCTV/NVR hardware testing | ❌ Blocked | No real cameras/NVR/Android devices |
| H | Mobile app (Flutter) | ❌ Blocked | Flutter/Dart SDK not installed |
| I | Production deployment + acceptance | ❌ Blocked | No production deployment |
| J | Real payment gateway integration | Design only (see below) | No provider account or keys |

## Payment integration (production) — design sketch

Goal: turn the sandbox payment adapter into a real money path without changing what the
business flow looks like (hold → pay → ticket → scan → reconcile).

### Provider options (Philippines first)

| Provider | Good for | Notes |
|---|---|---|
| PayMongo | GCash, Maya, cards, QR Ph | PH-focused, hosted checkout, webhook events, BIR-friendly receipts via merchant setup |
| Xendit | GCash, Maya, cards, e-wallets | Strong APIs, invoice + payment-intent products |
| Maya Business | Maya wallet direct | Useful if most riders use Maya |
| Stripe | Cards, international | Not the best fit for GCash/Maya heavy ridership |

Recommendation: start with one PH aggregator (PayMongo or Xendit) behind an adapter
interface; add others only if riders ask for them.

### Hard rules

1. **No card data in this app.** Use the provider's hosted checkout or payment element.
   That keeps us in PCI-DSS SAQ A scope.
2. **The client reference is never proof of payment.** Only a provider confirmation
   (signed webhook, re-verified by polling the provider) marks a reservation paid.
3. **The server sets the amount.** Price comes from the scheduled trip, never from the app.
4. **One payment per reservation, one ticket per payment.** Enforced by unique constraints
   plus idempotency keys (the sandbox already re-checks inside the write transaction).
5. **Every state change posts to the ledger or to an exception queue.** Nothing is silently
   dropped.

### Target flow

1. Customer holds a seat (`POST /v1/scheduled/reservations/hold`). Hold TTL 10 minutes.
2. Backend creates a provider payment intent for `price_minor` / `currency` and stores
   `provider_payment_intent_id` on the reservation. It returns the checkout URL to the app.
3. Customer pays in the provider's page (GCash/Maya/card).
4. Provider sends a **webhook** (`payment.paid`, `payment.failed`, `payment.refunded`).
   The handler:
   - verifies the signature (`HMAC-SHA256` of the raw body with the provider secret) and the
     timestamp tolerance,
   - stores the raw event in `payment_webhook_events` (unique provider event ID → replay safe),
   - loads the reservation, checks amount/currency,
   - inside one DB transaction: marks the reservation paid, writes the payment row, issues
     the ticket (QR HMAC), posts the journal entry (gateway clearing → passenger revenue),
   - if the hold has already expired: do not issue a ticket; flag for automatic refund.
5. A reconciliation job polls the provider for anything the webhook missed (webhook loss is
   routine), and compares the provider settlement report against the ledger daily.

### State machine

`held → payment_pending → paid/confirmed → (boarded | refunded | cancelled)`
plus `expired` for unpaid holds. A ticket is issued exactly once, in the same transaction as
`paid`.

### Data model additions

- `payments`: `provider`, `provider_payment_intent_id` (unique), `provider_payment_id`
  (unique), `provider_event_id`, `fee_minor`, `net_minor`.
- `payment_webhook_events`: `provider_event_id` (unique), `event_type`, `raw_body`,
  `signature_ok`, `processed_at`.
- `refunds`: `payment_id`, `provider_refund_id` (unique), `amount_minor`, `reason`,
  `requested_by`, `approved_by` (must differ).

### Refunds, cancellations, exceptions

- Cancellation before boarding may refund according to the operator's policy; the refund is
  requested by support and approved by finance (separation of duties).
- The ledger reversal is posted with the refund, not before.
- Exceptions (paid after hold expiry, amount mismatch, webhook signature failure, duplicate
  event, settlement mismatch) go to a queue that a human resolves; the app never guesses.

### Prerequisites and security notes

- Real authentication (OIDC) must land first: today `X-Role` is client-controlled, so a
  payment endpoint is only as protected as the deployment network (see
  `docs/SECURITY_REVIEW.md`, findings 1–2).
- Rate-limit booking/payment endpoints and the webhook route.
- Provider secrets only from environment variables; never in the repo or the database.
- HTTPS only; webhook endpoint must reject unsigned or stale requests.
- Daily reconciliation report: provider settlement vs ledger vs cash handovers.

### Suggested phases

1. Adapter interface + sandbox adapter refactor (tests stay green).
2. Provider sandbox account (PayMongo/Xendit test mode) + webhook handler + replay tests.
3. Reconciliation job + exception queue + refunds with dual approval.
4. Production cutover with a small route and real money cap.

## Recommended order

B → C → D → F → (G, H, I blocked by environment)

Each item gets:
1. An ADR under `docs/DECISIONS/`
2. Design documentation under `docs/`
3. Code changes where implementable
4. Tests where runnable
5. `openapi.json` regeneration + `validate_docs.py` + `pytest -q`
6. Commit + push to `main`

## Already complete (reference)
- Trip Detail report + GPS distance — `bb5ccd4`
- AI report readability — `bb5ccd4`
- Staff + trip crew + certifications — `88bb6d6`
- CCTV camera spec (PoE + NVR + Android gateway) — `6a797da` / `6c74276` / `929a467`
- Signed immutable report snapshots — `6d7aafe`
- Condition-based maintenance plan + reminders — latest commit

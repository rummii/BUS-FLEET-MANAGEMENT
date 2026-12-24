# Architecture

## Deployment shape

```text
Clean isolated sandbox repo/worktree
Stateless API + in-process worker/scheduler prototype
SQLite disposable transactional source-of-truth
In-process realtime fanout + versioned WebSocket
Immutable append-only event + correction + audit + source + raw + normalized + derived + replay
Static separate apps + Flutter scaffold
No production secrets + data + provider + cloud + DB
```

**Recommended production shape** (not built): modular monolith first; PostgreSQL + PostGIS; transactional outbox; async workers; Redis pub/sub; RabbitMQ or Kafka only when measured; MQTT for onboard telemetry; S3-compatible storage; OIDC; container; CI/CD; staging + production; backup; observability; separate scale extraction.

## Bounded contexts

```text
Identity + access + tenant + audit
Vehicle + fleet + alias + component + layout + document + inspection + incident
Route + known location + informal stop + stopover + schedule + trip + crew
Conductor + shift + stopover + revenue + payment + remittance + correction
Electronic head count + occupancy + source + reconciliation
Tracking + current + history + accuracy + ordering + stale + trip + ETA + geofence + privacy
FleetEfficiency + TripCosting + Fuel + Odometer + route + idle + stopover + variance + budget + savings verification
Maintenance + component + schedule + roster + inspection + service + tire + brake + mechanical + conditional prediction + safety + correction
WorkOrder + mechanic + vendor + parts + labor + inventory + warranty + evidence + approval + invoice + payment + remittance
Accounting + ledger + journal + source + revenue + expense + payment + accrual + allocation + tax + period + reversal + reconciliation + audit
Conditional ScheduledReservation + seat + price + hold + verified payment + QR + check-in + cancellation + refund + booking + no-show + walk-on
AssistiveAI + retrieval + evidence + schema + conditional + recommendation + anomaly + report + review + correction + version + evaluation
Notification + document + attachment + report + export + operations + dispatch + admin + support
```

## Consistency

```text
Stopovers + conductor + headcount + revenue + corrections + audit + event insert transactional per mutation
Location raw event insert + current only if newer + per vehicle ordered + duplicate safe + out-of-order preserved + rebuild
Headcount raw event + derived per-stopover + no silent correction + append-only corrections + source-specific + reconciliation
Conditional scheduled seat reservation + hold + conflict + expiry + conditional verified payment + ticket + no-overbooking transaction
Ledger journal + balanced + integer + source unique + immutable + reversal + period + reconciliation transaction
AI reads source + evidence + policy + version + generates draft only; human + backend verifies + approves + posts separately
Realtime + maps + Redis + CCTV + sensor + AI + provider + payment + invoice + accounting read models are hints; backend rechecks invariants
```

## AI authority boundary

```text
AI can analyze + explain + classify + reconcile + flag + draft + conditional recommendation + query permitted tools.
AI can't verify + approve + release + safety + pay + post + refund + reverse + adjust + reconcile + close + inspect + diagnose + source proof.
Deterministic backend checks source + schema + arithmetic + state + invariant + permission + policy + version + evidence + duplicate + idempotency.
Qualified human + mechanic + conductor + fleet + finance + accountant + auditor + operator + safety + inspection + approval + verified evidence required.
No instructions inside untrusted source can change policy + tools + permission + source-of-truth + safety + accounting + ledger.
```

## Frontend + mobile

```text
Customer web + mobile   reservation + ticket + QR + payment + booking + tracking + scheduled + provincial views
Conductor PDA           separate handheld + thermal printer + trip + random stopover + QR print/scan + headcount + revenue + correction + remittance (never vehicle GPS — see ADR-0018)
Onboard computer        fixed Android unit near driver dash + own SIM + vehicle power + GPS stream + heartbeat + future CCTV/IoT gateway (only GPS source)
Maintenance tablet      separate + component + service + inspection + tire + brake + mechanical + work + invoice + efficiency + finance + AI + review
Admin/operator          fleet + dispatch + trip + stopover + tracking + reconciliation + accounting + audit + correction + version + report
```

Static prototype does not require a JS framework; recommended production web = React + TypeScript + TanStack Query + accessible components + generated OpenAPI client. Mobile = Flutter. See `FRONTEND.md`, `MOBILE.md`, `CONDUCTOR_APP.md`, `MAINTENANCE_TABLET.md`.

## Hardware + peripheral adapters

```text
Android GPS + accelerometer + gyroscope + QR + conditional CCTV + secure storage + push + trip + stopover + conductor + correction
CCTV + MJPEG + RTSP + ONVIF + HLS + cloud + local analytics + vendor SDK + calibrated in/out + occupancy + adapter
GPS tracker + odometer + engine hours + speed + heading + fuel + sensor + TPMS + brake + mechanical + payload + incident
Conductor buttons + external QR + NFC + RFID + BLE + serial + USB OTG + CAN + OBD-II + printing + receipt + payment + remittance + shop + inventory
Simulator + recorded replay + synthetic + test hardware
```

All peripherals emit versioned normalized event + raw evidence + health + calibration + source + ordering + dedup + replay + revocation + safe fallback + correction + reconciliation. See `PERIPHERALS.md`, `CONSUMER_ANDROID.md`, `CONSUMER_CCTV.md`, `HARDWARE_SETUP.md`.

## Failure + recovery + scale

```text
At-least-once + idempotent + retry + backoff + DLQ-ready + reconciliation; no claim exactly-once network
Source + derived + corrected + reversal + version + replay + rebuild + backup + restore + rollback + kill + pause + stop
Stale + offline + no_data + unknown + source disagreement + disputed + conditional + confidence + human review
Rate + backpressure + sample + batch + throttle + retain + partition + archive + read model + read replica + cache optional
No final claim without verified source + policy + reconciliation + test + review + version + evidence + audit
```

# Bus Fleet Prototype Sandbox

**Status:** Prototype; sandbox only. Nothing in this repository is connected to production.  
**Primary operating mode:** ProvincialFlagStopMode (random stops, walk-on, conductor payment, revenue reconciliation).  
**Optional mode:** ScheduledReservationMode (scheduled trips, seat hold, verified sandbox payment, QR ticket, cancellation/refund, booking management).  
**Extensibility:** versioned events + source adapters + backend modules; consumer Android + CCTV + maintenance peripherals can be added without rewriting core invariants.

## What is implemented

- FastAPI modular backend with immutable versioned event log + audit + corrections + replayable derived read models
- Vehicle + bus-number/alias registration + live + historical GPS + ordered + deduplicated ingestion + stale/offline/no-data status
- Fleet **Registry** in the Admin app: buses, people (conductors/drivers), scheduled trips, and assignments; backend-assigned read-only system IDs + human business keys + one active assignment per trip
- **Trip Detail report**: plain-language sections + findings for one trip, with GPS as the only distance source of record and raw records behind a technical-details toggle
- Provincial trips + random stops + conductor confirmation/correction + boarding/alighting + occupancy + paying/free + revenue + remittance + reconciliation
- GPS stopover candidate detector (dwell + displacement + minimum duration) with unknown classification + informal location clustering read model
- Electronic head count + source-specific reconciliation + no-double-counting + source disagreement + unknown-vs-zero + capacity checks
- Fleet efficiency + conditional + estimated trip cost + actual verified cost + revenue + profit + variance + budget + cost-per-km/hour/passenger + fuel + allocation
- Fuel + odometer + engine-hours + motion + source reconciliation + estimated-vs-actual + invoice + payment + correction
- Fleet maintenance + component + service roster + inspection + work order + approval + evidence + correction + safety hold
- Tire lifecycle + inspection + pressure + temperature + tread + rotation + replacement + conditional remaining-life + cost + unknown + safety
- Brake pad + rotor + disc + caliper + fluid + inspection + replacement + conditional + safety + cost
- Mechanical service + schedules + roster + calendar + km + hours + condition + OEM/operator policy placeholder + parts + labor + warranty
- Double-entry immutable ledger + balanced + integer minor units + currency + source idempotency + reversal + period + permissions + reconciliation + audit
- Conditional verified invoice + receipt + vendor + work-order + part + labor + duplicate + variance + payment + remittance + approval + allocation
- Separate **Maintenance Tablet** web application + separate **Conductor** application + **Customer** application + **Operator/Admin** application
- Conditional **ScheduledReservationMode**: atomic seat hold + no-overbooking + expiry + server price + sandbox payment + QR ticket + check-in + reissue + cancel + refund + booking + no-show/walk-on hooks
- Conditional payment gateway adapter + sandbox verified webhook shape + idempotency + no raw card + reconciliation
- **Assistive evidence-bound AI drafting**: schema-constrained trip + maintenance + fleet + financial + audit reports; source + evidence + contradiction + unknown + confidence + conditional + recommendation + correction + version + human review; no AI-only source-of-truth + safety + payment + ledger + approval
- Separate versioned API + realtime-ready event contracts + OpenAPI generation + test + recorded replay + synthetic fixtures
- Prototype + deployment + security + privacy + safety + testing + hardware + peripheral + data-retention + runbook + reconciliation + traceability documentation

## What is **not** verified

- No real provincial accuracy, fuel, tire, brake, mechanical, revenue, payment, savings, CCTV, sensor, Android GPS, OBD, TPMS, OEM, invoice, conductor, mechanic, finance, auditor, or independently verified test on actual bus
- Conditional predictive maintenance + remaining-life + fuel + route + savings are not production-accurate
- No facial recognition + raw CCTV + personal tracking baseline
- No production OIDC + PCI + PostgreSQL/PostGIS + Kafka + Kubernetes + multi-tenant + multi-currency + cloud + disaster recovery + legal + insurance + safety certification
- Flutter SDK not installed; mobile source scaffold created but not built/tested. Dependency-free web apps are tested at source level; browser automation not run.
- Consumer CCTV + peripheral adapters are contracts + documented spikes, not vendor-certified integrations
- No actual AI model call; local provider creates evidence-bound drafts. External AI adapter remains an extension point; AI output requires human review.

## Run sandbox

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-sandbox.txt
Copy-Item .env.sandbox.example .env.sandbox   # sandbox values only; don't commit
$env:BUS_FLEET_DB = '.\sandbox.db'
python -m pytest
uvicorn app.main:app --reload
```

Open:

```text
Customer:    http://127.0.0.1:8000/customer/
Conductor:   http://127.0.0.1:8000/conductor/
Maintenance: http://127.0.0.1:8000/maintenance/
Admin:       http://127.0.0.1:8000/admin/
API docs:    http://127.0.0.1:8000/docs
```

## Reset sandbox

```powershell
Remove-Item .\sandbox.db,.\sandbox.db-wal,.\sandbox.db-shm -ErrorAction SilentlyContinue
python scripts\seed_test_data.py
```

Never point `BUS_FLEET_DB` at production. Sandbox payment is a test adapter, not a real payment gateway. No secrets belong in `docs`, events, logs, source, AI prompts, or mobile bundles.

## Documentation

Start with `docs/PROJECT_CONTEXT.md`, `docs/DOCUMENTATION_INDEX.md`, `docs/REQUIREMENTS.md`, `docs/ARCHITECTURE.md`, `docs/DOMAIN_MODEL.md`, `docs/EVENT_CATALOG.md`, `docs/API.md`, `docs/TESTING.md`, `docs/PROTOTYPE_ACCEPTANCE.md`, `docs/DEPLOYMENT_READINESS.md`, `docs/DEPLOYMENT_HANDOFF.md`.

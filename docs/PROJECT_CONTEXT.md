# Project context — provincial bus fleet prototype

**Version:** 0.1.0-sandbox  
**Date:** 2026-12-08  
**Status:** Prototype only; complete sandbox acceptance does **not** mean production readiness.  
**Repository:** isolated sandbox `bus-fleet-prototype-sandbox`; original checkout is not modified.  
**Sandbox branch:** `prototype/sandbox`.  
**Data:** synthetic + recorded test only; no real customer + passenger + conductor + mechanic + payment + invoice + revenue + location + vehicle + safety + accounting + evidence.  
**Deployment:** separate explicitly approved deployment stage; no production connection + secrets + database + payment + accounting + cloud + hardware.

## Original requested platform

Build an open-ended bus fleet management application with backend + frontend + mobile.

### Backend

- Ticketing
- Accounting
- Fleet management
- Electronic head count
- Fleet efficiency + cost per trip
- Conditional fuel consumption
- Service tracing
- Tire depletion + lifecycle
- Brake pads
- Other mechanical service rosters
- Conditional predictive maintenance
- Financial controls
- Conditional assistive AI reports + checks + reconciliation

### Frontend

- Reservation
- Ticketing + seat allocation
- Payment gateway
- Booking management
- Fleet efficiency + financial control separate maintenance application

### Mobile

- Customer features incl. reservation + ticketing + seat + payment + booking
- Live geolocation tracking of buses by number
- Consumer Android can run onboard GPS + QR + head count + payment logging + trip + conditional CCTV + peripherals
- Conditional conductor + customer + maintenance tablet + operator roles

## Revised actual provincial operating model

The actual service is **not** scheduled reservation + designated stops + pre-issued tickets + customer advance payment.

```text
ProvincialFlagStopMode                 baseline
  Random stops anywhere safe + permitted
  No designated stops
  No advance reservation
  No pre-issued ticket
  Walk-on passengers
  Pay conductor directly
  Conditional paying + free + rejected + discount + fare type + payment type
  Conductor revenue + receipt + correction + remittance + reconciliation
  Stopover generated from GPS + conductor + headcount + payment evidence
  Unknown not invented

ScheduledReservationMode               optional separate mode
  Scheduled trips + reservation + seat hold + no-overbooking
  Server fare + verified payment + QR ticket + check-in + reissue
  Cancellation + refund + booking + no-show + walk-on + conditional
  Sandbox provider only; external payment gateway not implemented
```

### Random-stop model

```text
stopover ≠ scheduled stop
stopover ≠ passenger stop unless corroborated
stopover_location anywhere + random + accuracy + confidence
stopover_duration measured conditional + corrected + verified
stopover_type unknown + possible + confirmed + traffic + accident + conductor + other
stopover_boarding/alighting + occupancy + paying + free + revenue separate sources
conductor can add GPS-missed stops + reject false stops + correct + approve
informal stop registry clusters repeated random stops; not scheduled stops
```

### What GPS + AI can assess

GPS can support halt candidates + location + duration + speed + idle + route + repeated stops + conditional type + evidence. AI can correlate + classify + reconcile + explain + flag + draft + version + recommend + conditional prediction. It cannot prove cause + payment + revenue + count + mechanical + safety + policy + invoice + accounting + savings + intent + misconduct. Source truth + independent verification + human review + deterministic backend + qualified mechanic + finance + auditor + accounting + policy remain authoritative.

## Architecture

```text
Consumer Android conductor + customer + maintenance + operator
Consumer CCTV + sensor + GPS + headcount + fuel + odometer + tire + brake + shop + payment peripherals
        ↓ source adapters + versioned event contracts
FastAPI modular monolith
   Fleet + vehicle + component + schedule + trip + conductor
   Stopover + tracking + electronic head count + source reconciliation
   Reservation + seat + ticket + payment + QR + booking conditional
   FleetEfficiency + TripCosting + Fuel + Odometer + route + idle + stop
   Maintenance + service + inspection + component + tire + brake + mechanical
   WorkOrder + invoice + vendor + parts + labor + remittance + payment
   Accounting + double-entry + reversal + period + reconciliation + budget hooks
   AssistiveAI + evidence + contradiction + unknown + confidence + correction + version + review
   Immutable event log + outbox-ready + correction + audit + attachments + replay
SQLite sandbox source-of-truth
[PostgreSQL + PostGIS production migration path]
In-process realtime + WebSocket
Static separate Customer + Conductor + Maintenance + Admin apps
Flutter mobile scaffold
```

### Core invariants

```text
Server authoritative + no client invented value
Unknown ≠ zero; estimated ≠ measured; conditional ≠ verified
Integer minor units + explicit currency + no float money + rounding version
Event id + source id + event version + timestamp + UTC + received + correlation + causation
Duplicate + late + out-of-order + invalid + restart + replay safe
Source disagreement preserved; no silent correction; no double counting
Correction + reversal + replacement + original + reason + evidence + actor + approval + version
Every claim has source + evidence + verification + conditional + unknown + review
No overbooking in conditional scheduled mode; atomic + no-double-sale test
Double-entry debit=credit; immutable posted; reversal; source idempotency; period
RBAC + permission + tenant + object + field + scope + separation + audit
Safety-critical + mechanical + payment + revenue + accounting + safety + inspection + release require verified evidence + human + qualified review
No AI + conductor + sensor + CCTV + GPS + invoice + payment + safety + accounting auto authority
```

## Implemented + tested in sandbox

See `IMPLEMENTATION_STATUS.md`, `TESTING.md`, `PROTOTYPE_ACCEPTANCE.md`, `evidence/`, `packages/contracts/`.

- Conditional synthetic test suite; automated test counts are recorded after run.
- Real bus + hardware + accuracy + safety + legal + payment + accounting + independent + conductor + mechanic + auditor + production verification pending.

## Source docs

```text
REQUIREMENTS.md SCOPE.md ASSUMPTIONS.md OPEN_QUESTIONS.md
ARCHITECTURE.md SYSTEM_CONTEXT.md PROVINCIAL_OPERATIONS.md
DOMAIN_MODEL.md EVENT_CATALOG.md DATABASE.md API.md
FRONTEND.md MOBILE.md CONDUCTOR_APP.md MAINTENANCE_TABLET.md
FLEET_EFFICIENCY.md COSTING.md ACCOUNTING.md FINANCIAL_CONTROLS.md
MAINTENANCE.md TIRES.md BRAKES.md MECHANICAL_SERVICES.md FUEL.md
ELECTRONIC_HEADCOUNT.md FLEET_TRACKING.md STOPOVER_DETECTION.md
CONSUMER_ANDROID.md CONSUMER_CCTV.md PERIPHERALS.md
AI_AGENT.md AI_EVALUATION.md REPORTS.md RECONCILIATION.md
SECURITY.md PRIVACY.md SAFETY.md PAYMENTS.md TICKETING.md RESERVATIONS.md
TESTING.md PROTOTYPE_GUIDE.md PROTOTYPE_ACCEPTANCE.md
DEPLOYMENT_READINESS.md DEPLOYMENT_HANDOFF.md RUNBOOK.md OPERATIONS.md
DATA_RETENTION.md HARDWARE_SETUP.md CHANGELOG.md DOCUMENTATION_INDEX.md
```

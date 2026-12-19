# API contract

**Generated OpenAPI:** `packages/contracts/openapi.json`; live sandbox `/docs` + `/openapi.json`.  
**Auth sandbox:** `X-Role`, `X-Actor`, `Content-Type`. **Production:** OIDC bearer + verified identity + role + permission + tenant + object + vehicle + trip + component + field + source + scope + separation + audit + revocation + MFA + rate + secure + CSRF where relevant + secrets + TLS + version.

API version `/v1`, event schema version `1`, response + error + pagination + filtering + realtime + webhook + versioning + correction + reversal + reconciliation + unknown + source + evidence + review + policy + responsibility + audit. Errors don't reveal secrets + private + source + production; no unsupported + false verified + conditional + invented value.

## Health + discovery

```http
GET /health
GET /v1/system/info
GET /v1/events/contract
GET /v1/payment/contract                       not implemented; see scheduled payment contract
GET /v1/scheduled/payment/contract
GET /                                           app directory
```

## Vehicle + tracking

```http
POST /v1/vehicles
GET  /v1/vehicles
GET  /v1/vehicles/{id}
POST /v1/vehicles/{id}/status
POST /v1/device/location
POST /v1/device/events
GET  /v1/buses/{busNumber}/location
GET  /v1/buses/{busNumber}/trip
GET  /v1/buses/{busNumber}/stream
GET  /v1/vehicles/{id}/location
GET  /v1/vehicles/{id}/history
GET  /v1/trips/{id}/location-history
WS   /v1/realtime
GET  /v1/informal-stops
```

## Registry: staff + assignments + crew

```http
POST /v1/staff
GET  /v1/staff?role={role}&status={status}
GET  /v1/staff/{staff_id}
POST /v1/staff/{staff_id}/status
POST /v1/staff/{staff_id}/certifications
GET  /v1/staff/{staff_id}/certifications?cert_type={cert_type}&status={status}
GET  /v1/staff/{staff_id}/certifications/{cert_id}
PATCH /v1/staff/{staff_id}/certifications/{cert_id}/status
POST /v1/assignments
GET  /v1/assignments?trip_id={trip_id}&vehicle_id={vehicle_id}&status={status}
GET  /v1/assignments/{assignment_id}
POST /v1/assignments/{assignment_id}/release
POST /v1/trips/{trip_id}/crew
GET  /v1/trips/{trip_id}/crew?staff_id={staff_id}&position={position}&status={status}
GET  /v1/trips/{trip_id}/crew/{crew_id}
PATCH /v1/trips/{trip_id}/crew/{crew_id}
POST /v1/trips/{trip_id}/crew/{crew_id}/check-in
POST /v1/trips/{trip_id}/crew/{crew_id}/check-out
PATCH /v1/trips/{trip_id}/crew/{crew_id}/release
POST /v1/crew/availability
GET  /v1/crew/availability?staff_id={staff_id}&status={status}
```

`staff_id` and `assignment_id` are backend-assigned UUIDs with `staff-` and `assignment-` prefixes. `employee_number` is optional and unique. Staff now also carries `employment_type` (`full_time`, `part_time`, `contract`, `casual`), `hire_date`, `base_depot`, and `hourly_rate_minor`.

`trip_assignments` enforces one active assignment per trip and validates that the vehicle matches the scheduled/actual trip, `conductor_id` references staff with role `conductor`, and `driver_id` references staff with role `driver`. Assignments are append-only; release instead of editing.

`trip_crew` lets a trip carry multiple crew members beyond the single conductor/driver assignment: `primary_conductor`, `assistant_conductor`, `primary_driver`, `relief_driver`, `dispatcher`, `trainee`, each with a duty role (`on_board`, `standby`, `relief`), planned duty window, check-in/check-out, and status (`assigned`, `checked_in`, `on_duty`, `checked_out`, `released`, `no_show`). Crew carries conditional warnings only — never hard blocks — because concurrency control is deferred to production:
- staff double-booking across overlapping duty windows,
- missing or expired certification relevant to the position (for example `driver_license` for a driver),
- planned duty hours beyond the sandbox conditional limit (driver 8 h, conductor 10 h, default 10 h).

`staff_certifications` tracks `cert_type` (`driver_license`, `conductor_certificate`, `first_aid`, `defensive_driving`, `passenger_safety`), certificate number, issue/expiry dates, issuing authority, and status (`active`, `expired`, `suspended`, `revoked`).

`crew_availability` records staff availability windows (`available`, `on_duty`, `on_leave`, `unavailable`) optionally linked to a trip.

Sandbox auth remains `X-Role`/`X-Actor`, not production OIDC. Crew/assignment mutations require `fleet_manager`, `dispatcher`, `admin`, or `operator`.

`POST /v1/device/location` fields include `event_id`, `vehicle_id`, `trip_id`, `latitude`, `longitude`, `timestamp`, `received_at`, `accuracy_meters`, `speed_meters_per_second`, `heading_degrees`, `odometer`, `sequence`, `source`, `device_id`, `raw`. Duplicate event returns `inserted=false`; older event doesn't replace newer current. `stale_after_seconds`; output `tracking_status`, `last_updated`, `stale`, `source`, `accuracy`, `speed`, `heading`, `trip`, `route`, `occupancy`, `conditional ETA if implemented`, `unknown`. `not_found`, `no_live_data`, `offline`, `stale`, `no_data`, `no_active_trip`. No invented last + location + speed + heading + accuracy + ETA + occupancy + route.

## Provincial trip + random stopover + conductor + head count + revenue + correction

```http
POST /v1/trips
GET  /v1/trips
GET  /v1/trips/{id}
POST /v1/trips/{id}/end
POST /v1/trips/{id}/stopovers
GET  /v1/trips/{id}/stopovers
POST /v1/trips/{id}/stopovers/detect
GET  /v1/stopovers/{stopover_id}
POST /v1/stopovers/{stopover_id}/correct
GET  /v1/trips/{id}/reconciliation
POST /v1/trips/{id}/remittance
POST /v1/conductor/remittances
POST /v1/conductor/walk-on
POST /v1/conductor/collections/post
POST /v1/conductor/remittances/post
GET  /v1/electronic-headcount/trips/{id}
```

**Stopovers** can occur anywhere; scheduled stop not required. Fields include start + end + duration + location + accuracy + type + confidence + source + boarding + alighting + occupancy + paying + free + rejected + revenue + payment + fare + discount + conditional + note + evidence + correction. Unknown `null`, not zero. `revenue_minor` conductor reported not automatically verified. `occupancy_after` checked when source supports. `stopover.corrected` + source + original + corrected + reason + evidence + actor + approval + version + timestamp; original event not rewritten.

`POST /v1/trips/{id}/stopovers/detect` accepts `min_duration_seconds`, `stop_radius_meters`, `stop_speed_meters_per_second`, `source`. It only creates GPS candidates + unknown type + evidence; no invented + payment + counts + reason + conductor + verified + passenger + type + scheduled. Conductor can add + reject + correct + verify separately.

## Conditional source + peripheral event

`POST /v1/device/events` accepts any versioned event type + source + raw + payload + sensor + vehicle + trip + stopover + component + timestamp + event id + sequence + correlation + causation. Known event types are processed; unknown events retained raw; new adapters + domain consumers + version + permission + reconciliation + test needed. Source-specific electronic head count `sensor_boarding`, `sensor_alighting`, `cctv`, `conductor`, `QR`, `occupancy`, `correction` reconciliation read model extension point.

## Fleet efficiency + conditional trip cost + fuel + odometer + source reconciliation

```http
GET  /v1/efficiency/trips/{trip_id}
GET  /v1/efficiency/vehicles/{vehicle_id}
GET  /v1/efficiency/routes/{route_name}
GET  /v1/efficiency/reports
POST /v1/efficiency/reconciliation/run
POST /v1/efficiency/reports/draft
GET  /v1/trips/{trip_id}/cost
POST /v1/trips/{trip_id}/cost
POST /v1/trips/{trip_id}/cost/recalculate
POST /v1/fuel
POST /v1/odometer
```

**Efficiency** output distance + duration + idle + stopover + speed + occupancy + revenue + paying + boarded + route + source + evidence + verified + conditional + unknown + mismatch. `distance_source` is `gps` when at least two usable fixes exist, otherwise `unknown`. A manually supplied `odometer_start`/`odometer_end` pair is returned as `odometer_cross_check_km` and is **not** used as the distance source. GPS distance is straight-line, not road map matching; `gps_point_count`, `gps_coverage_ratio`, `gps_largest_gap_seconds`, `gps_skipped_point_count` and `gps_low_accuracy_point_count` expose how trustworthy the trace is. **Cost** `estimated + actual + accrued + committed + invoiced + paid + verified + allocated + variance`, components + revenue + profit + margin + `cost_per_km`, `cost_per_hour`, `cost_per_boarded`, `cost_per_paying`, `revenue_per_km`, `fuel`, `maintenance`, `tire`, `brake`, `mechanical`, `conditional`. Optional `POST /v1/trips/{id}/cost` body `data` can supply verified + conditional + allocated + actual + budget fields; backend rejects negative + float + invalid + unknown + source + invented. No automatic `actual_verified_cost_minor` inference from GPS + conductor + AI + estimated + conditional + invoice + payment + policy + reconciliation + review + verification.

```text
GET  /v1/efficiency/trips/{trip_id}
GET  /v1/trips/{trip_id}/report
```

**Trip report** (`/v1/trips/{trip_id}/report?currency=PHP`) is the human-readable projection used by the Admin Trip Detail screen: `headline`, `status`, `sections[]` (`trip`, `distance`, `passengers`) each holding `items[]` of `label`, `display`, `value`, `status` (`ok`/`unknown`/`warning`/`critical`) and optional `hint`, plus `findings[]` (`severity`, `code`, `message`) in plain language, `unknowns[]`, `notes[]`, and `raw` (the untouched trip, efficiency and reconciliation records). A missing measurement is rendered as `Not recorded`, never as zero. Findings flag implausible records (for example a trip shorter than a minute), missing GPS, sparse GPS coverage, missing headcount, missing revenue, and reconciliation mismatches. Sandbox only: no OIDC, no signed snapshot.

**Fuel** quantity + price + total + odometer + invoice + receipt + source + verified + payment + correction + reconciliation + variance; actual + estimated + inferred + conditional + unknown. **Odometer** + engine hours + source + verified + correction. `reconcile_fuel` domain helper implements conditional tank + cost + variance; API route uses recorded verified totals when available + explicitly outputs unknown; not invent.

## Maintenance + component + tire + brake + mechanical + service + inspection + work + invoice + payment + financial + correction

```http
GET  /v1/maintenance/service-roster
GET  /v1/maintenance/vehicles/{id}
GET  /v1/maintenance/vehicles/{id}/components
POST /v1/maintenance/components
GET  /v1/maintenance/components/{id}
GET  /v1/maintenance/components/{id}/history
GET  /v1/maintenance/components/{id}/tire
GET  /v1/maintenance/components/{id}/brake
GET  /v1/maintenance/components/{id}/conditional-life
POST /v1/maintenance/inspections
POST /v1/maintenance/service-events
POST /v1/maintenance/tire-events
POST /v1/maintenance/brake-events
POST /v1/maintenance/fuel
POST /v1/maintenance/odometer-readings
POST /v1/maintenance/corrections
GET  /v1/maintenance/exceptions
POST /v1/maintenance/work-orders
GET  /v1/maintenance/work-orders
GET  /v1/maintenance/work-orders/{id}
PATCH /v1/maintenance/work-orders/{id}
POST /v1/maintenance/work-orders/{id}/approve
POST /v1/maintenance/work-orders/{id}/schedule
POST /v1/maintenance/work-orders/{id}/start
POST /v1/maintenance/work-orders/{id}/complete
POST /v1/maintenance/work-orders/{id}/cancel
POST /v1/maintenance/work-orders/{id}/defer
POST /v1/maintenance/invoices
GET  /v1/maintenance/invoices
POST /v1/maintenance/invoices/{id}/verify
POST /v1/maintenance/invoices/{id}/dispute
```

Conditional schedule fields + inspection + service + replacement + rotation + measured value + condition + policy + OEM + evidence + verified + source + corrected + reason + actor + approval + version + cost + safety + responsibility + inspection + release + review + correction + reversal + audit. **Tire + brake** outputs pressure + temperature + tread + pad + rotor + disc + caliper + fluid + wear + inspection + replacement + rotation + conditional + safety + unknown + cost + source + verified. No AI + hardware + conductor + invoice + inference → verified mechanical + safety + revenue + payment + accounting + replacement + release + inspection + certification. No raw personal + private + production + payment + secret.

## Accounting + financial controls + reconciliation + audit + period + reversal + source

```http
GET  /v1/accounting/accounts
POST /v1/accounting/journals
GET  /v1/accounting/journals
GET  /v1/accounting/journals/{id}
POST /v1/accounting/journals/{id}/reverse
GET  /v1/accounting/trial-balance
GET  /v1/accounting/reconciliation
POST /v1/accounting/invoices/{invoice_id}/post
GET  /v1/financial-controls
```

Balanced double-entry integer + currency + source + idempotency + immutable + reversal + period + permission + approval + separation + duplicate + invoice + variance + payment + settlement + allocation + revenue + expense + accrued + verified + reconciliation + correction + reversal + version + evidence + audit + policy + period + responsibility. Conditional maintenance invoice posting uses `verified + approved_by`, total minor, balanced Dr expense / Cr accounts payable according to simplified prototype policy; **tax + capital + accrual + inventory + revenue recognition + actual payment + procurement + external accounting + period + legal + tax + policy need verified accounting**; invoice `payment_status=paid` doesn't itself verify payment + reconciliation. `source_type + source_id + event_type` duplicate rejected; original not edited; reversal creates new balanced journal. **No AI posting + payment + approval + reconciliation + period + correction + safety + revenue + verification.**

## Conditional scheduled reservation + ticket + QR + payment + booking + cancellation + refund + no-show + walk-on

```http
POST /v1/scheduled/trips
GET  /v1/scheduled/trips
GET  /v1/scheduled/trips/{id}/seats
GET  /v1/scheduled/trips/{id}/live-buses
POST /v1/scheduled/reservations/hold
GET  /v1/scheduled/reservations/{id}
POST /v1/scheduled/reservations/{id}/pay
POST /v1/scheduled/reservations/{id}/checkout
GET  /v1/scheduled/bookings
GET  /v1/scheduled/bookings/{id}
POST /v1/scheduled/bookings/{id}/cancel
POST /v1/scheduled/bookings/{id}/reissue
POST /v1/scheduled/bookings/{id}/no-show
POST /v1/scheduled/ticket-scans
POST /v1/ticket-scans
POST /v1/scheduled/payment/webhooks/{provider}             NOT IMPLEMENTED
```

Server checks scheduled + capacity + seat + state + expiry + active + ownership + amount + currency + payment + price + fare + discount + tax + source + permission + trip + stop + evidence + version + policy + responsibility + verified + conditional + correction + reversal + reconciliation + audit. `hold_expires_at`; `held`; `confirmed`; `checked_in`; `completed`; `cancelled`; `refunded`; `no_show`; `expired`; `walk_on`. `held` + `confirmed` + `checked_in` block seat; expired release; no-overbooking tested. Conditional QR `credential` signed + version + current status + revocation + reissue + trip + seat + scan + check + expiry + replay + wrong + duplicate + correction + audit; raw credential intentionally omitted from event raw + logs + report. Reissue + cancel + refund + correction + reversal + reconciliation + human + policy + verification. 

**Payment sandbox** `POST pay` requires `payment_reference` starting `sandbox-`, server amount + currency + state + expiry + idempotency; no real provider + external verified webhook + real card + raw card + CVV + production + PCI + refund policy + disputes + settlement + provider + tax + verified + reconciliation + responsibility + policy + approval + legal. Conditional accounting revenue + reversal created in sandbox for paid scheduled test + cancel; real payment requires verified provider + reconciliation + period + legal + tax + revenue + verification + approval.

## Conditional AI + versioned report + human correction + approval + review + evaluation

```http
POST /v1/ai/assist
POST /v1/trips/{trip_id}/ai-report
GET  /v1/trips/{trip_id}/ai-report/readable
POST /v1/trips/{trip_id}/audit-report/draft
GET  /v1/trips/{trip_id}/audit-report
POST /v1/ai/reports/draft
GET  /v1/ai/reports/{report_id}
POST /v1/ai/reports/{report_id}/review
POST /v1/ai/reports/{report_id}/correct
POST /v1/ai/reports/{report_id}/approve-final
POST /v1/reports/{report_id}/snapshot
GET  /v1/reports/{report_id}/snapshot/{snapshot_id}/verify
GET  /v1/reports/{report_id}/snapshots
POST /v1/maintenance/ai-report
POST /v1/maintenance-tablet/ai-report
POST /v1/efficiency/reports/draft
POST /v1/maintenance/ai-report...
```

`POST /v1/ai/assist` kinds `trip`, `maintenance`, `fleet`, `efficiency`, `financial`, `maintenance_report`, `service_roster`, `fleet_efficiency`. Local provider uses verified backend reads + evidence + deterministic checks + no external model + no hallucination; output schema fields `conditional`, `measured`, `conductor_reported`, `invoice_verified`, `estimated`, `inferred`, `conditional`, `verified`, `allocated`, `unknown`, `disputed`, `corrected`, `final`, `evidence`, `contradictions`, `unknown`, `confidence`, `source`, `version`, `policy`, `review`. Conditional recommendation + not conclusion + safety + payment + revenue + accounting + mechanical + inspection + verification + qualified + human + review + correction + reversal + responsibility + evidence + source + policy + version + reproducibility + evaluation + audit + retention + accuracy + drift + prompt injection + permission + privacy + scope + output + correction + approval + disclaimer. Review action `accept`, `reject`, `correct`, `defer`, `approve_final`, `add_investigation_finding`; appends new version + original + correction + reason + evidence + reviewer + approval + source + version + timestamp; no silent + retroactive + AI + policy + responsibility + verification + reconciliation + safety + payment + accounting + release + inspection + review + correction + version + audit + retention + evidence + source + responsibility + verification + approval + policy + qualified + human + review + version + correction + reversal + responsibility + verification.

`POST /v1/executive/ask` answers a CEO question from live read-only data: the question is matched to a fixed tool catalog (`routes_today`, `revenue`, `maintenance`, `fleet`, `bookings`, `finance`), and the answer is phrased only from what those deterministic queries returned. Response: `answer`, `lines`, `evidence` (`tools`, `sources`, `counts`, `generated_at`, `read_only`), `unknowns`, `confidence`, `read_only`, `not_decisions`, `suggestions`. It cannot approve, post or pay; unrecorded data stays unknown ("Not recorded"), never zero. Role-gated (`ceo`, `executive`, `fleet_manager`, `finance`, `auditor`) and every question is audited. The standalone chat UI is `apps/executive` at `/executive/` (text + browser voice input); a Telegram/WhatsApp channel can call the same endpoint later.

Optional LLM layer: with `BUS_FLEET_LLM_PROVIDER` set, an OpenAI-compatible model routes the question to the same tool catalog and phrases the answer from the tool results. Providers: `deepseek` (`DEEPSEEK_API_KEY`, `DEEPSEEK_MODEL`, `DEEPSEEK_BASE_URL`) or `ollama` for a free local model (`LLM_MODEL` default `qwen2.5:1.5b`, `LLM_BASE_URL` default `http://127.0.0.1:11434/v1`); any other provider uses `LLM_API_KEY` + `LLM_BASE_URL` + `LLM_MODEL`. The model never receives database access, unknown tool names are discarded, the deterministic tool `lines` are always returned alongside the prose, and any provider failure falls back to the local rules engine.

`POST /v1/channels/telegram/webhook` is the Telegram channel for the CEO assistant (see `TELEGRAM.md`): it accepts Telegram update JSON, whitelists chat IDs in live mode, answers via the same read-only assistant, audits the question, and returns the reply (or `dry_run`/`sent` metadata). `GET /v1/channels/telegram/status` reports whether the channel is configured without ever returning the token.

`GET /v1/trips/{trip_id}/ai-report/readable?currency=PHP` is the human-readable projection of the assistive AI trip draft used by the Admin AI Report section: labelled sections (Trip, Distance and GPS, Passengers and cash, Trip cost, Financial controls), stopovers table, plain-language findings with severities, recommendations and conditional causes flagged as "investigate, not conclusions", evidence and review status, plus `raw` with the untouched machine record. A missing measurement reads as "Not recorded", never zero; distance is GPS only with the odometer pair shown as a cross-check; the draft carries the same disclaimer and cannot certify or approve anything.

`POST /v1/reports/{report_id}/snapshot` creates a signed immutable snapshot of a report version: the payload is canonicalised, SHA-256 hashed, and signed with HMAC-SHA256. Returns `snapshot_id`, `payload_hash`, `signature`, `signing_key_id`, `signed_at`. Snapshots are immutable (database triggers reject update/delete).
`GET /v1/reports/{report_id}/snapshot/{snapshot_id}/verify` recomputes the HMAC and returns `valid: true/false` plus `signing_key_id` and `signed_at`.
`GET /v1/reports/{report_id}/snapshots` lists all snapshots for a report.
Sandbox signing key is `BUS_FLEET_SANDBOX_TOKEN`; production should use a KMS/HSM-backed key with rotation.

`POST /v1/vehicles/{vehicle_id}/maintenance-plan` creates a condition-based maintenance plan at vehicle onboarding. Fields include bus type, manufacturer, model, year, current odometer/engine hours, last service details, and service intervals (oil change, general service, tire rotation, brake inspection, full inspection). The system computes next due km for each service type from current odometer + interval.

`GET /v1/vehicles/{vehicle_id}/maintenance-plan` returns the current plan for a vehicle.
`GET /v1/vehicles/{vehicle_id}/maintenance-plans` lists all plans for a vehicle.
`PATCH /v1/maintenance-plans/{plan_id}` updates odometer, service details, or notes (e.g., after a service is completed).

`POST /v1/vehicles/{vehicle_id}/maintenance-reminders` creates a service reminder tied to a plan, with due odometer and optional due date. `km_remaining` is computed as `due_odometer_km - current_odometer_km_at_creation`.

`GET /v1/vehicles/{vehicle_id}/maintenance-reminders` lists reminders for a vehicle.
`GET /v1/fleet/maintenance-reminders` lists fleet-wide reminders (optionally filtered by status or type).
`GET /v1/maintenance-reminders/{reminder_id}` returns a single reminder.
`PATCH /v1/maintenance-reminders/{reminder_id}` updates status (pending, acknowledged, completed, overdue, cancelled).

`POST /v1/vehicles/{vehicle_id}/maintenance-schedule-report?currency=PHP` generates an assistive AI maintenance schedule report. Returns labelled sections with km remaining per service type, plain-language findings (e.g., "Oil change: 5,000 km remaining", "Oil change: Due now"), and a summary. All findings are conditional recommendations — a qualified mechanic must review and approve before any work is ordered. Unknown intervals read as "Not recorded", never zero.

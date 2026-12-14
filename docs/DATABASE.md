# Database + persistence + migration

## Sandbox

SQLite `sandbox.db`, disposable, transactional, foreign keys + busy timeout + thread-safe per-operation connections. Store uses `BEGIN IMMEDIATE` for contended scheduled seat hold + `INSERT OR IGNORE` + unique event + correction + source + reversal ids + check constraints + explicit validation + transactions + append-only source. Reset + seed scripts refuse non-sandbox environments.

**Not implemented in sandbox:** PostgreSQL + PostGIS live + multi-process concurrency + PostgreSQL exclusion + row + tenant + field security + migration test + backup + PITR + restore + full scale. Automated SQLite concurrent last-seat test passes; PostgreSQL production concurrency still needs test.

## Tables

```text
events processed_events outbox-ready audit corrections (event + stopover_corrections + service correction fields + report corrections + journal reversal)
vehicles vehicle_aliases vehicle_current_location location_events trips stopovers
staff trip_assignments
conductor_remittances fuel_records odometer_readings
maintenance_components service_events work_orders invoices
ledger_accounts journals journal_lines accounting_periods
scheduled_trips reservations payments tickets
reports
```

`stopover_corrections` original + corrected + reason + evidence + actor + approval + version. `events` original + corrected source event both remain; correction event references original + source + reason + evidence + version. `journals` original + reversal both remain; `journals` lines aren't edited. `stopovers` current projection can be corrected but original event + correction source + audit remain; rebuild derived from raw + corrected + version. `reports` original version + reviewed version remain; no silent overwrite.

`staff` holds people with backend-assigned `staff_id` (UUID) and optional unique `employee_number`; `role` distinguishes conductor + driver + mechanic + dispatcher + fleet manager + finance + auditor. `trip_assignments` is an append-only assignment record linking `trip_id` + `vehicle_id` + `conductor_id` + `driver_id`; one active assignment per trip, released instead of edited. `vehicle_id` and `staff_id` remain the only internal references; bus_number, fleet_number, plate_number, and employee_number are business keys that can change.

## PostgreSQL + PostGIS production migration

```text
UUID + tenant + operator + source + version + timezone + UTC + retention
PostGIS geometry(Point,4326) + GiST + location event partitioning + route + geofence + map matching + accuracy + ordering
Partial uniqueness + conditional scheduled active seat + `EXCLUDE` for optional segment overlap
Scheduled conditional active reservation uniqueness + transaction `SELECT FOR UPDATE` + serializable + conflict retry + expired hold sweeper + lock order
No-overbooking + seat + trip + stop + segment + source + version checks
Immutable posted ledger + balanced deferred constraint + source unique + period + reversal + correction + audit
Source + raw + normalized + derived + corrected + rebuild + replay checkpoint
Accounting integer + currency + rounding + tax + revenue + allocation + payment + settlement + reconciliation + period + legal + retention + external
JSONB raw + evidence + payload + schema + version + migration + backup + restore + test
```

## Recommended indexes

```text
events(event_id UNIQUE); events(event_type,occurred_at); events(trip_id,occurred_at); events(vehicle_id,occurred_at); events(stopover_id); events(correlation_id); processed_events(consumer,event_id UNIQUE)
vehicles(bus_number_normalized UNIQUE per tenant); vehicle_aliases(kind,alias_normalized UNIQUE per tenant); vehicles(status); vehicles(location)
staff(role,status); staff(full_name); staff(employee_number_normalized UNIQUE per tenant); trip_assignments(trip_id,status); trip_assignments(vehicle_id,status)
location_events(vehicle_id,timestamp); location_events(trip_id,timestamp); location_events(vehicle_id,sequence); location_events(timestamp); current(vehicle_id); GiST location
trips(vehicle_id,started_at); trips(trip_id); trips(conductor_id,started_at); trips(status); trip assignment
stopovers(trip_id,start_time); stopovers(trip_id,stopover_sequence); stopovers(location); stopovers(stopover_type); stopover_corrections(stopover_id,created_at)
maintenance_components(vehicle_id); maintenance_components(component_type); maintenance_components(next_due); maintenance_components(status); maintenance_components(safety); service_events(component_id,performed_at); service_events(vehicle_id,performed_at); service_events(work_order_id); work_orders(vehicle_id,status); work_orders(component_id); work_orders(priority); work_orders(safety); invoices(vendor,invoice_number); invoices(vehicle_id); invoices(work_order_id); invoices(verified); invoices(reconciliation_status); invoices(payment_status); invoices(period)
journals(source_type,source_id,event_type UNIQUE); journals(accounting_period); journals(occurred_at); journals(reversal_of); journal_lines(journal_id); journal_lines(account); journal_lines(vehicle_id); journal_lines(trip_id); journal_lines(component_id); journal_lines(conductor_id); journal_lines(cost_center)
scheduled_trips(scheduled_start); reservations(trip_id,seat_number active); reservations(trip_id,seat_number,start+end optional); reservations(status,hold_expires_at); reservations(customer); reservations(correction); payments(idempotency_key UNIQUE); payments(provider,provider_payment_id UNIQUE per provider); payments(reservation_id); tickets(trip_id,seat_number active); tickets(credential UNIQUE); tickets(status); tickets(checked); tickets(version); reports(type,scope,version); reports(review_status)
```

## Money + time + correction

Integer minor units + explicit currency; no floats. Timestamps UTC; scheduled local + timezone + service date + DST. Unknown null; no unknown→zero; no silent numeric + type + date + correction + reversal + source + legal + retention + accounting + responsibility + verification. No source secret + raw private + PII + CCTV + card + payment + production + test + contamination.

## Backup + migration + recovery

Sandbox disposable reset. Production require versioned additive + reversible + backup + restore + PITR + test + reconciliation + source + event + version + checksum + schema + rollback + canary + migration + period + correction + audit + retention + legal + tenant + data residency + security + approval + runbook.

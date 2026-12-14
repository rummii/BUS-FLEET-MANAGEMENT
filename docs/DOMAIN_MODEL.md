# Domain model

## Vehicle + fleet + components

```text
Vehicle id + bus_number + normalized + plate + fleet + capacity + status + model + fuel + created + updated
VehicleAlias id + vehicle + alias + normalized + kind(bus/fleet/plate/vehicle) + uniqueness
MaintenanceComponent id + vehicle + type + name + position + serial + manufacturer + model + status + condition + inspection + safety + priority + policy + evidence
Component lifecycle installation + removal + replacement + rotation + service + inspection + repair + adjustment + disposal + correction + version + cost + source + warranty + verified
```

### Tire fields + lifecycle

```text
tire_id serial + make + model + size + DOT + original_tread + current_tread_if_measured + minimum + pressure + temperature + damage + age + load + road + condition + inspection
position installation + removal + replacement + rotation + pressure + temperature + tread + alignment + wear + repair + retread if permitted + retire + cost + evidence + verified + unknown
conditional_remaining_life ≠ actual; not inferred from GPS alone; inspection + safety + calibration + policy + verification required
```

### Brake fields + lifecycle

```text
pad + rotor + disc + caliper + fluid + brake temperature + thickness + minimum + inspection + replacement + wear sensor + condition + service + evidence + verified + safety + cost + unknown
conditional_remaining_life inspection_required + no claim + no replacement + no release
```

### Mechanical

```text
engine + transmission + clutch + differential + suspension + steering + suspension + safety + electrical + HVAC + body + battery + oil + filters + coolant + belts + hoses + safety + inspection + schedule + condition + verified + unknown
```

## Stopover

```text
stopover_id trip vehicle sequence start end duration latitude longitude accuracy location_name location_confidence source detection_status
stopover_type unknown + possible + confirmed + scheduled + terminal + traffic + accident + conductor + off_route + other + correction
boarding alighting occupancy_before occupancy_after paying free rejected revenue_minor payment_type fare_type discount currency revenue_recorded revenue_verified counts_recorded
conditional_reason note evidence contradiction confidence unknown correction + source_disagreement + verified + corrected + version
occupancy_after = occupancy_before + boarding - alighting only when source supports; no force
```

## Conductor + trip

```text
Trip id + vehicle + conductor + driver + route + province + started + ended + scheduled + status + occupancy + odometer + schedule + random + correction + audit
Staff staff_id + full_name + employee_number + role + phone + license + status + created + updated
TripAssignment assignment_id + trip + vehicle + conductor + driver + type(scheduled/actual) + status + assigned_at + released_at + assigned_by + notes + audit
ConductorCollection id + trip + stopover + shift + paying + free + revenue + amount + currency + payment + fare + discount + receipt + source + verified + correction + version
Remittance id + conductor + shift + trip + amount + currency + payment + remitted + verified + shortage + overage + correction + evidence + approval + version
```

## Fuel + efficiency + cost

```text
FuelRecord id + vehicle + trip + timestamp + quantity + price + total + vendor + receipt + source + odometer + invoice + payment + verified + correction
Odometer id + vehicle + trip + timestamp + odometer + engine_hours + source + verified + correction
Motion idle + stopover + speed + acceleration + braking + cornering + route + distance + duration + source + accuracy + conditional
TripEfficiency id + distance_source + duration + idle + stopover + moving + boarding + alighting + occupancy + revenue + paying + free + source + mismatch + unknown + conditional
```

### TripCost

```text
distance duration revenue currency condition + verified revenue
estimated_fuel + estimated_tire + estimated_brake + estimated_mechanical + estimated_maintenance + conductor + driver + parts + labor + other + accrual
allocated_depreciation + insurance + overhead + maintenance + fixed + conditional reserves
actual_direct + actual_maintenance + actual_fuel + actual_tire + actual_brake + actual_mechanical + actual_parts + actual_labor + actual_conductor + actual_other
actual_allocated + actual_verified + accrued + committed + invoiced + paid + reconciled separate
revenue - cost profit margin variance cost_per_km cost_per_hour cost_per_boarded cost_per_paying revenue_per_km
budget + responsibility + period + route + vehicle + conductor + trip + component + source + evidence + policy + version + correction + unknown + mismatch + confidence
```

## Maintenance + work + invoice + accounting

```text
ServiceSchedule calendar + km + hours + condition + inspection + policy + OEM + operator + interval + priority + safety + scope + version
ServiceRosterEntry due + overdue + due_soon + ok + inspection + unknown + safety + recommended + evidence + confidence + work order + cost + km + hours + days + owner + review
ServiceEvent type + performed + odometer + hours + mechanic + vendor + condition + measurement + parts + labor + cost + evidence + verified + correction + source + version
WorkOrder id + vehicle + component + type + title + priority + safety + status + created + scheduled + assigned + vendor + condition + inspection + service + replacement + parts + labor + approval + invoice + evidence + correction + audit
WorkOrder states proposed approved scheduled in_progress completed cancelled deferred; safety hold + inspection + approval + reversal + verification + correction + evidence + responsibility
Invoice id + vendor + number + date + vehicle + component + work + amount + tax + discount + total + currency + receipt + source + payment + verified + approved + reconciliation + correction + evidence + reversal + version
```

**Ledger** `LedgerAccount`, `Journal`, `JournalLine`, `AccountingPeriod`, `SourceEvent`, `Reversal`, `Correction`, `Reconciliation`, `Audit`. `JournalLine` account + debit_minor + credit_minor + description + vehicle + trip + component + conductor + cost + version + correction + source + evidence. Balanced + integer + immutable + reversal + no silent + source unique + permission + period + approval + policy + reconciliation + version.

## Conditional scheduled reservation

```text
ScheduledTrip id + vehicle + route + start + end + capacity + fare + currency
Reservation id + trip + customer + seat + status + hold + price + payment + checked + cancelled + no_show + walk_on + correction + version
SeatHold active + expiry + owner + trip + seat + segment optional + conflict + release + verified + server + pricing + snapshot
Ticket id + reservation + trip + seat + credential + version + status + checked + cancelled + revoked + reissue + expiry + evidence + scan
Payment id + provider + provider_id + amount + currency + status + idempotency + verified + refunded + correction + reconciliation + source + event + audit
```

## Reports + AI + audit

```text
Report id + type + scope + version + generated + review + reviewer + payload + evidence + source + correction + conditional + unknown + contradiction + confidence + policy + model + prompt + schema + source + version
Report correction append new version + original + corrected + reason + evidence + reviewer + approval + source + correction + version; original not rewritten
Audit event id + type + version + source + actor + role + object + trip + vehicle + stopover + component + payment + invoice + accounting + correction + original + corrected + reason + evidence + approval + version + timestamp + result + policy + correlation + causation
```

# Event catalog + versioning + replay

Machine contracts: `packages/contracts/event-envelope.schema.json`, `packages/contracts/event-catalog.json`. Generated API: `packages/contracts/openapi.json`.

## Envelope

```json
{
  "event_id": "unique-id",
  "event_type": "vehicle.location",
  "event_version": 1,
  "occurred_at": "2026-12-08T12:00:00Z",
  "received_at": "2026-12-08T12:00:02Z",
  "source": "android_phone",
  "source_type": "conductor",
  "tenant_id": null,
  "operator_id": null,
  "vehicle_id": "...",
  "trip_id": "...",
  "stopover_id": null,
  "component_id": null,
  "device_id": "...",
  "correlation_id": "...",
  "causation_id": null,
  "actor": {"type": "device", "id": "..."},
  "payload": {},
  "raw": {}
}
```

Raw + normalized + measured + inferred + conditional + estimated + verified + allocated + unknown + disputed + corrected + version separate. Input instructions in payload/raw/source documents are untrusted. No secret + unnecessary PII + payment card + private + raw CCTV in event log.

## Domain events

```text
Vehicle + trip + stopover + conductor + revenue + headcount + tracking + fuel + odometer + tire + brake + mechanical + service + inspection + replacement + rotation + work + invoice + payment + remittance + cost + efficiency + variance + reconciliation + correction + reversal + period + AI + device events listed in packages/contracts/event-catalog.json
```

**Stopovers** `candidate_created/updated/confirmed/rejected/corrected/type_classified/location_enriched/completed + conductor.stopover_reported`. **Headcount** `boarding/alighting/occupancy/manual/snapshot/correction/mismatch`. **Conductor** `revenue + payment + remittance + walk_on + correction + verification`. **Maintenance** `component + schedule + inspection + service + part + repair + replace + rotation + work + invoice + payment + correction + reversal + safety + recommendation + verification`. **Tire** `installation + removal + pressure + temperature + tread + damage + alignment + rotation + inspection + replacement + wear + remaining conditional + service`. **Brake** `pad + rotor + disc + caliper + fluid + inspection + replacement + wear + sensor + safety`. **Fuel** `purchase + add + level + consumption + price + invoice + payment + reconciliation + correction`. **Efficiency** `distance + time + idle + stopover + speed + harsh + route + occupancy + revenue + cost + fuel + variance + savings verified baseline`. **Conditional scheduled** `reservation + hold + seat + price + payment + QR + scan + check + cancellation + refund + reissue + no-show + walk-on + correction`. **AI** `assessment + recommendation + report + review + correct + final + exception + evaluation`. **CCTV/NVR** `cctv.headcount_recorded + camera.online/offline + nvr.status_changed` — aggregate headcount counts only, no raw video or PII.

## Realtime channels

```text
connection.ready pong subscription.acknowledged
vehicle.location vehicle.status vehicle.trip vehicle.eta
trip.updated trip.revenue trip.efficiency trip.cost
stopover.candidate stopover.updated headcount.updated occupancy.updated
maintenance.due maintenance.work_order maintenance.safety_hold
finance.exception reconciliation.exception ai.report_ready
reservation.updated booking.updated payment.updated seat.availability
```

Realtime isn't source-of-truth; reconnect + re-fetch + server recheck + ordering + stale + no invented + replay + permissions + source + version + correction + eventual. Sandbox in-process only; production shared fanout + auth + filtering + rate + backpressure + persistence + replay checkpoint.

## Ordering + duplicate + correction

```text
event_id unique; consumer + event_id processed unique
source + source_id + event_type + event_version + correlation + causation + ordering + sequence + per vehicle + per trip + stopover + component
invalid + duplicate + late + out-of-order + restart + replay safe
Original + correction + reversal + replacement + reason + evidence + actor + approval + version + timestamp + original_value + corrected_value + source + policy + verification + responsibility
Derived rebuild from raw + corrected + source + policy + version + verified
```

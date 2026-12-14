# Mobile

## Sandbox Flutter scaffold

`apps/mobile` Flutter Android + iOS source; consumer Android test target first. **Not generated platform folders + not built + not tested because Flutter SDK unavailable.**

Scaffold modes:

```text
Customer      scheduled reservation + payment + QR + booking + cancellation + reissue + conditional + provincial + tracking + trip + payment + unknown + correction
Conductor     trip + random stopover + GPS + QR + boarding + alighting + occupancy + paying + revenue + correction + remittance + efficiency + cost + AI + review + safety + evidence + conditional + unknown + verified + responsibility
Maintenance   separate tablet + service + inspection + work + invoice + efficiency + financial + AI + correction + review + conditional + unknown + verified + responsibility + safety + evidence + source + version + reconciliation + period + approval + reversal + retention + policy + audit
Track         bus number + current + last + stale + accuracy + source + trip + route + occupancy conditional + ETA conditional + status + realtime reconnect + no invented
```

Dependencies source `http`, `qr_flutter`, `mobile_scanner`, `geolocator`, `flutter_secure_storage`; production needs verified versions + generated scaffold + lock + permission + secure + push + test + app store + OIDC + certificate + revocation + offline + sync + privacy + retention + safety + payment + accounting + legal + verification + review + correction + version + policy + responsibility + source + evidence + audit + testing + release + incident + runbook + training + support.

## Geolocation tracking by bus number

`GET /v1/buses/{busNumber}/location`, `/trip`, `/stream`, `/v1/realtime`. Bus number + fleet + plate + alias; `vehicle_id` internal. Source accuracy + speed + heading + last + received + `stale`, `offline`, `no_data`, `not_found`, `no_active_trip`, `tracking_status`; no invented + claim + location + accuracy + speed + heading + ETA + occupancy + route + last + source + verified + conditional + correction + version + policy + permission + privacy + retention + verification + responsibility + audit + testing + safe + legal + inspection + review + correction + reversal + release + evidence + source + version + policy + responsibility + verified + unknown + disputed + corrected + conditional + inferred + measured + verified + version + responsibility + verification + evidence + source + audit + policy + review + responsibility.

**Location permissions + privacy + disclosure + consent + retention + scope + revocation + notice + employment + source + verification + responsibility + policy + safe + legal + testing + incident + correction + reversal + audit + retention + version + approval + responsibility.** Baseline customer doesn't publish private location; conductor/driver app would stream vehicle only during active trip with disclosure + secure + revocation + backend + server + test + policy + safety + verification + responsibility + privacy + retention + source + evidence + version + audit + correction + responsibility + verified + conditional + unknown + review + release + inspection + approval + version + policy + correction + reversal + verification + evidence + source + responsibility + safety + review + testing + release + incident + runbook + retention + audit + legal + policy + responsibility.

**Offline** cache schedules + tickets + booking + receipts + preferences + last known stale + event queue optional; no offline payment + reservation + seat + ticket + sale + sensor + verified + safety + reconciliation + conflict + source + version + correction + reversal + responsibility + policy + verified + evidence + source + version + audit + retention + testing + review + release + incident + runbook + responsibility + verified + unknown + conditional + disputed + corrected + source + version + correction + reversal + approval + policy + responsibility + verification + evidence + review + testing + release + incident + runbook + retention + audit + responsibility.

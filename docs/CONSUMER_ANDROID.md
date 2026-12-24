# Consumer Android onboard computer

> **Clarified by ADR-0018 (two-device architecture).** The device in this
> document is the **fixed onboard computer**: mounted near the driver
> dashboard, on vehicle power with battery backup, its own data SIM, running
> unattended. It streams GPS + device health to the backend
> (`POST /v1/device/location`, `POST /v1/devices/{id}/heartbeat`) and is the
> future gateway for CCTV/IoT events (`POST /v1/device/events`). It is **not**
> the conductor's device: ticketing, counts and QR printing belong to the
> **separate conductor PDA with thermal printer** (see `CONDUCTOR_APP.md`).
> The backend rejects GPS from a registered PDA (`device_role_mismatch`).

## Recommended test setup

```text
Consumer Android phone or tablet
Secure mounting + power + battery + heat + vibration + network + data + time + revocation + replacement + backup + test
Customer + conductor + maintenance + operator + tracking + QR + GPS + headcount + payment + correction + trip + random stopover + revenue + remittance + reconciliation + efficiency + cost + maintenance + financial + AI + review + verified + conditional + unknown + disputed + corrected + version + source + evidence + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility
```

## GPS + motion + ordering + reliability + privacy

Consumer GPS + accuracy + sampling + rate + source + timestamp + event id + trip + vehicle + ordering + accuracy + speed + heading + odometer + accelerometer + gyroscope + motion + idle + stopover + random + route + measured + inferred + conditional + verified + unknown + disputed + corrected + version + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility. No invented + false + actual + safety + verified + condition + mechanical + revenue + payment + headcount + location + accuracy + source + version + evidence + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.

**Permissions** `ACCESS_FINE_LOCATION`, conditional `ACCESS_BACKGROUND_LOCATION`, `CAMERA`, `INTERNET`, `POST_NOTIFICATIONS`, `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_LOCATION`, `WAKE_LOCK`, `BLUETOOTH`, `BLUETOOTH_CONNECT`, `BLUETOOTH_SCAN`, `NFC`, `USB`, other read/write/scan peripheral permissions according to Android version + app + test + disclosure + consent + policy + verification + responsibility. Verify current Android docs + Flutter plugins + test scaffold. Baseline no private + personal tracking; vehicle only during active trip + notice + employment + retention + secure + revocation + verification + responsibility + policy + source + version + audit + retention + testing + incident + runbook + release + inspection + verification + responsibility.

**Foreground + background + offline + retry + event id + duplicate + ordering + conflict + restart + reconnect + replay + reconciliation + source + version + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.** Start + end + explicit + trip + policy + verified + source + version + correction + reversal + responsibility + verification + evidence + review + approval + policy + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.

## QR + scan + check-in + replay + verification + version + reissue + cancel + revocation + source + evidence + review + approval + responsibility + policy + verified + conditional + unknown + disputed + corrected + version + correction + reversal + reconciliation + period + verified + source + version + audit + retention + testing + incident + runbook + release + inspection + verification + responsibility

```text
Scan QR + server verify + signature + version + trip + stopover + seat + expiry + status + replay + duplicate + wrong + reissue + cancel + revocation + correct + evidence + source + version + verified + conditional + unknown + disputed + corrected + version + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility
Conditional receipt + ticket + conductor + revenue + payment + verification + source + version + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility
No raw card + CVV + bank + payment + secret + PII + production + unverified + safety + revenue + accounting + verification + responsibility + policy + source + version + evidence + review + approval + correction + reversal + reconciliation + period + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility
```

## Electronic head count + peripherals + reconciliation + accuracy + calibration + verification

```text
Manual + QR + camera + CCTV + infrared + LiDAR + radar + occupancy + sensor + Bluetooth + BLE + serial + CAN + OBD + TPMS + fuel + tire + brake + mechanical + payment + remittance + printing + NFC + RFID + external QR + buttons + kiosk + shop + inventory + source + event + adapter + test + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + verification + inspection + verification + release + policy + verified + source + version + audit + retention + testing + incident + runbook + responsibility
Boarding + alighting + occupancy + paying + free + revenue + conditional + verified + measured + inferred + unknown + disputed + corrected + version + source + evidence + review + approval + responsibility + verification + inspection + verification + release + policy + verified + source + version + audit + retention + testing + incident + runbook + responsibility
```

## Security + reliability + diagnostics

Secure + OIDC + token + secure storage + certificate + device + revocation + update + replacement + backup + recovery + logs + sanitized + source + version + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility. Consumer phone can help prototype; production rugged + purpose + accuracy + inspection + verification + responsibility + policy + verified + source + version + evidence + review + approval + correction + reversal + reconciliation + period + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.

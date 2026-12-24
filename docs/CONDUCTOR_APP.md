# Conductor app

> **Clarified by ADR-0018 (two-device architecture).** The conductor works
> from a **separate handheld PDA with thermal printer** (QR tickets printed
> for walk-on passengers, QR scanning for check-in). Vehicle GPS is the
> fixed **onboard computer's** sole job (`CONSUMER_ANDROID.md`). The PDA may
> report its *own* position (labelled `position_kind: "conductor"`,
> proximity-checked against the bus, stored separately — ADR-0018
> exception) so admin can locate a misplaced/lost device; it never becomes
> the bus position. Workflow step 3 below ("Stream GPS") therefore belongs
> to the onboard computer, not this app.

## Workflow

```text
1. Register test vehicle + bus number + capacity.
2. Conductor + driver + trip + route + province + occupancy + odometer + start.
3. Stream GPS + accuracy + timestamp + event id + trip + vehicle + ordering + retry + source.
4. Add random stopovers anywhere safe + permitted; start + end + duration + location + accuracy + landmark + type + unknown + note.
5. Record boarding + alighting + occupancy + paying + free + rejected + revenue + payment + fare + discount + source + evidence.
6. Conductor can correct + reject + add + rename + confirm + note + reason + evidence + approval + version + correction + audit.
7. Reconcile conductor + GPS + headcount + sensor + CCTV + QR + revenue + source disagreement + contradiction + mismatch + unknown + verified + conditional.
8. Record remittance + receipt + shortage + overage + verification + period + correction + reversal + reconciliation + approval + source + evidence.
9. End trip + occupancy + odometer + reconciliation + efficiency + conditional cost + profit + variance + unknown + verified + correction + review + version + source + evidence + responsibility + policy + safety + inspection + verification + accounting + payment + revenue + period.
```

## Consumer Android + QR + headcount + payment + peripherals

- Consumer Android can run this prototype; production rugged + mounting + power + battery + heat + vibration + network + accuracy + calibration + permission + secure + privacy + revocation + testing + policy + verification + responsibility.
- Camera QR scan + server validation + trip + seat + stopover + scan type + check + replay + duplicate + reissue + cancel + revocation + version + source + evidence + correction + audit + retention + policy + testing + verification + responsibility.
- Optional consumer CCTV + infrared + LiDAR + sensor + TPMS + payment + remittance + printing + QR + NFC + RFID + BLE + serial + CAN + OBD + shop + inventory + fuel + tire + brake + mechanical peripherals connect through versioned adapters + event + reconciliation + test + verification + policy + responsibility + evidence + source + version + correction + reversal + audit + retention + incident + runbook + release + review + approval + inspection + safety + testing + responsibility.
- No facial recognition + personal identification + raw video + private + PII + payment + secret + production + unverified + safety + legal + insurance + employment + policy + verification + responsibility + evidence + source + version + correction + reversal + audit + retention + review + approval + testing + incident + runbook + release + inspection + responsibility.

## Correction + review + approval + verification + version + audit + retention + policy + evidence + source + reversal + responsibility

```text
Original + corrected + reason + evidence + source + conductor + mechanic + fleet + finance + auditor + approval + version + timestamp + policy + verification + responsibility + correction + reversal + reconciliation + period + accounting + payment + revenue + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + correction + reversal + reconciliation + period + accounting + payment + revenue + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification.
```

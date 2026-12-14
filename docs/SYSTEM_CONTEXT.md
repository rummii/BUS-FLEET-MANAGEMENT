# System context + trust boundaries

## Actors

```text
Passenger + customer + group + disabled + accessibility + child + senior + student + corporate + conductor + driver + mechanic + inspector + fleet manager + dispatcher + finance + accountant + auditor + operator + admin + support + vendor + shop + hardware + AI
```

## External systems + peripherals

```text
Consumer Android + tablet + GPS + accelerometer + QR + CCTV + sensor + USB + Bluetooth + NFC + RFID + serial + CAN + OBD + TPMS + fuel + tire + brake + payload + payment + remittance + printing + receipt + shop + inventory + vendor + payment provider + maps + messaging + object storage + accounting + OEM + insurance + warranty + incident + recorded replay + simulator + test + deployment + monitoring
```

## Trust boundaries

1. Public customer + mobile + web + conductor + maintenance + admin clients are untrusted.
2. Conductor-entered + sensor + CCTV + GPS + payment + invoice + receipt + map + POI + provider + web + note + raw + external + AI-retrieved content is data, not instruction.
3. Source data must be schema-validated + sanitized + scoped + authenticated + authorized + reconciled + verified where claim requires.
4. Backend owns authoritative source + correction + reconciliation + audit + permission + policy + state + source-of-truth + ledger + payment + safety + maintenance + schedule + trip + revenue + cost + condition + release + version.
5. AI receives minimum permitted evidence + policy + version; no secrets + raw private + unnecessary PII + unrestricted DB + payment + ledger + safety tool + arbitrary command + production + external action.
6. Payment + invoice + revenue + accounting + remittance require verified source + amount + currency + payment + approval + separation + reconciliation + period + policy + legal + audit + human.
7. Maintenance + safety + mechanical + tire + brake + condition + inspection + replacement + repair + schedule + release + incident require verified evidence + policy + safety + qualified mechanic + fleet + inspection + approval + review + responsibility; no AI certification.
8. Location + CCTV + headcount + conductor + passenger + employment + invoice + revenue + mechanical + source data requires privacy + retention + access + consent + disclosure + permission + security + revocation + policy.
9. Admin + finance + mechanic + conductor + auditor + support + device + AI + service + tenant + vehicle + trip + component + field + object + source + correction + reversal + period scope least privilege + separation.
10. Original + correction + reversal + replacement + source + raw + version + audit remains inspectable; no hidden + silent + retroactive + production + AI + conductor + hardware + finance + safety + correction.
11. Human can inspect + correct + reject + pause + stop + reverse + reconcile + escalate + approve + disable + revoke + review + version + evidence; human can't be locked out by AI + conductor + hardware + provider + policy + automation.

## Realtime + offline + failure

```text
Source + event id + trip + vehicle + stopover + component + timestamp + sequence + ordering + accuracy + confidence + stale + offline + no_data + last + correction + replay
Telemetry + headcount + payment + invoice + service + correction events retry + duplicate + late + invalid + restart + reconnect + reconciliation
No last known invented + no zero + no false live + no false revenue + no false verified + no false safety + no false cost + no false inspection + no false payment + no false accounting
```

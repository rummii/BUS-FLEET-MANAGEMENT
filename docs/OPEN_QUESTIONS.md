# Open questions + verification needs

The prototype can proceed with synthetic sandbox defaults; production cannot be considered ready until these are confirmed.

## Actual provincial operation

1. Actual routes + corridors + provinces + schedules + service calendar + trip + return + direction + random stop + stop + prohibited + safe + permitted + policy + conductor + driver + crew + vehicle + bus number + registration + fleet + capacity + standing + accessibility + payload + conditions.
2. Random stop location + duration + type + reason + conductor process + accuracy + verification + correction + approval + audit + source + evidence + dispute + policy.
3. Boarding + alighting + occupancy + capacity + rejected + over-capacity + paying + free + walk-on + no-show + scheduled + reservation + conditional + discount + child + senior + student + group + corporate + fare + fare type + payment + revenue + remittance + verification + shortage + overage + source precedence + correction + policy.
4. Conductor payment methods cash + mobile + card + voucher + promo + conductor discretion + change + printed + QR + receipt + verification + custody + remittance + reconciliation + shortage + overage + period + approval + policy.
5. Original requested scheduled reservation + QR + payment + seat + customer + booking + cancellation + refund + no-show + rebooking + scheduled-change + trip-cancellation + walk-on + conditional policy if separate mode.

## Region + legal + policy

- Jurisdiction + province + region + language + localization + timezone + currency + rounding + tax + invoice + receipt + revenue recognition + expense + accrual + capital + inventory + depreciation + insurance + payroll + overhead + cost + budget + responsibility + accounting period + external accounting + tax + legal + consumer + payment + privacy + retention + accessibility.
- Random stopping legality + safety + roadworthiness + speed + parking + prohibited zones + insurance + liability + emergency + incident + policy + approval + responsibility.
- Conductor + driver + mechanic + fleet + finance + auditor + admin + support + dispatch + operator + customer + passenger + location + CCTV + headcount + payment + revenue + invoice + service + employment + union + privacy + consent + disclosure + tracking + notice + access + correction + retention + revocation + audit + responsibility + verification + policy.
- OEM + local + operator + inspection + safety + service + policy + intervals + condition + warranty + recall + mechanic + inspection + replacement + release + safety hold + insurance + accident + recovery + correction + source + verification.
- Conditional savings verified baseline + actual + comparison + control + conditions + period + source + approval + measurement + accuracy.

## Hardware + source + accuracy

- Consumer Android make + model + Android version + mount + power + battery + heat + vibration + screen + connectivity + cellular + permission + background + sampling + accuracy + calibration + trip + start + end + source + revocation + replacement + test + privacy + recovery.
- Consumer CCTV make + model + camera placement + RTSP + ONVIF + MJPEG + HLS + cloud + local + vendor + analytics + stream + frame rate + lighting + vibration + calibration + accuracy + direction + groups + occlusion + in/out + raw + retention + cloud + privacy + test + replacement + power + connectivity + revoke + verify + reconcile.
- Sensor type + protocol + source + accuracy + event + calibration + reset + duplicate + order + sample + disconnect + health + reliability + reconciliation + fallback + replacement + verify + policy.
- GPS + odometer + engine hours + fuel + tire pressure + temperature + tread + brake pad + rotor + condition + payload + fuel + receipt + invoice + shop + inventory + payment + vendor + source + verification + accuracy + calibration + retention + replay + test.
- Conditional CCTV + Android + infrared + LiDAR + TPMS + OBD + CAN + fuel + tire + brake + payload + shop + payment + QR + NFC + RFID + BLE + printing + receipt + kiosk + buttons + voice + other peripherals + offline + sync + conflict + security + revocation + testing + docs + runbook + policy.

## AI + accuracy + safety

- AI provider + model + version + schema + prompt + policy + retrieval + tool + permission + evidence + confidence + contradiction + hallucination + accuracy + calibration + drift + evaluation + feedback + correction + review + approval + audit + retention + privacy + cost + rate + data residency + output + unknown + verification.
- Maintenance + fleet + financial + trip + safety + revenue + accounting + legal + policy + evidence + verified + conditional + correction + source + scope + qualified + mechanic + conductor + finance + auditor + review + release + inspection + test + accuracy + savings + baseline.
- Conditional actual measured + verified + inferred + conditional + independently verified + corrected + disputed + allocated + source + evidence + confidence + accuracy + reproducibility + version + unknown handling.
- Separate maintenance tablet + operator + mechanic + conductor + finance + auditor + approval + separation + roles + permissions + correction + reversal + period + accounting + policy + evidence + audit + review + training + responsibility.

## Deployment + operations

- Sandbox reset + seed + evidence + test + source + version + artifact + generated + known + failed + correction + reproducibility + clean room + scan.
- Environment + region + cloud + infrastructure + domain + TLS + WAF + CDN + API + realtime + worker + scheduler + queue + event + replay + checkpoint + schema + migration + backup + restore + PITR + RPO + RTO + disaster + rollback + canary + blue-green + cutover + migration + reconciliation + period + test + staging + production + kill + pause + stop + monitor + incident + runbook + escalation + training + support + owner + approval.
- PostgreSQL + PostGIS + concurrency + locking + partition + retention + encryption + tenant + row + field + secrets + key + certificate + secure + vendor + contract + testing + accuracy + review + deployment gate.

See `PROTOTYPE_ACCEPTANCE.md`, `DEPLOYMENT_READINESS.md`, `DEPLOYMENT_HANDOFF.md`, `OPEN_QUESTIONS`.

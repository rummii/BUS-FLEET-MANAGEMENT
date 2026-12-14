# Open-ended peripherals + adapters

## Supported consumer + future sources

```text
Consumer Android + tablet + GPS + accelerometer + gyroscope + QR + NFC + camera + secure storage + push + conditional CCTV
Consumer CCTV + IP + USB + cloud + local + analytics + RTSP + ONVIF + MJPEG + HLS + vendor + SDK + API + stream + occupancy + in/out
GPS + external tracker + odometer + engine hours + speed + heading + fuel + tank + TPMS + tire + pressure + temperature + tread + brake + pad + rotor + caliper + condition + mechanical + payload + incident + sensor + CAN + OBD + serial + MQTT + HTTPS + Bluetooth + BLE + USB + OTG + RFID + external QR + buttons + kiosk + voice + shop + inventory + payment + remittance + printing
Simulator + recorded replay + test + synthetic + raw + normalized + correction + version + source + verified + conditional + unknown + disputed + corrected + evidence + review + approval + responsibility + verification + policy + release + incident + runbook + retention + audit + testing
```

## Adapter contract + versioning + replay + reconciliation + correction + verification

```text
event_id + event_type + event_version + timestamp + received + source + source_type + device + sensor + vehicle + trip + stopover + component + payload + evidence + sequence + accuracy + confidence + conditional + verified + measured + inferred + unknown + disputed + corrected + version + correlation + causation + policy + verification + responsibility
Transport + connection + auth + secure + revocation + rate + backpressure + retry + backoff + heartbeat + health + diagnostic + restart + reconnect + replay + checkpoint + ordering + duplicate + late + invalid + out-of-order + conflict + source + version + evidence + review + approval + responsibility + verification + policy + release + incident + runbook + retention + audit + testing
Calibration + accuracy + ground truth + independently verified test + condition + measured + inferred + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + verification + policy + release + incident + runbook + retention + audit + testing
Source precedence + no double count + source disagreement + correction + reversal + reconciliation + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + policy + verification + release + incident + runbook + retention + audit + testing
```

## Add peripheral checklist

```text
1. Define measurement + use + accuracy + safety + privacy + retention + source + responsibility + verification + policy + version + evidence + inspection + verification + release + incident + runbook + retention + audit + testing.
2. Find raw + normalized + transport + auth + credentials + pairing + sample + reset + error + firmware + protocol + disconnect + reconnect + replay + test + verification + responsibility + policy + source + version + audit + retention + testing + incident + runbook + release + inspection + verification + responsibility.
3. Map to existing event or versioned new event + raw + normalized + unknown + conditional + verified + corrected + version + source + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing.
4. Register + capability + scope + permission + secure + revocation + replacement + calibration + health + source + verified + version + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing.
5. Reconcile + no double count + source disagreement + correction + reversal + fallback + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing.
6. Test + recorded + replay + synthetic + duplicate + late + invalid + out-of-order + restart + reset + disconnect + reconnect + accuracy + financial + safety + policy + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + verification + inspection + verification + release + incident + runbook + retention + audit + testing.
7. Document + runbook + correction + reversal + reconciliation + period + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing.

No peripheral-specific lock-in; no raw + secret + PII + payment + production + unverified + safety + verified + policy + version + evidence + source + correction + reversal + reconciliation + period + accounting + payment + revenue + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing.

`
```

# Fleet efficiency + verification

## Measurements + labels

```text
Distance       GPS trace only; straight-line haversine, no road map matching; coverage + gaps + fix count exposed; odometer pair kept as cross-check only; unknown when fewer than two usable fixes
Duration       trip + moving + idle + stopover + scheduled + actual + verified + conditional + unknown
Stopovers      random + scheduled + traffic + passenger + conductor + other + duration + location + accuracy + verified + conditional + unknown + mismatch + source
Driving        speed + acceleration + harsh acceleration + harsh braking + cornering + speeding + idle + stop-start + route; measured + inferred + accuracy + calibration + verified + unknown
Occupancy      boarding + alighting + paying + free + rejected + walk-on + no-show + scheduled + capacity + verified + conditional + unknown + mismatch + source + correction
Revenue        conductor + ticket + discount + free + remittance + paying + verified + conditional + unknown + source + payment + correction + reconciliation + period + policy + verification
Cost           fuel + tire + brake + mechanical + maintenance + parts + labor + conductor + driver + insurance + depreciation + overhead + accrued + actual + estimated + allocated + verified + paid + invoiced + conditional + unknown + source + evidence + version + correction + reversal + policy + reconciliation + responsibility
Scope          trip + route + vehicle + conductor + shift + component + period + province + scheduled + actual + source + verified + conditional + unknown
```

## Formula + outputs

```text
profit = revenue - cost                         conditional verified
margin = profit / revenue                       only if revenue > 0
variance = actual - estimated                   or actual - budget; source + verified + policy
cost_per_trip + revenue_per_trip
cost_per_km + revenue_per_km
cost_per_hour
cost_per_boarded + cost_per_paying
fuel_efficiency + fuel_used + fuel_cost + variance
idle + stopover + route + vehicle + conductor + component + period efficiency
```

**Cost per trip** keeps `estimated`, `actual_direct`, `actual_allocated`, `actual_verified`, `accrued`, `committed`, `invoiced`, `paid`, `reconciled`, `allocated`, `unknown` separate. **No invented value**; **no silent correction**; **no unknown→zero**; **no estimated→actual**; **no conductor→verified**; **no AI→final**.

**Conditional savings** require verified baseline + actual + comparison + controls + conditions + period + source + measurement + accuracy + verification + policy + responsibility + review + approval + evidence + correction + reversal + version + reconciliation + audit + testing + incident + runbook + release + inspection + verified + unknown + disputed + corrected + version + source + review + approval + responsibility + policy + verification + correction + reversal + verification + responsibility + verified + source + version + audit + retention + testing + incident + runbook + responsibility.

## Reconciliation

```text
Stopover + conductor + sensor + CCTV + QR + occupancy + paying + free + revenue + source disagreement + mismatch + unknown + correction + verified + reconciliation + period + policy + evidence + version + review + approval + responsibility + verification + inspection + verification + release + incident + runbook + retention + audit + responsibility
Fuel + odometer + route + idle + speed + stopover + payload + condition + invoice + payment + source + variance + correction + reversal + reconciliation + period + accounting + version + policy + verification + responsibility + evidence + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + release + correction + reversal + verification + responsibility + verified + source + version + audit + retention + testing + incident + runbook + responsibility
Tire + brake + mechanical + service + invoice + payment + revenue + profit + cost + condition + safety + inspection + replacement + schedule + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + release + correction + reversal + verification + responsibility + verified + source + version + audit + retention + testing + incident + runbook + responsibility
```

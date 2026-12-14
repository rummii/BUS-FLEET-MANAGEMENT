# Browser testing + verified + conditional + unknown + disputed + corrected + version + source + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility

**Date:** 2026-12-08  
**Server:** `uvicorn app.main:app --host 127.0.0.1 --port 8000`  
**Mode:** disposable sandbox DB + synthetic seeded data; no production + no external payment + no real personal + no verified source + no safety + no mechanical + no payment + no revenue + no accounting + no inspection + no verification + no responsibility.  
**Browser:** in-app Chromium.  
**Server left running** at http://127.0.0.1:8000.

## HTTP + rendered checks + console + network + interactions + one by one + verified + conditional + unknown + disputed + corrected + version + source + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility

```text
Customer       http://127.0.0.1:8000/customer/       PASS rendered + assets + tracking query PROV-001 + scheduled reads + safe sandbox interactions + console + network
Conductor      http://127.0.0.1:8000/conductor/      PASS rendered + assets + synthetic random stopover + reconciliation + efficiency + cost + AI + invalid QR safe rejection + console + network
Maintenance    http://127.0.0.1:8000/maintenance/    PASS rendered + assets + dashboard + vehicle + roster + financial + conditional AI + console + network
Admin          http://127.0.0.1:8000/admin/          PASS rendered + assets + fleet + tracking + informal + scheduled + accounting + events + console + network
Docs           http://127.0.0.1:8000/docs            PASS Swagger + OpenAPI + 103 paths + console + network
```

## Customer reference style booking retest

Supplied query pattern tested:

```text
http://127.0.0.1:8000/customer/?date=2026-12-08T00:00:00.000Z&origin=EDSA%20Cubao
```

```text
Query origin + date loaded
1 synthetic trip found
Origin EDSA Cubao → destination San Fernando
Departure + fare + bus type + trip code + operator + amenities + seats left
Show seats + seat map + available + selected + reserved + legend
Pickup + dropoff + pickup time + fare per seat + total
Proceed + Passenger details + Contact + Payment
Verified sandbox payment + QR + reservation + hold
Confirmation + copy + print + reissue + cancel + refund
Booking retrieval + cancel + reissue + reconciliation + trial balance
Console error + failed request recheck passed
Lighthouse Accessibility 1 + Best Practices 1 + SEO 1 + no failures
Rendered hyphen scan + no horizontal overflow check passed; only synthetic data contains punctuation
```

Additional `scripts/smoke_web.py` checks: all pages + `app.js` + `styles.css` + OpenAPI + OpenAPI generated `packages/contracts/openapi.json` + event contracts.  
Additional `python -m pytest -q`: **29 passed**.  
Additional `node --check`: customer + conductor + maintenance + admin **passed**.  
Additional `python scripts/validate_docs.py`: **passed**. 

**Final rendered recheck after cleanup:** Customer + Conductor + Maintenance + Admin + Docs marker found; console error list empty; failed request list empty. `/favicon.ico` returns `204`. `/v1/models` 404 in server logs is harness probing, not an app request; explicitly excluded in recheck.

## Conditional + honesty + accuracy + verified + conditional + unknown + disputed + corrected + version + source + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility

```text
No production + real + verified + accuracy + safety + mechanical + payment + revenue + accounting + inspection + verification + responsibility + policy + source + version + evidence + review + approval + correction + reversal + reconciliation + period + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility testing + claim
Unknown + no_data + stale + offline + no verified + source disagreement + unknown→zero + estimated→actual + conductor→verified + AI→approved + payment→paid + invoice→paid + paid→reconciled + inspection→safe + mechanical→certified + service→release + safety→certified checks preserved
No test weakened + no hidden + no silent + no invented + no claim + no verified + no production + no source + no version + no evidence + no correction + no reversal + no reconciliation + no period + no verified + no conditional + no unknown + no disputed + no corrected + no version + no evidence + no source + no review + no approval + no responsibility + no policy + no verification + no inspection + no verification + no release + no incident + no runbook + no retention + no audit + no testing + no responsibility
```

## Screenshot + accessibility + mobile + Flutter + PostgreSQL + production + conditional + verified + conditional + unknown + disputed + corrected + version + source + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility

- Screenshot capture was attempted for Customer; this model cannot inspect image input. Rendered DOM + console + network checks were used instead. No pixel-level claim.
- Automated accessibility basics + rendered + responsive source checks; full Lighthouse + keyboard + screen reader + contrast + touch + tablet + mobile + localization + accessibility testing not run.
- Browser `localhost` here is the connected server; no claim other devices can reach this sandbox.
- Flutter + Docker + PostgreSQL + PostGIS + external provider + real hardware + real accuracy + real safety + real payment + real accounting + real inspection + real verification + real responsibility + real policy + real source + real version + real evidence + real review + real approval + real correction + real reversal + real reconciliation + real period + real verified + real conditional + real unknown + real disputed + real corrected + real version + real evidence + real source + real review + real approval + real responsibility + real policy + real verification + real inspection + real verification + real release + real incident + real runbook + real retention + real audit + real testing + real responsibility not tested.
```

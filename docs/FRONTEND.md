# Frontend

## Sandbox implementations

```text
apps/customer    reference style booking + origin + destination + date + search + trip + fare + bus + trip code + seat + pickup + dropoff + total + passenger + sandbox payment + QR + booking + cancellation + reissue + tracking + provincial + conditional scheduled + unknown + disclaimer; see CUSTOMER_BOOKING.md
apps/conductor   dependency-free responsive conductor + trip + random stopover + GPS + headcount + revenue + correction + QR + remittance + reconciliation + efficiency + cost + AI + safety + review
apps/maintenance separate maintenance tablet + efficiency + financial + service + inspection + component + tire + brake + mechanical + fuel + invoice + payment + approval + AI + correction + reconciliation + audit + conditional + unknown
apps/admin       operator + dispatcher + fleet + finance + auditor + registry + buses + staff + scheduled + assignments + read-only system id + business key + tracking + stopover + scheduled + accounting + events + corrections + version + reconciliation + audit + evidence
```

Served by FastAPI at `/customer`, `/conductor`, `/maintenance`, `/admin`. No JS framework required in sandbox. **Accessibility basics** labels + semantic + keyboard + focus + live + responsive + unknown + non-map list + no hidden instructions + no invented; full WCAG + browser + screen reader + keyboard + contrast + touch + localization + accessibility + mobile + tablet test pending. **No raw secrets + payment + production + PII** in bundle + source + logs + events + AI.

## Recommended production frontend

React + TypeScript + Vite or Next.js; TanStack Query; React Hook Form + Zod; generated OpenAPI client; accessible component library; maps + QR + responsive; server-authoritative + no client money + price + seat + payment + safety + revenue + cost + mechanical + verification + correction + permission; realtime + reconnect + stale + offline + conflict; version + audit + correction + review + evidence + source + conditional + unknown + policy + verification + safe + safety + payment + accounting + responsibility + retention + privacy + legal + accessibility + localization + testing + release.

## Provincial customer + conductor

**Customer** sees random stops + conductor payment baseline + no reservation required + no QR baseline + tracking + receipt + trip + scheduled optional + payment + booking + cancellation + correction + disclaimer. **Conductor** uses consumer Android + tablet + GPS + QR + headcount + revenue + paying + free + rejected + revenue + remittance + correction + evidence + trip + stopover + route + source + verified + conditional + safety + inspection + review + policy + responsibility. 

**Random stops** not scheduled + not forced + anywhere safe + permitted + unknown + informal + corrected + verified + evidence + contradiction + reconciliation + version + source + type + reason + duration + location + accuracy + conditional + confidence + review + correction + responsibility + policy + verified + inspection + safety + release + review + verification + approval + responsibility + policy + verified + correction + reversal + audit + retention + evidence + source + responsibility + verification.

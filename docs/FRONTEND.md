# Frontend

## Sandbox implementations

```text
apps/customer    reference style booking + origin + destination + date + search + trip + fare + bus + trip code + seat + pickup + dropoff + total + passenger + sandbox payment + QR + booking + cancellation + reissue + tracking + provincial + conditional scheduled + unknown + disclaimer; see CUSTOMER_BOOKING.md
apps/conductor   dependency-free responsive conductor + trip + random stopover + GPS + headcount + revenue + correction + QR + remittance + reconciliation + efficiency + cost + AI + safety + review
apps/maintenance separate maintenance tablet + efficiency + financial + service + inspection + component + tire + brake + mechanical + fuel + invoice + payment + approval + AI + correction + reconciliation + audit + conditional + unknown
apps/admin       operator + dispatcher + fleet + finance + auditor + registry + buses + staff + crew + certifications + availability + scheduled + assignments + read-only system id + business key + tracking + stopover + scheduled + accounting + events + corrections + version + reconciliation + audit + evidence
```

**Trip Detail is a report, not a data dump.** The Admin Trip Detail screen calls `GET /v1/trips/{trip_id}/report` and renders labelled sections (Trip, Distance and GPS, Passengers and cash) with human units, a plain-language findings list at the top, and the raw records collapsed behind “Technical details (raw records)”. Missing measurements read as “Not recorded”, never `null` or zero. Distance comes from the GPS trace only; an odometer pair, when present, is shown as a cross-check. On narrow screens the layout scrolls with the document instead of trapping the report in a short inner scroller.

**AI Report** (Admin) calls `GET /v1/trips/{trip_id}/ai-report/readable` and renders the assistive AI draft the same way: labelled sections (Trip, Distance and GPS, Passengers and cash, Trip cost, Financial controls), a stopovers table, findings at the top, recommendations and conditional causes flagged as “investigate, not conclusions”, and the raw AI record behind “Technical details (raw records)” with the assistive disclaimer at the bottom. Drafts are conditional and not conclusions.

**Crew** (Admin Registry) exposes `GET /v1/trips/{trip_id}/crew`, `POST /v1/trips/{trip_id}/crew`, check-in/check-out/release, staff certifications (`GET /v1/staff/{staff_id}/certifications`), and crew availability (`GET /v1/crew/availability`). Crew warnings (double-booking, expired certification, duty-hours beyond the conditional limit) are flagged as conditional causes to investigate, never hard blocks.

Served by FastAPI at `/customer`, `/conductor`, `/maintenance`, `/admin`. No JS framework required in sandbox. **Accessibility basics** labels + semantic + keyboard + focus + live + responsive + unknown + non-map list + no hidden instructions + no invented; full WCAG + browser + screen reader + keyboard + contrast + touch + localization + accessibility + mobile + tablet test pending. **No raw secrets + payment + production + PII** in bundle + source + logs + events + AI.

## Recommended production frontend

React + TypeScript + Vite or Next.js; TanStack Query; React Hook Form + Zod; generated OpenAPI client; accessible component library; maps + QR + responsive; server-authoritative + no client money + price + seat + payment + safety + revenue + cost + mechanical + verification + correction + permission; realtime + reconnect + stale + offline + conflict; version + audit + correction + review + evidence + source + conditional + unknown + policy + verification + safe + safety + payment + accounting + responsibility + retention + privacy + legal + accessibility + localization + testing + release.

## Provincial customer + conductor

**Customer** sees random stops + conductor payment baseline + no reservation required + no QR baseline + tracking + receipt + trip + scheduled optional + payment + booking + cancellation + correction + disclaimer. **Conductor** uses consumer Android + tablet + GPS + QR + headcount + revenue + paying + free + rejected + revenue + remittance + correction + evidence + trip + stopover + route + source + verified + conditional + safety + inspection + review + policy + responsibility. 

**Random stops** not scheduled + not forced + anywhere safe + permitted + unknown + informal + corrected + verified + evidence + contradiction + reconciliation + version + source + type + reason + duration + location + accuracy + conditional + confidence + review + correction + responsibility + policy + verified + inspection + safety + release + review + verification + approval + responsibility + policy + verified + correction + reversal + audit + retention + evidence + source + responsibility + verification.

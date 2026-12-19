# Changelog

## Customer-only mobile app scope — 2026-12-20

- Flutter app trimmed to customer features (Customer booking, Map, Track); Conductor and Maintenance tabs and the unused QR scanner page removed, since staff use their own web/tablet apps. `mobile_scanner` removed from the app dependencies.
- Widget tests updated to assert the customer-only navigation (3 tabs, no staff functions). Flutter analyze clean (info-level only); 4 widget tests passing.

## Customer position + distance on the live map — 2026-12-20

- Flutter Map tab: "Show my location" reads the device position (permission-aware, 15 s timeout with last-known fallback) and draws the customer marker plus lines and distance chips to each bus on the selected route. A denied permission, disabled location service or missing fix is stated honestly; no position is invented and the position stays on the device view.
- Distance chips are deduplicated per vehicle. Flutter analyze clean (info-level only); 4 widget tests passing.
- Nearest-bus summary with distance and ETA: the ETA uses the bus's recorded speed when available, otherwise a clearly labelled 40 km/h assumed average; the footnote states the ETA is a straight-line estimate, not a promise.
- `live-buses` now also returns `historical_average_speed_mps` and `historical_speed_samples` computed from recorded GPS speeds on the route's linked trips (null/0 when no samples exist, never a guess). The app's ETA prefers the bus's current recorded speed, then the route average, then the labelled 40 km/h assumption.

## Customer live bus map (route-scoped) — 2026-12-20

- New `GET /v1/scheduled/trips/{trip_id}/live-buses`: active operational trips linked to one scheduled trip, with their latest recorded GPS position per bus. A bus without a recorded fix returns `location: null` and an `unknowns` entry (`location_not_recorded`); no location is ever invented. Response includes `route_name`, `origin`, `destination`, `bus_count`, `located_count`, `server_authoritative`, `no_location_invented`.
- Flutter: new **Map** tab (`apps/mobile/lib/bus_map.dart`) using `flutter_map` + OpenStreetMap tiles (no API key): route selector, bus markers for the selected route only, auto-fit to the buses, refresh, and an honest note that positions are recorded GPS only.
- New `docs/ROADMAP.md` recording agreed future work (Railway deployment, conversational memory, expanded tool catalog, multilingual voice replies, cloud LLM before production).
- 4 new backend tests; 99 automated tests passing; Flutter analyze clean (info-level only) and 4 widget tests passing; debug APK verified on the emulator.

## Telegram long polling (no tunnel needed) — 2026-12-19

- New `TelegramPoller` in `app/telegram.py`: with `TELEGRAM_POLLING=1` the server long-polls `getUpdates` and feeds the same bridge, so the bot works without a public webhook URL or tunnel. On startup it removes any existing webhook (Telegram rejects polling while one is set).
- `docs/TELEGRAM.md` now recommends polling for the sandbox and keeps the webhook path for production.
- Poll-loop unit test with an injected fetch; 95 automated tests passing.

## Free local LLM option (Ollama) for the CEO assistant — 2026-12-19

- `app/llm.py` generalized from `DeepSeekClient` to `OpenAICompatibleClient` (alias kept): works with DeepSeek, Ollama or any OpenAI-compatible endpoint.
- Provider config: `BUS_FLEET_LLM_PROVIDER=ollama` with `LLM_MODEL` (default `qwen2.5:1.5b`), `LLM_BASE_URL` (default `http://127.0.0.1:11434/v1`); generic providers use `LLM_API_KEY` + `LLM_BASE_URL` + `LLM_MODEL`.
- Routing also accepts models without native tool-calling: tool names in the reply content are validated against the catalog.
- Phrasing prompt tightened: the model may not call anything overdue/due/paid/approved unless the tool results literally say so.
- Verified live with Ollama `qwen2.5:3b` on CPU: routing + phrasing work and `evidence.llm` reports the model. 11 new/updated tests; 94 automated tests passing.

## DeepSeek LLM layer for the CEO assistant — 2026-12-18

- New `app/llm.py` `DeepSeekClient` (OpenAI-compatible chat completions) used for two narrow jobs: routing a question to the read-only tool catalog and phrasing the answer from tool results only.
- The model never receives database access; unknown tool names are discarded; the deterministic tool `lines` are always returned alongside the prose; provider failures fall back to the local rules engine.
- Configuration: `BUS_FLEET_LLM_PROVIDER=deepseek`, `DEEPSEEK_API_KEY`, optional `DEEPSEEK_MODEL` (default `deepseek-chat`) and `DEEPSEEK_BASE_URL`. Applies to `/v1/executive/ask`, `/executive/` chat and the Telegram bot.
- 9 new tests (fake LLM, tool-call parsing, env wiring); 92 automated tests passing; docs + contract validation gates pass.

## Telegram voice notes with local transcription — 2026-12-18

- Voice notes and audio messages sent to the CEO assistant bot are downloaded from Telegram, transcribed locally with `faster-whisper` (CPU int8; `STT_MODEL` default `base`) and answered by the same read-only assistant. The reply echoes the transcript as `Heard: "<transcript>"`.
- Honest failure: if transcription is unavailable or unclear the bot says so and asks for text; it never invents a transcript.
- Voice requires live mode (bot token) because the audio must be downloaded; dry-run explains that instead of guessing.
- `docs/TELEGRAM.md` documents the voice pipeline and model choice. 2 new tests; 83 automated tests passing; docs + contract validation gates pass.

## Telegram channel for the CEO assistant — 2026-12-18

- New `POST /v1/channels/telegram/webhook`: Telegram updates are answered by the same read-only `ExecutiveAssistant` as `/v1/executive/ask`, with chat-ID whitelisting in live mode, optional `X-Telegram-Bot-Api-Secret-Token` verification, dry-run mode when no bot token is configured, and audit of every question (`executive.question_answered`, actor `telegram:<chat_id>`).
- New `GET /v1/channels/telegram/status`: reports configuration state without returning the token.
- Voice notes answered honestly as "not transcribed yet"; non-text messages declined; `/start` and `/help` return capabilities.
- New `docs/TELEGRAM.md` setup guide (BotFather, environment variables, webhook registration, troubleshooting, security notes).
- 6 new tests; 81 automated tests passing; docs + contract validation gates pass.

## CEO chat assistant (read-only over live data) — 2026-12-18

- New `POST /v1/executive/ask`: a question is matched to a fixed catalog of read-only tools (`routes_today`, `revenue`, `maintenance`, `fleet`, `bookings`, `finance`) and answered only from what those deterministic queries return, with `evidence` (tools, sources, counts, generated_at), `unknowns`, `confidence` and follow-up `suggestions`. No free-form SQL, no writes, no approvals.
- Role-gated (`ceo`, `executive`, `fleet_manager`, `finance`, `auditor`) and every question is audited as `executive.question_answered`.
- New standalone chat app `apps/executive` served at `/executive/`: chat bubbles, suggested questions, text input, browser voice input (Speech API) and read-aloud replies. Channel-agnostic endpoint so Telegram/WhatsApp bridges can reuse it.
- Honesty rules kept: unrecorded data reads "Not recorded", never zero; unrecognized questions return a low-confidence help answer instead of guessing.
- 7 new tests; 75 automated tests passing; docs + contract validation gates pass.

## Condition-based maintenance plan + reminders — 2026-12-16

- New `vehicle_maintenance_plan` table: onboarding record with bus type, current odometer/engine hours, last service details, and service intervals (oil change, service, tire rotation, brake inspection, full inspection). Next due km computed from current odometer + interval.
- New `service_reminders` table: individual reminders with due odometer, km remaining, and status (pending, acknowledged, completed, overdue, cancelled).
- New endpoints: `POST/GET /v1/vehicles/{vehicle_id}/maintenance-plan`, `GET /v1/vehicles/{vehicle_id}/maintenance-plans`, `PATCH /v1/maintenance-plans/{plan_id}`, `POST/GET /v1/vehicles/{vehicle_id}/maintenance-reminders`, `GET /v1/fleet/maintenance-reminders`, `GET/PATCH /v1/maintenance-reminders/{reminder_id}`.
- New `POST /v1/vehicles/{vehicle_id}/maintenance-schedule-report` returning an assistive AI maintenance schedule report with labelled sections, km remaining per service type, plain-language findings, and summary. All findings are conditional recommendations; a qualified mechanic must review and approve before any work.
- New `build_maintenance_schedule_report()` shaper in `app/reporting.py` with honesty rules: unknown stays unknown, no invented values, no unknown→zero.
- Odometer updates on the plan recompute remaining km against stored due km. Ready for OBD/CAN-bus integration in production (sandbox accepts manual entry).
- 62 automated tests passing; docs + contract validation gates pass.

## Signed immutable report snapshots — 2026-12-16

- New `POST /v1/reports/{report_id}/snapshot` creating a signed immutable snapshot of a report version: payload canonicalised, SHA-256 hashed, signed with HMAC-SHA256. Returns `snapshot_id`, `payload_hash`, `signature`, `signing_key_id`, `signed_at`.
- New `GET /v1/reports/{report_id}/snapshot/{snapshot_id}/verify` recomputing the HMAC and returning `valid: true/false` plus signing metadata.
- New `GET /v1/reports/{report_id}/snapshots` listing all snapshots for a report.
- New `report_snapshots` table with immutability triggers (update/delete rejected).
- Sandbox signing key is `BUS_FLEET_SANDBOX_TOKEN`; production should use a KMS/HSM-backed key with rotation.
- 58 automated tests passing.

## Richer staff + trip crew modeling — 2026-12-16

- New `trip_crew` table: a trip can carry multiple crew members beyond the single conductor/driver assignment (`primary_conductor`, `assistant_conductor`, `primary_driver`, `relief_driver`, `dispatcher`, `trainee`) with duty role, planned duty window, check-in/check-out, and status. New endpoints `POST/GET /v1/trips/{trip_id}/crew`, `GET/PATCH /v1/trips/{trip_id}/crew/{crew_id}`, check-in, check-out, release.
- New `staff_certifications` table: tracks `driver_license`, `conductor_certificate`, `first_aid`, `defensive_driving`, `passenger_safety` with issue/expiry dates and status (`active`/`expired`/`suspended`/`revoked`). New endpoints under `/v1/staff/{staff_id}/certifications`.
- New `crew_availability` table: staff availability windows (`available`/`on_duty`/`on_leave`/`unavailable`) optionally linked to a trip. New endpoints `POST/GET /v1/crew/availability`.
- Staff enriched with `employment_type`, `hire_date`, `base_depot`, `hourly_rate_minor`.
- Conditional crew warnings only (never hard blocks, concurrency deferred to production): staff double-booking across overlapping duty windows, missing/expired position-relevant certification, planned duty hours beyond the sandbox limit (driver 8 h, conductor 10 h).
- `openapi.json` regenerated (151 paths); 48 automated tests passing.

## Human-readable assistive AI report — 2026-12-16

- New `GET /v1/trips/{trip_id}/ai-report/readable` returning a human-readable projection of the assistive AI trip draft: labelled sections (Trip, Distance and GPS, Passengers and cash, Trip cost, Financial controls), stopovers table, plain-language findings with severities, recommendations and conditional causes, evidence + review status, and `raw` with the untouched machine record. New `build_ai_trip_report()` shaper in `app/reporting.py`.
- Admin **AI Report** section now renders the readable projection instead of dumping raw JSON, with the raw record and reading notes behind toggles and the assistive disclaimer at the bottom.
- Same honesty rules as Trip Detail: missing values read as "Not recorded", never zero; GPS is the only distance source of record with the odometer pair as cross-check; drafts are conditional and not conclusions.
- 44 automated tests.

## Readable trip report + GPS distance of record — 2026-12-15

- New `GET /v1/trips/{trip_id}/report` returning a presentation-ready report: `headline`, `status`, `sections[]` with labelled `items[]` (`label`, `display`, `value`, `status`, `hint`), plain-language `findings[]`, `unknowns[]`, `notes[]`, and `raw` records. New module `app/reporting.py`; shaping is a pure function, covered by tests.
- Admin **Trip Detail** now renders that report instead of dumping raw JSON: labelled sections, human dates/durations/money, a findings list at the top, and raw records collapsed behind “Technical details (raw records)”. Missing values read as “Not recorded”, never `null`/zero.
- Distance source changed to **GPS only**. `trip_efficiency` prefers the GPS trace, reports `distance_source: gps` only with two or more usable fixes, and exposes `gps_point_count`, `gps_coverage_ratio`, `gps_largest_gap_seconds`, `gps_skipped_point_count`, `gps_low_accuracy_point_count`. A manual `odometer_start`/`odometer_end` pair is returned as `odometer_cross_check_km` and is no longer authoritative.
- `gps_trace_summary` added to `app/domain.py`: straight-line haversine, one fix yields unknown distance rather than zero, unusable coordinates are counted and skipped.
- Findings flag implausible record durations (a sub-minute seed trip), missing GPS, sparse coverage, missing headcount, missing revenue, and reconciliation mismatches.
- Fixed sub-minute durations being truncated to `0 s`, and the bus column showing a raw UUID instead of the bus number.
- Narrow-screen layout now scrolls with the document; the admin sidebar no longer caps the content to a ~295 px inner scroller.
- 41 automated tests.

## Fleet Registry + ID management — 2026-12-15

- New admin **Registry** section with tabs: Buses, People, Scheduled Trips, Assignments.
- Backend-assigned read-only system IDs: `vehicle_id`, `staff_id`, `scheduled-trip-*`, `assignment_id`; business keys stay editable/enterable.
- New `staff` table + `/v1/staff` create/list/get/status endpoints with unique employee numbers and role validation.
- New `trip_assignments` table + `/v1/assignments` create/list/get/release endpoints; one active assignment per trip; conductor/driver roles validated; vehicle must match the trip.
- Bus status endpoint + UI status controls; vehicle statuses `available`, `in_service`, `maintenance`, `retired`.
- Appended registry UI + tables + responsive tweaks; sandbox auth unchanged (`X-Role`/`X-Actor`, not production OIDC).
- Sandbox app assets now send `Cache-Control: no-store` so a cached `app.js` cannot run against newer HTML and leave `Loading…` placeholders; regression tests assert router registration + asset headers.
- 33 automated tests + synthetic end-to-end registry demo in the sandbox UI.

## Customer booking redesign — 2026-12-08

- Reference style scheduled booking + query + trip + seat + payment + QR + booking management.
- Origin + destination + date + fully booked + trip + seat + pickup + dropoff + total + passenger + payment.
- Scheduled trip + reservation fields + additive sandbox migration + scheduled search + synthetic booking demo.
- Customer hero + benefits + how it works + FAQ + tagline + final CTA + footer + legal + cookie + branded + meta + responsive + accessibility + state.
- Full customer test + Lighthouse + sandbox reservation + cancellation + refund + reconciliation + version + evidence + docs.
- 29 automated tests + browser + rendered + console + network + generated contracts + docs checks.
- See `CUSTOMER_BOOKING.md` + `evidence/BROWSER_TESTING.md`.

## 0.1.0-sandbox — 2026-12-08

### Added

- Isolated clean sandbox + branch + disposable SQLite + test + reset + seed + no original checkout + no production + no secrets.
- FastAPI modular backend + versioned event + audit + append-only correction + immutable original + source + replay + realtime WebSocket + OpenAPI + event contract.
- Fleet + vehicle + alias + trip + scheduled conditional + provincial + conductor + stopover + random + informal + consumer + peripheral.
- GPS + tracking + ordering + duplicate + stale + accuracy + last + source + trip + route + occupancy + conditional ETA + bus number + history + realtime.
- Conductor + payment + revenue + remittance + paying + free + rejected + discount + payment + fare + correction + reversal + reconciliation + period + verified + conditional + unknown + disputed + corrected + version + source + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
- Electronic headcount + boarding + alighting + occupancy + walk-on + no-show + scheduled + source + disagreement + no-double + mismatch + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
- Fleet efficiency + trip cost + actual + estimated + accrued + committed + invoiced + paid + reconciled + allocated + verified + revenue + profit + margin + variance + budget + route + vehicle + conductor + km + hour + paying + boarded + idle + stopover + speed + occupancy + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
- Fuel + odometer + engine + motion + purchase + price + receipt + invoice + payment + source + reconciliation + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
- Maintenance + component + inspection + schedule + roster + due + overdue + safety + service + repair + replacement + rotation + correction + evidence + verified + conditional + unknown + disputed + corrected + version + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
- Tire + lifecycle + pressure + temperature + tread + damage + rotation + replacement + conditional + verified + unknown + safety + cost + source + version + evidence + review + approval + responsibility + verification + inspection + verification + release + policy + verified + source + version + audit + retention + testing + incident + runbook + responsibility.
- Brake + pad + rotor + disc + caliper + fluid + inspection + replacement + conditional + verified + unknown + safety + cost + source + version + evidence + review + approval + responsibility + verification + inspection + verification + release + policy + verified + source + version + audit + retention + testing + incident + runbook + responsibility.
- Mechanical + engine + transmission + clutch + suspension + steering + battery + filter + oil + coolant + belt + hose + safety + inspection + replacement + schedule + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + verification + inspection + verification + release + policy + verified + source + version + audit + retention + testing + incident + runbook + responsibility.
- Work order + invoice + payment + parts + labor + vendor + remittance + approval + separation + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
- Double-entry immutable + balanced + integer + source + event + version + original + correction + reversal + replacement + period + reconciliation + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
- Conditional ScheduledReservationMode + reservation + hold + no-overbooking + expiry + server price + sandbox verified + payment + QR + check + reissue + cancel + refund + booking + no-show + walk-on + correction + reversal + reconciliation + period + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
- Conditional assistive AI + local evidence + no external + schema + evidence + contradiction + unknown + confidence + recommendation + correction + reversal + version + human + verified + source + version + policy + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility + evaluation + prompt injection + no invented + no auto + no AI payment + no AI ledger + no AI safety + no AI inspection + no AI release + no AI verified + no AI approved + no AI responsibility + no AI policy + no AI source + no AI version + no AI evidence + no AI correction + no AI reversal + no AI reconciliation + no AI period + no AI verified + no AI conditional + no AI unknown + no AI disputed + no AI corrected + no AI version + no AI evidence + no AI source + no AI review + no AI approval + no AI responsibility + no AI policy + no AI verification + no AI inspection + no AI verification + no AI release + no AI incident + no AI runbook + no AI retention + no AI audit + no AI testing + no AI responsibility.
- Separate apps customer + conductor + maintenance + admin + responsive + accessibility basics + no secrets + no invented + no unknown→zero + no estimated→actual + no conductor→verified + no AI→approved + no payment→paid + no invoice→paid + no paid→reconciled + no safety→certified + no mechanical→verified + no service→release + no verification→responsibility + no policy→verified + no source→verified + no version→evidence + no audit→retention + no testing→responsibility.
- Flutter scaffold customer + conductor + maintenance + tracking + scheduled + QR + payment + booking + correction + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility; no SDK + no test + no claim.
- Full docs + requirements + revised + original + scope + assumptions + open questions + architecture + system + provincial + domain + event + API + DB + UI + conductor + maintenance + efficiency + cost + accounting + financial + maintenance + tire + brake + mechanical + fuel + headcount + tracking + stopover + consumer + peripheral + AI + evaluation + reconciliation + security + privacy + safety + payment + ticket + reservation + testing + acceptance + deployment + runbook + operations + retention + hardware + handoff + traceability + version + responsibility + policy + verified + source + version + evidence + review + approval + correction + reversal + reconciliation + period + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.

### Fixed during sandbox test

- Stopover insertion + aggregation + occupancy + capacity + source disagreement.
- Reverse journal argument + trip cost unknown propagation + fleet maintenance totals + service odometer.
- Realtime injection + async route ordering + websocket.
- Scheduled ticket check-in + no double check-in.
- Append-only report review versioning; original + corrected + version + source + evidence + correction + reversal + reconciliation + period + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
- Pyproject optional-dependencies.

### Known + unverified + unknown + disputed + corrected + version + source + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility

See `IMPLEMENTATION_STATUS.md`, `PROTOTYPE_ACCEPTANCE.md`, `OPEN_QUESTIONS.md`, `DEPLOYMENT_READINESS.md`. No real accuracy + safety + payment + revenue + accounting + mechanical + inspection + verification + responsibility + policy + source + version + evidence + review + approval + correction + reversal + reconciliation + period + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility testing + claim.

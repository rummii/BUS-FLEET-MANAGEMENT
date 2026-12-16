# ADR-0017 — Condition-based maintenance plan + reminders

**Status:** accepted prototype — implementable in sandbox  
**Date:** 2026-12-16  

**Context:** The current maintenance system records service events and work orders reactively, but does not proactively plan or remind about upcoming service needs. For a fleet of 200+ buses, manual per-trip review and manual odometer tracking does not scale and creates human error risk. A condition-based maintenance planning system is needed where each bus has an onboarding maintenance plan that generates automatic reminders (e.g., "5000 km to next oil change").

**Decision:** Add vehicle maintenance plans and service reminders as a condition-based, odometer-driven system:

1. **Vehicle maintenance plan** — Created once at onboarding with bus type, current odometer, last service details, and service intervals (oil change, general service, tire rotation, brake inspection, full inspection). The system computes next due km for each service type.

2. **Service reminders** — Generated from the plan with due odometer values and km remaining. Status: pending, acknowledged, completed, overdue, cancelled.

3. **Assistive AI report** — `build_maintenance_schedule_report()` produces a human-readable, labelled report with plain-language findings (e.g., "Oil change: 5,000 km remaining", "Oil change: Due now"). All findings are conditional recommendations, not verified service authorizations. A qualified mechanic must review and approve before any work.

4. **Odometer updates** — The plan's current odometer can be updated (e.g., when a service is completed or GPS/odometer reading is received). Remaining km is recomputed against the stored due km.

5. **Sandbox vs production** — The sandbox accepts manual odometer entry via API. Production can integrate with OBD/CAN-bus telemetry for automatic odometer updates. The AI report is a drafting aid only; it cannot certify or approve work.

6. **Honesty rules** — Unknown stays unknown (missing intervals show "Not recorded"). No invented values. No unknown→zero conversions.

**API endpoints:**
- `POST /v1/vehicles/{vehicle_id}/maintenance-plan` — create onboarding plan
- `GET /v1/vehicles/{vehicle_id}/maintenance-plan` — get current plan
- `GET /v1/vehicles/{vehicle_id}/maintenance-plans` — list all plans for vehicle
- `PATCH /v1/maintenance-plans/{plan_id}` — update odometer/service details
- `POST /v1/vehicles/{vehicle_id}/maintenance-reminders` — create reminder
- `GET /v1/vehicles/{vehicle_id}/maintenance-reminders` — list vehicle reminders
- `GET /v1/fleet/maintenance-reminders` — list fleet-wide reminders
- `GET /v1/maintenance-reminders/{reminder_id}` — get reminder
- `PATCH /v1/maintenance-reminders/{reminder_id}` — update reminder status
- `POST /v1/vehicles/{vehicle_id}/maintenance-schedule-report` — generate AI assistive report

**Tables:**
- `vehicle_maintenance_plan` — plan data with due km computations
- `service_reminders` — individual reminders with km_remaining and status

**Production considerations:**
- OBD/CAN-bus integration for automatic odometer updates
- Integration with existing `service_events`, `work_orders`, and `maintenance_components` tables
- SMS/email notification integration for reminder alerts
- Multi-batch reminder generation for fleet-wide planning

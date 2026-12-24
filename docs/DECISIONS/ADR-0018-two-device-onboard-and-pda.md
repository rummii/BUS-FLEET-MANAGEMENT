# ADR-0018 — Two Android devices per bus: fixed onboard computer + conductor PDA

Status: Accepted (clarifies and supersedes the conflated device wording in
`CONSUMER_ANDROID.md` / `CONDUCTOR_APP.md`)

## Context

Earlier design notes described a single "consumer Android" that both
streamed GPS and ran the conductor workflow. That conflation is wrong for
operations: the GPS source must keep working independently of whatever the
conductor is doing, and ticket printing must not depend on the same handset
the conductor carries around the bus.

## Decision — two separate, fixed-role devices per bus

### 1. Onboard computer (fixed to the bus, near the driver dashboard)

- Dedicated Android phone/tablet, tamper-resistant mount, **always powered**
  (vehicle supply + battery backup), charged by the bus.
- Own **data SIM**; works with no human interaction.
- Runs a foreground-service agent that:
  - streams GPS (lat/lon, accuracy, speed, heading, odometer, sequence,
    event_id) to `POST /v1/device/location` — at-least-once, idempotent,
    offline queue + retry on reconnect;
  - sends periodic heartbeats (battery, temperature, network, firmware) to
    `POST /v1/devices/{device_id}/heartbeat`;
  - is the **only** device allowed to stream vehicle GPS.
- Future gateway role: CCTV/NVR status + headcount events and other IoT
  (door sensors, TPMS, CAN/OBD) arrive through the same device via
  `POST /v1/device/events` adapters — counts/events only, no raw video/PII.
  Production telemetry transport may move to MQTT (see `ARCHITECTURE.md`).

### 2. Conductor PDA (handheld, separate device)

- Rugged handheld with **thermal printer** (+ QR scanner) carried by the
  conductor; may use Wi-Fi/depot sync or its own SIM.
- Runs the conductor workflow only: trip start/stop, stopover confirmation,
  board/alight counts, checkpoints, cash, and **printing walk-on QR tickets**.
- **Exception (amended):** the PDA may post its *own* position to
  `/v1/device/location`, clearly labelled `position_kind: "conductor"`.
  These fixes go to a separate table (`conductor_device_locations`), never
  update `vehicle_current_location`, and are proximity-checked against the
  bus's last fix at ingest (`near_bus` ≤ 1 km / `far_from_bus` /
  `bus_location_not_recorded`). This lets admin locate a misplaced/lost PDA
  (`GET /v1/devices/{id}/location`, `GET /v1/conductor-devices/locations`,
  orange markers on the admin map) without ever confusing it for the bus.

### Backend enforcement (implemented)

- `bus_devices` registry: one *active* `onboard_computer` and one active
  `conductor_pda` per vehicle (`POST/GET /v1/devices`, revoke endpoint).
- Location intake checks role + vehicle binding for registered devices and
  stamps `last_seen_at` on accepted fixes. Onboard fixes update the vehicle
  position; PDA fixes update only the conductor stream (store-level
  `record_location` still refuses PDA ids for the vehicle path).
- Customer phones are a third, unrelated class: they only read the map/ETA
  and their own position never becomes bus telemetry.

## Consequences

- GPS keeps flowing if the PDA is off, discharged, or left at a stop.
- A missing/dead onboard computer shows as "no live location" — never
  invented from the conductor's phone position.
- Hardware cost: two devices + printer per bus, but each is cheaper/simpler
  than a combined unit, and either can be swapped/revoked independently.
- Still to build: the onboard agent app itself (foreground service) and the
  conductor PDA app (today's prototype conductor UI is a web page); the
  backend contracts above are ready for both.

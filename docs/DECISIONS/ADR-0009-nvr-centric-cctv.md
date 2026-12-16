# ADR-0009 — Camera-first CCTV + PoE edge cameras + optional NVR

**Status:** accepted prototype  
**Date:** 2026-12-16  

**Context:** Provincial buses need optional electronic headcount corroboration at random stops. The earlier NVR-centric assumption added cost and a single point of failure inside a moving bus. A PoE edge camera is cheaper per camera, uses one cable for power + data, and is more reliable than Wi-Fi on a moving vehicle. An NVR should be optional — only when an operator wants centralized retention and management.

**Decision:** Camera-first architecture.

- **PoE edge camera is the primary device.** One Cat5e/Cat6 cable carries 802.3af/at power + Ethernet data from a PoE switch (or injector) to the camera. No separate power adapter at the camera.
- **NVR is optional.** Cameras can record to edge SD card and emit aggregate count events directly. An NVR is added only if the operator wants centralized recording, retention enforcement, or multi-camera management. Camera-to-NVR linkage is optional (`nvr_id` nullable).
- **Wi-Fi cameras are not primary for a moving bus.** Wi-Fi handoff, interference, bandwidth, and security make them unsuitable as the primary headcount source on a moving provincial bus. Wi-Fi cameras are depot/garage or optional only.
- **No facial recognition, no personal identity, no raw video/PII in the event log or sandbox.** CCTV produces aggregate counts only (`cctv_boarding`, `cctv_alighting`, `cctv_occupancy`) with confidence and camera position/direction.
- CCTV counts are a **corroborating source**, not a source of truth for payment, revenue, safety, or capacity. They feed `record_apc_count` with `source='cctv'` + `camera_id`, and reconcile against conductor counts via existing source-disagreement rules.
- Unknown count stays unknown; never zero. No invented values. Counts are conditional and require independent verification/ground-truth testing.
- Sandbox: adapter stub + registry only; no RTSP/ONVIF stream ingestion, no recording, no hardware. Production: PoE camera selection, edge/NVR retention, privacy, and accuracy testing pending.

**Consequences:**
- New `nvrs` (optional) and `nvr_cameras` (primary) registry tables. `nvr_id` on cameras is nullable.
- Camera registry is the system of record for headcount cameras; NVR table is auxiliary.
- CCTV headcount adapter records into `apc_counts` with `source='cctv'` and `camera_id`; no core rewrite, follows the existing peripheral adapter contract.
- New CCTV event types (`cctv.headcount_recorded`, `camera.online`, `camera.offline`); `nvr.status_changed` only when an NVR is present.
- Privacy/retention rules documented; no production claims.

# ADR-0009 — NVR-centric CCTV + camera registry + headcount adapter

**Status:** accepted prototype  
**Date:** 2026-12-16  

**Context:** Provincial buses need optional electronic headcount corroboration at random stops. Consumer CCTV can expose RTSP/ONVIF/MJPEG/HLS plus analytics (line crossing, occupancy) and produce boarding/alighting/occupancy counts that feed the existing headcount reconciliation alongside conductor, QR, and sensor sources. The sandbox has no real cameras, NVR, or Android devices; CCTV is deferred to production but needs a spec + sandbox adapter stub so the headcount reconciliation source (`cctv`) is defined and testable.

**Decision:** Local-first NVR-centric architecture.

- **NVR is the primary recorder and system of record for video.** Cameras (bus-mounted at doorway/exit) connect to the NVR; the NVR records locally and retains footage per operator policy.
- **Android is an optional client/viewer only**, never the primary recorder. No real-time video is streamed through or stored by the Android app.
- **No facial recognition, no personal identity, no raw video/PII in the event log or sandbox.** CCTV produces aggregate counts only (`cctv_boarding`, `cctv_alighting`, `cctv_occupancy`) with confidence and camera position/direction.
- CCTV counts are a **corroborating source**, not a source of truth for payment, revenue, safety, or capacity. They feed `record_apc_count` with `source='cctv'` + `camera_id`, and reconcile against conductor counts via existing source-disagreement rules (`conductor_vs_cctv_boarding`, `conductor_vs_cctv_alighting`).
- Unknown count stays unknown; never zero. No invented values. Counts are conditional and require independent verification/ground-truth testing.
- Sandbox: adapter stub + registry only; no RTSP/ONVIF stream ingestion, no recording, no hardware. Production: vendor NVR/camera selection, calibration, retention, privacy, and accuracy testing pending.

**Consequences:**
- New `nvrs` and `nvr_cameras` registry tables + CRUD endpoints.
- CCTV headcount adapter records into `apc_counts` with `source='cctv'` and `camera_id`; no core rewrite, follows the existing peripheral adapter contract.
- New CCTV event types (`cctv.headcount_recorded`, `camera.online`, `camera.offline`, `nvr.status_changed`) added to the event catalog.
- Privacy/retention rules documented; no production claims.

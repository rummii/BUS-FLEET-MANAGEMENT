# NVR-centric CCTV + camera registry + headcount adapter

**Status:** accepted prototype spec — production deferred  
**Date:** 2026-12-16  
**Decision:** ADR-0009 — local-first NVR-centric; Android is optional client, not primary recorder

## Purpose

Provide optional electronic headcount corroboration at random provincial stops. Cameras mounted at the bus doorway/exit feed a local NVR, which records video and runs analytics (line crossing, directional in/out, occupancy). The analytics emit aggregate boarding/alighting/occupancy counts that flow into the existing headcount reconciliation as a `cctv` source, alongside conductor, QR, and sensor counts.

CCTV is **corroborating only**: it never authorizes payment, revenue, safety, capacity release, or mechanical decisions. Unknown count stays unknown; never zero. No invented values.

## Architecture

```
Bus cameras (doorway/exit, in/out/directional)
        | RTSP / ONVIF / MJPEG / HLS (production only)
        v
Local NVR (primary recorder, system of record for video)
        | local storage, retention per policy
        v
CCTV analytics (aggregate counts + confidence, no facial recognition, no PII)
        | versioned event: cctv.headcount_recorded
        v
Sandbox adapter stub -> store.record_apc_count(source='cctv', camera_id=...)
        v
Headcount reconciliation (conductor vs CCTV source disagreement)
```

- **NVR = primary recorder.** Cameras register to an NVR; the NVR records locally and retains footage per operator retention policy.
- **Android = optional client/viewer only.** The Android app may view camera health/status or receive count events; it never records video and is not the system of record.
- **No raw video, no facial recognition, no personal identity, no PII in the event log.** Only aggregate counts + camera position/direction + confidence + timestamp.
- **No real-time video through the sandbox backend.** The sandbox adapter stub accepts a count and records it; it does not ingest RTSP/ONVIF streams or manage recording.

## Data model

### `nvrs` — NVR registry

| Column | Type | Notes |
|---|---|---|
| nvr_id | TEXT PK | `nvr-` prefix, backend-assigned |
| name | TEXT | human-readable NVR name |
| make, model, serial_number | TEXT | hardware identity |
| ip_address, port, rtsp_port, onvif_port | TEXT/INT | network endpoints (production) |
| storage_path | TEXT | local recording path |
| retention_days | INTEGER | footage retention per policy |
| storage_total_gb, storage_used_gb | REAL | storage capacity/usage |
| status | TEXT | `online`, `offline`, `degraded`, `maintenance`, `retired` |
| vehicle_id | TEXT FK | assigned bus (one NVR per bus in sandbox) |
| firmware_version, last_heartbeat, last_sync | TEXT | device health |
| created_at, updated_at | TEXT | audit |

### `nvr_cameras` — camera registry

| Column | Type | Notes |
|---|---|---|
| camera_id | TEXT PK | `camera-` prefix, backend-assigned |
| nvr_id | TEXT FK | owning NVR |
| vehicle_id | TEXT FK | bus the camera serves |
| name | TEXT | human-readable camera name |
| position | TEXT | `doorway`, `exit`, `full`, `narrow` |
| direction | TEXT | `in`, `out`, `both` |
| rtsp_url, stream_type | TEXT | `rtsp`, `mjpeg`, `hls` (production) |
| resolution, fps | TEXT/INT | stream settings (production) |
| analytics_enabled | INTEGER | 0/1 line crossing + occupancy |
| confidence_threshold | REAL | 0–1 |
| status | TEXT | `active`, `offline`, `maintenance`, `retired` |
| last_frame_at, health_status | TEXT | device health |
| created_at, updated_at | TEXT | audit |

### `apc_counts` (existing) — CCTV headcount records

Reused unchanged. A CCTV count is recorded with `source='cctv'`, `camera_id=<camera_id>`, `sensor_id=null`, plus `boarding_count`/`alighting_count`/`timestamp`/`confidence`/`evidence_ids`. Stopover linkage is optional (`stopover_id`); unlinked counts are still useful as corroboration.

## API

All endpoints require `fleet_manager`, `dispatcher`, `admin`, or `operator`.

### NVR registry

```http
POST   /v1/nvr
GET    /v1/nvr?status={status}&vehicle_id={vehicle_id}
GET    /v1/nvr/{nvr_id}
PATCH  /v1/nvr/{nvr_id}/status   body: {"status": "online|offline|degraded|maintenance|retired"}
```

### Camera registry

```http
POST   /v1/nvr/cameras
GET    /v1/nvr/cameras?nvr_id={nvr_id}&vehicle_id={vehicle_id}&status={status}
GET    /v1/nvr/cameras/{camera_id}
PATCH  /v1/nvr/cameras/{camera_id}/status   body: {"status": "active|offline|maintenance|retired"}
```

### CCTV headcount adapter

```http
POST   /v1/trips/{trip_id}/cctv-headcount
body: {
  "camera_id": "...",            # required; must belong to an NVR
  "vehicle_id": "...",           # required
  "stopover_id": "...",          # optional
  "stop_sequence": 0,            # optional
  "stop_latitude": 0.0,          # optional
  "stop_longitude": 0.0,         # optional
  "boarding_count": 0,           # required, >= 0
  "alighting_count": 0,          # required, >= 0
  "timestamp": "2026-12-20T08:00:00Z",  # optional, now if omitted
  "confidence": 0.9,             # optional, 0–1
  "evidence_ids": []             # optional
}
```

Records into `apc_counts` with `source='cctv'` and emits `cctv.headcount_recorded`. The camera must be registered and active on the NVR; validation failure returns 400/404 without recording anything.

### List CCTV counts for a trip

```http
GET /v1/trips/{trip_id}/apc-counts?source=cctv
```

Existing endpoint; filter `source='cctv'` client-side or add a `source` query param.

## Event types

Added to `packages/contracts/event-catalog.json`:

- `cctv.headcount_recorded` — aggregate CCTV count recorded for a trip/stopover
- `camera.online` / `camera.offline` — camera health transition
- `nvr.status_changed` — NVR status transition

Envelope fields follow the standard contract: `event_id`, `event_type`, `event_version`, `occurred_at`, `received_at`, `source`, `source_type`, `vehicle_id`, `trip_id`, `stopover_id`, `device_id` (camera_id), `correlation_id`, `causation_id`, `actor`, `payload`, `raw`. No raw video, no PII.

## Reconciliation integration

CCTV counts participate in existing stopover reconciliation (`app/domain.py` `aggregate_trip`):

- `cctv_boarding` != conductor `boarding` → `conductor_vs_cctv_boarding` source disagreement
- `cctv_alighting` != conductor `alighting` → `conductor_vs_cctv_alighting` source disagreement

Source disagreement is flagged, not resolved silently. Counts remain conditional until a qualified human reconciles conductor vs CCTV vs sensor vs QR vs ticket evidence.

## Privacy + retention + safety

- **No facial recognition.** No personal identity, no license plates as identifiers, no raw video frames in the event log or sandbox.
- **Retention:** footage retention is an operator policy decision stored on the NVR (`retention_days`). The sandbox stores only count events; video retention is production-deferred.
- **Access:** count events are read-only for auditors/finance/fleet; camera/NVR registry is writeable by fleet_manager/dispatcher/admin/operator.
- **No safety claim:** CCTV cannot certify door safety, passenger safety, or mechanical condition. It is a count corroboration source only.

## Sandbox vs production boundary

| | Sandbox (now) | Production (deferred) |
|---|---|---|
| NVR/camera registry | ✅ implemented stub | vendor selection, provisioning |
| RTSP/ONVIF/MJPEG/HLS ingestion | ❌ not implemented | NVR + camera integration |
| Local video recording | ❌ not implemented | NVR local storage |
| CCTV analytics (line crossing, occupancy) | ❌ not implemented | NVR/vendor analytics |
| Headcount counts into reconciliation | ✅ adapter stub | live analytics → counts |
| Retention, privacy, calibration, accuracy testing | ❌ not implemented | operator policy + independent test |

## Testing

- Registry CRUD + status transitions are tested with the in-memory SQLite sandbox.
- CCTV headcount adapter validation (unknown camera → 404, inactive camera → 400, negative count → 422) is tested.
- Counts are recorded with `source='cctv'` and reconcile via existing source-disagreement rules.
- No real camera, NVR, stream, or Android device is used. No production claims.

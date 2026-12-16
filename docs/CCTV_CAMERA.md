# CCTV camera spec — PoE edge primary, NVR optional, Android USB gateway

**Status:** accepted prototype spec — production deferred  
**Date:** 2026-12-16  
**Decisions:** ADR-0009 (camera-first, NVR optional), ADR-0010 (Android Edge Vision Gateway)

## Purpose

Provide optional electronic headcount corroboration at random provincial stops. Cameras mounted at the bus doorway/exit run analytics (line crossing, directional in/out, occupancy) and emit aggregate boarding/alighting/occupancy counts that flow into the existing headcount reconciliation as a `cctv` source, alongside conductor, QR, and sensor counts.

Three implementation paths are supported, in priority order:

1. **PoE edge camera (primary, recommended)** — dedicated IP camera over Cat5e/Cat6 PoE.
2. **Optional NVR** — added only when an operator wants centralized recording/retention.
3. **Android Edge Vision Gateway (budget)** — Android smartphone + Hikvision DS-U02 USB webcam via powered USB-C OTG PD hub, running on-device inference and JSON-only uplink.

CCTV is **corroborating only**: it never authorizes payment, revenue, safety, capacity release, or mechanical decisions. Unknown count stays unknown; never zero. No invented values.

## Architecture

```
Path 1 — PoE edge camera                      Path 3 — Android USB gateway
Camera (doorway/exit)                         Android phone + Hikvision DS-U02
   |                                           | USB-C OTG PD hub
   | Cat5e/Cat6 (802.3af/at PoE)               | USB UVC (MJPEG 720p)
   v                                           v
PoE switch on bus LAN                        Android edge app (TFLite 3-5 FPS)
   |                                           | aggregate JSON only
   v                                           v
Bus router / gateway (LAN VLAN) -----------> 4G/LTE / Wi-Fi
   |                                           |
   | Ethernet                                  v
   v                                   POST /v1/trips/{trip_id}/cctv-headcount
optional NVR <--- aggregate counts only       | source='cctv', camera_id
   |                                           v
   v                                  store.record_apc_count(...) --> apc_counts
   v                                               v
CCTV headcount adapter stub --> POST /v1/trips/{trip_id}/cctv-headcount   Headcount reconciliation
   | source='cctv', camera_id                       (conductor vs CCTV source disagreement)
   v
store.record_apc_count(...) --> apc_counts
```

- **Camera = primary device** (in all three paths). Registers in the camera registry (`nvr_cameras`), standalone or linked to an optional NVR.
- **NVR = optional.** Only for centralized recording/retention. A camera can operate standalone without an NVR (`nvr_id` nullable).
- **Android gateway = alternative primary device.** The Android phone is the edge compute + uplink; it never records raw video to the backend. It may optionally expose an on-demand WebRTC live view (`START_STREAM`/`STOP_STREAM`) — production-deferred.
- **No facial recognition, no personal identity, no raw video/PII in the event log.** Only aggregate counts + camera position/direction + confidence + timestamp.
- **No real-time video through the sandbox backend.** The sandbox adapter stub accepts a count via API; it does not ingest RTSP/ONVIF/USB streams or manage recording.

## How each camera type connects to the application

### Path 1 — PoE camera (recommended)

```
Camera (doorway/exit)
   |
   | Cat5e / Cat6 Ethernet (802.3af/at PoE: power + data, one cable)
   v
PoE switch (or PoE injector) — powered from bus 12/24V DC
   |
   | Ethernet
   v
Bus router / gateway (LAN, VLAN separate from passenger Wi-Fi)
   |
   | LAN
   v
Backend application (sandbox API / production adapter)
```

- One cable carries both DC power and data to the camera — no separate power adapter at the camera.
- Camera mounts at the doorway or exit, wired through the bus harness to the PoE switch near the dashboard.
- Camera gets an IP address via DHCP (or static) on the bus LAN.

### Path 3 — Android Edge Vision Gateway (budget)

```
Hikvision DS-U02 USB webcam
   |
   | USB UVC (MJPEG 720p @ 15–30fps)
   v
Powered USB-C OTG PD charging hub — powered from bus 12/24V DC
   |
   | USB-C
   v
Android smartphone (API 29+)
   | Kotlin edge app:
   | - CameraSourceAdapter (HikvisionUvcCameraAdapter / SandboxCameraAdapter)
   | - TensorFlow Lite on-device inference (3–5 FPS)
   | - Line-crossing / zone-occupancy tracking
   | - GPS + device health telemetry
   v
   | 4G/LTE or bus Wi-Fi (JSON only, no raw video)
   v
POST /v1/trips/{trip_id}/cctv-headcount  (source='cctv', camera_id)
```

### Adapter pattern (sandbox vs production)

```kotlin
interface CameraSourceAdapter {
    fun frames(): Flow<VideoFrame>
    fun health(): StateFlow<CameraHealth>
}

class SandboxCameraAdapter : CameraSourceAdapter {
    // Reads local MP4 loop files or static test images from assets/storage
    // Simulates bus boarding/cabin traffic without physical hardware
}

class HikvisionUvcCameraAdapter : CameraSourceAdapter {
    // Uses libuvc / AndroidUSBCamera via android.hardware.usb.UsbManager
    // Requests USB permission on USB_DEVICE_ATTACHED
    // Handles USB disconnect/reconnect (engine cranking, voltage dips)
    // MJPEG capture at 1280x720 with 640x480 fallback
    // UVC controls: exposure/brightness for low-light night routes
}
```

Edge inference emits structured JSON:

```json
{
  "bus_id": "BUS-001",
  "timestamp_utc": "2026-12-16T02:00:00Z",
  "camera_adapter": "HIKVISION_DS_U02_UVC",
  "camera_status": "ONLINE",
  "metrics": {
    "cabin_occupancy": 24,
    "entries_delta": 2,
    "exits_delta": 0
  },
  "gps": {
    "lat": 14.4081,
    "lng": 121.0415,
    "speed_kph": 38.5
  },
  "device_health": {
    "battery_pct": 82,
    "is_charging": true,
    "cpu_temp_c": 41.2,
    "network_type": "4G_LTE"
  }
}
```

This maps to the sandbox `cctv-headcount` endpoint: `camera_id` = Android serial / USB camera ID, `boarding_count` = `entries_delta`, `alighting_count` = `exits_delta`, `confidence` from detection confidence, `source='cctv'`.

## Data model

### `nvr_cameras` — camera registry (primary)

| Column | Type | Notes |
|---|---|---|
| camera_id | TEXT PK | `camera-` prefix, backend-assigned; Android serial or USB camera ID for gateway |
| nvr_id | TEXT FK (nullable) | owning NVR — **optional**, camera/gateway can be standalone |
| vehicle_id | TEXT FK | bus the camera serves |
| name | TEXT | human-readable camera name |
| position | TEXT | `doorway`, `exit`, `full`, `narrow` |
| direction | TEXT | `in`, `out`, `both` |
| rtsp_url, stream_type | TEXT | `rtsp`, `mjpeg`, `hls` (production PoE) |
| resolution, fps | TEXT/INT | stream settings (production) |
| analytics_enabled | INTEGER | 0/1 line crossing + occupancy |
| confidence_threshold | REAL | 0–1 |
| status | TEXT | `active`, `offline`, `maintenance`, `retired` |
| last_frame_at, health_status | TEXT | device health |
| created_at, updated_at | TEXT | audit |

### `nvrs` — NVR registry (optional/auxiliary)

| Column | Type | Notes |
|---|---|---|
| nvr_id | TEXT PK | `nvr-` prefix |
| name | TEXT | human-readable NVR name |
| make, model, serial_number | TEXT | hardware identity |
| ip_address, port, rtsp_port, onvif_port | TEXT/INT | network endpoints (production) |
| storage_path, retention_days | TEXT/INTEGER | local recording path + retention policy |
| storage_total_gb, storage_used_gb | REAL | storage capacity/usage |
| status | TEXT | `online`, `offline`, `degraded`, `maintenance`, `retired` |
| vehicle_id | TEXT FK | assigned bus |
| firmware_version, last_heartbeat, last_sync | TEXT | device health |
| created_at, updated_at | TEXT | audit |

### `apc_counts` (existing) — CCTV headcount records

Reused unchanged. A CCTV count is recorded with `source='cctv'`, `camera_id=<camera_id>`, `sensor_id=null`, plus `boarding_count`/`alighting_count`/`timestamp`/`confidence`/`evidence_ids`. Stopover linkage is optional; unlinked counts are still useful as corroboration.

## API

All endpoints require `fleet_manager`, `dispatcher`, `admin`, or `operator`.

### Camera registry (primary)

```http
POST   /v1/nvr/cameras
body: {
  "nvr_id": "...",              # optional; camera/gateway can be standalone
  "vehicle_id": "...",          # required
  "name": "...",                # required
  "position": "doorway",        # doorway | exit | full | narrow
  "direction": "in",            # in | out | both
  "rtsp_url": "...",            # optional (production PoE)
  "stream_type": "rtsp",        # optional
  "resolution": "1920x1080",    # optional
  "fps": 15.0,                  # optional
  "analytics_enabled": true,    # optional
  "confidence_threshold": 0.8,  # optional
  "status": "active"            # active | offline | maintenance | retired
}
GET    /v1/nvr/cameras?nvr_id={nvr_id}&vehicle_id={vehicle_id}&status={status}
GET    /v1/nvr/cameras/{camera_id}
PATCH  /v1/nvr/cameras/{camera_id}/status   body: {"status": "active|offline|maintenance|retired"}
```

### NVR registry (optional)

```http
POST   /v1/nvr
GET    /v1/nvr?status={status}&vehicle_id={vehicle_id}
GET    /v1/nvr/{nvr_id}
PATCH  /v1/nvr/{nvr_id}/status   body: {"status": "online|offline|degraded|maintenance|retired"}
```

### CCTV headcount adapter

```http
POST   /v1/trips/{trip_id}/cctv-headcount
body: {
  "camera_id": "...",           # required; must be an active registered camera
  "vehicle_id": "...",          # required
  "stopover_id": "...",         # optional
  "stop_sequence": 0,           # optional
  "stop_latitude": 0.0,         # optional
  "stop_longitude": 0.0,        # optional
  "boarding_count": 0,          # required, >= 0
  "alighting_count": 0,         # required, >= 0
  "timestamp": "2026-12-20T08:00:00Z",  # optional, now if omitted
  "confidence": 0.9,            # optional, 0–1
  "evidence_ids": []            # optional
}
```

Records into `apc_counts` with `source='cctv'` and emits `cctv.headcount_recorded`. The camera must be registered and active; validation failure returns 400/404 without recording anything.

### List CCTV counts for a trip

```http
GET /v1/trips/{trip_id}/apc-counts?source=cctv
```

Existing endpoint; filter `source='cctv'`.

## Event types

Added to `packages/contracts/event-catalog.json`:

- `cctv.headcount_recorded` — aggregate CCTV count recorded for a trip/stopover
- `camera.online` / `camera.offline` — camera health transition
- `nvr.status_changed` — NVR status transition (only when an NVR is present)

Envelope fields follow the standard contract. No raw video, no PII.

## Reconciliation integration

CCTV counts participate in existing stopover reconciliation:

- `cctv_boarding` != conductor `boarding` → `conductor_vs_cctv_boarding` source disagreement
- `cctv_alighting` != conductor `alighting` → `conductor_vs_cctv_alighting` source disagreement

Source disagreement is flagged, not resolved silently. Counts remain conditional until a qualified human reconciles conductor vs CCTV vs sensor vs QR vs ticket evidence.

## Privacy + retention + safety

- **No facial recognition.** No personal identity, no license plates as identifiers, no raw video frames in the event log or sandbox.
- **Retention:** footage retention is an operator policy decision (stored on NVR `retention_days`, or camera/gateway edge policy when standalone). The sandbox stores only count events; video retention is production-deferred.
- **Access:** count events are read-only for auditors/finance/fleet; camera/NVR registry is writeable by fleet_manager/dispatcher/admin/operator.
- **No safety claim:** CCTV cannot certify door safety, passenger safety, or mechanical condition. It is a count corroboration source only.

## Sandbox vs production boundary

| | Sandbox (now) | Production (deferred) |
|---|---|---|
| Camera registry | ✅ implemented stub | vendor selection, provisioning |
| Standalone PoE camera | ✅ registry + adapter stub | PoE switch + camera install |
| Android Edge Vision Gateway | ✅ registry accepts `camera_id` uplink | Kotlin app + TFLite + USB UVC + WebRTC |
| NVR (optional) | ✅ registry stub | centralized recording + retention |
| RTSP/ONVIF/MJPEG/HLS ingestion | ❌ not implemented | NVR + camera integration |
| Edge SD / Android local recording | ❌ not implemented | camera/gateway local storage |
| CCTV analytics (line crossing, occupancy) | ❌ not implemented | camera/NVR/vendor analytics or on-device TFLite |
| Headcount counts into reconciliation | ✅ adapter stub | live analytics → counts |
| Retention, privacy, calibration, accuracy testing | ❌ not implemented | operator policy + independent test |

## Testing

- Registry CRUD + status transitions are tested with the in-memory SQLite sandbox.
- CCTV headcount adapter validation (unknown camera → 404, inactive camera → 400, negative count → 422) is tested.
- Camera can register standalone without an NVR (supports Android gateway).
- Counts are recorded with `source='cctv'` and reconcile via existing source-disagreement rules.
- No real camera, NVR, stream, or Android device is used. No production claims.

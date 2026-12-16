# ADR-0010 — Android Edge Vision Gateway (budget camera setup)

**Status:** accepted prototype — production deferred  
**Date:** 2026-12-16  
**Supersedes/extends:** ADR-0009 (camera-first CCTV)

**Context:** PoE IP cameras + optional NVR are the recommended primary setup, but cost and bus-installation complexity may be prohibitive for small operators. A budget alternative is to repurpose an Android smartphone connected to a Hikvision DS-U02 2MP USB webcam via a powered USB-C OTG PD charging hub, running an edge telemetry application that performs on-device inference and uploads only JSON metadata.

**Decision:** Support the Android Edge Vision Gateway as a third, equal implementation path alongside (1) PoE edge cameras and (2) optional NVR.

- **Android phone = edge compute + uplink.** Runs Kotlin application targeting API 29+ (Android 10). Performs on-device TensorFlow Lite object detection (EfficientDet-Lite0 / YOLOv8n-int8) at 3–5 FPS to limit thermal load inside a hot bus cabin.
- **Hikvision DS-U02 = USB UVC camera.** Connected via powered USB-C OTG PD hub. App uses `libuvc` / `AndroidUSBCamera` via `android.hardware.usb.UsbManager` (not Camera2/CameraX External HAL, since budget Android kernels often omit external UVC HAL). Captures MJPEG at 1280x720 with 640x480 fallback; handles USB attach/detach (engine cranking, voltage dips).
- **No continuous raw video upload.** Raw frames stay on the Android device. Only lightweight JSON metadata (counts, bounding-box summaries, GPS, device health, timestamps) is uplinked.
- **On-demand live view only.** Remote backend command (`START_STREAM` / `STOP_STREAM`) temporarily streams downscaled video (720p @ 15fps) via WebRTC to an admin viewer; auto-terminates on close or timeout.
- **Adapter pattern:** `CameraSourceAdapter` interface with two implementations:
  1. `SandboxCameraAdapter` — reads local MP4 loop files / static test images (no hardware).
  2. `HikvisionUvcCameraAdapter` — real USB UVC ingestion.
- **Registration:** Android device + Hikvision camera registers as a standalone `nvr_cameras` entry (`nvr_id: null`, `position: "doorway"`, `status: "active"`). The Android serial or USB camera ID serves as `camera_id`.
- **Uplink:** `POST /v1/trips/{trip_id}/cctv-headcount` with `source='cctv'`, `camera_id`, `boarding_count`/`alighting_count`, `confidence`, optional `stopover_id`. Emits `cctv.headcount_recorded`.
- **Privacy:** No facial recognition, no personal identity, no raw video frames leave the device. WebRTC on-demand stream is production-deferred.
- **Concurrency:** USB disconnect/reconnect handled gracefully; inference throttled; camera health telemetry reported (battery, CPU temp, network type).

**Consequences:**
- Small operators get a low-cost headcount corroboration source without PoE switches or NVRs.
- Backend requires no changes — the existing `cctv-headcount` endpoint accepts the Android uplink.
- Android app, TFLite model, USB UVC library integration, and WebRTC are production-deferred build items.
- Fits the existing sandbox-vs-production adapter contract; no core rewrite.

"""
hecos/core/vision_core/camera/device_registry.py
Multi-source camera enumerator supporting USB/integrated cameras (fast DirectShow on Win11),
Browser Frame Relay (zero-conflict with webcam_feed), custom IP/RTSP cams, and OmniStage relay.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any, Dict, List, Optional

from hecos.core.logging import logger
from hecos.core.vision_core.camera.browser_relay import get_browser_relay
from hecos.core.vision_core.config.schema import VisionCameraHubConfig

# Prevent OpenCV 4.13 from probing Orbbec depth devices or spamming C++ warnings on Windows
os.environ.setdefault("OPENCV_VIDEOIO_PRIORITY_OBSENSOR", "0")

# Shared re-entrant lock protecting ALL OpenCV VideoCapture / DirectShow hardware calls
# across device probing, background frame broker captures, and plugin snapshots.
CAMERA_HARDWARE_LOCK = threading.RLock()
_PROBE_LOCK = CAMERA_HARDWARE_LOCK
_LAST_USB_SCAN: List[Dict[str, Any]] = []
_LAST_USB_SCAN_TS: float = 0.0
_LAST_USB_PROBED: bool = False
_SCAN_CACHE_TTL = 20.0
_CV2_SCAN_WARNED = False

_CANDIDATE_MODES = [
    (3840, 2160),
    (2560, 1440),
    (1920, 1080),
    (1280, 720),
    (800, 600),
    (640, 480),
]


def _probe_capture_capabilities(cap) -> Dict[str, Any]:
    """Probe supported WxH resolutions, native maximum resolution, and FPS on an opened cv2.VideoCapture."""
    init_w = int(cap.get(3) or 0)
    init_h = int(cap.get(4) or 0)
    fps = round(float(cap.get(5) or 0.0), 1)
    seen_dims = set()
    supported: List[tuple[int, int]] = []

    if init_w > 0 and init_h > 0:
        seen_dims.add((init_w, init_h))
        supported.append((init_w, init_h))

    for tw, th in _CANDIDATE_MODES:
        try:
            cap.set(3, float(tw))
            cap.set(4, float(th))
            aw = int(cap.get(3) or 0)
            ah = int(cap.get(4) or 0)
            if aw > 0 and ah > 0 and (aw, ah) not in seen_dims:
                seen_dims.add((aw, ah))
                supported.append((aw, ah))
        except Exception:
            continue

    supported.sort(key=lambda wh: (wh[0] * wh[1], wh[0]), reverse=True)
    max_w, max_h = supported[0] if supported else (init_w, init_h)
    res_labels = [f"{w}x{h}" for (w, h) in supported]
    return {
        "initial_resolution": f"{init_w}x{init_h}" if (init_w and init_h) else "auto",
        "max_width": int(max_w or 0),
        "max_height": int(max_h or 0),
        "max_resolution": f"{max_w}x{max_h}" if (max_w and max_h) else "auto",
        "supported_resolutions": res_labels,
        "fps": fps if fps > 0 else None,
    }


def _open_capture_fast(index: int):
    try:
        from hecos.core.system.stdio_guard import ensure_safe_stdio_fds
        ensure_safe_stdio_fds(reconfigure_utf8=False)
    except Exception:
        pass
    import cv2
    if os.name == "nt" and hasattr(cv2, "CAP_DSHOW"):
        cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        if cap is not None and cap.isOpened():
            return cap
        if cap is not None:
            cap.release()
    return cv2.VideoCapture(index)


def get_cached_usb_camera(camera_id: str) -> Optional[Dict[str, Any]]:
    """Return cached USB camera metadata without touching OpenCV hardware."""
    target = str(camera_id or "").strip()
    with CAMERA_HARDWARE_LOCK:
        for cam in _LAST_USB_SCAN:
            if cam.get("id") == target:
                return dict(cam)
    return None


def probe_usb_cameras(max_indices: int = 4, force_refresh: bool = False) -> List[Dict[str, Any]]:
    """Probe connected OS cameras (0..max_indices-1) safely without holding hardware locks."""
    global _LAST_USB_SCAN, _LAST_USB_SCAN_TS, _LAST_USB_PROBED, _CV2_SCAN_WARNED
    with CAMERA_HARDWARE_LOCK:
        now = time.time()
        if not force_refresh and _LAST_USB_PROBED and (now - _LAST_USB_SCAN_TS) < _SCAN_CACHE_TTL:
            return list(_LAST_USB_SCAN)
        if not force_refresh and get_browser_relay().is_claimed():
            return list(_LAST_USB_SCAN)
        if not force_refresh and _LAST_USB_SCAN:
            try:
                from hecos.core.vision_core.camera.live_stream import get_live_stream_hub
                if get_live_stream_hub().get_latest_if_active("usb_0") is not None:
                    return list(_LAST_USB_SCAN)
            except Exception:
                pass
        if force_refresh:
            try:
                from hecos.core.vision_core.camera.live_stream import get_live_stream_hub
                get_live_stream_hub().release_local_usb_streams()
            except Exception:
                pass

        found: List[Dict[str, Any]] = []
        try:
            import cv2  # noqa: F401
        except Exception as exc:
            if not _CV2_SCAN_WARNED:
                _CV2_SCAN_WARNED = True
                logger.warning(f"[VISION:CAM] OpenCV unavailable for USB camera scan: {exc}")
            _LAST_USB_SCAN = []
            _LAST_USB_SCAN_TS = now
            _LAST_USB_PROBED = True
            return found

        for idx in range(max(1, int(max_indices))):
            cap = None
            try:
                cap = _open_capture_fast(idx)
                if cap is not None and cap.isOpened():
                    caps = _probe_capture_capabilities(cap)
                    res_str = caps["max_resolution"] if caps["max_resolution"] != "auto" else caps["initial_resolution"]
                    found.append({
                        "id": f"usb_{idx}",
                        "name": f"Local Camera #{idx}" + (" (Integrated / Primary)" if idx == 0 else " (External USB)"),
                        "kind": "usb",
                        "index": idx,
                        "url": "",
                        "resolution": res_str,
                        "max_width": caps["max_width"],
                        "max_height": caps["max_height"],
                        "max_resolution": caps["max_resolution"],
                        "supported_resolutions": caps["supported_resolutions"],
                        "fps": caps["fps"],
                        "available": True,
                        "builtin": True,
                    })
            except Exception as exc:
                logger.debug(f"[VISION:CAM] Probe index {idx} skipped: {exc}")
            finally:
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:
                        pass

        _LAST_USB_SCAN = list(found)
        _LAST_USB_SCAN_TS = now
        _LAST_USB_PROBED = True
        return found


def list_all_cameras(
    hub_cfg: Optional[VisionCameraHubConfig] = None,
    *,
    probe_hardware: bool = False,
    force_refresh: bool = False,
) -> List[Dict[str, Any]]:
    """
    Return the unified registry of available cameras:
    - Browser Frame Relay (zero-conflict when webcam_feed/browser owns camera)
    - Local USB/Integrated cameras (probed on demand or usb_0 default)
    - OmniStage / go2rtc Relay (if configured)
    - User-configured RTSP / HTTP MJPEG IP cameras
    """
    cfg = hub_cfg or VisionCameraHubConfig()
    cameras: List[Dict[str, Any]] = []

    # 1. Local USB cameras
    if probe_hardware:
        cameras.extend(probe_usb_cameras(force_refresh=force_refresh))
    elif _LAST_USB_SCAN:
        cameras.extend(list(_LAST_USB_SCAN))

    if not any(c["id"] == "usb_0" for c in cameras):
        cameras.insert(0, {
            "id": "usb_0",
            "name": "Local Camera #0 (Primary PC Webcam)",
            "kind": "usb",
            "index": 0,
            "url": "",
            "resolution": "auto",
            "available": True,
            "builtin": True,
        })

    # 2. Browser Relay source
    relay_st = get_browser_relay().get_status()
    relay_res = relay_st.get("resolution") or "live"
    cameras.append({
        "id": "browser",
        "name": f"Browser / Webcam Feed Relay ({relay_st.get('source_label') or 'WebRTC'})",
        "kind": "browser",
        "index": None,
        "url": "",
        "resolution": relay_res,
        "max_width": relay_st.get("width") or 0,
        "max_height": relay_st.get("height") or 0,
        "supported_resolutions": [relay_res] if relay_res != "live" else [],
        "available": bool(relay_st.get("active")),
        "builtin": True,
    })

    # 3. OmniStage / go2rtc shared snapshot relay (future Piano #4 zero-conflict hook)
    if cfg.omnistage_relay_url and cfg.omnistage_relay_url.strip():
        cameras.append({
            "id": "omnistage_relay",
            "name": "OmniStage / go2rtc Shared Relay",
            "kind": "http_mjpeg",
            "index": None,
            "url": cfg.omnistage_relay_url.strip(),
            "resolution": "relay",
            "available": True,
            "builtin": True,
        })

    # 4. User-configured IP / RTSP / USB cameras
    seen = {c["id"] for c in cameras}
    for custom in cfg.custom_cameras or []:
        if custom.id in seen:
            continue
        cameras.append({
            "id": custom.id,
            "name": custom.name or custom.id,
            "kind": custom.kind,
            "index": custom.index,
            "url": custom.url,
            "resolution": "stream",
            "available": bool(custom.enabled),
            "builtin": False,
        })
        seen.add(custom.id)

    return cameras


def resolve_camera_descriptor(
    camera_id: str,
    hub_cfg: Optional[VisionCameraHubConfig] = None,
) -> Dict[str, Any]:
    """Resolve a camera ID into its concrete capture descriptor."""
    cid = str(camera_id or "usb_0").strip()
    cams = list_all_cameras(hub_cfg, probe_hardware=False)
    for c in cams:
        if c["id"] == cid:
            return c
    if cid.startswith("usb_"):
        try:
            idx = int(cid.split("_", 1)[1])
            return {"id": cid, "name": f"Local Camera #{idx}", "kind": "usb", "index": idx, "url": ""}
        except ValueError:
            pass
    return {"id": "usb_0", "name": "Local Camera #0", "kind": "usb", "index": 0, "url": ""}

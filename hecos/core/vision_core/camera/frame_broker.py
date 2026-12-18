"""
hecos/core/vision_core/camera/frame_broker.py
Zero-conflict, strictly RAM-only ephemeral frame acquisition across:
1. Direct client-uploaded frame bytes (browser WebRTC enrollment / Face Login)
2. OmniStage / go2rtc shared snapshot relay (when configured)
3. Browser Frame Relay (when webcam_feed / browser already owns camera on Windows)
4. Custom IP / RTSP / HTTP MJPEG camera
5. Direct OpenCV USB / integrated camera (CAP_DSHOW fast open + immediate release)
"""
from __future__ import annotations

import base64
import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional

from hecos.core.logging import logger
from hecos.core.vision_core.camera.browser_relay import get_browser_relay
from hecos.core.vision_core.camera.device_registry import (
    CAMERA_HARDWARE_LOCK,
    get_cached_usb_camera,
    resolve_camera_descriptor,
)
from hecos.core.vision_core.config.schema import VisionCameraHubConfig

os.environ.setdefault("OPENCV_VIDEOIO_PRIORITY_OBSENSOR", "0")
_CAPTURE_LOCK = CAMERA_HARDWARE_LOCK


@dataclass
class EphemeralFrame:
    """In-memory camera frame container; never persisted to disk."""
    bgr: Any  # numpy.ndarray (H, W, 3) BGR
    jpeg_bytes: bytes
    width: int
    height: int
    source_id: str
    source_kind: str
    captured_at: float
    seq: Optional[int] = None

    def to_b64_dict(
        self,
        name: str = "ephemeral_camera.jpg",
        max_px: int = 0,
        jpeg_quality: int = 85,
    ) -> dict:
        """Encode frame in RAM as base64 JPEG, optionally downscaling max dimension to max_px (0 = native)."""
        raw_bytes = self.jpeg_bytes
        try:
            px_limit = int(max_px or 0)
        except (TypeError, ValueError):
            px_limit = 0
        try:
            q_val = max(30, min(100, int(jpeg_quality or 85)))
        except (TypeError, ValueError):
            q_val = 85

        if px_limit > 0 and raw_bytes:
            try:
                import io
                from PIL import Image

                with Image.open(io.BytesIO(raw_bytes)) as img:
                    w, h = img.size
                    if max(w, h) > px_limit:
                        rgb = img.convert("RGB")
                        resampling = getattr(Image, "Resampling", Image).LANCZOS
                        rgb.thumbnail((px_limit, px_limit), resampling)
                        buf = io.BytesIO()
                        rgb.save(buf, format="JPEG", quality=q_val, optimize=True)
                        raw_bytes = buf.getvalue()
            except Exception as exc:
                logger.debug(f"[VISION:FRAME] RAM downscale skipped ({exc}); using native frame.")

        return {
            "data_b64": base64.b64encode(raw_bytes).decode("utf-8"),
            "mime_type": "image/jpeg",
            "name": name,
        }

    def wipe(self) -> None:
        """Best-effort reference drop for strict RAM hygiene."""
        self.bgr = None
        self.jpeg_bytes = b""


def decode_jpeg_bytes(raw_bytes: bytes, source_id: str = "upload", source_kind: str = "upload") -> Optional[EphemeralFrame]:
    """Decode raw image bytes (JPEG/PNG) into an in-memory EphemeralFrame."""
    if not raw_bytes:
        return None
    try:
        import cv2
        import numpy as np
        arr = np.frombuffer(raw_bytes, dtype=np.uint8)
        bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if bgr is None or bgr.size == 0:
            return None
        h, w = bgr.shape[:2]
        ok, enc = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        jpg = enc.tobytes() if ok else bytes(raw_bytes)
        return EphemeralFrame(
            bgr=bgr,
            jpeg_bytes=jpg,
            width=int(w),
            height=int(h),
            source_id=source_id,
            source_kind=source_kind,
            captured_at=time.time(),
        )
    except Exception as exc:
        logger.warning(f"[VISION:BROKER] Failed decoding image bytes: {exc}")
        return None


def decode_base64_frame(data_url_or_b64: str, source_id: str = "browser_upload") -> Optional[EphemeralFrame]:
    raw = str(data_url_or_b64 or "").strip()
    if not raw:
        return None
    if "," in raw and raw.lower().startswith("data:image"):
        raw = raw.split(",", 1)[1]
    try:
        return decode_jpeg_bytes(base64.b64decode(raw, validate=False), source_id=source_id, source_kind="browser_upload")
    except Exception as exc:
        logger.debug(f"[VISION:BROKER] Invalid base64 frame: {exc}")
        return None


def _fetch_http_snapshot(url: str, source_id: str, timeout: float = 4.0) -> Optional[EphemeralFrame]:
    try:
        import requests
        r = requests.get(url, timeout=timeout)
        if r.status_code == 200 and r.content:
            return decode_jpeg_bytes(r.content, source_id=source_id, source_kind="http_snapshot")
    except Exception as exc:
        logger.debug(f"[VISION:BROKER] HTTP snapshot failed for '{url}': {exc}")
    return None


_CONSECUTIVE_FAILS: dict = {}
_NEXT_RETRY_AT: dict = {}
_BACKOFF_BASE_SEC = 15.0
_BACKOFF_MAX_SEC = 120.0
_CV2_MISSING_WARNED = False


def clear_capture_backoff(source_id: Optional[str] = None) -> None:
    """Reset camera hardware backoff timers (e.g. when Browser Relay becomes active)."""
    with _CAPTURE_LOCK:
        if source_id:
            _CONSECUTIVE_FAILS.pop(source_id, None)
            _NEXT_RETRY_AT.pop(source_id, None)
        else:
            _CONSECUTIVE_FAILS.clear()
            _NEXT_RETRY_AT.clear()


def _try_read_single_backend(target: Any, backend_flag: Optional[int], width: int, height: int, warmup_frames: int):
    import cv2
    cap = None
    try:
        cap = cv2.VideoCapture(target, backend_flag) if backend_flag is not None else cv2.VideoCapture(target)
        if cap is None or not cap.isOpened():
            return False, None
        if isinstance(target, int):
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, float(width))
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, float(height))
        for _ in range(max(0, int(warmup_frames))):
            cap.read()
            time.sleep(0.04)
        # Retry a few reads so cold USB webcams finish auto-exposure init
        for _ in range(6):
            ret, bgr = cap.read()
            if ret and bgr is not None and bgr.size > 0:
                return True, bgr
            time.sleep(0.06)
        return True, None
    finally:
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass


def _capture_opencv_source(
    target: Any,
    *,
    source_id: str,
    source_kind: str,
    width: int = 640,
    height: int = 480,
    warmup_frames: int = 3,
    jpeg_quality: int = 85,
    allow_backoff: bool = False,
) -> Optional[EphemeralFrame]:
    global _CV2_MISSING_WARNED
    with _CAPTURE_LOCK:
        if allow_backoff and time.monotonic() < _NEXT_RETRY_AT.get(source_id, 0.0):
            return None
        try:
            try:
                import cv2
            except ImportError as exc:
                if not _CV2_MISSING_WARNED:
                    _CV2_MISSING_WARNED = True
                    logger.warning(f"[VISION:BROKER] OpenCV (cv2) unavailable ({exc}); skipping local OpenCV capture.")
                if allow_backoff:
                    _NEXT_RETRY_AT[source_id] = time.monotonic() + _BACKOFF_MAX_SEC
                return None
            bgr = None
            if isinstance(target, int) and os.name == "nt" and hasattr(cv2, "CAP_DSHOW"):
                dshow_opened, bgr = _try_read_single_backend(target, cv2.CAP_DSHOW, width, height, warmup_frames)
                # Only probe default Windows backend (MSMF) if DirectShow failed to open on an explicit user request
                if bgr is None and not dshow_opened and not allow_backoff:
                    _, bgr = _try_read_single_backend(target, None, width, height, warmup_frames)
            else:
                _, bgr = _try_read_single_backend(target, None, width, height, warmup_frames)

            if bgr is None or bgr.size == 0:
                prev_fails = _CONSECUTIVE_FAILS.get(source_id, 0) + 1
                _CONSECUTIVE_FAILS[source_id] = prev_fails
                if allow_backoff:
                    delay = min(_BACKOFF_MAX_SEC, _BACKOFF_BASE_SEC * (2 ** min(prev_fails - 1, 3)))
                    _NEXT_RETRY_AT[source_id] = time.monotonic() + delay
                # Warn on explicit failure or persistent background failure (prev_fails == 2 avoids startup race spam)
                warn_threshold = 2 if allow_backoff else 1
                if prev_fails == warn_threshold:
                    logger.warning(
                        f"[VISION:BROKER] Failed reading frame from '{source_id}' "
                        "(camera may be held exclusively by browser/another app; Browser Relay / Webcam Feed widget shares it automatically)."
                    )
                else:
                    logger.debug(f"[VISION:BROKER] Unable to read '{source_id}' (attempt #{prev_fails}, backoff={allow_backoff}).")
                return None

            if _CONSECUTIVE_FAILS.get(source_id, 0) > 0:
                logger.info(f"[VISION:BROKER] Camera '{source_id}' recovered and streaming frames.")
            _CONSECUTIVE_FAILS[source_id] = 0
            _NEXT_RETRY_AT.pop(source_id, None)

            h, w = bgr.shape[:2]
            ok, enc = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), int(jpeg_quality)])
            if not ok:
                return None

            return EphemeralFrame(
                bgr=bgr,
                jpeg_bytes=enc.tobytes(),
                width=int(w),
                height=int(h),
                source_id=source_id,
                source_kind=source_kind,
                captured_at=time.time(),
            )
        except Exception as exc:
            logger.error(f"[VISION:BROKER] Capture error on '{source_id}': {exc}")
            return None


def capture_ephemeral_frame(
    hub_cfg: Optional[VisionCameraHubConfig] = None,
    *,
    camera_id: Optional[str] = None,
    image_b64: Optional[str] = None,
    image_bytes: Optional[bytes] = None,
    jpeg_quality: int = 85,
    allow_backoff: bool = False,
    live_stream: bool = False,
    wait_after_seq: Optional[int] = None,
) -> Optional[EphemeralFrame]:
    """
    Capture a single ephemeral frame strictly in RAM using the zero-conflict priority chain:
    direct upload -> OmniStage relay -> Browser relay (if active & preferred) -> selected camera.
    When `live_stream=True` (or when a shared live stream is already running for the target camera),
    frames are served from RAM at native FPS without reopening DirectShow every frame.
    """
    if image_bytes:
        return decode_jpeg_bytes(image_bytes, source_id=camera_id or "direct_bytes", source_kind="upload")
    if image_b64:
        return decode_base64_frame(image_b64, source_id=camera_id or "browser_upload")

    cfg = hub_cfg or VisionCameraHubConfig()
    target_id = str(camera_id or cfg.active_camera_id or "usb_0").strip()
    relay = get_browser_relay()

    # 1. Explicit Browser Relay or zero-conflict fallback when browser owns USB cam
    if target_id == "browser" or (cfg.prefer_browser_relay and target_id.startswith("usb_")):
        relay_max_age = 35.0 if allow_backoff else None
        fresh = relay.get_fresh_frame(max_age_sec=relay_max_age)
        if fresh:
            raw_jpg, label, _age = fresh
            frame = decode_jpeg_bytes(raw_jpg, source_id="browser", source_kind="browser_relay")
            if frame is not None:
                return frame
        if target_id == "browser":
            return None
        if allow_backoff and relay.is_claimed():
            logger.debug(f"[VISION:BROKER] Yielding '{target_id}' DirectShow capture while browser opens webcam.")
            return None

    # 2. Explicit OmniStage / go2rtc HTTP snapshot relay
    if target_id == "omnistage_relay" and cfg.omnistage_relay_url:
        return _fetch_http_snapshot(cfg.omnistage_relay_url, source_id="omnistage_relay")

    # 3. Resolve camera descriptor (USB / RTSP / HTTP MJPEG)
    desc = resolve_camera_descriptor(target_id, cfg)
    kind = desc.get("kind", "usb")
    url = str(desc.get("url") or "").strip()

    if kind == "http_mjpeg" and url:
        snap = _fetch_http_snapshot(url, source_id=desc["id"])
        if snap is not None:
            return snap
        return _capture_opencv_source(
            url,
            source_id=desc["id"],
            source_kind="http_mjpeg",
            warmup_frames=1,
            jpeg_quality=jpeg_quality,
            allow_backoff=allow_backoff,
        )

    if kind == "rtsp" and url:
        if live_stream:
            from hecos.core.vision_core.camera.live_stream import get_live_stream_hub
            s_frame = get_live_stream_hub().acquire_frame(
                desc["id"],
                url,
                source_kind="rtsp",
                width=0,
                height=0,
                jpeg_quality=jpeg_quality,
                wait_after_seq=wait_after_seq,
                wait_timeout=0.45,
            )
            if s_frame is not None:
                return s_frame
        else:
            from hecos.core.vision_core.camera.live_stream import get_live_stream_hub
            cached_s = get_live_stream_hub().get_latest_if_active(desc["id"], jpeg_quality=jpeg_quality)
            if cached_s is not None:
                return cached_s
        return _capture_opencv_source(
            url,
            source_id=desc["id"],
            source_kind="rtsp",
            warmup_frames=2,
            jpeg_quality=jpeg_quality,
            allow_backoff=allow_backoff,
        )

    idx = int(desc.get("index") if desc.get("index") is not None else 0)
    req_w, req_h = int(cfg.capture_width), int(cfg.capture_height)
    res_mode = str(getattr(cfg, "capture_resolution_mode", "auto_max") or "auto_max").strip().lower()
    if res_mode == "auto_max":
        max_w = int(desc.get("max_width") or 0)
        max_h = int(desc.get("max_height") or 0)
        if not (max_w and max_h):
            cached = get_cached_usb_camera(desc.get("id"))
            if cached:
                max_w = int(cached.get("max_width") or 0)
                max_h = int(cached.get("max_height") or 0)
        if not (max_w and max_h) and not allow_backoff and not live_stream:
            try:
                from hecos.core.vision_core.camera.device_registry import probe_usb_cameras
                for probed in probe_usb_cameras(max_indices=max(1, idx + 1), force_refresh=False):
                    if probed.get("id") == desc.get("id"):
                        max_w = int(probed.get("max_width") or 0)
                        max_h = int(probed.get("max_height") or 0)
                        break
            except Exception:
                pass
        if max_w > 0 and max_h > 0:
            req_w, req_h = max_w, max_h
    elif "x" in res_mode and res_mode != "custom":
        try:
            pw, ph = res_mode.split("x", 1)
            if int(pw) >= 320 and int(ph) >= 240:
                req_w, req_h = int(pw), int(ph)
        except Exception:
            pass

    from hecos.core.vision_core.camera.live_stream import get_live_stream_hub
    stream_hub = get_live_stream_hub()
    if live_stream:
        if relay.is_claimed() and cfg.prefer_browser_relay:
            return None
        frame = stream_hub.acquire_frame(
            desc["id"],
            idx,
            source_kind="usb",
            width=req_w,
            height=req_h,
            jpeg_quality=jpeg_quality,
            wait_after_seq=wait_after_seq,
            wait_timeout=0.45,
        )
    else:
        frame = stream_hub.get_latest_if_active(desc["id"], jpeg_quality=jpeg_quality)
        if frame is None:
            frame = _capture_opencv_source(
                idx,
                source_id=desc["id"],
                source_kind="usb",
                width=req_w,
                height=req_h,
                warmup_frames=cfg.warmup_frames,
                jpeg_quality=jpeg_quality,
                allow_backoff=allow_backoff,
            )
    # Last-resort fallback for throttled background browser tabs still holding hardware USB lock
    if frame is None and cfg.prefer_browser_relay and target_id.startswith("usb_"):
        recent = get_browser_relay().get_fresh_frame(max_age_sec=60.0)
        if recent:
            raw_jpg, _, age = recent
            fallback_fr = decode_jpeg_bytes(raw_jpg, source_id="browser", source_kind="browser_relay")
            if fallback_fr is not None:
                logger.debug(
                    f"[VISION:BROKER] Hardware '{target_id}' busy; served recent Browser Relay frame (age={age:.1f}s)."
                )
                return fallback_fr
    return frame

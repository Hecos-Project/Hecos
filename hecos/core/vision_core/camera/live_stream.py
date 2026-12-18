"""
hecos/core/vision_core/camera/live_stream.py
Persistent, shared RAM-only OpenCV stream hub for smooth multi-consumer FPS:
- Keeps a single VideoCapture open while MJPEG / Recorder / HUD are actively reading.
- Prefers CAP_DSHOW + MJPG + BUFFERSIZE=1 on Windows for native ~25-30 FPS without stutter.
- Yields immediately (closes capture) whenever Browser WebRTC claims the webcam.
- Auto-closes idle captures after a short inactivity timeout so camera LED turns off.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any, Dict, Optional, Tuple

from hecos.core.logging import logger
from hecos.core.vision_core.camera.device_registry import CAMERA_HARDWARE_LOCK

_IDLE_AUTO_RELEASE_SEC = 6.0
_FRAME_STALE_SEC = 3.0


def _ensure_stdio() -> None:
    try:
        from hecos.core.system.stdio_guard import ensure_safe_stdio_fds
        ensure_safe_stdio_fds(reconfigure_utf8=False)
    except Exception:
        pass


def _open_persistent_capture(target: Any, width: int, height: int):
    """Open cv2.VideoCapture with standard CAP_DSHOW + resolution (no forced MJPG/FPS overrides)."""
    import cv2

    _ensure_stdio()
    cap = None
    if isinstance(target, int) and os.name == "nt" and hasattr(cv2, "CAP_DSHOW"):
        cap = cv2.VideoCapture(target, cv2.CAP_DSHOW)
        if cap is None or not cap.isOpened():
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
            cap = cv2.VideoCapture(target)
    else:
        cap = cv2.VideoCapture(target)

    if cap is None or not cap.isOpened():
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass
        return None

    try:
        if isinstance(target, int) and width > 0 and height > 0:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, float(width))
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, float(height))
    except Exception:
        pass
    return cap


class _SharedCaptureStream:
    """Single-camera background reader thread feeding latest BGR + cached JPEG to any reader."""

    def __init__(
        self,
        source_id: str,
        target: Any,
        *,
        source_kind: str = "usb",
        width: int = 1280,
        height: int = 720,
    ) -> None:
        self.source_id = source_id
        self.target = target
        self.source_kind = source_kind
        self.width = int(width or 0)
        self.height = int(height or 0)

        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._stop_ev = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._seq: int = 0
        self._bgr: Any = None
        self._frame_w: int = 0
        self._frame_h: int = 0
        self._captured_at: float = 0.0
        self._cached_jpeg_seq: int = -1
        self._cached_jpeg_quality: int = -1
        self._cached_jpeg: bytes = b""
        self._last_consumer_mono: float = time.monotonic()
        self._open_failed_at: float = 0.0

    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive() and not self._stop_ev.is_set()

    def ensure_started(self) -> None:
        with self._lock:
            self._last_consumer_mono = time.monotonic()
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_ev.clear()
            self._thread = threading.Thread(
                target=self._run,
                name=f"VisionStream-{self.source_id}",
                daemon=True,
            )
            self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_ev.set()
        with self._lock:
            th = self._thread
            self._cond.notify_all()
        if th is not None and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=max(0.2, float(timeout)))
        with self._lock:
            self._thread = None
            self._bgr = None
            self._cached_jpeg = b""
            self._cached_jpeg_seq = -1

    def _run(self) -> None:
        from hecos.core.vision_core.camera.browser_relay import get_browser_relay

        cap = None
        try:
            with CAMERA_HARDWARE_LOCK:
                if self._stop_ev.is_set():
                    return
                if (self.source_kind == "usb" or isinstance(self.target, int)) and get_browser_relay().is_claimed():
                    return
                cap = _open_persistent_capture(self.target, self.width, self.height)
            if cap is None:
                with self._lock:
                    self._open_failed_at = time.monotonic()
                    self._cond.notify_all()
                return

            # Yield immediately if Browser WebRTC claimed the webcam while DirectShow was opening
            if self._stop_ev.is_set() or (
                (self.source_kind == "usb" or isinstance(self.target, int)) and get_browser_relay().is_claimed()
            ):
                return

            # Discard cold startup frames (USB cameras often emit 1-2 black frames right after open)
            for _ in range(2):
                if self._stop_ev.is_set():
                    return
                cap.read()
                self._stop_ev.wait(0.03)

            with self._lock:
                # Start idle clock AFTER hardware open + warmup completes so slow driver init never triggers immediate close
                self._last_consumer_mono = time.monotonic()

            logger.info(
                f"[VISION:STREAM] Opened persistent capture for '{self.source_id}' "
                f"({self.width or 'auto'}x{self.height or 'auto'})."
            )
            fail_streak = 0
            black_skip = 0
            while not self._stop_ev.is_set():
                if (time.monotonic() - self._last_consumer_mono) > _IDLE_AUTO_RELEASE_SEC:
                    logger.debug(f"[VISION:STREAM] Releasing idle stream '{self.source_id}'.")
                    break

                ret, bgr = cap.read()
                if not ret or bgr is None or getattr(bgr, "size", 0) == 0:
                    fail_streak += 1
                    if fail_streak >= 15:
                        logger.warning(f"[VISION:STREAM] Read stalled on '{self.source_id}'; closing stream.")
                        break
                    self._stop_ev.wait(0.03)
                    continue

                if self._seq == 0 and black_skip < 5 and float(bgr.mean()) < 1.5:
                    black_skip += 1
                    self._stop_ev.wait(0.03)
                    continue

                fail_streak = 0
                h, w = bgr.shape[:2]
                now_ts = time.time()
                with self._lock:
                    self._seq += 1
                    self._bgr = bgr
                    self._frame_w = int(w)
                    self._frame_h = int(h)
                    self._captured_at = now_ts
                    self._cond.notify_all()
        except Exception as exc:
            logger.debug(f"[VISION:STREAM] Reader error on '{self.source_id}': {exc}")
        finally:
            if cap is not None:
                with CAMERA_HARDWARE_LOCK:
                    try:
                        cap.release()
                    except Exception:
                        pass
            with self._lock:
                self._bgr = None
                self._cached_jpeg = b""
                self._cached_jpeg_seq = -1
                self._thread = None
                self._cond.notify_all()

    def get_frame(
        self,
        *,
        jpeg_quality: int = 85,
        wait_after_seq: Optional[int] = None,
        wait_timeout: float = 0.0,
    ) -> Tuple[Optional[Any], int]:
        from hecos.core.vision_core.camera.frame_broker import EphemeralFrame
        import cv2

        q = max(30, min(100, int(jpeg_quality or 85)))
        deadline = time.monotonic() + max(0.0, float(wait_timeout or 0.0))

        with self._lock:
            self._last_consumer_mono = time.monotonic()
            while not self._stop_ev.is_set():
                has_bgr = self._bgr is not None and (time.time() - self._captured_at) <= _FRAME_STALE_SEC
                is_new = wait_after_seq is None or self._seq > int(wait_after_seq)
                if has_bgr and is_new:
                    seq = self._seq
                    bgr_copy = self._bgr.copy()
                    w = self._frame_w
                    h = self._frame_h
                    captured_at = self._captured_at
                    if self._cached_jpeg_seq == seq and self._cached_jpeg_quality == q and self._cached_jpeg:
                        jpg = self._cached_jpeg
                    else:
                        ok, enc = cv2.imencode(".jpg", bgr_copy, [int(cv2.IMWRITE_JPEG_QUALITY), q])
                        if not ok:
                            return None, seq
                        jpg = enc.tobytes()
                        self._cached_jpeg = jpg
                        self._cached_jpeg_seq = seq
                        self._cached_jpeg_quality = q
                    return (
                        EphemeralFrame(
                            bgr=bgr_copy,
                            jpeg_bytes=jpg,
                            width=w,
                            height=h,
                            source_id=self.source_id,
                            source_kind=self.source_kind,
                            captured_at=captured_at,
                            seq=seq,
                        ),
                        seq,
                    )

                if (self._open_failed_at > 0 or self._thread is None) and self._bgr is None:
                    return None, self._seq
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None, self._seq
                self._cond.wait(timeout=remaining)

        return None, self._seq


class SharedStreamHub:
    """Process-wide registry managing active SharedCaptureStream instances."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._streams: Dict[str, _SharedCaptureStream] = {}

    def get_latest_if_active(
        self,
        source_id: str,
        *,
        jpeg_quality: int = 85,
    ) -> Optional[Any]:
        with self._lock:
            st = self._streams.get(str(source_id or ""))
            if st is None or not st.is_running():
                return None
        frame, _ = st.get_frame(jpeg_quality=jpeg_quality, wait_timeout=0.0)
        return frame

    def acquire_frame(
        self,
        source_id: str,
        target: Any,
        *,
        source_kind: str = "usb",
        width: int = 1280,
        height: int = 720,
        jpeg_quality: int = 85,
        wait_after_seq: Optional[int] = None,
        wait_timeout: float = 0.45,
    ) -> Optional[Any]:
        sid = str(source_id or "usb_0")
        with self._lock:
            st = self._streams.get(sid)
            if st is not None and (st.target != target or not st.is_running()):
                st.stop(timeout=1.5)
                self._streams.pop(sid, None)
                st = None
            if st is None:
                st = _SharedCaptureStream(
                    sid,
                    target,
                    source_kind=source_kind,
                    width=width,
                    height=height,
                )
                self._streams[sid] = st
            st.ensure_started()

        frame, _ = st.get_frame(
            jpeg_quality=jpeg_quality,
            wait_after_seq=wait_after_seq,
            wait_timeout=wait_timeout,
        )
        if frame is None and not st.is_running():
            with self._lock:
                if self._streams.get(sid) is st:
                    self._streams.pop(sid, None)
        return frame

    def release_stream(self, source_id: str) -> None:
        with self._lock:
            st = self._streams.pop(str(source_id or ""), None)
        if st is not None:
            st.stop(timeout=2.0)

    def release_local_usb_streams(self) -> None:
        """Stop all local USB streams so Browser WebRTC or hardware probe can own the device."""
        with self._lock:
            targets = [
                (sid, st)
                for sid, st in self._streams.items()
                if st.source_kind == "usb" or isinstance(st.target, int)
            ]
            for sid, _ in targets:
                self._streams.pop(sid, None)
        for _, st in targets:
            st.stop(timeout=2.0)

    def release_all(self) -> None:
        with self._lock:
            targets = list(self._streams.values())
            self._streams.clear()
        for st in targets:
            st.stop(timeout=2.0)


_STREAM_HUB = SharedStreamHub()


def get_live_stream_hub() -> SharedStreamHub:
    return _STREAM_HUB

"""
hecos/core/vision_core/camera/browser_relay.py
Thread-safe RAM-only frame relay fed by the WebUI / webcam_feed widget when the browser
already owns the local webcam (prevents Windows DirectShow 'device busy' conflicts).
"""
from __future__ import annotations

import base64
import threading
import time
from typing import Any, Dict, Optional, Tuple


class BrowserFrameRelay:
    """In-memory ephemeral cache for the most recent camera frame uploaded by a browser client."""

    def __init__(self, default_ttl_sec: float = 25.0):
        self._lock = threading.RLock()
        self._jpeg_bytes: Optional[bytes] = None
        self._updated_at: float = 0.0
        self._source_label: str = "Browser Camera"
        self._width: int = 0
        self._height: int = 0
        self._seq: int = 0
        self._default_ttl = float(default_ttl_sec)
        self._claim_until: float = 0.0

    def claim_camera(self, ttl_sec: float = 8.0) -> None:
        """Signal background DirectShow pollers that the browser is opening the webcam."""
        try:
            ttl = max(0.5, min(20.0, float(ttl_sec or 8.0)))
        except (TypeError, ValueError):
            ttl = 8.0
        with self._lock:
            self._claim_until = max(self._claim_until, time.monotonic() + ttl)
        try:
            from hecos.core.vision_core.camera.live_stream import get_live_stream_hub
            get_live_stream_hub().release_local_usb_streams()
        except Exception:
            pass

    def release_claim(self) -> None:
        """Release any pending browser-open hardware yield claim."""
        with self._lock:
            self._claim_until = 0.0

    def is_claimed(self) -> bool:
        """Return True while the browser has an active pending claim to open the webcam."""
        with self._lock:
            return time.monotonic() < self._claim_until

    def push_frame(self, jpeg_bytes: bytes, source_label: str = "Browser Camera") -> bool:
        if not jpeg_bytes:
            return False
        w, h = 0, 0
        try:
            import io
            from PIL import Image
            with Image.open(io.BytesIO(jpeg_bytes)) as im:
                w, h = im.size
        except Exception:
            pass
        with self._lock:
            self._jpeg_bytes = bytes(jpeg_bytes)
            self._updated_at = time.time()
            self._source_label = str(source_label or "Browser Camera")[:80]
            self._width = int(w or 0)
            self._height = int(h or 0)
            self._seq += 1
            self._claim_until = 0.0
        try:
            from hecos.core.vision_core.camera.live_stream import get_live_stream_hub
            get_live_stream_hub().release_local_usb_streams()
        except Exception:
            pass
        try:
            from hecos.core.vision_core.camera.frame_broker import clear_capture_backoff
            clear_capture_backoff()
        except Exception:
            pass
        return True

    def push_base64(self, data_url_or_b64: str, source_label: str = "Browser Camera") -> bool:
        raw = str(data_url_or_b64 or "").strip()
        if not raw:
            return False
        if "," in raw and raw.lower().startswith("data:image"):
            raw = raw.split(",", 1)[1]
        try:
            decoded = base64.b64decode(raw, validate=False)
            return self.push_frame(decoded, source_label=source_label)
        except Exception:
            return False

    def get_fresh_frame(self, max_age_sec: Optional[float] = None) -> Optional[Tuple[bytes, str, float]]:
        ttl = self._default_ttl if max_age_sec is None else float(max_age_sec)
        with self._lock:
            if not self._jpeg_bytes:
                return None
            age = time.time() - self._updated_at
            if age > ttl:
                return None
            return self._jpeg_bytes, self._source_label, age

    def get_seq(self) -> int:
        with self._lock:
            return int(self._seq)

    def get_updated_at(self) -> float:
        with self._lock:
            return float(self._updated_at)

    def clear(self) -> None:
        with self._lock:
            self._jpeg_bytes = None
            self._updated_at = 0.0
            self._seq = 0
            self._claim_until = 0.0

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            res = f"{self._width}x{self._height}" if (self._width and self._height) else "live"
            if not self._jpeg_bytes:
                return {"active": False, "age_sec": None, "source_label": self._source_label, "width": 0, "height": 0, "resolution": "live"}
            age = round(max(0.0, time.time() - self._updated_at), 2)
            return {
                "active": age <= self._default_ttl,
                "age_sec": age,
                "source_label": self._source_label,
                "width": self._width,
                "height": self._height,
                "resolution": res,
                "bytes": len(self._jpeg_bytes),
            }


_GLOBAL_RELAY = BrowserFrameRelay()


def get_browser_relay() -> BrowserFrameRelay:
    return _GLOBAL_RELAY

"""
hecos/core/vision_core/scene/occlusion_detector.py
Zero-VRAM CPU camera occlusion / blackout detector (e.g. cloth, hand, or tape over lens).
All thresholds are provided by caller from VisionOpticalHudConfig (zero hardcoded rules).
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, Optional

import numpy as np


def compute_frame_luma_stats(cur_bgr: Any) -> Optional[Dict[str, float]]:
    """Return mean and standard deviation of grayscale luminance [0..255]."""
    if cur_bgr is None:
        return None
    try:
        import cv2

        gray = cv2.cvtColor(cur_bgr, cv2.COLOR_BGR2GRAY)
        small = cv2.resize(gray, (96, 72), interpolation=cv2.INTER_AREA)
        return {
            "mean_luma": round(float(np.mean(small)), 2),
            "std_luma": round(float(np.std(small)), 2),
        }
    except Exception:
        return None


class OcclusionDetector:
    """Thread-safe hold-time & cooldown tracker for covered/blacked-out cameras."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._occluded_since: Dict[str, float] = {}
        self._last_emit_ts: Dict[str, float] = {}

    def reset(self, camera_id: Optional[str] = None) -> None:
        with self._lock:
            if not camera_id:
                self._occluded_since.clear()
                self._last_emit_ts.clear()
            else:
                key = str(camera_id)
                self._occluded_since.pop(key, None)
                self._last_emit_ts.pop(key, None)

    def evaluate(
        self,
        camera_id: str,
        cur_bgr: Any,
        *,
        max_mean_luma: float,
        max_std_luma: float,
        min_hold_sec: float,
        cooldown_sec: float,
        now_ts: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Return occlusion event dict when frame stays dark or flat/uniform for >= min_hold_sec,
        respecting cooldown_sec. Returns None otherwise.
        """
        stats = compute_frame_luma_stats(cur_bgr)
        if not stats:
            return None

        mean_l = stats["mean_luma"]
        std_l = stats["std_luma"]
        is_dark = mean_l <= float(max_mean_luma) and std_l <= (float(max_std_luma) * 1.8)
        is_uniform = std_l <= float(max_std_luma)
        is_occluded = bool(is_dark or is_uniform)

        cam_key = str(camera_id or "default")
        now = time.monotonic() if now_ts is None else float(now_ts)

        with self._lock:
            if not is_occluded:
                self._occluded_since.pop(cam_key, None)
                return None

            since = self._occluded_since.get(cam_key)
            if since is None:
                self._occluded_since[cam_key] = now
                return None

            held_sec = now - since
            if held_sec < max(0.0, float(min_hold_sec)):
                return None

            last_ts = self._last_emit_ts.get(cam_key)
            if last_ts is not None and (now - last_ts) < max(0.5, float(cooldown_sec)):
                return None
            self._last_emit_ts[cam_key] = now

        reason = "dark_covered" if is_dark else "uniform_blocked"
        return {
            "camera_id": cam_key,
            "reason": reason,
            "mean_luma": mean_l,
            "std_luma": std_l,
            "held_sec": round(held_sec, 2),
        }


_DETECTOR_SINGLETON = OcclusionDetector()


def get_occlusion_detector() -> OcclusionDetector:
    return _DETECTOR_SINGLETON

"""
hecos/core/vision_core/scene/motion_detector.py
Zero-VRAM CPU motion gate and bounding-box motion region extraction,
respecting user-defined False-Positive Ignored Zones.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from hecos.core.logging import logger

_SENS_GRAY_SIZE = (96, 72)


def compute_frame_motion_score(
    prev_gray: Any,
    cur_bgr: Any,
    *,
    ignored_zones: Any = None,
    camera_id: str = "",
) -> Tuple[float, Any]:
    """
    Compute lightweight normalized mean absolute difference [0..1] on CPU.
    Returns (motion_score, downscaled_gray_array). First frame returns (1.0, gray).
    """
    if cur_bgr is None:
        return 0.0, prev_gray
    try:
        import cv2
        import numpy as np

        gray = cv2.cvtColor(cur_bgr, cv2.COLOR_BGR2GRAY)
        small = cv2.resize(gray, _SENS_GRAY_SIZE, interpolation=cv2.INTER_AREA)
        blurred = cv2.GaussianBlur(small, (5, 5), 0)
        if prev_gray is None or getattr(prev_gray, "shape", None) != blurred.shape:
            return 1.0, blurred
        diff = np.abs(blurred.astype(np.float32) - prev_gray.astype(np.float32))
        if ignored_zones:
            from hecos.config.schemas.vision_schema import camera_ids_compatible
            gh, gw = diff.shape[:2]
            cam = str(camera_id or "").strip().lower()
            for zone in ignored_zones:
                z_get = (lambda k, d=None: zone.get(k, d)) if isinstance(zone, dict) else (lambda k, d=None: getattr(zone, k, d))
                if not bool(z_get("ignore_motion", True)):
                    continue
                z_cam = str(z_get("camera_id", "") or "").strip().lower()
                if not camera_ids_compatible(z_cam, cam):
                    continue
                z_poly = z_get("polygon", None)
                if z_poly and len(z_poly) >= 3:
                    pts = np.array(
                        [[int(round(max(0.0, min(1.0, float(p[0]))) * gw)), int(round(max(0.0, min(1.0, float(p[1]))) * gh))] for p in z_poly],
                        dtype=np.int32,
                    )
                    cv2.fillPoly(diff, [pts], 0.0)
                    continue
                zb = z_get("norm_bbox", None)
                if zb and len(zb) >= 4:
                    x0 = max(0, min(gw, int(round(float(zb[0]) * gw))))
                    y0 = max(0, min(gh, int(round(float(zb[1]) * gh))))
                    x1 = max(x0, min(gw, int(round((float(zb[0]) + float(zb[2])) * gw))))
                    y1 = max(y0, min(gh, int(round((float(zb[1]) + float(zb[3])) * gh))))
                    if x1 > x0 and y1 > y0:
                        diff[y0:y1, x0:x1] = 0.0
        score = float(np.mean(diff) / 255.0)
        return round(score, 5), blurred
    except Exception as exc:
        logger.debug(f"[VISION:LIVE] Motion score fallback: {exc}")
        return 0.0, prev_gray


def compute_motion_regions(
    prev_gray: Any,
    cur_gray: Any,
    *,
    max_boxes: int = 6,
    min_area_ratio: float = 0.020,
    pixel_diff_threshold: int = 32,
    ignored_zones: Any = None,
    camera_id: str = "",
) -> List[Dict[str, Any]]:
    """Extract normalized [nx, ny, nw, nh] bounding boxes of active CPU motion contours."""
    if prev_gray is None or cur_gray is None:
        return []
    try:
        import cv2
        import numpy as np

        if getattr(prev_gray, "shape", None) != getattr(cur_gray, "shape", None):
            return []
        gh, gw = cur_gray.shape[:2]
        if gw <= 0 or gh <= 0:
            return []
        diff_u8 = np.clip(np.abs(cur_gray.astype(np.int16) - prev_gray.astype(np.int16)), 0, 255).astype(np.uint8)
        px_thr = max(5, min(120, int(pixel_diff_threshold)))
        _, mask = cv2.threshold(diff_u8, px_thr, 255, cv2.THRESH_BINARY)
        kernel = np.ones((3, 3), np.uint8)
        mask = cv2.dilate(mask, kernel, iterations=2)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        min_area = float(gw * gh) * float(min_area_ratio)
        match_fn = None
        if ignored_zones:
            from hecos.config.schemas.vision_schema import match_ignored_zone
            match_fn = match_ignored_zone
        boxes = []
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            area = float(w * h)
            if area < min_area or w < 3 or h < 3:
                continue
            nb = [
                round(x / float(gw), 4),
                round(y / float(gh), 4),
                round(w / float(gw), 4),
                round(h / float(gh), 4),
            ]
            if match_fn and match_fn(nb, ignored_zones, camera_id=camera_id, kind="motion") is not None:
                continue
            boxes.append((
                area,
                {
                    "norm_bbox": nb,
                    "area_pct": round((area / float(gw * gh)) * 100.0, 1),
                },
            ))
        boxes.sort(key=lambda t: t[0], reverse=True)
        return [item[1] for item in boxes[: max(1, int(max_boxes))]]
    except Exception:
        return []

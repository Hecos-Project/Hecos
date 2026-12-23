"""
hecos/core/vision_core/contour_mask.py
Smart OpenCV contour detection for Vision Core / Webcam Feed Pro Smart Masking 2.0.
Given a clicked normalized point (nx, ny) and a JPEG frame (or BGR ndarray),
traces the enclosing mirror, TV, monitor, window, or surface polygon contour.
"""
from __future__ import annotations

import base64
from typing import Any, Dict, List


def bbox_from_polygon(poly: List[List[float]]) -> List[float]:
    """Compute normalized [x, y, w, h] bounding box from a normalized polygon [[x, y], ...]."""
    xs = [float(p[0]) for p in poly]
    ys = [float(p[1]) for p in poly]
    x1, x2 = max(0.0, min(xs)), min(1.0, max(xs))
    y1, y2 = max(0.0, min(ys)), min(1.0, max(ys))
    return [
        round(x1, 4),
        round(y1, 4),
        round(max(0.02, x2 - x1), 4),
        round(max(0.02, y2 - y1), 4),
    ]


def auto_detect_object_contour(image_b64: str, nx: float, ny: float) -> Dict[str, Any]:
    """
    2-stage OpenCV contour detector:
      Stage 1: CLAHE + Bilateral + Canny + morphological close -> tightest enclosing edge contour.
      Stage 2: Perceptual LAB FloodFill around clicked point.
      Fallback: compact box centered at (nx, ny).
    """
    import cv2
    import numpy as np

    nx = max(0.01, min(0.99, float(nx)))
    ny = max(0.01, min(0.99, float(ny)))
    raw_b64 = str(image_b64 or "").strip()
    bgr = None
    if raw_b64:
        if "," in raw_b64:
            raw_b64 = raw_b64.split(",", 1)[1]
        raw = base64.b64decode(raw_b64)
        arr = np.frombuffer(raw, dtype=np.uint8)
        bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None:
        return {"ok": False, "error": "No valid frame provided for contour detection."}

    h0, w0 = bgr.shape[:2]
    scale = min(1.0, 640.0 / max(1, w0))
    img = cv2.resize(bgr, (int(w0 * scale), int(h0 * scale)), interpolation=cv2.INTER_AREA) if scale < 1.0 else bgr
    ih, iw = img.shape[:2]
    px = max(1, min(iw - 2, int(round(nx * iw))))
    py = max(1, min(ih - 2, int(round(ny * ih))))
    frame_area = float(iw * ih)

    best_poly = None
    method_used = "edge_contour"

    # Stage 1: Crisp edge / quadrilateral / frame contour containing (px, py)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    enh = clahe.apply(gray)
    blur = cv2.bilateralFilter(enh, 7, 50, 50)
    med = float(np.median(blur))
    lo = int(max(18, 0.55 * med))
    hi = int(min(220, max(lo + 40, 1.35 * med)))
    edges = cv2.Canny(blur, lo, hi)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel, iterations=2)

    contours, _ = cv2.findContours(closed, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    candidates = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        frac = area / frame_area
        if frac < 0.008 or frac > 0.72:
            continue
        if cv2.pointPolygonTest(cnt, (float(px), float(py)), False) < 0:
            continue
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
        v_cnt = len(approx)
        score = frac * (0.65 if 4 <= v_cnt <= 8 else 1.15)
        candidates.append((score, approx))

    if candidates:
        candidates.sort(key=lambda x: x[0])
        chosen = candidates[0][1]
        best_poly = [[round(float(p[0][0]) / iw, 4), round(float(p[0][1]) / ih, 4)] for p in chosen]

    # Stage 2: Perceptual LAB FloodFill contour around clicked point
    if not best_poly or len(best_poly) < 3:
        method_used = "flood_contour"
        lab = cv2.cvtColor(cv2.GaussianBlur(img, (5, 5), 0), cv2.COLOR_BGR2LAB)
        for tol in (14, 22, 32):
            ff_mask = np.zeros((ih + 2, iw + 2), dtype=np.uint8)
            flags = 4 | (255 << 8) | cv2.FLOODFILL_MASK_ONLY | cv2.FLOODFILL_FIXED_RANGE
            cv2.floodFill(lab, ff_mask, (px, py), 0, (tol, tol, tol), (tol, tol, tol), flags)
            bin_mask = ff_mask[1:-1, 1:-1]
            bin_mask = cv2.morphologyEx(bin_mask, cv2.MORPH_CLOSE, kernel, iterations=2)
            cnts, _ = cv2.findContours(bin_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if not cnts:
                continue
            cnt = max(cnts, key=cv2.contourArea)
            frac = cv2.contourArea(cnt) / frame_area
            if 0.006 <= frac <= 0.68:
                peri = cv2.arcLength(cnt, True)
                approx = cv2.approxPolyDP(cnt, 0.018 * peri, True)
                if len(approx) >= 3:
                    best_poly = [[round(float(p[0][0]) / iw, 4), round(float(p[0][1]) / ih, 4)] for p in approx]
                    break

    # Fallback: compact neat rectangle centered on cursor
    if not best_poly or len(best_poly) < 3:
        method_used = "fallback_box"
        x1, y1 = max(0.0, nx - 0.09), max(0.0, ny - 0.11)
        x2, y2 = min(1.0, nx + 0.09), min(1.0, ny + 0.11)
        best_poly = [
            [round(x1, 4), round(y1, 4)],
            [round(x2, 4), round(y1, 4)],
            [round(x2, 4), round(y2, 4)],
            [round(x1, 4), round(y2, 4)],
        ]

    return {
        "ok": True,
        "polygon": best_poly,
        "norm_bbox": bbox_from_polygon(best_poly),
        "method": method_used,
        "vertices": len(best_poly),
    }


def apply_ignored_zones_mask(
    bgr: Any,
    ignored_zones: Any,
    *,
    camera_id: str = "",
    kind: str = "object",
    fill_color: tuple = (114, 114, 114),
):
    """
    Paint over all applicable ignored zones (polygons or rectangles) on a copy of `bgr`
    BEFORE running YOLOv8 or face detection so reflections (mirrors, TVs, posters) are
    physically invisible to the detector.

    Returns `(masked_bgr, applied_zone_ids)`.
    """
    if bgr is None or not ignored_zones:
        return bgr, []
    import cv2
    import numpy as np
    from hecos.config.schemas.vision_schema import camera_ids_compatible

    flag_map = {"face": "ignore_faces", "object": "ignore_objects", "motion": "ignore_motion"}
    flag_key = flag_map.get(kind, "ignore_objects")
    h, w = bgr.shape[:2]
    if h <= 0 or w <= 0:
        return bgr, []

    applicable = []
    for zone in ignored_zones:
        z_get = (lambda k, d=None: zone.get(k, d)) if isinstance(zone, dict) else (lambda k, d=None: getattr(zone, k, d))
        if not bool(z_get(flag_key, True)):
            continue
        z_cam = str(z_get("camera_id", "") or "").strip().lower()
        if not camera_ids_compatible(z_cam, camera_id):
            continue
        applicable.append((zone, z_get))

    if not applicable:
        return bgr, []

    masked = bgr.copy()
    applied_ids: List[str] = []
    for _, z_get in applicable:
        zid = str(z_get("id", "") or "")
        poly = z_get("polygon", None)
        if poly and len(poly) >= 3:
            pts = np.array(
                [[int(round(max(0.0, min(1.0, float(p[0]))) * w)), int(round(max(0.0, min(1.0, float(p[1]))) * h))] for p in poly],
                dtype=np.int32,
            )
            cv2.fillPoly(masked, [pts], fill_color)
            if zid:
                applied_ids.append(zid)
            continue
        nb = z_get("norm_bbox", None)
        if nb and len(nb) >= 4:
            zx, zy, zw, zh = [float(v) for v in nb[:4]]
            x1 = max(0, min(w - 1, int(round(zx * w))))
            y1 = max(0, min(h - 1, int(round(zy * h))))
            x2 = max(x1 + 1, min(w, int(round((zx + zw) * w))))
            y2 = max(y1 + 1, min(h, int(round((zy + zh) * h))))
            cv2.rectangle(masked, (x1, y1), (x2, y2), fill_color, -1)
            if zid:
                applied_ids.append(zid)

    return masked, applied_ids

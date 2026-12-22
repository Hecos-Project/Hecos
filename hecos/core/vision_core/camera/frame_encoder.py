"""
hecos/core/vision_core/camera/frame_encoder.py
Fast RAM-only frame downscaling and JPEG/base64 encoding helper.
Prefers direct OpenCV resize on the native BGR array (avoiding an extra
JPEG decode + Pillow re-encode round-trip) and falls back cleanly to raw
`jpeg_bytes` when `bgr` is absent or out of sync with frame dimensions.
"""
from __future__ import annotations

import base64
import io
from typing import Any, Optional

from hecos.core.logging import logger


def _encode_bgr_resized(bgr: Any, max_px: int, jpeg_quality: int, *, flip_horizontal: bool = False) -> Optional[bytes]:
    """Resize (and optionally flip) BGR frame in memory with OpenCV and encode once to JPEG."""
    try:
        import cv2

        h, w = bgr.shape[:2]
        if h <= 0 or w <= 0:
            return None
        target = bgr
        if flip_horizontal:
            target = cv2.flip(target, 1)
        if max_px > 0 and max(w, h) > max_px:
            scale = float(max_px) / float(max(w, h))
            new_w = max(1, int(round(w * scale)))
            new_h = max(1, int(round(h * scale)))
            target = cv2.resize(target, (new_w, new_h), interpolation=cv2.INTER_AREA)
        ok, enc = cv2.imencode(".jpg", target, [int(cv2.IMWRITE_JPEG_QUALITY), int(jpeg_quality)])
        return enc.tobytes() if ok else None
    except Exception as exc:
        logger.debug(f"[VISION:ENC] OpenCV BGR resize fallback ({exc}).")
        return None


def _encode_jpeg_bytes_resized(
    raw_bytes: bytes,
    max_px: int,
    jpeg_quality: int,
    *,
    flip_horizontal: bool = False,
) -> bytes:
    """Resize (and optionally horizontally flip) existing JPEG bytes with Pillow when BGR array is unavailable."""
    if (max_px <= 0 and not flip_horizontal) or not raw_bytes:
        return raw_bytes
    try:
        from PIL import Image

        with Image.open(io.BytesIO(raw_bytes)) as img:
            w, h = img.size
            needs_resize = max_px > 0 and max(w, h) > max_px
            if needs_resize or flip_horizontal:
                rgb = img.convert("RGB")
                if flip_horizontal:
                    transpose_enum = getattr(Image, "Transpose", Image)
                    rgb = rgb.transpose(transpose_enum.FLIP_LEFT_RIGHT)
                if needs_resize:
                    resampling = getattr(Image, "Resampling", Image).LANCZOS
                    rgb.thumbnail((max_px, max_px), resampling)
                buf = io.BytesIO()
                rgb.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
                return buf.getvalue()
    except Exception as exc:
        logger.debug(f"[VISION:ENC] Pillow downscale/flip skipped ({exc}); using native frame.")
    return raw_bytes


def encode_frame_to_b64_dict(
    *,
    bgr: Any,
    jpeg_bytes: bytes,
    width: int = 0,
    height: int = 0,
    name: str = "ephemeral_camera.jpg",
    max_px: int = 0,
    jpeg_quality: int = 85,
    flip_horizontal: bool = False,
) -> dict:
    """Encode an in-memory camera frame to `{data_b64, mime_type, name}` with optional downscale/flip."""
    try:
        px_limit = int(max_px or 0)
    except (TypeError, ValueError):
        px_limit = 0
    try:
        q_val = max(30, min(100, int(jpeg_quality or 85)))
    except (TypeError, ValueError):
        q_val = 85

    out_bytes = jpeg_bytes or b""
    if px_limit > 0 or flip_horizontal:
        bgr_matches = (
            bgr is not None
            and getattr(bgr, "size", 0) > 0
            and len(getattr(bgr, "shape", ())) >= 2
            and (width <= 0 or int(bgr.shape[1]) == int(width))
            and (height <= 0 or int(bgr.shape[0]) == int(height))
        )
        fast_bytes = (
            _encode_bgr_resized(bgr, px_limit, q_val, flip_horizontal=flip_horizontal)
            if bgr_matches
            else None
        )
        out_bytes = (
            fast_bytes
            if fast_bytes
            else _encode_jpeg_bytes_resized(out_bytes, px_limit, q_val, flip_horizontal=flip_horizontal)
        )

    return {
        "data_b64": base64.b64encode(out_bytes).decode("utf-8"),
        "mime_type": "image/jpeg",
        "name": name,
    }

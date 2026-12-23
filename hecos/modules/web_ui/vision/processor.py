"""
hecos/modules/web_ui/vision/processor.py
Image processing, Pillow optimization, resizing, Base64 conversion,
and resilient thumbnail fetching.
"""
import io
import base64
import logging
import urllib.request
import urllib.error
import urllib.parse
from typing import Optional, Tuple

logger = logging.getLogger("hecos.web_ui.vision.processor")

try:
    from PIL import Image as _PILImage
    _PIL_OK = True
except ImportError:
    _PIL_OK = False
    logger.warning("[VisionProcessor] Pillow not available — images will not be resized.")


def optimize_image_bytes(
    raw_bytes: bytes,
    max_px: int = 0,
    quality: int = 90,
    target_mime: str = "image/jpeg"
) -> Tuple[bytes, str]:
    """
    Optionally resizes an image proportionally if `max_px > 0` and its longest dimension exceeds `max_px`.
    When `max_px <= 0` (Native / No Downscale), preserves full original resolution without downscaling.
    Converts non-RGB/alpha images to clean JPEG when re-encoding is required.
    Returns (optimized_bytes, mime_type).
    """
    if not raw_bytes or not _PIL_OK:
        return raw_bytes, target_mime

    if max_px <= 0 and raw_bytes[:2] == b"\xff\xd8" and quality >= 90:
        return raw_bytes, "image/jpeg"

    try:
        img = _PILImage.open(io.BytesIO(raw_bytes))
        w, h = img.size

        # Only resize if an explicit max_px cap (> 0) was configured by the user
        if max_px > 0 and max(w, h) > max_px:
            ratio = max_px / max(w, h)
            new_w = max(1, int(w * ratio))
            new_h = max(1, int(h * ratio))
            img = img.resize((new_w, new_h), _PILImage.LANCZOS)
            logger.debug(f"[VisionProcessor] Resized {w}x{h} -> {new_w}x{new_h}")
        elif max_px <= 0 and raw_bytes[:2] == b"\xff\xd8" and img.mode == "RGB":
            # Native JPEG with no resize requested: preserve exact original pixels
            return raw_bytes, "image/jpeg"

        # Convert transparency modes to RGB for clean JPEG compression
        if img.mode in ("RGBA", "P", "LA", "CMYK"):
            img = img.convert("RGB")

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        return buf.getvalue(), "image/jpeg"

    except Exception as e:
        logger.debug(f"[VisionProcessor] Pillow optimization skipped: {e}")
        return raw_bytes, target_mime


def bytes_to_b64_dict(
    raw_bytes: bytes,
    name: str = "image.jpg",
    max_px: int = 0,
    quality: int = 90
) -> Optional[dict]:
    """
    Takes raw image bytes, optimizes them, and returns a standard vision dict:
    {"data_b64": "...", "mime_type": "image/jpeg", "name": "..."}
    """
    if not raw_bytes:
        return None

    # Reject obvious non-image payloads (HTML error pages, SVG, JSON) before hitting Ollama
    head_low = raw_bytes[:128].lstrip().lower()
    if head_low.startswith((b"<!doctype", b"<html", b"<?xml", b"<svg", b"{", b"[")):
        logger.debug(f"[VisionProcessor] Skipping non-image payload for '{name}'.")
        return None

    if _PIL_OK:
        try:
            with _PILImage.open(io.BytesIO(raw_bytes)) as _probe:
                _probe.verify()
        except Exception as e:
            logger.debug(f"[VisionProcessor] Dropping invalid/corrupt image '{name}': {e}")
            return None

    try:
        opt_bytes, mime = optimize_image_bytes(raw_bytes, max_px=max_px, quality=quality)
        b64 = base64.b64encode(opt_bytes).decode("utf-8")
        return {
            "data_b64": b64,
            "mime_type": mime,
            "name": name
        }
    except Exception as e:
        logger.error(f"[VisionProcessor] Error converting bytes to b64: {e}")
        return None


def fetch_image_from_url(url: str, timeout: int = 5, use_proxy: bool = True, max_bytes: int = 8 * 1024 * 1024) -> Optional[bytes]:
    """
    Downloads an image from a URL with browser headers and server proxy fallback.
    Rejects non-image Content-Type responses (e.g. HTML error pages) and oversized bodies.
    """
    if not url or not isinstance(url, str):
        return None

    def _is_acceptable_resp(resp) -> bool:
        ctype = str(resp.headers.get("Content-Type") or "").lower()
        if ctype and any(bad in ctype for bad in ("text/html", "text/plain", "application/json", "image/svg")):
            return False
        clen = resp.headers.get("Content-Length")
        if clen and str(clen).isdigit() and int(clen) > max_bytes:
            return False
        return True

    # Try via server-side media proxy first if enabled
    if use_proxy and not url.startswith("http://127.0.0.1") and not url.startswith("http://localhost"):
        try:
            proxy_url = f"http://127.0.0.1:5000/api/hsearch/media_proxy?url={urllib.parse.quote(url, safe='')}"
            req = urllib.request.Request(proxy_url, headers={"User-Agent": "HecosVision/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if _is_acceptable_resp(resp):
                    data = resp.read(max_bytes + 1)
                    if 512 <= len(data) <= max_bytes:
                        return data
        except Exception:
            pass  # Fall back to direct fetch below

    # Direct fetch
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "image/*,*/*;q=0.8"
    }
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if _is_acceptable_resp(resp):
                data = resp.read(max_bytes + 1)
                if 512 <= len(data) <= max_bytes:
                    return data
    except Exception as e:
        logger.debug(f"[VisionProcessor] Direct download failed for {url[:70]}: {e}")

    return None


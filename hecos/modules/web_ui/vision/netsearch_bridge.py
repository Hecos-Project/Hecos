"""
hecos/modules/web_ui/vision/netsearch_bridge.py
Connects Hecos Net Search sessions with the Unified Multimodal Perception pipeline.
Extracts media result thumbnails from search sessions, fetches them resiliently,
and prepares them for AI visual verification.
"""
import logging
from typing import Optional, List

from .config import load_vision_config
from .processor import fetch_image_from_url, bytes_to_b64_dict

logger = logging.getLogger("hecos.web_ui.vision.netsearch_bridge")


def _resolve_netsearch_vision_settings(vision_cfg: dict, explicit_override: bool) -> tuple[bool, int]:
    """
    Resolve (verify_results, max_thumbnails) giving priority to Net Search's own config
    (`plugins.BROWSER.search.vision`) unless the caller explicitly passed an override dict
    with a `net_search` block.
    """
    if explicit_override and isinstance(vision_cfg.get("net_search"), dict):
        ns_cfg = vision_cfg["net_search"]
        return (
            bool(ns_cfg.get("verify_results", True)),
            max(1, min(12, int(ns_cfg.get("max_thumbnails", 4) or 4))),
        )

    try:
        from hecos.modules.net_search.search.config import get_search_config, is_netsearch_package_enabled

        if not is_netsearch_package_enabled():
            return False, 0
        scfg = get_search_config() or {}
        ns_vis = scfg.get("vision") or {}
        if isinstance(ns_vis, dict) and ns_vis:
            return (
                bool(ns_vis.get("verify_results", True)),
                max(1, min(12, int(ns_vis.get("max_thumbnails", 4) or 4))),
            )
    except Exception as exc:
        logger.debug(f"[NetSearchVisionBridge] Using vision.yaml fallback ({exc})")

    ns_cfg = vision_cfg.get("net_search", {})
    return (
        bool(ns_cfg.get("verify_results", True)),
        max(1, min(12, int(ns_cfg.get("max_thumbnails", 4) or 4))),
    )


def extract_search_session_images(session_id: str, config: Optional[dict] = None) -> List[dict]:
    """
    Loads a search session from SQLite, picks the top media thumbnails,
    downloads them and returns a list of vision dicts [{"data_b64": ..., "mime_type": ..., "name": ...}].
    """
    if not session_id:
        return []

    cfg = config or load_vision_config()
    if not cfg.get("enabled", True):
        return []

    verify_results, max_thumbs = _resolve_netsearch_vision_settings(cfg, explicit_override=(config is not None))
    if not verify_results or max_thumbs <= 0:
        logger.debug("[NetSearchVisionBridge] Result verification disabled in Net Search config.")
        return []

    timeout = cfg.get("timeout_seconds", 5)
    raw_max_px = cfg.get("max_resolution_px")
    max_px = 0 if raw_max_px is None else int(raw_max_px)
    raw_qual = cfg.get("jpeg_quality")
    quality = 90 if raw_qual is None else int(raw_qual)

    try:
        from hecos.modules.net_search.search.sessions import get_session_store
        session = get_session_store().get_session(session_id)
        if not session or not session.results:
            logger.debug(f"[NetSearchVisionBridge] Session '{session_id}' has no results.")
            return []
    except Exception as e:
        logger.warning(f"[NetSearchVisionBridge] Could not load session '{session_id}': {e}")
        return []

    # Filter candidate URLs
    candidates = []
    seen = set()

    # Pass 1: Visual thumbnails (prefer thumbnail_url; allow media_url for image results)
    for r in session.results:
        if len(candidates) >= max_thumbs:
            break
        cat = str(getattr(r, "category", "") or "").lower()
        url = getattr(r, "thumbnail_url", None)
        if not url and cat == "images":
            url = getattr(r, "media_url", None)
        if url and url not in seen and str(url).startswith("http"):
            seen.add(url)
            candidates.append((url, r.title or "search_result"))

    # Pass 2: Any remaining result with thumbnail_url
    for r in session.results:
        if len(candidates) >= max_thumbs:
            break
        url = getattr(r, "thumbnail_url", None)
        if url and url not in seen and str(url).startswith("http"):
            seen.add(url)
            candidates.append((url, r.title or "search_result"))

    logger.info(f"[NetSearchVisionBridge] Found {len(candidates)} thumbnail candidate(s) for session '{session_id}'")

    images_out = []
    for idx, (thumb_url, title) in enumerate(candidates, start=1):
        raw = fetch_image_from_url(thumb_url, timeout=timeout, use_proxy=True)
        if raw:
            safe_name = f"search_thumb_{idx}.jpg"
            img_dict = bytes_to_b64_dict(raw, name=safe_name, max_px=max_px, quality=quality)
            if img_dict:
                img_dict["title"] = title
                images_out.append(img_dict)

    logger.info(f"[NetSearchVisionBridge] Downloaded {len(images_out)}/{len(candidates)} thumbnails for verification.")
    return images_out


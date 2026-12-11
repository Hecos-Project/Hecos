"""
MODULE: core/llm/vision/factory.py
PURPOSE: Factory that selects the correct VisionAdapter based on model/backend.

Usage:
    from hecos.core.llm.vision.factory import get_vision_adapter
    adapter = get_vision_adapter(model_name, backend_type)
    if adapter:
        messages = adapter.build_messages(system_prompt, user_text, images)
"""

import json as _json
import time as _time
import urllib.error as _ue
import urllib.request as _ur
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging.logger import debug as zlog_debug, error as zlog_error


# ── Known Cloud Provider Prefixes ─────────────────────────────────
_KNOWN_CLOUD_PROVIDERS = {
    "gemini":    "gemini",
    "openai":    "openai",
    "groq":      "openai",    # Groq is OpenAI-compatible; vision depends on model
    "anthropic": "openai",    # LiteLLM normalizes Anthropic vision via standard multipart
    "ollama":    "ollama",
}

# Offline fallback keywords ONLY when Ollama /api/show is unreachable.
# Deliberately excludes generic model families (e.g. 'qwen3.5') that ship both text-only and vision checkpoints.
_STRICT_OFFLINE_VISION_KEYWORDS = (
    "llava", "moondream", "minicpm-v", "cogvlm", "bakllava",
    "pixtral", "internvl", "obsidian", "-vl", "_vl", "vl:", "-vision",
)

_OLLAMA_CAP_CACHE_TTL_SEC = 180.0
# Maps (base_url, model_lower) -> (has_vision: bool, monotonic_ts: float)
_OLLAMA_CAP_CACHE: Dict[Tuple[str, str], Tuple[bool, float]] = {}


def clear_ollama_vision_cache() -> None:
    """Clear the cached Ollama vision capability probe results."""
    _OLLAMA_CAP_CACHE.clear()


def _normalize_ollama_model_name(model_name: str) -> str:
    clean = str(model_name or "").strip()
    if clean.lower().startswith("ollama/"):
        clean = clean[7:].strip()
    return clean


def resolve_ollama_base_url(cfg: Optional[Dict[str, Any]] = None) -> str:
    """Resolve the configured Ollama base URL with safe localhost fallback."""
    base = ""
    if isinstance(cfg, dict):
        base = ((cfg.get("backend") or {}).get("ollama") or {}).get("url") or ""
    if not base:
        try:
            from hecos.core.llm.brain import load_config
            loaded = load_config() or {}
            base = ((loaded.get("backend") or {}).get("ollama") or {}).get("url") or ""
        except Exception:
            base = ""
    return (base or "http://127.0.0.1:11434").rstrip("/")


def _post_ollama_json(url: str, payload: Dict[str, Any], timeout: float = 1.5) -> Dict[str, Any]:
    req = _ur.Request(
        url,
        data=_json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with _ur.urlopen(req, timeout=timeout) as resp:
        return _json.loads(resp.read().decode("utf-8"))


def _get_ollama_json(url: str, timeout: float = 1.5) -> Dict[str, Any]:
    req = _ur.Request(url)
    with _ur.urlopen(req, timeout=timeout) as resp:
        return _json.loads(resp.read().decode("utf-8"))


def _has_projector_vision_weights(proj_info: Any) -> bool:
    if not isinstance(proj_info, dict) or not proj_info:
        return False
    if "clip.has_vision_encoder" in proj_info:
        return bool(proj_info.get("clip.has_vision_encoder"))
    return any("vision" in str(k).lower() or "projector" in str(k).lower() for k in proj_info.keys())


def _has_embedded_vision_weights(model_info: Any) -> bool:
    if not isinstance(model_info, dict) or not model_info:
        return False
    return any(
        ".vision." in str(k).lower() or str(k).lower().startswith("vision.") or "mmproj" in str(k).lower()
        for k in model_info.keys()
    )


def _inspect_show_vision_support(info: Dict[str, Any], model_name: str = "") -> bool:
    """
    Determine real vision support from Ollama /api/show metadata:
    - Dual-blob / CLIP projector models (Gemma-4, Qwen38, LLaVA) expose `projector_info`.
    - Fused single-GGUF ViT models (Qwen3.5) expose `<arch>.vision.*` tensors in `model_info`.
    - When Ollama reports `capabilities`, require `'vision' in capabilities` AND real vision weights
      (when GGUF metadata dicts are present) so text-only models never masquerade as multimodal.
    """
    if not isinstance(info, dict):
        return False

    caps = [str(c).lower() for c in (info.get("capabilities") or [])]
    proj_info = info.get("projector_info")
    model_info = info.get("model_info")
    has_weights = _has_projector_vision_weights(proj_info) or _has_embedded_vision_weights(model_info)

    if caps:
        if "vision" not in caps:
            return False
        if has_weights:
            return True
        if not proj_info and not model_info:
            return True
        zlog_debug(
            "VisionFactory",
            f"Ollama model '{model_name}' lists 'vision' capability but has no projector/vision weights in metadata.",
        )
        return False

    return has_weights


def _check_verified_offline_vision_cache(clean_name: str) -> Optional[bool]:
    """
    When Ollama is offline or still booting, consult previously verified /api/show
    metadata on disk (cache_ver >= 2, show_checked=True) or local manifest projectors.
    """
    try:
        from hecos.core.llm.hybrid_model_manager import (
            _META_CACHE_VERSION,
            _load_meta_cache,
            _read_local_ollama_manifest,
        )
        target_low = clean_name.lower()
        cache = _load_meta_cache() or {}
        for k, entry in cache.items():
            if not isinstance(entry, dict):
                continue
            k_low = str(k).lower()
            if k_low == target_low or (":" not in target_low and k_low == f"{target_low}:latest"):
                if entry.get("show_checked") and int(entry.get("cache_ver") or 0) >= _META_CACHE_VERSION:
                    return "vision" in [str(c).lower() for c in (entry.get("capabilities") or [])]
        manifest = _read_local_ollama_manifest(clean_name) or {}
        if manifest.get("has_projector"):
            return True
    except Exception:
        pass
    return None


def ollama_model_has_vision_capability(model_name: str, ollama_url: str = "", force_refresh: bool = False) -> bool:
    """
    Verify whether an Ollama model genuinely supports image inputs using live /api/show
    (capabilities + projector_info + model_info vision tensors), with verified offline cache
    and strict keyword fallback.
    """
    clean = _normalize_ollama_model_name(model_name)
    if not clean:
        return False

    base = (ollama_url or "").rstrip("/") or resolve_ollama_base_url()
    cache_key = (base.lower(), clean.lower())
    now = _time.monotonic()

    if not force_refresh and cache_key in _OLLAMA_CAP_CACHE:
        cached_val, cached_ts = _OLLAMA_CAP_CACHE[cache_key]
        if (now - cached_ts) < _OLLAMA_CAP_CACHE_TTL_SEC:
            return cached_val

    try:
        try:
            info = _post_ollama_json(f"{base}/api/show", {"name": clean}, timeout=1.5)
        except _ue.HTTPError as http_err:
            if http_err.code == 404 and ":" not in clean:
                info = _post_ollama_json(f"{base}/api/show", {"name": f"{clean}:latest"}, timeout=1.5)
            else:
                raise
        has_v = _inspect_show_vision_support(info, model_name=clean)
        _OLLAMA_CAP_CACHE[cache_key] = (has_v, now)
        return has_v
    except Exception:
        # Offline / cold-boot fallback: check verified disk metadata first, then strict offline keywords
        cached_verified = _check_verified_offline_vision_cache(clean)
        if cached_verified is not None:
            return cached_verified
        key_low = clean.lower()
        return any(vk in key_low for vk in _STRICT_OFFLINE_VISION_KEYWORDS)


def _ollama_model_has_vision_capability(model_name: str, ollama_url: str = "") -> bool:
    """Backward-compatible wrapper for `ollama_model_has_vision_capability`."""
    return ollama_model_has_vision_capability(model_name, ollama_url=ollama_url)


def find_best_local_ollama_vision_model(
    preferred_model: str = "",
    ollama_url: str = "",
) -> Optional[str]:
    """
    Select the best available local Ollama model with verified vision capability:
    1. `preferred_model` if it supports vision (avoids swap when active chat model is multimodal)
    2. Already VRAM-resident vision models from `/api/ps` (zero cold-load latency)
    3. Installed vision-capable models from `/api/tags`, smallest first (lowest VRAM footprint)
    """
    base = (ollama_url or "").rstrip("/") or resolve_ollama_base_url()
    pref = _normalize_ollama_model_name(preferred_model)
    if pref and pref.lower() not in ("default", "disabled", "none", "n/d"):
        if ollama_model_has_vision_capability(pref, ollama_url=base):
            return pref

    resident_names: List[str] = []
    try:
        ps_data = _get_ollama_json(f"{base}/api/ps", timeout=1.5)
        for item in ps_data.get("models") or []:
            n = _normalize_ollama_model_name(item.get("name") or item.get("model") or "")
            if n:
                resident_names.append(n)
    except Exception:
        pass

    for res_name in resident_names:
        if ollama_model_has_vision_capability(res_name, ollama_url=base):
            return res_name

    try:
        tags_data = _get_ollama_json(f"{base}/api/tags", timeout=2.0)
        candidates: List[Tuple[int, str]] = []
        for item in tags_data.get("models") or []:
            n = _normalize_ollama_model_name(item.get("name") or item.get("model") or "")
            if not n:
                continue
            if ollama_model_has_vision_capability(n, ollama_url=base):
                size_bytes = int(item.get("size") or (10 ** 15))
                candidates.append((size_bytes, n))
        if candidates:
            candidates.sort(key=lambda pair: (pair[0], pair[1]))
            return candidates[0][1]
    except Exception:
        pass

    return None


def get_vision_adapter(model_name: str, backend_type: str):
    """
    Return the appropriate VisionAdapter instance, or None if vision is not supported natively.

    Args:
        model_name:   Full model name, e.g. 'gemini/gemini-2.5-flash', 'masska129/gemma-4-abliterated', 'llava:7b'
        backend_type: 'cloud', 'ollama', 'kobold', 'llama_cpp'
    """
    if not model_name:
        return None

    try:
        m_lower = model_name.lower().strip()
        b_lower = (backend_type or "").lower().strip()

        # 1. First check if explicit cloud prefix is present (e.g. gemini/..., openai/...)
        prefix = m_lower.split("/")[0] if "/" in m_lower else ""
        resolved_provider = None

        if prefix in _KNOWN_CLOUD_PROVIDERS:
            resolved_provider = _KNOWN_CLOUD_PROVIDERS[prefix]
        elif b_lower == "ollama" or m_lower.startswith("ollama/"):
            resolved_provider = "ollama"
        elif "gemini" in m_lower:
            resolved_provider = "gemini"
        elif "gpt-4" in m_lower or "o1" in m_lower or "o3" in m_lower:
            resolved_provider = "openai"
        elif b_lower in ("cloud", "hybrid"):
            # Check model name keywords
            if "claude" in m_lower:
                resolved_provider = "openai"
            elif "gemini" in m_lower:
                resolved_provider = "gemini"
            else:
                resolved_provider = "openai"

        # 2. Provider-specific handling
        if resolved_provider == "gemini":
            from .gemini_vision import GeminiVisionAdapter
            zlog_debug("VisionFactory", f"Selected GeminiVisionAdapter for '{model_name}'")
            return GeminiVisionAdapter()

        elif resolved_provider == "openai":
            from .openai_vision import OpenAIVisionAdapter
            zlog_debug("VisionFactory", f"Selected OpenAIVisionAdapter for '{model_name}'")
            return OpenAIVisionAdapter()

        elif resolved_provider == "ollama":
            # Check if this local Ollama model actually possesses vision weights
            has_vision = _ollama_model_has_vision_capability(model_name)
            if not has_vision:
                zlog_debug(
                    "VisionFactory",
                    f"Ollama model '{model_name}' is text-only (no vision weights) — native vision adapter skipped."
                )
                return None

            from .ollama_vision import OllamaVisionAdapter
            zlog_debug("VisionFactory", f"Selected OllamaVisionAdapter for '{model_name}'")
            return OllamaVisionAdapter()

        else:
            zlog_debug("VisionFactory", f"No native vision adapter for model '{model_name}' (backend: '{backend_type}')")
            return None

    except Exception as e:
        zlog_error(f"VisionFactory: Error selecting adapter: {e}")
        return None

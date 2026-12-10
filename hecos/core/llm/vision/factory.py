"""
MODULE: core/llm/vision/factory.py
PURPOSE: Factory that selects the correct VisionAdapter based on model/backend.

Usage:
    from hecos.core.llm.vision.factory import get_vision_adapter
    adapter = get_vision_adapter(model_name, backend_type)
    if adapter:
        messages = adapter.build_messages(system_prompt, user_text, images)
"""

from hecos.core.logging.logger import debug as zlog_debug, error as zlog_error


# ── Known Cloud Provider Prefixes ─────────────────────────────────
_KNOWN_CLOUD_PROVIDERS = {
    "gemini":    "gemini",
    "openai":    "openai",
    "groq":      "openai",    # Groq is OpenAI-compatible; vision depends on model
    "anthropic": "openai",    # LiteLLM normalizes Anthropic vision via standard multipart
    "ollama":    "ollama",
}

# Keywords indicating an Ollama model has computer vision capabilities
_OLLAMA_VISION_KEYWORDS = [
    "vision", "vl", "llava", "moondream", "minicpm", "cogvlm",
    "bakllava", "pixtral", "internvl", "obsidian",
    "qwen3.5", "qwen35", "gemma-4", "gemma4", "gemma-3", "gemma3", "mistral-small3.1",
]

_OLLAMA_CAP_CACHE: dict = {}


def _ollama_model_has_vision_capability(model_name: str) -> bool:
    """
    Check native Ollama /api/show capabilities (cached) with keyword fallback so
    multimodal local models (e.g. qwen3.5, gemma-4, gemma3, llava) are recognized accurately.
    """
    clean = str(model_name or "").strip()
    if clean.lower().startswith("ollama/"):
        clean = clean[7:].strip()
    key = clean.lower()
    if key in _OLLAMA_CAP_CACHE:
        return _OLLAMA_CAP_CACHE[key]

    if any(vk in key for vk in _OLLAMA_VISION_KEYWORDS):
        _OLLAMA_CAP_CACHE[key] = True
        return True

    # Query local Ollama /api/show dynamically (fast localhost check, 1.5s timeout)
    try:
        import json as _json
        import urllib.request as _ur
        base = "http://127.0.0.1:11434"
        try:
            from hecos.core.llm.brain import load_config
            cfg = load_config() or {}
            base = (cfg.get("backend", {}).get("ollama", {}).get("url") or base).rstrip("/")
        except Exception:
            pass
        req = _ur.Request(
            f"{base}/api/show",
            data=_json.dumps({"name": clean}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with _ur.urlopen(req, timeout=1.5) as resp:
            info = _json.loads(resp.read().decode("utf-8"))
        caps = [str(c).lower() for c in (info.get("capabilities") or [])]
        has_v = "vision" in caps
        _OLLAMA_CAP_CACHE[key] = has_v
        return has_v
    except Exception:
        return False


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

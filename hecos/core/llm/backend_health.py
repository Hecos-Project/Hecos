"""
hecos/core/llm/backend_health.py
Lightweight cached reachability probe for whichever AI backend is currently active
(Ollama, Kobold, LlamaCPP, or Cloud API providers). Never starts processes or burns tokens.
"""
from __future__ import annotations

import socket
import threading
import time
import urllib.request
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

_LOCAL_TTL_SEC = 3.0
_CLOUD_TTL_SEC = 8.0

_CLOUD_HOSTS: Dict[str, str] = {
    "gemini": "generativelanguage.googleapis.com",
    "google": "generativelanguage.googleapis.com",
    "openai": "api.openai.com",
    "anthropic": "api.anthropic.com",
    "groq": "api.groq.com",
    "openrouter": "openrouter.ai",
    "deepseek": "api.deepseek.com",
    "xai": "api.x.ai",
    "mistral": "api.mistral.ai",
    "cohere": "api.cohere.com",
    "together": "api.together.xyz",
    "together_ai": "api.together.xyz",
    "fireworks": "api.fireworks.ai",
    "fireworks_ai": "api.fireworks.ai",
    "perplexity": "api.perplexity.ai",
    "huggingface": "api-inference.huggingface.co",
    "cerebras": "api.cerebras.ai",
    "sambanova": "api.sambanova.ai",
    "novita": "api.novita.ai",
    "dashscope": "dashscope.aliyuncs.com",
}

_lock = threading.Lock()
_cache: Dict[Tuple[str, str, str], Tuple[float, Dict[str, Any]]] = {}


def _tcp_reachable(host: str, port: int, timeout: float = 0.65) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def _http_ok(url: str, timeout: float = 0.65) -> bool:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= int(getattr(resp, "status", 0)) < 500
    except Exception:
        return False


def _probe_ollama(cfg: Dict[str, Any], timeout: float = 0.6) -> Tuple[bool, str, str]:
    from hecos.core.llm.lifecycle.process import is_ollama_running, normalize_ollama_base

    raw_url = (cfg.get("backend") or {}).get("ollama", {}).get("url") or "http://127.0.0.1:11434"
    base = normalize_ollama_base(raw_url)
    if is_ollama_running(base, timeout=timeout):
        return True, base, "Running"
    return False, base, "Unreachable — start Ollama"


def _probe_kobold(cfg: Dict[str, Any], timeout: float = 0.6) -> Tuple[bool, str, str]:
    raw_url = (cfg.get("backend") or {}).get("kobold", {}).get("url") or "http://127.0.0.1:5001"
    base = str(raw_url).rstrip("/").replace("localhost", "127.0.0.1")
    if _http_ok(f"{base}/v1/models", timeout=timeout) or _http_ok(f"{base}/api/v1/model", timeout=timeout):
        return True, base, "Running"
    return False, base, "Unreachable — start Kobold"


def _probe_llama_cpp(cfg: Dict[str, Any], timeout: float = 0.6) -> Tuple[bool, str, str]:
    try:
        from hecos.core.llm.backends.llama_cpp.server import server_manager
        port = int(getattr(server_manager, "port", 8080) or 8080)
    except Exception:
        port = 8080
    base = f"http://127.0.0.1:{port}"
    if _tcp_reachable("127.0.0.1", port, timeout=0.25) and _http_ok(f"{base}/health", timeout=timeout):
        return True, base, "Running"
    return False, base, "Server not running"


def _probe_cloud(provider: str, cfg: Dict[str, Any], timeout: float = 0.7) -> Tuple[bool, str, str]:
    prov = str(provider or "").strip().lower()
    cloud_cfg = (cfg.get("backend") or {}).get("cloud") or {}
    custom_base = str(cloud_cfg.get("api_base") or cloud_cfg.get("base_url") or "").strip()

    # Check API key availability without leaking any secret
    has_key = False
    if prov:
        try:
            from hecos.core.keys import get_key_manager
            km = get_key_manager()
            has_key = bool(km.get_key(prov))
        except Exception:
            has_key = False

    endpoint = ""
    if custom_base:
        parsed = urlparse(custom_base)
        host = parsed.hostname or ""
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        endpoint = f"{parsed.scheme}://{host}" if host else custom_base
    elif prov in _CLOUD_HOSTS:
        host = _CLOUD_HOSTS[prov]
        port = 443
        endpoint = f"https://{host}"
    else:
        host = ""
        port = 443
        endpoint = prov or "cloud"

    if not prov:
        return False, endpoint, "No cloud provider configured"
    if not has_key:
        return False, endpoint, f"No API key configured for '{prov}'"
    if host and not _tcp_reachable(host, port, timeout=timeout):
        return False, endpoint, "Endpoint unreachable (check internet)"
    return True, endpoint, "API key ready & reachable" if host else "API key ready"


def check_active_backend_health(
    cfg: Dict[str, Any],
    backend_type: str,
    model_name: str,
    backend_meta: Optional[Dict[str, str]] = None,
    *,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """
    Check reachability of the currently active AI backend with a short TTL cache.
    Safe to call from `/hecos/status` polling every few seconds.
    """
    bt = str(backend_type or "").strip().lower()
    meta = backend_meta or {}
    mode = str(meta.get("backend_mode") or "").strip().lower()
    provider = str(meta.get("provider") or "").strip().lower()
    label = str(meta.get("backend_label") or bt or "Unknown").strip()

    if not mode:
        if bt in ("ollama", "kobold", "koboldcpp", "llama_cpp", "llamacpp", "local"):
            mode = "local"
        elif bt in ("cloud", "api") or bt in _CLOUD_HOSTS:
            mode = "cloud"

    if bt in ("ollama", "kobold", "koboldcpp", "llama_cpp", "llamacpp"):
        eff_kind = "kobold" if bt == "koboldcpp" else ("llama_cpp" if bt == "llamacpp" else bt)
    elif mode == "cloud":
        eff_kind = "cloud"
    else:
        eff_kind = bt or "unknown"

    eff_prov = provider or (eff_kind if eff_kind != "cloud" else "")
    cache_key = (eff_kind, eff_prov, str(model_name or ""))
    ttl = _CLOUD_TTL_SEC if eff_kind == "cloud" else _LOCAL_TTL_SEC
    now = time.monotonic()

    if not force_refresh:
        with _lock:
            hit = _cache.get(cache_key)
            if hit and (now - hit[0]) < ttl:
                return dict(hit[1])

    if eff_kind == "ollama":
        online, endpoint, detail = _probe_ollama(cfg)
    elif eff_kind == "kobold":
        online, endpoint, detail = _probe_kobold(cfg)
    elif eff_kind == "llama_cpp":
        online, endpoint, detail = _probe_llama_cpp(cfg)
    elif eff_kind == "cloud":
        online, endpoint, detail = _probe_cloud(eff_prov, cfg)
    else:
        online = bool(model_name and model_name != "?")
        endpoint = ""
        detail = "Configured" if online else "Unknown backend"

    result = {
        "online": bool(online),
        "backend_type": eff_kind,
        "backend_mode": mode or ("local" if eff_kind in ("ollama", "kobold", "llama_cpp") else "cloud"),
        "provider": eff_prov,
        "label": label,
        "model": str(model_name or ""),
        "endpoint": endpoint,
        "detail": detail,
        "checked_at": int(time.time()),
    }

    with _lock:
        _cache[cache_key] = (now, result)

    return dict(result)

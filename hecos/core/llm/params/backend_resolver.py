"""Backend/model resolution and local/cloud inference timeout helpers."""

from __future__ import annotations

from typing import Any, Dict, Tuple


def resolve_backend_and_model(config_or_subconfig: Dict[str, Any]) -> Tuple[str, str, Dict[str, Any]]:
    """Extract `(backend_type, model_name, specific_config)` from root config or sub-config."""
    if "backend" in config_or_subconfig:
        backend_info = config_or_subconfig.get("backend", {})
        backend_type = backend_info.get("type", "ollama")
        specific_config = backend_info.get(backend_type, {})

        if backend_type == "hybrid":
            cloud_conf = backend_info.get("cloud", {})
            ollama_conf = backend_info.get("ollama", {})
            if cloud_conf.get("model"):
                specific_config = cloud_conf
                backend_type = "cloud"
            else:
                specific_config = ollama_conf
                backend_type = "ollama"
    else:
        specific_config = config_or_subconfig
        backend_type = specific_config.get("backend_type", "ollama")

    model_name = specific_config.get("model") or ""
    return backend_type, model_name, specific_config


def resolve_local_llm_timeout(specific_config: Dict[str, Any]) -> int:
    """Resolve HTTP timeout (seconds) for local backends from config or KeyManager UI override."""
    default_local = 900
    raw_cfg = specific_config.get("request_timeout_sec") or specific_config.get("timeout")
    try:
        cfg_val = int(raw_cfg) if raw_cfg is not None else default_local
    except (TypeError, ValueError):
        cfg_val = default_local
    try:
        import hecos.core.keys.key_manager as km_mod

        km_webui = int(getattr(km_mod, "_KM_WEBUI_INFERENCE_TIMEOUT", 0) or 0)
    except Exception:
        km_webui = 0
    return max(60, min(3600, max(cfg_val, km_webui)))


def resolve_cloud_timeout() -> int:
    """Resolve HTTP timeout (seconds) for cloud backends from KeyManager."""
    try:
        import hecos.core.keys.key_manager as km_mod

        return getattr(km_mod, "_KM_CLOUD_TIMEOUT", 30)
    except Exception:
        return 30

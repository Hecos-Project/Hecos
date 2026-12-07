"""
hecos/core/agent/module_awareness/config/store.py
Atomic load/save helpers, `routing_override.yaml` synchronization,
and runtime preset merger for AwarenessConfig.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore[assignment]

from hecos.core.constants import CONFIG_DATA_DIR
from hecos.core.logging import logger
from hecos.config import load_yaml, save_yaml
from .schema import AwarenessConfig

AWARENESS_CONFIG_PATH = os.path.join(CONFIG_DATA_DIR, "awareness.yaml")
_HECOS_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
AWARENESS_ROUTING_OVERRIDE_PATH = os.path.join(
    _HECOS_DIR, "modules", "module_awareness", "routing_override.yaml"
)


def sync_awareness_routing_override_yaml(cfg: Optional[AwarenessConfig] = None) -> bool:
    """
    Synchronizes `hecos/modules/module_awareness/routing_override.yaml` with the user's
    active `routing_override_enabled` & `routing_override_prompt` (just like Messenger).
    """
    if yaml is None:
        return False
    try:
        active = cfg if cfg is not None else load_awareness_config()
        instruction = (active.routing_override_prompt or "").strip()
        payload = {
            "enabled": bool(active.enabled and active.routing_override_enabled and instruction),
            "instruction": instruction,
        }
        os.makedirs(os.path.dirname(AWARENESS_ROUTING_OVERRIDE_PATH), exist_ok=True)
        with open(AWARENESS_ROUTING_OVERRIDE_PATH, "w", encoding="utf-8") as fh:
            yaml.safe_dump(payload, fh, allow_unicode=True, sort_keys=False)
        return True
    except Exception as exc:
        logger.debug(f"[Awareness:Config] Could not sync routing_override.yaml: {exc}")
        return False


def load_awareness_config() -> AwarenessConfig:
    """Load awareness.yaml from disk, returning validated defaults if missing."""
    try:
        if os.path.isfile(AWARENESS_CONFIG_PATH):
            return load_yaml(AWARENESS_CONFIG_PATH, AwarenessConfig)
    except Exception as exc:
        logger.warning(f"[Awareness:Config] Could not load awareness.yaml, using defaults: {exc}")
    return AwarenessConfig()


def save_awareness_config(cfg: AwarenessConfig | Dict[str, Any]) -> bool:
    """Validate and persist AwarenessConfig to config/data/awareness.yaml + sync routing_override.yaml."""
    try:
        model = (
            cfg
            if isinstance(cfg, AwarenessConfig)
            else AwarenessConfig.model_validate(cfg or {})
        )
        os.makedirs(os.path.dirname(AWARENESS_CONFIG_PATH), exist_ok=True)
        ok = bool(save_yaml(AWARENESS_CONFIG_PATH, model))
        if ok:
            sync_awareness_routing_override_yaml(model)
        return ok
    except Exception as exc:
        logger.error(f"[Awareness:Config] Failed saving awareness.yaml: {exc}")
        return False


def _is_builtin_awareness_enabled(runtime_config: Optional[Dict[str, Any]] = None) -> bool:
    """Read built-in module state (`plugins.AWARENESS.enabled`) managed in Module Manager."""
    if isinstance(runtime_config, dict):
        plug_cfg = (runtime_config.get("plugins") or {}).get("AWARENESS")
        if isinstance(plug_cfg, dict) and "enabled" in plug_cfg:
            return bool(plug_cfg["enabled"])
    try:
        import sys
        cfg_mgr = getattr(sys, "hecos_config_manager", None)
        if cfg_mgr and isinstance(getattr(cfg_mgr, "config", None), dict):
            plug_cfg = (cfg_mgr.config.get("plugins") or {}).get("AWARENESS")
            if isinstance(plug_cfg, dict) and "enabled" in plug_cfg:
                return bool(plug_cfg["enabled"])
    except Exception:
        pass
    return True


def resolve_effective_awareness_config(runtime_config: Optional[Dict[str, Any]] = None) -> AwarenessConfig:
    """
    Resolve effective AwarenessConfig by combining:
      1. Built-in module enable/disable state from Module Manager (`plugins.AWARENESS.enabled`)
      2. Persistent settings from `awareness.yaml`
      3. Optional session / Global Preset overrides from `runtime_config['awareness']`
    """
    base = load_awareness_config().model_dump()
    module_on = _is_builtin_awareness_enabled(runtime_config)
    if isinstance(runtime_config, dict):
        override = runtime_config.get("awareness")
        if isinstance(override, dict):
            for key, val in override.items():
                if key in base and val is not None:
                    base[key] = val
    # Module Manager is the single source of truth: a preset may only turn awareness OFF, never re-enable a disabled module
    base["enabled"] = bool(module_on and base.get("enabled", True))
    try:
        return AwarenessConfig.model_validate(base)
    except Exception:
        return load_awareness_config()

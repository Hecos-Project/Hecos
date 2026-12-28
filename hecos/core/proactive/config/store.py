"""
hecos/core/proactive/config/store.py
Thread-safe atomic YAML persistence for hecos/config/data/companion.yaml.
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
from typing import Any, Dict, Optional

import yaml

from hecos.core.constants import CONFIG_DATA_DIR
from hecos.core.logging import logger
from hecos.core.proactive.config.schema import CompanionConfig

_CONFIG_FILENAME = "companion.yaml"
_lock = threading.RLock()
_cached_cfg: Optional[CompanionConfig] = None
_cached_mtime: float = 0.0


def is_builtin_companion_enabled(runtime_config: Optional[Dict[str, Any]] = None) -> bool:
    """
    Single source of truth for Proactive Companion module enable/disable state:
    Module Manager -> Core System (Built-in Modules) -> `plugins.COMPANION.enabled`.
    Mirrors `is_builtin_presenter_enabled` in Presenter extension.
    """
    if isinstance(runtime_config, dict):
        plug_cfg = (runtime_config.get("plugins") or {}).get("COMPANION")
        if isinstance(plug_cfg, dict) and "enabled" in plug_cfg:
            return bool(plug_cfg["enabled"])

    try:
        cfg_mgr = getattr(sys, "hecos_config_manager", None)
        if cfg_mgr and isinstance(getattr(cfg_mgr, "config", None), dict):
            plug_cfg = (cfg_mgr.config.get("plugins") or {}).get("COMPANION")
            if isinstance(plug_cfg, dict) and "enabled" in plug_cfg:
                return bool(plug_cfg["enabled"])
    except Exception:
        pass

    try:
        bm_path = os.path.join(CONFIG_DATA_DIR, "builtin_modules.yaml")
        if not os.path.isfile(bm_path):
            bm_path = os.path.join(CONFIG_DATA_DIR, "plugins.yaml")
        if os.path.isfile(bm_path):
            with open(bm_path, "r", encoding="utf-8") as fh:
                raw = yaml.safe_load(fh) or {}
            plug_cfg = (raw.get("plugins") or {}).get("COMPANION")
            if isinstance(plug_cfg, dict) and "enabled" in plug_cfg:
                return bool(plug_cfg["enabled"])
    except Exception:
        pass

    return True


def set_builtin_companion_enabled(enabled: bool) -> bool:
    """Persist `plugins.COMPANION.enabled` into ConfigManager / builtin_modules.yaml."""
    val = bool(enabled)
    try:
        cfg_mgr = getattr(sys, "hecos_config_manager", None)
        if cfg_mgr and hasattr(cfg_mgr, "set"):
            cfg_mgr.set(val, "plugins", "COMPANION", "enabled")
            if hasattr(cfg_mgr, "save"):
                cfg_mgr.save()
            return True
    except Exception as exc:
        logger.debug(f"[Proactive:Store] ConfigManager update notice: {exc}")

    try:
        bm_path = os.path.join(CONFIG_DATA_DIR, "builtin_modules.yaml")
        raw: Dict[str, Any] = {}
        if os.path.isfile(bm_path):
            with open(bm_path, "r", encoding="utf-8") as fh:
                raw = yaml.safe_load(fh) or {}
        if not isinstance(raw, dict):
            raw = {}
        raw.setdefault("plugins", {}).setdefault("COMPANION", {})["enabled"] = val
        os.makedirs(os.path.dirname(bm_path), exist_ok=True)
        with open(bm_path, "w", encoding="utf-8") as fh:
            yaml.safe_dump(raw, fh, sort_keys=False, allow_unicode=True)
        return True
    except Exception as exc:
        logger.error(f"[Proactive:Store] Failed updating builtin_modules.yaml for COMPANION: {exc}")
        return False


def get_companion_config_path() -> str:
    """Return the canonical hermetic path to companion.yaml."""
    return os.path.join(CONFIG_DATA_DIR, _CONFIG_FILENAME)


def load_companion_config(
    force_reload: bool = False,
    runtime_config: Optional[Dict[str, Any]] = None,
) -> CompanionConfig:
    """
    Load and validate companion.yaml, creating defaults on first run.
    Module Manager (Built-in Modules -> plugins.COMPANION.enabled) is always
    the sole authority for `cfg.enabled`.
    """
    global _cached_cfg, _cached_mtime
    path = get_companion_config_path()

    with _lock:
        exists = os.path.isfile(path)
        mtime = os.path.getmtime(path) if exists else 0.0
        if not force_reload and _cached_cfg is not None and mtime == _cached_mtime:
            out = _cached_cfg.model_copy(deep=True)
            out.enabled = is_builtin_companion_enabled(runtime_config)
            return out

        if not exists:
            cfg = CompanionConfig()
            save_companion_config(cfg)
            out = cfg.model_copy(deep=True)
            out.enabled = is_builtin_companion_enabled(runtime_config)
            return out

        try:
            with open(path, "r", encoding="utf-8") as fh:
                raw = yaml.safe_load(fh) or {}
            if not isinstance(raw, dict):
                raw = {}
            cfg = CompanionConfig.model_validate(raw)
            from hecos.core.proactive.config.default_rules import build_default_rules
            for r_topic, r_def in build_default_rules().items():
                if r_topic not in cfg.rules:
                    cfg.rules[r_topic] = r_def.model_copy(deep=True)
            _cached_cfg = cfg
            _cached_mtime = mtime
            out = cfg.model_copy(deep=True)
            out.enabled = is_builtin_companion_enabled(runtime_config)
            return out
        except Exception as exc:
            logger.error(f"[Proactive:Store] Failed reading {path}: {exc}. Using defaults.")
            cfg = CompanionConfig()
            _cached_cfg = cfg
            out = cfg.model_copy(deep=True)
            out.enabled = is_builtin_companion_enabled(runtime_config)
            return out


def save_companion_config(cfg: CompanionConfig) -> bool:
    """Atomically write companion.yaml to CONFIG_DATA_DIR."""
    global _cached_cfg, _cached_mtime
    path = get_companion_config_path()

    with _lock:
        try:
            validated = CompanionConfig.model_validate(cfg.model_dump())
            os.makedirs(os.path.dirname(path), exist_ok=True)
            data = validated.model_dump(mode="json")

            fd, tmp_path = tempfile.mkstemp(prefix=".companion_", suffix=".yaml.tmp", dir=os.path.dirname(path))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    yaml.safe_dump(data, fh, sort_keys=False, allow_unicode=True)
                os.replace(tmp_path, path)
            finally:
                if os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        pass

            _cached_cfg = validated
            _cached_mtime = os.path.getmtime(path)
            try:
                from hecos.core.flows_packs.builtin_companion import invalidate_core_companion_cache
                invalidate_core_companion_cache()
            except Exception:
                pass
            return True
        except Exception as exc:
            logger.error(f"[Proactive:Store] Failed saving {path}: {exc}")
            return False


def reset_companion_config() -> CompanionConfig:
    """Reset companion.yaml back to factory defaults."""
    cfg = CompanionConfig()
    save_companion_config(cfg)
    return cfg


def get_companion_ui_defaults() -> Dict[str, Any]:
    """Return factory default values for Central Hub UI reset helpers."""
    return CompanionConfig().model_dump(mode="json")

import os
import sys
from typing import Optional, Dict, Any
from hecos.config.yaml_utils import load_yaml, save_yaml
from hecos.core.constants import CONFIG_DATA_DIR
from .schema import PresenterConfig


def _get_config_path() -> str:
    return os.path.join(CONFIG_DATA_DIR, "presenter.yaml")


def is_builtin_presenter_enabled(runtime_config: Optional[Dict[str, Any]] = None) -> bool:
    """
    Single source of truth for Presenter module enable/disable state:
    Module Manager -> Built-in Modules (`plugins.PRESENTER.enabled` in builtin_modules.yaml / cfg_mgr).
    """
    if isinstance(runtime_config, dict):
        plug_cfg = (runtime_config.get("plugins") or {}).get("PRESENTER")
        if isinstance(plug_cfg, dict) and "enabled" in plug_cfg:
            return bool(plug_cfg["enabled"])

    try:
        cfg_mgr = getattr(sys, "hecos_config_manager", None)
        if cfg_mgr and isinstance(getattr(cfg_mgr, "config", None), dict):
            plug_cfg = (cfg_mgr.config.get("plugins") or {}).get("PRESENTER")
            if isinstance(plug_cfg, dict) and "enabled" in plug_cfg:
                return bool(plug_cfg["enabled"])
    except Exception:
        pass

    # Disk fallback (useful in CLI/tests or before cfg_mgr is attached)
    try:
        import yaml
        bm_path = os.path.join(CONFIG_DATA_DIR, "builtin_modules.yaml")
        if not os.path.exists(bm_path):
            bm_path = os.path.join(CONFIG_DATA_DIR, "plugins.yaml")
        if os.path.exists(bm_path):
            with open(bm_path, "r", encoding="utf-8") as f:
                raw = yaml.safe_load(f) or {}
            plug_cfg = (raw.get("plugins") or {}).get("PRESENTER")
            if isinstance(plug_cfg, dict) and "enabled" in plug_cfg:
                return bool(plug_cfg["enabled"])
    except Exception:
        pass

    return True


def load_presenter_config(runtime_config: Optional[Dict[str, Any]] = None) -> PresenterConfig:
    cfg = load_yaml(_get_config_path(), PresenterConfig)
    # Module Manager (Built-in Modules) is the sole authority for enabling/disabling the Presenter module
    cfg.enabled = is_builtin_presenter_enabled(runtime_config)
    return cfg


def save_presenter_config(config: PresenterConfig) -> bool:
    return save_yaml(_get_config_path(), config)

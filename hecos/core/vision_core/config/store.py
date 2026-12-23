"""
hecos/core/vision_core/config/store.py
Thread-safe loader/saver for shared Vision Core settings inside hecos/config/data/vision.yaml.
Synchronizes with web_ui/vision/config.py cache so Multimodal Perception stays unified.
"""
from __future__ import annotations

import os
import threading
from typing import Any, Dict, Optional

from hecos.core.constants import CONFIG_DATA_DIR
from hecos.core.logging import logger
from hecos.core.vision_core.config.schema import VisionConfig

_LOCK = threading.RLock()
_CACHED_CFG: Optional[VisionConfig] = None


def get_vision_yaml_path() -> str:
    return os.path.join(CONFIG_DATA_DIR, "vision.yaml")


def load_vision_core_config(force_reload: bool = False) -> VisionConfig:
    """Load and validate full VisionConfig from hecos/config/data/vision.yaml."""
    global _CACHED_CFG
    with _LOCK:
        if _CACHED_CFG is not None and not force_reload:
            return _CACHED_CFG
        path = get_vision_yaml_path()
        try:
            from hecos.config import load_yaml
            if os.path.exists(path):
                _CACHED_CFG = load_yaml(path, VisionConfig)
            else:
                _CACHED_CFG = VisionConfig()
        except Exception as exc:
            logger.warning(f"[VISION:CONFIG] Falling back to default VisionConfig ({exc})")
            _CACHED_CFG = VisionConfig()
        return _CACHED_CFG


def save_vision_core_config(cfg: VisionConfig) -> VisionConfig:
    """Atomically persist VisionConfig to vision.yaml and refresh both caches."""
    global _CACHED_CFG
    with _LOCK:
        validated = VisionConfig.model_validate(cfg.model_dump(mode="json"))
        path = get_vision_yaml_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            from hecos.config import save_yaml
            save_yaml(path, validated)
        except Exception as exc:
            logger.error(f"[VISION:CONFIG] Failed saving vision.yaml: {exc}")
            raise
        _CACHED_CFG = validated
        try:
            from hecos.modules.web_ui.vision.config import reload_vision_config
            reload_vision_config()
        except Exception:
            pass
        return validated


def update_vision_core_sections(patch: Dict[str, Any]) -> VisionConfig:
    """
    Merge partial updates (camera_hub, optical_privacy, face_identity, etc.)
    onto the current vision.yaml without overwriting unrelated Multimodal Perception keys.
    """
    with _LOCK:
        current = load_vision_core_config(force_reload=True).model_dump(mode="json")
        for key in ("camera_hub", "optical_privacy", "face_identity", "live_vision", "optical_hud", "instant_read", "recording", "episodes", "bridge", "net_search"):
            if key in patch and isinstance(patch[key], dict):
                merged_sub = dict(current.get(key) or {})
                if key == "live_vision":
                    if isinstance(patch[key].get("category_cooldowns"), dict):
                        if "category_rules" in patch[key]:
                            merged_sub["category_cooldowns"] = dict(patch[key]["category_cooldowns"])
                        else:
                            merged_sub["category_cooldowns"] = {
                                **dict(merged_sub.get("category_cooldowns") or {}),
                                **patch[key]["category_cooldowns"],
                            }
                    if isinstance(patch[key].get("category_rules"), dict):
                        merged_sub["category_rules"] = dict(patch[key]["category_rules"])
                    rest = {k: v for k, v in patch[key].items() if k not in ("category_cooldowns", "category_rules")}
                    merged_sub.update(rest)
                else:
                    merged_sub.update(patch[key])
                current[key] = merged_sub
        for scalar_key in (
            "enabled",
            "max_resolution_px",
            "jpeg_quality",
            "timeout_seconds",
            "anti_hallucination_guard_enabled",
            "anti_hallucination_prompt",
            "active_vision_preset",
            "default_vision_preset",
        ):
            if scalar_key in patch:
                current[scalar_key] = patch[scalar_key]
        validated = VisionConfig.model_validate(current)
        return save_vision_core_config(validated)


def reload_vision_core_config() -> VisionConfig:
    return load_vision_core_config(force_reload=True)


def is_incognito() -> bool:
    """Return True when Hecos Privacy Manager is currently in Incognito tier."""
    try:
        from hecos.core.privacy import privacy_manager
        return bool(privacy_manager.is_incognito())
    except Exception:
        return False

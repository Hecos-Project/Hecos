"""
hecos/core/onnx_registry/runtime_control.py
Reads and toggles REAL live runtime activation flags in audio.yaml / vision.yaml
for integrated ONNX models (zero duplicate state files).
"""
from __future__ import annotations

from typing import Any, Dict

from .telemetry import emit_presenter, log_onnx

_RUNTIME_BINDINGS: Dict[str, Dict[str, Any]] = {
    "silero_vad": {
        "source": "audio",
        "section": "ambient_perception",
        "key": "silero_vad_enabled",
        "config_panel": "voice",
        "config_label": "Voice → Ambient Perception",
        "shared_group": "",
    },
    "yunet_face_det": {
        "source": "vision",
        "section": "face_identity",
        "key": "enabled",
        "config_panel": "vision",
        "config_label": "Vision Core → Face Identity",
        "shared_group": "face_identity",
    },
    "sface_face_rec": {
        "source": "vision",
        "section": "face_identity",
        "key": "enabled",
        "config_panel": "vision",
        "config_label": "Vision Core → Face Identity",
        "shared_group": "face_identity",
    },
    "yolov8n_det": {
        "source": "vision",
        "section": "optical_hud",
        "key": "show_object_reticles",
        "config_panel": "vision",
        "config_label": "Vision Core → Optical HUD",
        "shared_group": "",
    },
    "yamnet_audio": {
        "source": "audio",
        "section": "ambient_perception",
        "key": "yamnet_enabled",
        "config_panel": "voice",
        "config_label": "Voice → Ambient Perception (YAMNet)",
        "shared_group": "",
    },
    "yolov8n_pose": {
        "source": "vision",
        "section": "optical_hud",
        "key": "show_pose_skeleton",
        "config_panel": "vision",
        "config_label": "Vision Core → Optical HUD (Pose)",
        "shared_group": "",
    },
}


def _read_audio_flag(section: str, key: str) -> bool:
    try:
        from hecos.core.audio.audio_config import _load_audio_config
        cfg = _load_audio_config() or {}
        return bool((cfg.get(section) or {}).get(key, False))
    except Exception:
        return False


def _read_vision_flag(section: str, key: str) -> bool:
    try:
        from hecos.core.vision_core.config.store import load_vision_core_config
        cfg = load_vision_core_config()
        return bool(getattr(getattr(cfg, section, None), key, False))
    except Exception:
        return False


def _sync_vision_runtime() -> None:
    try:
        from hecos.modules.web_ui.extensions.vision_core.main import get_vision_core
        get_vision_core().sync_from_config()
    except Exception as exc:
        log_onnx("debug", f"[ONNX:Runtime] vision sync skipped: {exc}")


def get_runtime_info(model_id: str, installed: bool) -> Dict[str, Any]:
    binding = _RUNTIME_BINDINGS.get(model_id)
    if not binding:
        return {
            "runtime_controllable": False,
            "runtime_enabled": False,
            "runtime_state": "staged" if installed else "not_installed",
            "config_panel": "",
            "config_label": "",
            "config_key": "",
            "shared_group": "",
        }

    enabled = (
        _read_audio_flag(binding["section"], binding["key"])
        if binding["source"] == "audio"
        else _read_vision_flag(binding["section"], binding["key"])
    )
    if not installed:
        r_state = "not_installed"
    elif enabled:
        r_state = "active"
    else:
        r_state = "off"

    return {
        "runtime_controllable": True,
        "runtime_enabled": enabled,
        "runtime_state": r_state,
        "config_panel": binding["config_panel"],
        "config_label": binding["config_label"],
        "config_key": f"{binding['section']}.{binding['key']}",
        "shared_group": binding["shared_group"],
    }


def set_model_runtime(model_id: str, enabled: bool) -> Dict[str, Any]:
    binding = _RUNTIME_BINDINGS.get(model_id)
    if not binding:
        return {"ok": False, "error": f"Model '{model_id}' does not have an active runtime hook yet."}

    flag = bool(enabled)
    if binding["source"] == "audio":
        from hecos.core.audio.audio_config import _load_audio_config, _save_audio_config
        cfg = _load_audio_config() or {}
        sec = dict(cfg.get(binding["section"]) or {})
        sec[binding["key"]] = flag
        cfg[binding["section"]] = sec
        ok = _save_audio_config(cfg)
        if not ok:
            return {"ok": False, "error": "Failed saving audio.yaml"}
    else:
        from hecos.core.vision_core.config.store import update_vision_core_sections
        update_vision_core_sections({binding["section"]: {binding["key"]: flag}})
        _sync_vision_runtime()

    log_onnx("info", f"[{model_id}] Runtime flag '{binding['section']}.{binding['key']}' set to {'ON' if flag else 'OFF'}")
    emit_presenter("onnx_runtime_toggled", f"ONNX {model_id}: {'ON' if flag else 'OFF'} ({binding['config_label']})", persist=False)
    return {
        "ok": True,
        "model_id": model_id,
        "runtime_enabled": flag,
        "config_key": f"{binding['section']}.{binding['key']}",
        "shared_group": binding["shared_group"],
    }


def set_all_runtime(enabled: bool) -> Dict[str, Any]:
    """Enable or disable all integrated ONNX runtime flags in one clean batch."""
    flag = bool(enabled)
    # 1. Audio flag
    from hecos.core.audio.audio_config import _load_audio_config, _save_audio_config
    acfg = _load_audio_config() or {}
    ap = dict(acfg.get("ambient_perception") or {})
    ap["silero_vad_enabled"] = flag
    ap["yamnet_enabled"] = flag
    acfg["ambient_perception"] = ap
    audio_ok = _save_audio_config(acfg)

    # 2. Vision flags
    from hecos.core.vision_core.config.store import update_vision_core_sections
    update_vision_core_sections({
        "face_identity": {"enabled": flag},
        "optical_hud": {"show_object_reticles": flag, "show_pose_skeleton": flag},
    })
    _sync_vision_runtime()

    log_onnx("info", f"Bulk toggle: all integrated ONNX models set to {'ON' if flag else 'OFF'} (audio_ok={audio_ok})")
    emit_presenter("onnx_runtime_toggled", f"ONNX models bulk toggle: all {'ON' if flag else 'OFF'}", persist=False)
    return {
        "ok": bool(audio_ok),
        "runtime_enabled": flag,
        "updated_ids": list(_RUNTIME_BINDINGS.keys()),
    }

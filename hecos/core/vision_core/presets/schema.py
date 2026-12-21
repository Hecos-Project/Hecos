"""
hecos/core/vision_core/presets/schema.py
Pydantic schema for reusable Visual Perception Preset Packs.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List
from pydantic import BaseModel, ConfigDict, Field


def sanitize_preset_id(raw: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(raw or "").strip().lower()).strip("_")
    return (clean or "custom_vision")[:64]


class VisionPresetPack(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="")
    tier: str = Field(default="custom")  # "eco" | "balanced" | "high" | "max" | "focus" | "security" | "custom"
    icon: str = Field(default="fa-eye")
    is_builtin: bool = Field(default=False)
    author: str = Field(default="User")

    # Root image pipeline & grounding
    max_resolution_px: int = Field(default=0, ge=0, le=4096)
    jpeg_quality: int = Field(default=90, ge=30, le=100)
    timeout_seconds: int = Field(default=5, ge=2, le=30)
    anti_hallucination_guard_enabled: bool = Field(default=True)
    anti_hallucination_prompt: str = Field(default="")

    # Sub-section tunables (privacy locks, cloud opt-ins, and HW camera IDs preserved by overlay)
    bridge: Dict[str, Any] = Field(default_factory=dict)
    face_identity: Dict[str, Any] = Field(default_factory=dict)
    live_vision: Dict[str, Any] = Field(default_factory=dict)
    optical_hud: Dict[str, Any] = Field(default_factory=dict)
    instant_read: Dict[str, Any] = Field(default_factory=dict)

    def to_summary(self) -> Dict[str, Any]:
        lv = self.live_vision or {}
        fi = self.face_identity or {}
        hud = self.optical_hud or {}
        br = self.bridge or {}
        ir = self.instant_read or {}

        # Backward-compat aliases for legacy preset JSONs
        ir_res = ir.get("vlm_max_resolution_px", ir.get("max_resolution_px", 0))
        ir_q = ir.get("vlm_jpeg_quality", ir.get("jpeg_quality", 90))
        obj_classes = hud.get("object_det_classes")
        obj_classes_list = list(obj_classes) if isinstance(obj_classes, list) else []
        obs_focus = lv.get("observation_focus")
        obs_focus_list = list(obs_focus) if isinstance(obs_focus, list) else []

        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "tier": self.tier,
            "icon": self.icon,
            "is_builtin": bool(self.is_builtin),
            "author": self.author,
            # General / Bridge
            "max_resolution_px": int(self.max_resolution_px),
            "jpeg_quality": int(self.jpeg_quality),
            "timeout_seconds": int(self.timeout_seconds),
            "anti_hallucination": bool(self.anti_hallucination_guard_enabled),
            "bridge_enabled": bool(br.get("enabled", True)),
            "bridge_mode": str(br.get("mode") or "auto"),
            "bridge_num_ctx": int(br.get("local_num_ctx") or 0),
            "prompt_preset": str(br.get("inspection_prompt_preset") or "standard"),
            # Live Vision
            "live_enabled": bool(lv.get("enabled", False)),
            "reactivity_profile": str(lv.get("reactivity_profile") or "balanced"),
            "live_res_px": int(lv.get("vlm_max_resolution_px", 640) or 0),
            "live_jpeg_q": int(lv.get("vlm_jpeg_quality", 82) or 82),
            "live_num_ctx": int(lv.get("vlm_num_ctx") or 0),
            "live_temperature": float(lv.get("vlm_temperature", 0.15) if lv.get("vlm_temperature") is not None else 0.15),
            "live_repeat_penalty": float(lv.get("vlm_repeat_penalty", 1.0) if lv.get("vlm_repeat_penalty") is not None else 1.0),
            "history_window": int(lv.get("history_window", 4) if lv.get("history_window") is not None else 4),
            "spoken_memory_window": int(lv.get("spoken_memory_window", 5) if lv.get("spoken_memory_window") is not None else 5),
            "spoken_memory_prompt_enabled": bool(lv.get("spoken_memory_prompt_enabled", True)),
            "enforce_category_cooldowns": bool(lv.get("enforce_category_cooldowns", True)),
            "use_persona_in_single_pass": bool(lv.get("use_persona_in_single_pass", True)),
            "ignore_stale_relay_frames": bool(lv.get("ignore_stale_relay_frames", True)),
            "custom_categories": list(lv.get("custom_categories") or []),
            "category_tags": list(lv.get("category_tags") or []),
            "category_rules_count": len(lv.get("category_rules") or {}),
            "category_rules_enabled_count": sum(
                1 for r in (lv.get("category_rules") or {}).values()
                if not isinstance(r, dict) or r.get("enabled", True) is not False
            ),
            "commentary_mode": str(lv.get("commentary_mode") or "selective"),
            "single_pass": bool(lv.get("single_pass_commentary", False)),
            "observation_focus": obs_focus_list,
            "live_chat_inject": bool(lv.get("inject_scene_in_chat", True)),
            "pause_when_busy": bool(lv.get("pause_when_llm_busy", True)),
            "pause_when_commentary": bool(lv.get("pause_when_commentary_active", True)),
            # Face Identity
            "face_enabled": bool(fi.get("enabled", True)),
            "presence_tracking": bool(fi.get("presence_tracking_enabled", True)),
            "face_poll_sec": float(fi.get("poll_interval_sec", 8.0) or 8.0),
            "solo_desk_mode": bool(fi.get("solo_home_desk_mode", False)),
            "align_crop_native": bool(fi.get("align_crop_on_native", True)),
            "inject_viewer": bool(fi.get("inject_viewer_in_chat", True)),
            "static_ghost_filter": bool(fi.get("static_ghost_filter_enabled", True)),
            # Optical HUD
            "hud_enabled": bool(hud.get("enabled", True)),
            "face_reticles": bool(hud.get("show_face_reticles", True)),
            "filtered_phantoms": bool(hud.get("show_filtered_phantoms", False)),
            "motion_regions": bool(hud.get("show_motion_regions", False)),
            "object_reticles": bool(hud.get("show_object_reticles", False)),
            "object_det_classes": obj_classes_list,
            "object_det_conf": float(hud.get("object_det_confidence", 0.42) or 0.42),
            "object_det_interval": float(hud.get("object_det_interval_sec", 1.2) or 1.2),
            # Instant Read (SNAP)
            "instant_read_enabled": bool(ir.get("enabled", True)),
            "instant_read_delivery": str(ir.get("delivery_mode") or "chat_message"),
            "instant_read_focus": str(ir.get("focus_mode") or "auto"),
            "instant_read_res_px": int(ir_res or 0),
            "instant_read_jpeg_q": int(ir_q or 90),
        }

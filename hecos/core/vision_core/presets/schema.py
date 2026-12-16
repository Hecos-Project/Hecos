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
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "tier": self.tier,
            "icon": self.icon,
            "is_builtin": bool(self.is_builtin),
            "author": self.author,
            "max_resolution_px": int(self.max_resolution_px),
            "jpeg_quality": int(self.jpeg_quality),
            "bridge_mode": str(br.get("mode") or "auto"),
            "prompt_preset": str(br.get("inspection_prompt_preset") or "standard"),
            "live_enabled": bool(lv.get("enabled", False)),
            "reactivity_profile": str(lv.get("reactivity_profile") or "balanced"),
            "face_enabled": bool(fi.get("enabled", True)),
            "solo_desk_mode": bool(fi.get("solo_home_desk_mode", False)),
            "object_reticles": bool(hud.get("show_object_reticles", False)),
        }

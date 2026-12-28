"""
hecos/core/proactive/presets/schema.py
Pydantic v2 schema for portable Companion Preset Packs (rules + dynamic custom
events + behavior directives + useful contacts, strictly excluding private LAN
MACs and Cloud Failover unlock flags).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from hecos.core.proactive.config.schema import AutonomyProfile, RuleConfig, RuleSeverity, StyleMode
from hecos.core.proactive.events.schema import ProactiveEventDefinition, UsefulContactEntry

_PRESET_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]$")


def sanitize_preset_id(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_-]+", "_", str(raw or "").strip().lower())
    cleaned = re.sub(r"[_-]{2,}", "_", cleaned).strip("_-")
    if len(cleaned) < 3:
        cleaned = f"preset_{cleaned or 'custom'}"
    return cleaned[:64]


class CompanionPresetPack(BaseModel):
    """Self-contained, shareable Companion Rules & Dynamic Events Preset."""

    model_config = ConfigDict(extra="ignore")

    schema_version: str = "1.0"
    id: str = Field(..., min_length=3, max_length=64)
    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field(default="", max_length=400)
    icon: str = Field(default="fa-heart-pulse", max_length=48)
    author: str = Field(default="Hecos", max_length=80)
    version: str = Field(default="1.0.0", max_length=32)
    tags: List[str] = Field(default_factory=list)
    is_builtin: bool = False

    # Companion behavior settings
    min_severity: RuleSeverity = "info"
    autonomy_profile: AutonomyProfile = "hecos"
    default_style_mode: StyleMode = "creative_live"
    category_styles: Dict[str, str] = Field(default_factory=dict)
    address_user_as: str = Field(default="Admin", max_length=60)
    max_spoken_tokens: int = Field(default=75, ge=16, le=300)
    custom_instructions: str = Field(default="", max_length=1200)

    # Optional quiet hours tuning (None = keep user's current Hub quiet hours)
    quiet_hours_enabled: Optional[bool] = None
    quiet_hours_start: Optional[str] = None
    quiet_hours_end: Optional[str] = None

    # Optional structured contacts (used by `useful_contacts` context action)
    useful_contacts: List[UsefulContactEntry] = Field(default_factory=list)

    # Dynamic custom events shipped inside this pack
    custom_events: Dict[str, ProactiveEventDefinition] = Field(default_factory=dict)

    # Event Rules Matrix overrides/states for built-in + custom topics
    rules: Dict[str, RuleConfig] = Field(default_factory=dict)

    # Modular HPM Dependencies & Regional Emergency Pack recommendation
    required_flow_packs: List[str] = Field(default_factory=list)
    required_event_packs: List[str] = Field(default_factory=list)  # deprecated compat alias
    required_plugins: List[str] = Field(default_factory=list)
    recommended_emergency_pack: Optional[str] = None  # "auto" | "IT" | "JP" | "CN" | None
    recommended_emergency_library: Optional[str] = None  # e.g. "emergency_numbers_pack"

    @field_validator("id", mode="before")
    @classmethod
    def _validate_id(cls, v: Any) -> str:
        norm = sanitize_preset_id(str(v or ""))
        if not _PRESET_ID_RE.match(norm):
            raise ValueError(f"Invalid companion preset id: {v!r}")
        return norm

    def to_summary(self) -> Dict[str, Any]:
        from hecos.core.proactive.presets.diff import compute_channels_summary

        active_rules = sum(1 for r in (self.rules or {}).values() if r.enabled)
        ch_sum = compute_channels_summary(self.rules or {})
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "icon": self.icon,
            "author": self.author,
            "version": self.version,
            "tags": list(self.tags or []),
            "is_builtin": self.is_builtin,
            "min_severity": self.min_severity,
            "autonomy_profile": self.autonomy_profile,
            "default_style_mode": self.default_style_mode,
            "rules_total": len(self.rules or {}),
            "rules_active": active_rules,
            "channels_label": ch_sum["channels_label"],
            "channels_min": ch_sum["channels_min"],
            "channels_max": ch_sum["channels_max"],
            "channels_unique": ch_sum["channels_unique"],
            "custom_events_count": len(self.custom_events or {}),
            "useful_contacts_count": len(self.useful_contacts or []),
            "required_flow_packs": list(dict.fromkeys(list(self.required_flow_packs or []) + list(self.required_event_packs or []))),
            "required_event_packs": list(self.required_event_packs or []),
            "required_plugins": list(self.required_plugins or []),
            "recommended_emergency_pack": self.recommended_emergency_pack,
        }

"""
hecos/core/proactive/events/schema.py
Pydantic v2 models for dynamic proactive event definitions and useful contacts.
All events share the exact same generic execution model (slash command, module tool,
opt-in console command, or Hecos Flow) — zero hardcoded one-off actions.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from hecos.core.proactive.events.legacy_migration import migrate_legacy_context_action

TriggerType = Literal["bus_event", "daily_time", "interval", "inactivity", "metric_watch", "manual"]
PrecisionMode = Literal["auto", "operational", "balanced", "conversational"]
ExecutionActionType = Literal["none", "run_slash_command", "run_module_tool", "run_shell_command", "trigger_flow"]
ExecutionMode = Literal["after_append", "before_context", "silent_only"]
ContextActionType = Literal[
    "none",
    "useful_contacts",
    "contacts_birthdays",
    "targeted_web_search",
    "system_health",
    "interactive_question",
    "vision_scene_checkin",
]
EventSeverity = Literal["info", "important", "critical"]

_TOPIC_SAFE_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,78}[a-z0-9]$")


def sanitize_event_topic(raw: str) -> str:
    """Normalize a user-provided event topic/id into a safe dotted identifier."""
    cleaned = re.sub(r"[^a-z0-9._-]+", "_", str(raw or "").strip().lower())
    cleaned = re.sub(r"[._-]{2,}", ".", cleaned).strip("._-")
    if not cleaned:
        return "custom.event"
    if "." not in cleaned:
        cleaned = f"custom.{cleaned}"
    return cleaned[:80]


class UsefulContactEntry(BaseModel):
    """Structured contact item for Senior Care / Emergency useful-numbers cards."""

    model_config = ConfigDict(extra="ignore")

    role: str = Field(..., min_length=1, max_length=80)
    name: str = Field(default="", max_length=100)
    phone: str = Field(default="", max_length=60)
    notes: str = Field(default="", max_length=200)
    is_public_emergency: bool = False


class ProactiveEventDefinition(BaseModel):
    """
    Dynamic definition of a proactive event (built-in, user-created, or imported
    via a Companion Preset Pack).
    """

    model_config = ConfigDict(extra="ignore")

    id: str = Field(..., min_length=3, max_length=80)
    category: str = Field(default="other", max_length=40)
    severity: EventSeverity = "info"
    offline_safe: bool = True

    label_en: str = Field(..., min_length=1, max_length=120)
    label_it: str = Field(default="", max_length=120)
    label_es: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=320)

    # Dynamic trigger configuration
    trigger_type: TriggerType = "bus_event"
    trigger_config: Dict[str, Any] = Field(default_factory=dict)

    # Deprecated legacy fields (auto-migrated to execution_action on load)
    context_action: ContextActionType = "none"
    action_params: Dict[str, Any] = Field(default_factory=dict)

    # Optional payload condition filter (e.g. {field: "label", operator: "contains", value: "cat, gatto"})
    match_filter: Dict[str, Any] = Field(default_factory=dict)

    # Unified dynamic execution action (slash command | module tool | opt-in shell | flow)
    execution_action: ExecutionActionType = "none"
    execution_mode: ExecutionMode = "after_append"
    suppress_if_empty: bool = False
    execution_params: Dict[str, Any] = Field(default_factory=dict)

    # Optional per-event prompt directive for Creative Live / Guided LLM
    llm_directive: str = Field(default="", max_length=500)

    # Optional structured parameter definitions & emitted payload field names
    params_schema: List[Dict[str, Any]] = Field(default_factory=list)
    payload_fields: List[str] = Field(default_factory=list)

    # Localized fallback templates (e.g. {"it": "...", "en": "...", "es": "..."})
    templates: Dict[str, str] = Field(default_factory=dict)

    # Rule defaults when first added to a preset or matrix
    is_builtin: bool = False
    default_enabled: bool = False
    default_cooldown_sec: int = Field(default=300, ge=0, le=86400)
    default_channels: List[str] = Field(default_factory=lambda: ["voice_tts", "webui_chat"])

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return migrate_legacy_context_action(data)
        return data

    @field_validator("id", mode="before")
    @classmethod
    def _validate_id(cls, v: Any) -> str:
        norm = sanitize_event_topic(str(v or ""))
        if not _TOPIC_SAFE_RE.match(norm):
            raise ValueError(f"Invalid event topic id: {v!r}")
        return norm

    @field_validator("category", mode="before")
    @classmethod
    def _validate_category(cls, v: Any) -> str:
        c = re.sub(r"[^a-z0-9_-]+", "_", str(v or "other").strip().lower()).strip("_-")
        return c or "other"

    def to_catalog_entry(self) -> Dict[str, Any]:
        """Serialize into the canonical catalog dictionary shape consumed by WebUI & engine."""
        return {
            "id": self.id,
            "category": self.category,
            "severity": self.severity,
            "offline_safe": self.offline_safe,
            "label_en": self.label_en,
            "label_it": self.label_it or self.label_en,
            "label_es": self.label_es or self.label_en,
            "description": self.description,
            "trigger_type": self.trigger_type,
            "trigger_config": dict(self.trigger_config or {}),
            "context_action": "none",
            "action_params": {},
            "match_filter": dict(self.match_filter or {}),
            "execution_action": self.execution_action,
            "execution_mode": self.execution_mode,
            "suppress_if_empty": bool(self.suppress_if_empty),
            "execution_params": dict(self.execution_params or {}),
            "llm_directive": self.llm_directive,
            "params_schema": [dict(p) for p in (self.params_schema or []) if isinstance(p, dict)],
            "payload_fields": list(self.payload_fields or []),
            "templates": dict(self.templates or {}),
            "is_builtin": self.is_builtin,
            "default_enabled": self.default_enabled,
            "default_cooldown_sec": self.default_cooldown_sec,
            "default_channels": list(self.default_channels or []),
        }

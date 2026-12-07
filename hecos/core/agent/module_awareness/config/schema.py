"""
hecos/core/agent/module_awareness/config/schema.py
Pydantic v2 configuration schema for Ecosystem & Multi-Repository Self-Awareness,
including transparent user-editable routing directives and Awareness-scoped guards.
"""

from __future__ import annotations

from typing import List, Literal
from pydantic import BaseModel, ConfigDict, Field

from ..defaults import (
    DEFAULT_AWARENESS_ROUTING_OVERRIDE,
    DEFAULT_GUARD_FAKE_INSTALL_PROMPT,
    DEFAULT_GUARD_STORE_QUERY_PROMPT,
    DEFAULT_PROMPT_RULES_DIRECTIVE,
)

AcquisitionMode = Literal["suggest_only", "ask_approval", "auto_trusted_signed"]
EnableDisabledMode = Literal["never", "ask_approval", "auto"]


class AwarenessConfig(BaseModel):
    """Persistent configuration for Hecos Ecosystem & Repository Self-Awareness."""

    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    inject_prompt_hint: bool = True
    enable_store_spotlight: bool = True
    acquisition_mode: AcquisitionMode = "ask_approval"
    auto_enable_disabled_packages: EnableDisabledMode = "ask_approval"
    trusted_repositories: List[str] = Field(
        default_factory=lambda: ["Hecos Official", "Hecos Elite"]
    )
    catalog_sync_ttl_minutes: int = Field(default=60, ge=1, le=1440)
    background_update_check_on_boot: bool = True

    # Transparent AI Routing & System Prompt Directives
    routing_override_enabled: bool = True
    routing_override_prompt: str = DEFAULT_AWARENESS_ROUTING_OVERRIDE
    prompt_rules_directive_enabled: bool = True
    prompt_rules_directive: str = DEFAULT_PROMPT_RULES_DIRECTIVE

    # Transparent Anti-Hallucination Guards (strictly scoped to Awareness / Store / Package install)
    anti_hallucination_guards_enabled: bool = True
    guard_fake_install_enabled: bool = True
    guard_fake_install_prompt: str = DEFAULT_GUARD_FAKE_INSTALL_PROMPT
    guard_store_query_enabled: bool = True
    guard_store_query_prompt: str = DEFAULT_GUARD_STORE_QUERY_PROMPT

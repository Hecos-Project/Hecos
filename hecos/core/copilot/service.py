"""
hecos/core/copilot/service.py
Unified, Flask-free Copilot orchestrator shared by WebUI, Pop-out Dock (/copilot), and CLI.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from .config_store import get_all_context_configs, get_context_config, save_context_config
from .presets import (
    build_preset_instructions,
    list_copilot_presets_payload,
    resolve_llm_subconfig,
)

logger = logging.getLogger("hecos.core.copilot.service")


@dataclass
class CopilotContextSpec:
    id: str
    label: str
    icon: str
    description: str = ""
    chat_endpoint: str = "/api/copilot/chat"
    supports_presenter: bool = False
    quick_chips: List[Dict[str, str]] = field(default_factory=list)
    system_prompt: str = ""

    def to_dict(self, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "icon": self.icon,
            "description": self.description,
            "chat_endpoint": self.chat_endpoint,
            "supports_presenter": self.supports_presenter,
            "quick_chips": list(self.quick_chips),
            "config": dict(cfg or get_context_config(self.id)),
        }


class CopilotService:
    """Registry and headless execution engine for all Hecos Copilot contexts."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._contexts: Dict[str, CopilotContextSpec] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        self.register_context(CopilotContextSpec(
            id="general",
            label="General",
            icon="fa-headset",
            description="Quick sidekick chat using its own Global Preset without affecting the main deck.",
            chat_endpoint="/api/copilot/chat",
            supports_presenter=False,
            quick_chips=[
                {"label": "Brainstorm", "icon": "fa-lightbulb", "prompt": "Help me brainstorm 5 sharp ideas for what I'm working on."},
                {"label": "Summarize", "icon": "fa-align-left", "prompt": "Summarize the key points clearly and concisely."},
                {"label": "Review", "icon": "fa-magnifying-glass", "prompt": "Review this critically and point out any weak spots or risks."},
            ],
            system_prompt=(
                "You are Hecos Copilot in General sidekick mode. "
                "Give crisp, practical, well-structured answers in the user's language."
            ),
        ))
        self.register_context(CopilotContextSpec(
            id="flows",
            label="Flows",
            icon="fa-project-diagram",
            description="Build, explain, debug, and optimize Hecos Flows YAML with its own dedicated Global Preset.",
            chat_endpoint="/api/flows/copilot/chat",
            supports_presenter=False,
            quick_chips=[
                {"label": "New Flow", "icon": "fa-wand-magic-sparkles", "prompt": "Create a new flow that watches RAM >= 80% and announces a warning."},
                {"label": "Explain Flow", "icon": "fa-circle-info", "prompt": "Explain what the currently open flow does step by step."},
                {"label": "Find Bugs", "icon": "fa-bug", "prompt": "Inspect the currently open flow YAML for missing CONTROL__start, invalid params, or logic bugs."},
                {"label": "Optimize", "icon": "fa-gauge-high", "prompt": "Suggest clean optimizations for the currently open flow and return the improved YAML."},
            ],
            system_prompt=(
                "You are Hecos Flows Copilot. Help design, explain, debug, and improve Hecos Flows YAML pipelines."
            ),
        ))
        self.register_context(CopilotContextSpec(
            id="netsearch",
            label="NetSearch",
            icon="fa-globe",
            description="Search-aware synthesis and OSINT helper bound to Hecos NetSearch.",
            chat_endpoint="/api/hsearch/copilot/chat",
            supports_presenter=True,
            quick_chips=[
                {"label": "Summarize", "icon": "fa-align-left", "prompt": "Summarize the key findings from these results."},
                {"label": "Find Media", "icon": "fa-film", "prompt": "What are the most relevant videos or media items found?"},
                {"label": "Key Points", "icon": "fa-bullseye", "prompt": "Extract the main takeaways and key facts."},
            ],
            system_prompt="You are Hecos NetSearch Copilot.",
        ))

    def register_context(self, spec: CopilotContextSpec) -> None:
        with self._lock:
            self._contexts[spec.id.lower()] = spec

    def get_context(self, ctx_id: str) -> Optional[CopilotContextSpec]:
        with self._lock:
            return self._contexts.get(str(ctx_id or "general").strip().lower())

    def list_contexts(self) -> List[Dict[str, Any]]:
        all_cfg = get_all_context_configs()
        ctxs_cfg = all_cfg.get("contexts") or {}
        with self._lock:
            return [
                spec.to_dict(ctxs_cfg.get(spec.id) or get_context_config(spec.id))
                for spec in self._contexts.values()
            ]

    def get_presets(self) -> Dict[str, Any]:
        return list_copilot_presets_payload(log=logger)

    def get_config(self) -> Dict[str, Any]:
        return get_all_context_configs()

    def update_config(self, ctx_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
        return save_context_config(ctx_id, patch)

    def run_turn(
        self,
        *,
        context_id: str = "general",
        message: str,
        history: Optional[List[Dict[str, str]]] = None,
        preset_id: Optional[str] = None,
        extra_system_context: str = "",
        default_temp: float = 0.35,
        default_max_tokens: int = 2048,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        """Execute one synchronous Copilot turn (shared by WebUI routes and CLI)."""
        user_msg = str(message or "").strip()
        if not user_msg:
            return {"ok": False, "error": "Empty message"}

        spec = self.get_context(context_id) or self.get_context("general")
        ctx_cfg = get_context_config(spec.id)
        eff_preset_id = str(preset_id or ctx_cfg.get("preset_id") or "default").strip()

        subconfig, soul, display_name = resolve_llm_subconfig(
            eff_preset_id,
            tag=spec.id.upper(),
            default_temp=default_temp,
            default_max_tokens=default_max_tokens,
        )
        if not subconfig.get("model"):
            return {"ok": False, "error": "No LLM model configured for this Copilot preset."}

        if on_status:
            on_status(f"Thinking with {display_name} ({subconfig.get('model')})...")

        sys_parts = [spec.system_prompt]
        p_instr = build_preset_instructions(soul)
        if p_instr:
            sys_parts.append(f"### PRESET INSTRUCTIONS ({display_name}) ###\n{p_instr}")
        if extra_system_context:
            sys_parts.append(extra_system_context)
        system_prompt = "\n\n".join(p for p in sys_parts if p.strip())

        # Fold recent conversation history compactly into the prompt (stateless across backends)
        turn_lines: List[str] = []
        for item in (history or [])[-12:]:
            if not isinstance(item, dict):
                continue
            r = str(item.get("role") or "").lower()
            c = str(item.get("content") or "").strip()
            if r in ("user", "assistant") and c:
                lbl = "USER" if r == "user" else "ASSISTANT"
                turn_lines.append(f"{lbl}: {c}")
        if turn_lines:
            prompt_text = "### CONVERSATION HISTORY ###\n" + "\n\n".join(turn_lines) + "\n\n### USER MESSAGE ###\n" + user_msg
        else:
            prompt_text = user_msg

        from hecos.core.llm.client import generate
        reply = generate(
            system_prompt=system_prompt,
            user_message=prompt_text,
            config_or_subconfig=subconfig,
        )
        reply_text = str(reply or "").strip()
        return {
            "ok": True,
            "context_id": spec.id,
            "preset_id": getattr(getattr(soul, "meta", None), "id", eff_preset_id) if soul else eff_preset_id,
            "persona_name": display_name,
            "model": subconfig.get("model", ""),
            "backend_type": subconfig.get("backend_type", ""),
            "reply": reply_text,
        }


_SINGLETON = CopilotService()


def get_copilot_service() -> CopilotService:
    return _SINGLETON

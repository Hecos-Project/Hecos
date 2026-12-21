"""
hecos/core/vision_core/scene/live_persona_context.py
Lightweight resolver that extracts a compact active Global Preset persona profile
(name, concise tone/style snippet, spoken language) for single-pass Live Vision
commentary so spontaneous reactions sound like the active character rather than
a generic CCTV module.
"""
from __future__ import annotations

import re
from typing import Dict

from hecos.core.logging import logger


def _compact_snippet(raw: str, max_chars: int = 240) -> str:
    txt = re.sub(r"\s+", " ", str(raw or "")).strip()
    if len(txt) <= max_chars:
        return txt
    cut = txt[:max_chars].rsplit(" ", 1)[0].strip()
    return (cut or txt[:max_chars]) + "..."


def resolve_live_persona_context() -> Dict[str, str]:
    """Return {preset_name, persona_name, style_hint, language_name} from active Global Preset."""
    out = {
        "preset_name": "",
        "persona_name": "Hecos",
        "style_hint": "",
        "language_name": "English",
    }
    try:
        from hecos.core.proactive.composer import resolve_persona_identity, resolve_preset_config
        from hecos.core.proactive.config.schema import CompanionConfig
        from hecos.core.proactive.config.store import load_companion_config
        from hecos.core.proactive.generation import resolve_spoken_language
        from hecos.core.proactive.generation.language_resolver import get_language_display_name
        from hecos.core.proactive.policy import PolicyDecision

        try:
            comp_cfg = load_companion_config()
            eff_preset_id = str(getattr(comp_cfg, "dedicated_preset_id", "") or "").strip()
            comp_lang = str(getattr(comp_cfg, "language", "auto") or "auto")
        except Exception:
            comp_cfg = CompanionConfig()
            eff_preset_id = ""
            comp_lang = "auto"

        stub = PolicyDecision(
            allowed=True,
            reason="live_vision",
            event_type="vision.live.commentary",
            severity="info",
            autonomy_profile=str(getattr(comp_cfg, "autonomy_profile", "hecos") or "hecos"),
            effective_preset_id=eff_preset_id,
            effective_address_user_as=str(getattr(comp_cfg, "address_user_as", "Admin") or "Admin"),
            effective_instructions=str(getattr(comp_cfg, "custom_instructions", "") or ""),
        )
        merged_cfg, _pid, preset_name = resolve_preset_config(stub)
        persona_name, _, _ = resolve_persona_identity(merged_cfg)
        lang_code, _ = resolve_spoken_language(comp_lang, merged_cfg)
        out["preset_name"] = str(preset_name or "").strip()
        out["persona_name"] = str(persona_name or "Hecos").strip()
        out["language_name"] = get_language_display_name(lang_code)

        # Pull a short tone/personality hint without bloating the VLM context
        ai_cfg = (merged_cfg or {}).get("ai") or {}
        hint_src = str(
            stub.effective_instructions
            or ai_cfg.get("personality_prompt")
            or ai_cfg.get("system_prompt")
            or ""
        ).strip()
        if not hint_src and persona_name:
            try:
                from hecos.core.persona.persona_loader import load_persona_yaml
                pdata = load_persona_yaml(persona_name) or {}
                hint_src = str(
                    pdata.get("description")
                    or pdata.get("personality")
                    or pdata.get("role")
                    or ""
                ).strip()
            except Exception:
                pass
        if hint_src:
            out["style_hint"] = _compact_snippet(hint_src, max_chars=240)
    except Exception as exc:
        logger.debug(f"[VISION:LIVE] Persona context fallback: {exc}")
    return out

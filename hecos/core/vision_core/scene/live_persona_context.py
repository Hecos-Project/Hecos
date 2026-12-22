"""
hecos/core/vision_core/scene/live_persona_context.py
Lightweight resolver that extracts a compact active Global Preset persona profile
(name, concise tone/style & traits snippet, spoken language) for single-pass Live Vision
commentary so spontaneous reactions sound like the active character rather than
a generic CCTV module.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List

from hecos.core.logging import logger


def _compact_snippet(raw: str, max_chars: int = 440) -> str:
    txt = re.sub(r"\s+", " ", str(raw or "")).strip()
    if len(txt) <= max_chars:
        return txt
    cut = txt[:max_chars].rsplit(" ", 1)[0].strip()
    return (cut or txt[:max_chars]) + "..."


def _load_persona_yaml_dict(persona_name: str) -> Dict[str, Any]:
    """Load `hecos/personas/<persona_name>/persona.yaml` cleanly (fallback-safe)."""
    name = str(persona_name or "").strip()
    if name.lower().endswith(".yaml"):
        name = name[:-5]
    if not name:
        return {}
    try:
        import yaml
        from hecos.core.llm.prompting.paths import PERSONAS_DIR

        path = os.path.join(PERSONAS_DIR, name, "persona.yaml")
        if not os.path.isfile(path):
            return {}
        with open(path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        logger.debug(f"[VISION:LIVE] Could not read persona.yaml for '{name}': {exc}")
        return {}


def _extract_tone_excerpt(system_prompt: str) -> str:
    """Pull concise personality/tone lines from system_prompt, skipping physical body specs."""
    raw = str(system_prompt or "").strip()
    if not raw:
        return ""
    skip_section = False
    kept: List[str] = []
    for line in raw.splitlines():
        s = line.strip()
        if not s:
            continue
        upper = s.upper()
        # Skip physical appearance/anatomy headers so the VLM doesn't recite body specs
        if any(tok in upper for tok in ("FISICITA", "CORPO IN PELLE", "ANATOMY", "PHYSICAL APPEARANCE")):
            skip_section = True
            continue
        if skip_section and (upper.endswith(":") or upper.startswith("REGOLE") or upper.startswith("TONO")):
            skip_section = False
        if skip_section:
            continue
        if any(
            kw in upper
            for kw in ("ANIMA:", "TONO:", "REGOLE DI RISPOSTA", "PERSONALITY", "CHARACTER", "STYLE", "VOICE")
        ):
            kept.append(s)
        elif len(kept) < 2 and len(s) <= 180 and "TUO NOME" not in upper:
            kept.append(s)
        if sum(len(x) for x in kept) >= 260:
            break
    return " ".join(kept).strip()


def _summarize_marked_traits(traits: Any) -> str:
    """Format standout personality traits (>=7 or <=3) into a compact one-liner."""
    if not isinstance(traits, dict):
        return ""
    highlights: List[str] = []
    for k, v in traits.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        iv = int(round(v))
        if iv <= 0:
            continue
        if iv >= 7 or iv <= 3:
            lbl = str(k).replace("_", " ").strip().title()
            highlights.append(f"{lbl} {min(10, iv)}/10")
    return ", ".join(highlights[:6])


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

        # Pull a rich yet compact personality/tone hint (without bloating VLM context)
        parts: List[str] = []
        if stub.effective_instructions:
            parts.append(stub.effective_instructions)

        ai_cfg = (merged_cfg or {}).get("ai") or {}
        cfg_prompt = str(ai_cfg.get("personality_prompt") or ai_cfg.get("system_prompt") or "").strip()
        if cfg_prompt:
            parts.append(_extract_tone_excerpt(cfg_prompt) or cfg_prompt)

        if persona_name:
            pdata = _load_persona_yaml_dict(persona_name)
            if pdata:
                disp = str(pdata.get("name") or "").strip()
                if disp:
                    out["persona_name"] = disp
                desc = str(pdata.get("description") or "").strip()
                if desc and desc not in " ".join(parts):
                    parts.append(desc)
                tone_ex = _extract_tone_excerpt(str(pdata.get("system_prompt") or ""))
                if tone_ex and tone_ex not in " ".join(parts):
                    parts.append(tone_ex)
                trait_line = _summarize_marked_traits(pdata.get("traits"))
                if trait_line:
                    parts.append(f"Traits: {trait_line}")

        if parts:
            out["style_hint"] = _compact_snippet(" | ".join(p for p in parts if p), max_chars=440)
    except Exception as exc:
        logger.debug(f"[VISION:LIVE] Persona context fallback: {exc}")
    return out

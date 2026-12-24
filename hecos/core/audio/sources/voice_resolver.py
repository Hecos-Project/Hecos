"""
hecos/core/audio/sources/voice_resolver.py
Tiny modular resolver mapping a Voice Preset selection ('active' | 'system' | <preset_id>)
to TTSManager-compatible `session_overrides`, reusing Global Presets and Proactive's
`extract_voice_session_overrides()`. Always falls back cleanly to `{}` (audio.yaml default).
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Tuple

from hecos.core.logging import logger


def _get_base_config() -> Dict[str, Any]:
    try:
        from hecos.core.llm.brain import load_config
        return copy.deepcopy(load_config() or {})
    except Exception:
        return {}


def list_voice_preset_choices() -> List[Dict[str, str]]:
    """Return UI dropdown options: Follow Active Global Preset, System Default, plus saved presets."""
    choices: List[Dict[str, str]] = [
        {"id": "active", "label": "Follow Active Global Preset (Default)"},
        {"id": "system", "label": "System Default (audio.yaml / Piper)"},
    ]
    try:
        from hecos.core.global_presets.manager import list_souls
        souls = list_souls() or []
        for s in souls:
            sid = str(getattr(getattr(s, "meta", None), "id", "") or getattr(s, "id", "") or "").strip()
            sname = str(getattr(getattr(s, "meta", None), "name", "") or sid).strip()
            if sid and sid not in ("active", "system"):
                choices.append({"id": sid, "label": sname})
    except Exception:
        try:
            # Fallback if manager returns dicts or uses a different helper
            from hecos.core.global_presets.manager import get_all_souls
            for s in (get_all_souls() or []):
                sid = str(s.get("id") or "").strip() if isinstance(s, dict) else str(getattr(s, "id", "") or "").strip()
                sname = str(s.get("name") or sid).strip() if isinstance(s, dict) else str(getattr(getattr(s, "meta", None), "name", "") or sid).strip()
                if sid and sid not in ("active", "system"):
                    choices.append({"id": sid, "label": sname})
        except Exception:
            pass
    return choices


def _find_active_global_preset_id(base_cfg: Dict[str, Any]) -> str:
    """Resolve the active system Global Preset ID (matching Proactive Composer order)."""
    return str(
        base_cfg.get("ai", {}).get("active_global_preset")
        or base_cfg.get("global_presets", {}).get("active_preset")
        or ""
    ).strip()


def resolve_voice_overrides(voice_preset: str = "active") -> Tuple[Dict[str, Any], str]:
    """
    Resolve `(session_overrides_dict, label)` for `TTSManager.generate_wav()` / `voice.speak()`.
      - `'system'` / `'default'` -> `({}, 'system_default')` (uses audio.yaml / Piper)
      - `'active'` (default)     -> merges active Global Preset voice overrides (e.g. Serena)
      - `<preset_id>`            -> merges that specific Global Preset's voice overrides
    Never raises; falls back cleanly to `{}` on any missing/broken preset.
    """
    req = str(voice_preset or "active").strip()
    if req.lower() in ("system", "default", "piper_default"):
        return {}, "system_default"

    base_cfg = _get_base_config()
    preset_id = _find_active_global_preset_id(base_cfg) if req.lower() in ("", "active") else req
    if not preset_id:
        return {}, "system_default"

    try:
        from hecos.core.global_presets.manager import get_soul
        from hecos.core.global_presets.merger import merge_soul_into_config
        from hecos.core.proactive.voice_dispatcher import extract_voice_session_overrides

        soul = get_soul(preset_id)
        if not soul:
            logger.debug(f"[AUDIO:VOICE_PRESET] Preset '{preset_id}' not found — using system default.")
            return {}, "system_default"

        merged = merge_soul_into_config(base_cfg, soul)
        overrides = extract_voice_session_overrides(merged)
        pname = str(getattr(getattr(soul, "meta", None), "name", "") or preset_id).strip()
        if not overrides:
            return {}, f"{pname} (system_default)"
        return overrides, pname
    except Exception as exc:
        logger.debug(f"[AUDIO:VOICE_PRESET] Failed resolving preset '{preset_id}': {exc} — using system default.")
        return {}, "system_default"

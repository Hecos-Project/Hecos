"""
hecos/core/copilot/presets.py
Canonical Global Preset (SoulProfile) discovery, display metadata, and resolution
shared across all Copilot contexts (Flows, NetSearch, General, CLI).
"""
from __future__ import annotations

import copy
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("hecos.core.copilot.presets")


def format_soul_name(soul_file: str) -> str:
    if not soul_file:
        return "Hecos AI"
    s = str(soul_file).replace(".yaml", "").strip()
    parts = s.split("_")
    cap_parts = [p.capitalize() if p.islower() else p for p in parts]
    return " ".join(cap_parts).strip()


def get_soul_display_name(s: Any) -> str:
    if not s:
        return "Hecos AI"
    persona_obj = getattr(s, "persona", None)
    soul_raw = (getattr(persona_obj, "soul_file", None) or "").strip() if persona_obj else ""
    if soul_raw:
        return format_soul_name(soul_raw)
    meta_obj = getattr(s, "meta", None)
    meta_name = (getattr(meta_obj, "name", None) or getattr(meta_obj, "id", None) or "").strip() if meta_obj else ""
    return meta_name or "Hecos AI"


def resolve_preset_voice_summary(s: Any, sys_tts_engine: str, sys_tts_voice: str) -> Dict[str, Any]:
    voice = getattr(s, "voice", None)
    raw_eng = (getattr(voice, "tts_engine", None) or "").strip() if voice else ""
    eff_eng = raw_eng if raw_eng and raw_eng != "unknown" else (sys_tts_engine or "piper")
    raw_v = ""
    if voice:
        eng_l = eff_eng.lower()
        if eng_l == "kokoro":
            raw_v = getattr(voice, "kokoro_voice", None) or getattr(voice, "kokoro_preset", None) or getattr(voice, "tts_voice", None) or ""
        elif eng_l == "xtts2":
            raw_v = getattr(voice, "xtts_speaker_wav", None) or getattr(voice, "xtts_preset", None) or getattr(voice, "tts_voice", None) or ""
        elif eng_l in ("fish_speech", "fish"):
            raw_v = getattr(voice, "fish_reference_audio", None) or getattr(voice, "fish_preset", None) or getattr(voice, "tts_voice", None) or ""
        else:
            raw_v = getattr(voice, "tts_voice", None) or ""
    eff_voice = (str(raw_v).strip() or sys_tts_voice or "Default")
    return {
        "tts_engine": eff_eng,
        "tts_voice": eff_voice,
        "is_default": not bool(raw_eng and raw_eng != "unknown"),
    }


def list_copilot_presets_payload(log: Optional[logging.Logger] = None) -> Dict[str, Any]:
    """Return available Global Presets (SoulProfiles) with model, inference, voice, and avatar metadata."""
    _log = log or logger
    try:
        from hecos.core.global_presets.manager import list_souls, get_active_soul_id
        from hecos.core.persona.persona_media import PersonaMediaManager

        sys_cfg: Dict[str, Any] = {}
        try:
            from hecos.core.llm.brain import load_config
            sys_cfg = load_config() or {}
        except Exception:
            pass

        try:
            from hecos.core.audio.device_manager import get_audio_config
            acfg = get_audio_config() or {}
            sys_tts_engine = acfg.get("tts_engine") or sys_cfg.get("ai", {}).get("tts_engine") or "piper"
            sys_tts_voice = acfg.get("tts_voice") or sys_cfg.get("ai", {}).get("tts_voice") or ""
        except Exception:
            ai_s = sys_cfg.get("ai", {})
            sys_tts_engine = ai_s.get("tts_engine") or "piper"
            sys_tts_voice = ai_s.get("tts_voice") or ""

        ai_defaults = sys_cfg.get("ai", {}) if isinstance(sys_cfg, dict) else {}
        sys_model = ai_defaults.get("model") or ai_defaults.get("model_name") or "System Default"
        sys_backend = ai_defaults.get("backend_type") or sys_cfg.get("llm", {}).get("backend_type") or "auto"
        active_global_id = get_active_soul_id("global") or ""

        presets: List[Dict[str, Any]] = []
        for s in list_souls():
            if not (s and getattr(s, "meta", None) and s.meta.id):
                continue
            pname = getattr(s.persona, "soul_file", None) or s.meta.id
            av_info = PersonaMediaManager.resolve_avatar(pname)
            soul_raw = getattr(s.persona, "soul_file", None) or ""
            soul_clean = get_soul_display_name(s)
            m_obj = getattr(s, "model", None)
            inf_obj = getattr(s, "inference", None)
            raw_model = (getattr(m_obj, "model_name", None) or "").strip() if m_obj else ""
            raw_backend = (getattr(m_obj, "backend_type", None) or "").strip() if m_obj else ""
            presets.append({
                "id": s.meta.id,
                "name": s.meta.name or s.meta.id,
                "soul_file": soul_raw,
                "soul_name": soul_clean,
                "icon": getattr(s.meta, "icon", "fa-sliders") or "fa-sliders",
                "avatar_url": av_info.get("url", "/assets/Hecos_Logo_SQR_NBG_LogoOnly.png"),
                "avatar_type": av_info.get("type", "image"),
                "description": getattr(s.meta, "description", "") or "",
                "is_active_global": (s.meta.id == active_global_id),
                "model": {
                    "model_name": raw_model or sys_model,
                    "backend_type": raw_backend or sys_backend,
                    "is_default": not bool(raw_model),
                },
                "inference": {
                    "preset_name": (getattr(inf_obj, "preset_name", None) or "") if inf_obj else "",
                    "temperature": getattr(inf_obj, "temperature", None) if inf_obj else None,
                    "top_p": getattr(inf_obj, "top_p", None) if inf_obj else None,
                    "repeat_penalty": getattr(inf_obj, "repeat_penalty", None) if inf_obj else None,
                    "num_ctx": getattr(inf_obj, "num_ctx", None) if inf_obj else None,
                    "max_tokens": getattr(inf_obj, "max_tokens", None) if inf_obj else None,
                },
                "voice": resolve_preset_voice_summary(s, sys_tts_engine, sys_tts_voice),
            })

        presets.sort(key=lambda x: (not x.get("is_active_global", False), str(x.get("name") or "").lower()))

        if not presets:
            presets = [{
                "id": "default", "name": "Default Soul", "soul_file": "Hecos_System_Soul",
                "soul_name": "Hecos AI", "icon": "fa-sliders",
                "avatar_url": "/assets/Hecos_Logo_SQR_NBG_LogoOnly.png",
                "avatar_type": "image", "description": "Standard Assistant",
                "is_active_global": True,
                "model": {"model_name": sys_model, "backend_type": sys_backend, "is_default": True},
                "inference": {"preset_name": "", "temperature": None, "top_p": None, "repeat_penalty": None, "num_ctx": None, "max_tokens": None},
                "voice": {"tts_engine": sys_tts_engine, "tts_voice": sys_tts_voice or "Default", "is_default": True},
            }]
        return {"ok": True, "active_global_id": active_global_id, "presets": presets}
    except Exception as e:
        _log.warning(f"[Copilot.Presets] Failed to list soul presets: {e}")
        return {
            "ok": True,
            "active_global_id": "",
            "presets": [{
                "id": "default", "name": "Hecos Default", "soul_file": "",
                "soul_name": "Hecos AI", "icon": "fa-sliders",
                "avatar_url": "/assets/Hecos_Logo_SQR_NBG_LogoOnly.png",
                "avatar_type": "image", "description": "System default configuration",
                "is_active_global": True,
                "model": {"model_name": "System Default", "backend_type": "auto", "is_default": True},
                "inference": {"preset_name": "", "temperature": None, "top_p": None, "repeat_penalty": None, "num_ctx": None, "max_tokens": None},
                "voice": {"tts_engine": "piper", "tts_voice": "Default", "is_default": True},
            }],
        }


def resolve_soul(preset_id: str = "", log: Optional[logging.Logger] = None) -> Any:
    """Resolve effective SoulProfile (explicit preset_id -> active global preset -> None)."""
    _log = log or logger
    try:
        from hecos.core.global_presets.manager import get_soul, get_active_soul_id
        pid = str(preset_id or "").strip()
        if pid and pid.lower() not in ("default", "active", "inherit", "none"):
            soul = get_soul(pid)
            if soul:
                return soul
        active_id = get_active_soul_id("global")
        if active_id and str(active_id).lower() not in ("default", ""):
            soul = get_soul(active_id)
            if soul:
                return soul
    except Exception as e:
        _log.warning(f"[Copilot.Presets] Could not resolve soul preset '{preset_id}': {e}")
    return None


def build_preset_instructions(soul: Any) -> str:
    """Collect special_instructions + custom_instructions from a preset without overwriting either."""
    if not soul:
        return ""
    parts: List[str] = []
    persona = getattr(soul, "persona", None)
    if persona:
        special = (getattr(persona, "special_instructions", None) or "").strip()
        custom = (getattr(persona, "custom_instructions", None) or "").strip()
        if special:
            parts.append(special)
        if custom:
            parts.append(custom)
    return "\n".join(parts)


def resolve_llm_subconfig(preset_id: str = "", *, base_cfg: Optional[Dict[str, Any]] = None, tag: str = "COPILOT", default_temp: float = 0.2, default_max_tokens: int = 2048) -> Tuple[Dict[str, Any], Any, str]:
    """
    Build a ready-to-call `hecos.core.llm.client.generate` subconfig from a Global Preset.
    Returns `(subconfig, soul, display_name)`.
    """
    if base_cfg is None:
        try:
            from hecos.core.llm.brain import load_config
            base_cfg = copy.deepcopy(load_config() or {})
        except Exception:
            base_cfg = {}
    else:
        base_cfg = copy.deepcopy(base_cfg)

    soul = resolve_soul(preset_id)
    merged = base_cfg
    if soul is not None:
        try:
            from hecos.core.global_presets.merger import merge_soul_into_config
            merged = merge_soul_into_config(base_cfg, soul)
        except Exception as exc:
            logger.warning(f"[Copilot.Presets] Soul merge failed: {exc}")

    # Resolve model name + backend strictly honoring the merged Global Preset
    m_obj = getattr(soul, "model", None) if soul else None
    raw_model = (getattr(m_obj, "model_name", None) or "").strip() if m_obj else ""
    raw_backend = (getattr(m_obj, "backend_type", None) or "").strip().lower() if m_obj else ""

    if not raw_model:
        try:
            from hecos.core.llm import manager
            mgr = manager.manager if hasattr(manager, "manager") else manager.LLMManager()
            raw_model = str(mgr.resolve_model(tag=tag, config_override=merged) or "").strip()
        except Exception:
            raw_model = ""

    if raw_backend in ("ollama", "cloud", "kobold"):
        backend_type = raw_backend
    elif any(raw_model.startswith(p + "/") for p in ("groq", "openai", "anthropic", "gemini", "cohere", "openrouter", "deepseek", "mistral")):
        backend_type = "cloud"
    elif raw_model.startswith("kobold/"):
        backend_type = "kobold"
    else:
        backend_type = "ollama"

    # Normalize Gemini/cloud shorthand if a cloud preset stores bare model name
    if backend_type == "cloud" and raw_model and "/" not in raw_model:
        if raw_model.lower().startswith("gemini"):
            raw_model = f"gemini/{raw_model}"
        elif raw_model.lower().startswith(("gpt-", "o1", "o3", "o4")):
            raw_model = f"openai/{raw_model}"
        elif raw_model.lower().startswith("claude"):
            raw_model = f"anthropic/{raw_model}"

    subconfig = dict((merged.get("backend") or {}).get(backend_type, {}) or {})
    subconfig["backend_type"] = backend_type
    subconfig["model"] = raw_model
    subconfig["temperature"] = default_temp
    subconfig["max_tokens"] = default_max_tokens

    inf = getattr(soul, "inference", None) if soul else None
    if inf is not None:
        if getattr(inf, "temperature", None) is not None:
            try:
                subconfig["temperature"] = max(0.0, min(2.0, float(inf.temperature)))
            except Exception:
                pass
        if getattr(inf, "max_tokens", None) is not None:
            try:
                subconfig["max_tokens"] = max(256, min(8192, int(inf.max_tokens)))
            except Exception:
                pass
        if getattr(inf, "num_ctx", None) is not None and backend_type == "ollama":
            try:
                subconfig["num_ctx"] = int(inf.num_ctx)
            except Exception:
                pass

    return subconfig, soul, get_soul_display_name(soul)

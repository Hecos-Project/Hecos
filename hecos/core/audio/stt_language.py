"""
MODULE: STT Language Resolver - Hecos
DESCRIPTION: Resolves the effective BCP-47 Speech-to-Text recognition locale
             from explicit request overrides, global audio.stt_language config,
             active TTS voice locale, or system UI language.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, Optional, Tuple

from hecos.core.proactive.generation.language_resolver import _infer_lang_from_translator

# Short ISO-639-1 codes -> default BCP-47 locale for Google Speech Recognition
STT_SHORT_TO_BCP47: Dict[str, str] = {
    "it": "it-IT",
    "en": "en-US",
    "es": "es-ES",
    "fr": "fr-FR",
    "de": "de-DE",
    "pt": "pt-PT",
    "nl": "nl-NL",
    "pl": "pl-PL",
    "ru": "ru-RU",
    "ja": "ja-JP",
    "zh": "zh-CN",
    "hi": "hi-IN",
}

# Kokoro G2P single-letter lang_code -> BCP-47
_KOKORO_LANG_CODE_TO_BCP47: Dict[str, str] = {
    "a": "en-US",
    "b": "en-GB",
    "i": "it-IT",
    "e": "es-ES",
    "f": "fr-FR",
    "j": "ja-JP",
    "z": "zh-CN",
    "p": "pt-PT",
    "h": "hi-IN",
}

# Kokoro voice prefix -> BCP-47 (preserves en-GB vs en-US distinction)
_KOKORO_VOICE_PREFIX_TO_BCP47: Dict[str, str] = {
    "af_": "en-US",
    "am_": "en-US",
    "bf_": "en-GB",
    "bm_": "en-GB",
    "if_": "it-IT",
    "im_": "it-IT",
    "ef_": "es-ES",
    "em_": "es-ES",
    "ff_": "fr-FR",
    "fm_": "fr-FR",
    "pf_": "pt-PT",
    "pm_": "pt-PT",
    "jf_": "ja-JP",
    "jm_": "ja-JP",
    "zf_": "zh-CN",
    "zm_": "zh-CN",
    "hf_": "hi-IN",
    "hm_": "hi-IN",
}

_BCP47_PAIR_RE = re.compile(r"^([a-z]{2,3})[-_]([a-z]{2})$", re.IGNORECASE)
_VOICE_LOCALE_RE = re.compile(r"([a-z]{2})[-_]([a-z]{2})", re.IGNORECASE)


def to_stt_locale(raw_lang: Optional[str], fallback: str = "en-US") -> str:
    """Normalize a language tag (e.g. 'it', 'en_gb', 'es-ES') to BCP-47 for STT."""
    raw = str(raw_lang or "").strip()
    if not raw or raw.lower() in {"auto", "tts"}:
        return fallback

    m = _BCP47_PAIR_RE.match(raw)
    if m:
        return f"{m.group(1).lower()}-{m.group(2).upper()}"

    short = raw.lower()
    if short in STT_SHORT_TO_BCP47:
        return STT_SHORT_TO_BCP47[short]

    if len(short) >= 2 and short[:2] in STT_SHORT_TO_BCP47:
        return STT_SHORT_TO_BCP47[short[:2]]

    return raw


def _match_voice_candidate(candidate: str) -> str:
    """Extract a BCP-47 locale from a Piper ONNX filename or Kokoro voice ID."""
    c = str(candidate or "").strip().lower()
    if not c:
        return ""
    for pfx, bcp in _KOKORO_VOICE_PREFIX_TO_BCP47.items():
        if c.startswith(pfx):
            return bcp
    m = _VOICE_LOCALE_RE.search(os.path.basename(c))
    if m:
        return f"{m.group(1).lower()}-{m.group(2).upper()}"
    return ""


def _infer_locale_from_audio_cfg(audio_cfg: Dict[str, Any]) -> str:
    """Infer STT BCP-47 locale from the currently active TTS engine in audio.yaml."""
    if not isinstance(audio_cfg, dict):
        return ""

    active = str(audio_cfg.get("active_engine") or "piper").strip().lower()

    def _from_kokoro() -> str:
        kok = audio_cfg.get("kokoro") or {}
        if isinstance(kok, dict):
            lc = str(kok.get("lang_code") or "").strip().lower()
            if lc and lc != "auto" and lc in _KOKORO_LANG_CODE_TO_BCP47:
                return _KOKORO_LANG_CODE_TO_BCP47[lc]
            return _match_voice_candidate(str(kok.get("voice") or ""))
        return ""

    def _from_xtts() -> str:
        xtts = audio_cfg.get("xtts") or {}
        if isinstance(xtts, dict):
            xl = str(xtts.get("language") or "").strip()
            if xl and xl.lower() != "auto":
                return to_stt_locale(xl)
        return ""

    def _from_piper() -> str:
        return _match_voice_candidate(str(audio_cfg.get("onnx_model") or ""))

    engine_checks = {
        "kokoro": (_from_kokoro, _from_piper, _from_xtts),
        "xtts": (_from_xtts, _from_kokoro, _from_piper),
        "piper": (_from_piper, _from_kokoro, _from_xtts),
    }.get(active, (_from_piper, _from_kokoro, _from_xtts))

    for checker in engine_checks:
        found = checker()
        if found:
            return found

    direct = str(audio_cfg.get("language") or "").strip()
    if direct and direct.lower() != "auto":
        return to_stt_locale(direct)

    return ""


def _infer_locale_from_persona_cfg(system_cfg: Dict[str, Any]) -> str:
    """Infer STT BCP-47 locale from AI/Persona voice overrides without reading disk."""
    ai = (system_cfg or {}).get("ai") or {}
    if not isinstance(ai, dict):
        return ""
    v_ov = ai.get("voice_overrides") or {}
    for raw in (
        ai.get("tts_voice"),
        v_ov.get("kokoro_voice") if isinstance(v_ov, dict) else "",
        v_ov.get("piper_voice") if isinstance(v_ov, dict) else "",
    ):
        found = _match_voice_candidate(str(raw or ""))
        if found:
            return found
    return ""


def _load_audio_cfg_safe() -> Dict[str, Any]:
    try:
        from hecos.core.audio.device_manager import get_audio_config
        return get_audio_config() or {}
    except Exception:
        return {}


def _load_system_cfg_safe() -> Dict[str, Any]:
    try:
        from hecos.config.yaml_utils import load_yaml
        from hecos.config.schemas.system_schema import SystemConfig
        sys_path = os.path.join(
            os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..")),
            "config",
            "data",
            "system.yaml",
        )
        if os.path.exists(sys_path):
            return load_yaml(sys_path, SystemConfig).model_dump()
    except Exception:
        pass
    return {}


def _resolve_from_system(sc: Dict[str, Any], fallback: str) -> Optional[Tuple[str, str]]:
    """Resolve STT locale from system.yaml language or live i18n translator."""
    sys_raw = str(
        (sc or {}).get("language")
        or ((sc or {}).get("system") or {}).get("language")
        or ""
    ).strip()
    if sys_raw and sys_raw.lower() not in {"auto", "tts"}:
        return to_stt_locale(sys_raw, fallback=fallback), "system_config"

    tr_lang = _infer_lang_from_translator()
    if tr_lang and tr_lang != "auto":
        return to_stt_locale(tr_lang, fallback=fallback), "i18n_translator"
    return None


def _resolve_from_tts(ac: Dict[str, Any], sc: Dict[str, Any], fallback: str) -> Optional[Tuple[str, str]]:
    """Resolve STT locale from active TTS engine or persona voice overrides."""
    audio_voice_loc = _infer_locale_from_audio_cfg(ac or {})
    if audio_voice_loc:
        return audio_voice_loc, "audio_tts_voice"

    persona_voice_loc = _infer_locale_from_persona_cfg(sc or {})
    if persona_voice_loc:
        return to_stt_locale(persona_voice_loc, fallback=fallback), "persona_voice_override"
    return None


def resolve_stt_language(
    requested_lang: Optional[str] = None,
    audio_cfg: Optional[Dict[str, Any]] = None,
    system_cfg: Optional[Dict[str, Any]] = None,
    fallback: str = "en-US",
) -> Tuple[str, str]:
    """
    Resolve effective BCP-47 STT language and source hint.

    Modes & priority:
      1. Explicit per-request language (not empty / 'auto' / 'tts') -> request_override
      2. Explicit global `audio.stt_language` (not empty / 'auto' / 'tts') -> audio_config
      3. 'tts' mode (via request or global `audio.stt_language == 'tts'`):
         active TTS voice locale -> persona voice override -> system language -> fallback
      4. 'auto' mode (default):
         system language (`system.yaml` / active translator) -> active TTS voice -> fallback
    """
    req = str(requested_lang or "").strip()
    req_low = req.lower()
    if req and req_low not in {"auto", "tts"}:
        return to_stt_locale(req, fallback=fallback), "request_override"

    ac = audio_cfg if audio_cfg is not None else _load_audio_cfg_safe()
    global_stt = str((ac or {}).get("stt_language") or "").strip()
    global_low = global_stt.lower()

    if req_low != "tts" and global_stt and global_low not in {"auto", "tts"}:
        return to_stt_locale(global_stt, fallback=fallback), "audio_config"

    sc = system_cfg if system_cfg is not None else _load_system_cfg_safe()
    follow_tts = (req_low == "tts") or (not req_low or req_low == "auto") and (global_low == "tts")

    if follow_tts:
        res = _resolve_from_tts(ac or {}, sc or {}, fallback) or _resolve_from_system(sc or {}, fallback)
        if res:
            return res
        return fallback, "default_fallback"

    res = _resolve_from_system(sc or {}, fallback) or _resolve_from_tts(ac or {}, sc or {}, fallback)
    if res:
        return res
    return fallback, "default_fallback"

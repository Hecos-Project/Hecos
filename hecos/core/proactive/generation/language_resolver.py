"""
hecos/core/proactive/generation/language_resolver.py
Resolves the user's real spoken language for Proactive Companion announcements.
Avoids forcing UI language ('en') when the user speaks another language (e.g. Italian
TTS voice `it_IT-paola-medium.onnx` or Kokoro Italian voice `if_sara`/`im_nicola`).
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict

LANGUAGE_NAMES: Dict[str, str] = {
    "it": "Italian",
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "pt": "Portuguese",
}

# Match locale prefixes in Piper ONNX filenames (e.g. it_IT-paola-medium.onnx, es_ES-...)
_VOICE_LOCALE_RE = re.compile(r"(?:^|[\\/_\-])(it|en|es|fr|de|pt)[_\-][a-z]{2}(?:[_\-\.]|$)", re.IGNORECASE)
# Kokoro standard voice prefixes: if_/im_ = Italian, ef_/em_ = Spanish, ff_ = French, af_/am_/bf_/bm_ = English, pf_/pm_ = Portuguese
_KOKORO_PREFIX_MAP: Dict[str, str] = {
    "if_": "it",
    "im_": "it",
    "ef_": "es",
    "em_": "es",
    "ff_": "fr",
    "fm_": "fr",
    "pf_": "pt",
    "pm_": "pt",
    "af_": "en",
    "am_": "en",
    "bf_": "en",
    "bm_": "en",
}


def normalize_lang_code(raw: str) -> str:
    """Normalize a language tag (e.g. 'it-IT', 'Italian', 'it') to ISO-639-1 code."""
    s = str(raw or "").strip().lower()
    if not s or s == "auto":
        return "auto"
    name_to_code = {v.lower(): k for k, v in LANGUAGE_NAMES.items()}
    if s in name_to_code:
        return name_to_code[s]
    code = re.split(r"[\-_]", s)[0]
    if code in LANGUAGE_NAMES:
        return code
    return code[:2] if len(code) >= 2 else "en"


def get_language_display_name(lang_code: str) -> str:
    """Return full English language name for clear LLM instructions."""
    code = normalize_lang_code(lang_code)
    return LANGUAGE_NAMES.get(code, "English")


def _infer_lang_from_voice_config(merged_cfg: Dict[str, Any]) -> str:
    """Infer spoken language from active/preset TTS voice configuration."""
    ai = (merged_cfg or {}).get("ai", {}) or {}
    v_ov = ai.get("voice_overrides") or {}
    candidates = [
        str(ai.get("tts_voice") or ""),
        str(v_ov.get("kokoro_voice") or ""),
        str(v_ov.get("piper_voice") or ""),
    ]

    try:
        from hecos.core.audio.device_manager import get_audio_config
        ac = get_audio_config() or {}
        candidates.append(os.path.basename(str(ac.get("onnx_model") or "")))
        candidates.append(str(ac.get("kokoro_voice") or ""))
    except Exception:
        pass

    for cand in candidates:
        c = cand.strip().lower()
        if not c:
            continue
        for pfx, lang in _KOKORO_PREFIX_MAP.items():
            if c.startswith(pfx):
                return lang
        m = _VOICE_LOCALE_RE.search(c)
        if m:
            return m.group(1).lower()
    return ""


def _infer_lang_from_translator() -> str:
    try:
        from hecos.core.i18n import translator
        cur = getattr(translator, "current_lang", None) or getattr(translator, "lang", None)
        if cur:
            norm = normalize_lang_code(str(cur))
            if norm != "auto":
                return norm
    except Exception:
        pass
    return ""


def resolve_spoken_language(
    configured_lang: str,
    merged_cfg: Dict[str, Any],
) -> tuple[str, str]:
    """
    Resolve the effective spoken language code and its detection source.
    Priority:
      1. Explicit `companion.language` (if != 'auto')
      2. Active / Preset TTS voice locale (e.g. Piper `it_IT-...onnx` or Kokoro `if_sara`)
      3. Active Hecos translator / system.yaml language
      4. Safe fallback ('en')
    Returns (lang_code, source_hint).
    """
    explicit = normalize_lang_code(configured_lang)
    if explicit != "auto":
        return explicit, "explicit_config"

    voice_lang = _infer_lang_from_voice_config(merged_cfg)
    if voice_lang:
        return voice_lang, "tts_voice_locale"

    sys_raw = str(
        (merged_cfg or {}).get("language")
        or (merged_cfg or {}).get("system", {}).get("language")
        or ""
    ).strip()
    if sys_raw:
        norm_sys = normalize_lang_code(sys_raw)
        if norm_sys != "auto":
            return norm_sys, "system_config"

    tr_lang = _infer_lang_from_translator()
    if tr_lang:
        return tr_lang, "i18n_translator"

    return "en", "default_fallback"

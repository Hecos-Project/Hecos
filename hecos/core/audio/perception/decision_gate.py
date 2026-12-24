"""
hecos/core/audio/perception/decision_gate.py
4-mode semantic routing gate for Shared Audio Perception Core:
  - `ai_discretion` (default) : Fast compact LLM judge chooses `ignore | context_only | proactive_react | chat_reply`
  - `smart_filter`            : Zero-GPU deterministic rules (min words, alert keywords, sigh cues)
  - `wake_word`               : Replies in Chat only on configured wake words; keeps context buffer active
  - `passive_only`            : Never interrupts Chat; silently feeds Vision & Episode Watch Mode context
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Callable, Dict, Optional

_LANGS_CACHE: Optional[tuple[float, list[str]]] = None
_LANGS_CACHE_TTL_SEC = 5.0

VALID_DECISIONS = ("ignore", "context_only", "proactive_react", "chat_reply")


DEFAULT_ALERT_KEYWORDS_BY_LANG: Dict[str, tuple[str, ...]] = {
    "en": ("help", "stop", "emergency", "call", "pain", "hurt", "leave"),
    "it": ("aiuto", "basta", "fermo", "stop", "chiama", "soccorso", "dolore"),
    "es": ("ayuda", "basta", "para", "detente", "socorro", "llama", "dolor"),
    "fr": ("aide", "arrête", "stop", "secours", "appelle", "douleur"),
    "de": ("hilfe", "stopp", "aufhören", "notfall", "ruf", "schmerz"),
}


def resolve_active_audio_langs() -> list[str]:
    """
    Collect active 2-letter language codes from:
      1. English base ('en')
      2. Configured STT / Audio language (`resolve_stt_language` tuple)
      3. Active TTS voice locale (e.g. Piper/Kokoro Italian voice even when UI is English!)
      4. Active Persona / UI language
    Cached briefly (5s) so repeated status polls don't re-read configs/persona 4x per request.
    """
    global _LANGS_CACHE
    now_m = time.monotonic()
    if _LANGS_CACHE is not None and (now_m - _LANGS_CACHE[0]) < _LANGS_CACHE_TTL_SEC:
        return list(_LANGS_CACHE[1])

    langs: list[str] = ["en"]

    def _add(raw: Any) -> None:
        s = str(raw or "").strip().lower()
        if not s:
            return
        code = s.split("-", 1)[0].split("_", 1)[0]
        if code in DEFAULT_ALERT_KEYWORDS_BY_LANG and code not in langs:
            langs.append(code)

    try:
        from hecos.core.audio.stt_language import resolve_stt_language, _infer_locale_from_audio_cfg, _load_audio_cfg_safe
        ac = _load_audio_cfg_safe() or {}
        stt_res = resolve_stt_language(audio_cfg=ac)
        if isinstance(stt_res, tuple) and stt_res:
            _add(stt_res[0])
        else:
            _add(stt_res)
        _add(_infer_locale_from_audio_cfg(ac))
    except Exception:
        pass

    try:
        from hecos.core.vision_core.scene.live_persona_context import resolve_live_persona_context
        pname = str((resolve_live_persona_context() or {}).get("language_name") or "").lower()
        if "ital" in pname:
            _add("it")
        elif "span" in pname or "espa" in pname:
            _add("es")
        elif "fren" in pname or "fran" in pname:
            _add("fr")
        elif "germ" in pname or "deut" in pname:
            _add("de")
    except Exception:
        pass

    try:
        from hecos.core.llm.brain import load_config
        _add((load_config() or {}).get("language"))
    except Exception:
        pass

    _LANGS_CACHE = (now_m, list(langs))
    return langs


def resolve_system_lang_code() -> str:
    """Return compact label of all active audio/UI languages (e.g. 'en+it')."""
    return "+".join(resolve_active_audio_langs())


def resolve_effective_alert_keywords(cfg: Dict[str, Any]) -> list[str]:
    """
    Use user-configured alert keywords when provided; otherwise auto-resolve
    presets for ALL active languages (EN + STT + TTS voice + UI language).
    Returns [] when `disable_alerts` is True (e.g. per-device satellite permission).
    """
    if cfg.get("disable_alerts") is True:
        return []
    custom = _split_csv(cfg.get("alert_keywords", ""))
    if custom:
        return custom
    combined: list[str] = []
    for lang in resolve_active_audio_langs():
        for kw in DEFAULT_ALERT_KEYWORDS_BY_LANG.get(lang, ()):
            if kw not in combined:
                combined.append(kw)
    return combined


def resolve_effective_wake_words(cfg: Dict[str, Any]) -> list[str]:
    """
    Resolve wake words from config (defaults to 'hecos', 'haicos' + active persona name dynamically).
    Returns [] when `wake_words_enabled` is explicitly False.
    """
    if cfg.get("wake_words_enabled") is False:
        return []
    out = _split_csv(cfg.get("wake_words", ""))
    if not out:
        out = ["hecos", "haicos"]
    else:
        for base in ("hecos", "haicos"):
            if base not in out and any(x in ("hecos", "haicos") for x in out):
                out.append(base)
    try:
        from hecos.core.vision_core.scene.live_persona_context import resolve_live_persona_context
        pname = str((resolve_live_persona_context() or {}).get("persona_name") or "").strip().lower()
        if pname:
            first_tok = pname.split()[0]
            for cand in (pname, first_tok):
                if cand and len(cand) >= 3 and cand not in out:
                    out.append(cand)
    except Exception:
        pass
    return out


def _split_csv(raw: Any) -> list[str]:
    return [p.strip().lower() for p in str(raw or "").split(",") if p.strip()]


def _has_any_keyword(text_low: str, keywords: list[str]) -> str:
    for kw in keywords:
        if kw and re.search(rf"\b{re.escape(kw)}\b", text_low):
            return kw
    return ""


def decide_deterministic(
    *,
    acoustic_kind: str,
    transcript: str,
    cfg: Dict[str, Any],
) -> Dict[str, str]:
    """Fast zero-GPU decision rules used by `smart_filter`, `wake_word`, `passive_only`, and fallback."""
    mode = str(cfg.get("mode") or "ai_discretion").strip().lower()
    text = str(transcript or "").strip()
    low = text.lower()
    words = re.findall(r"[a-z0-9à-öø-ÿ]+", low)
    alert_kws = resolve_effective_alert_keywords(cfg)
    wake_kws = resolve_effective_wake_words(cfg)
    min_words = max(1, int(cfg.get("min_words_smart", 3) or 3))

    # 1. Urgent distress / conflict keywords always escalate (even in wake_word or smart_filter!)
    hit_alert = _has_any_keyword(low, alert_kws)
    if hit_alert:
        return {
            "decision": "proactive_react",
            "reason": f"alert_keyword:{hit_alert}",
            "severity": "critical",
        }

    # 2. Passive-only black box mode: store context, never talk back
    if mode == "passive_only":
        if acoustic_kind in ("speech", "soft_sigh", "ambient_steady"):
            return {"decision": "context_only", "reason": f"passive:{acoustic_kind}", "severity": "info"}
        return {"decision": "ignore", "reason": f"passive_noise:{acoustic_kind}", "severity": "info"}

    # 3. Strict wake-word gate when `wake_words_enabled` is ON (applies to ALL modes except passive_only):
    # Only wake words (chat_reply) and urgent alert keywords (handled above) may trigger a response.
    if wake_kws and (cfg.get("wake_words_enabled") is True or mode == "wake_word"):
        if acoustic_kind in ("silence", "loud_impulse"):
            return {"decision": "ignore", "reason": f"filtered:{acoustic_kind}", "severity": "info"}
        if acoustic_kind == "ambient_steady":
            return {"decision": "context_only", "reason": "ambient_background", "severity": "info"}
        hit_wake = _has_any_keyword(low, wake_kws)
        if hit_wake:
            return {"decision": "chat_reply", "reason": f"wake_word:{hit_wake}", "severity": "info"}
        if acoustic_kind == "speech" and len(words) >= 2:
            return {"decision": "context_only", "reason": "no_wake_word_context_saved", "severity": "info"}
        if acoustic_kind == "soft_sigh":
            return {"decision": "context_only", "reason": "no_wake_word_sigh_saved", "severity": "info"}
        return {"decision": "ignore", "reason": "short_fragment_no_wake", "severity": "info"}

    # 4. Non-speech acoustic cues (when wake-word gate is OFF)
    if acoustic_kind == "soft_sigh":
        return {"decision": "proactive_react", "reason": "soft_sigh_detected", "severity": "info"}
    if acoustic_kind == "ambient_steady":
        return {"decision": "context_only", "reason": "ambient_background", "severity": "info"}
    if acoustic_kind in ("silence", "loud_impulse"):
        return {"decision": "ignore", "reason": f"filtered:{acoustic_kind}", "severity": "info"}

    # 5. Smart Filter (or fallback from AI Discretion when wake-word gate is OFF)
    hit_wake = _has_any_keyword(low, wake_kws) if wake_kws else ""
    if hit_wake:
        return {"decision": "chat_reply", "reason": f"wake_word:{hit_wake}", "severity": "info"}
    if len(words) >= min_words or text.endswith("?"):
        return {"decision": "chat_reply", "reason": f"coherent_phrase:{len(words)}w", "severity": "info"}
    if len(words) >= 1:
        return {"decision": "context_only", "reason": f"short_fragment:{len(words)}w", "severity": "info"}
    return {"decision": "ignore", "reason": "empty_speech", "severity": "info"}


def _fast_ollama_judge(prompt: str, b_cfg: Dict[str, Any]) -> str:
    """
    Ultra-fast Ollama `/api/chat` call with `think: false` so reasoning models
    (e.g. Gemma 4 / Qwen 3) skip multi-second thinking traces.
    - Uses `127.0.0.1` instead of `localhost` to avoid Windows IPv6 delays.
    - Preserves `num_ctx` / `keep_alive` / `num_gpu` from `b_cfg` so Ollama does NOT
      unload & reload the active model's KV cache when Chat/Vision are already loaded.
    - Uses a short connect timeout (2.5s) and tolerant read timeout (18s).
    """
    import requests

    raw_url = str(b_cfg.get("url") or b_cfg.get("base_url") or "http://127.0.0.1:11434").rstrip("/")
    base_url = raw_url.replace("localhost", "127.0.0.1")
    model = str(b_cfg.get("model") or "").strip()
    if not model:
        raise RuntimeError("No Ollama model configured.")
    if model.startswith("ollama/"):
        model = model[7:]

    options: Dict[str, Any] = {
        "num_predict": 90,
        "temperature": 0.1,
    }
    if b_cfg.get("num_ctx") is not None:
        options["num_ctx"] = int(b_cfg["num_ctx"])
    if b_cfg.get("num_gpu") is not None:
        options["num_gpu"] = int(b_cfg["num_gpu"])
    if b_cfg.get("keep_alive") is not None:
        options["keep_alive"] = b_cfg["keep_alive"]

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are a concise JSON-only audio attention gate. Return ONLY one compact JSON object."},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
        "think": False,
        "format": "json",
        "options": options,
    }
    resp = requests.post(f"{base_url}/api/chat", json=payload, timeout=(2.5, 18.0))
    resp.raise_for_status()
    data = resp.json() or {}
    msg = data.get("message") or {}
    return str(msg.get("content") or "")


def _classify_judge_error(exc: Exception) -> str:
    """Classify an LLM judge exception into 'busy' (online but slow/busy), 'offline', or 'error'."""
    name = type(exc).__name__
    msg = str(exc or "").lower()
    if name in ("ReadTimeout", "TimeoutError") or "read timed out" in msg:
        return "busy"
    if name in ("ConnectTimeout", "ConnectionError", "NewConnectionError") or any(
        tok in msg for tok in ("connection refused", "failed to establish", "actively refused", "max retries exceeded", "connect timed out")
    ):
        return "offline"
    if "offline" in msg or "unreachable" in msg:
        return "offline"
    return "error"


def _default_llm_judge(prompt: str) -> str:
    """Invoke active LLM with a tiny budget; raises on offline/unreachable backend so caller notifies the user."""
    import copy
    from hecos.core.llm.brain import load_config
    from hecos.core.llm.client import generate

    cfg = load_config() or {}
    b_type = str((cfg.get("backend") or {}).get("type") or "ollama").strip().lower()
    b_cfg = copy.deepcopy((cfg.get("backend") or {}).get(b_type) or {})
    b_cfg["backend_type"] = b_type

    if b_type == "ollama":
        return _fast_ollama_judge(prompt, b_cfg)

    llm_cfg = copy.deepcopy(cfg.get("llm") or {})
    llm_cfg["max_tokens"] = 90
    llm_cfg["temperature"] = 0.1
    llm_cfg["stream"] = False
    llm_cfg["debug_llm"] = False
    out = generate(
        system_prompt="You are a concise JSON-only audio attention gate. Return ONLY one JSON object.",
        user_message=prompt,
        config_or_subconfig=b_cfg,
        llm_config=llm_cfg,
        stream=False,
    )
    txt = str(out or "").strip()
    if txt.startswith("[SYSTEM] Error") or "Connection refused" in txt or "Failed to establish" in txt:
        raise ConnectionError(txt[:180])
    return txt


def decide_with_ai_discretion(
    *,
    acoustic_kind: str,
    transcript: str,
    recent_context: str,
    cfg: Dict[str, Any],
    llm_judge_fn: Optional[Callable[[str], str]] = None,
) -> Dict[str, str]:
    """
    Ask the LLM judge whether to `ignore`, store `context_only`, emit `proactive_react`,
    or send a full `chat_reply`. Gracefully falls back to `decide_deterministic` if busy/unavailable.
    """
    low = str(transcript or "").lower()
    alert_kws = resolve_effective_alert_keywords(cfg)
    hit_alert = _has_any_keyword(low, alert_kws)
    if hit_alert:
        return {"decision": "proactive_react", "reason": f"alert_keyword:{hit_alert}", "severity": "critical"}

    # Skip LLM completely for obvious silence/impulses/steady noise
    if acoustic_kind in ("silence", "loud_impulse", "background_noise"):
        return {"decision": "ignore", "reason": f"dsp_filtered:{acoustic_kind}", "severity": "info"}
    if acoustic_kind == "ambient_steady":
        return {"decision": "context_only", "reason": "dsp_steady_ambient", "severity": "info"}

    # Strict Wake Word gate: when `wake_words_enabled` is ON, ONLY wake words (chat_reply)
    # and urgent alert keywords (handled above) trigger a response — zero LLM calls otherwise.
    wake_kws = resolve_effective_wake_words(cfg)
    if wake_kws and cfg.get("wake_words_enabled") is True:
        hit_wake = _has_any_keyword(low, wake_kws)
        if hit_wake:
            return {
                "decision": "chat_reply",
                "reason": f"wake_word:{hit_wake}",
                "severity": "info",
                "backend_error": "",
                "backend_state": "ok",
            }
        words = re.findall(r"[a-z0-9à-öø-ÿ]+", low)
        if len(words) >= 2 or acoustic_kind == "soft_sigh":
            return {
                "decision": "context_only",
                "reason": "no_wake_word_context_saved",
                "severity": "info",
                "backend_error": "",
                "backend_state": "ok",
            }
        return {
            "decision": "ignore",
            "reason": "short_fragment_no_wake",
            "severity": "info",
            "backend_error": "",
            "backend_state": "ok",
        }

    prompt = (
        "You are an autonomous audio attention gate for a home AI companion (continuous mic, no push-to-talk).\n"
        f"Heard acoustic class: {acoustic_kind}\n"
        f"Transcript (may be empty for sighs/non-verbal): {transcript!r}\n"
        f"Recent ambient context:\n{recent_context or '(none)'}\n\n"
        "Choose ONE decision:\n"
        "- \"ignore\": meaningless noise, cough, mumbling, broken half-word fragment, or TV chatter.\n"
        "- \"context_only\": normal thinking out loud, talking to oneself, incomplete sentence, monologue, music, or background talk. Remember silently, do NOT interrupt.\n"
        "- \"proactive_react\": ONLY clear non-command emotional/safety cues (sigh of pain/stress, crying, insult, shouting, argument, distress, call for help). Do NOT use for ordinary conversation or testing.\n"
        "- \"chat_reply\": coherent direct question, greeting, request, or command spoken to the assistant (e.g. \"mi senti?\", \"che ore sono?\", \"apri la webcam\").\n\n"
        "Return ONLY JSON: {\"decision\": \"...\", \"reason\": \"short reason\", \"severity\": \"info|important|critical\"}"
    )

    judge_error = ""
    backend_state = "ok"
    try:
        fn = llm_judge_fn or _default_llm_judge
        raw = str(fn(prompt) or "").strip()
        m = re.search(r"\{[\s\S]*\}", raw)
        if m:
            parsed = json.loads(m.group(0))
            dec = str(parsed.get("decision") or "").strip().lower()
            if dec in VALID_DECISIONS:
                sev = str(parsed.get("severity") or "info").strip().lower()
                if sev not in ("info", "important", "critical"):
                    sev = "info"
                return {
                    "decision": dec,
                    "reason": f"ai:{str(parsed.get('reason') or dec)[:90]}",
                    "severity": sev,
                    "backend_error": "",
                    "backend_state": "ok",
                }
        judge_error = "invalid_json_response"
        backend_state = "busy"
    except Exception as exc:
        judge_error = str(exc or "backend_unavailable")[:180]
        backend_state = _classify_judge_error(exc)

    # Safe fallback if LLM judge is offline/unreachable, busy/timed out, or returned malformed output
    fb = decide_deterministic(acoustic_kind=acoustic_kind, transcript=transcript, cfg={**cfg, "mode": "smart_filter"})
    fb["reason"] = f"fallback_{fb['reason']}"
    fb["backend_error"] = judge_error
    fb["backend_state"] = backend_state
    return fb

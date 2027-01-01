"""
hecos/core/chat_title.py
Centralized Chat Session Title & Auto-Rename service.
Supports:
  - auto_title_mode: "off" | "smart_local" (default, zero LLM) | "ai" (background LLM)
  - trigger_after: "first_message" | "first_exchange" | "second_exchange"
  - Transparent, user-editable natural-language / voice rename trigger phrases
  - Official Core Event Bus emission (`sys.chat.renamed`) + Presenter feed + live SSE
"""

from __future__ import annotations

import copy
import json
import os
import re
import threading
from typing import Any, Dict, List, Optional

from hecos.core.constants import CONFIG_DATA_DIR
from hecos.core.logging import logger

DEFAULT_TITLE_CONFIG_PATH = os.path.join(CONFIG_DATA_DIR, "chat_title.json")

VALID_AUTO_TITLE_MODES = ("off", "smart_local", "ai")
VALID_TRIGGERS = ("first_message", "first_exchange", "second_exchange")

DEFAULT_TRIGGER_PHRASES: List[str] = [
    "cambia nome chat",
    "rinomina chat",
    "rinomina questa chat",
    "cambia titolo chat",
    "rename chat",
    "rename this chat",
    "change chat title",
]

DEFAULT_CHAT_TITLE_CONFIG: Dict[str, Any] = {
    "auto_title_mode": "smart_local",
    "trigger_after": "first_exchange",
    "max_length": 48,
    "ai_preset_id": "",
    "nl_rename_enabled": True,
    "trigger_phrases": list(DEFAULT_TRIGGER_PHRASES),
    "emit_presenter_event": True,
}

# Matches Hecos default timestamped titles ("Chat 01/01/2027 10:15")
DEFAULT_TITLE_RE = re.compile(r"^Chat \d{2}/\d{2}/\d{4} \d{2}:\d{2}$", re.IGNORECASE)

# Leading greetings / filler words stripped in zero-LLM smart_local mode
_FILLER_PREFIX_RE = re.compile(
    r"^(?:(?:ciao|salve|ehi|hey|hi|hello|buongiorno|buonasera|ok|allora|senti|ascolta|dimmi|scusa|please|per\s+favore)[,!.\s]+)+",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_MD_SYNTAX_RE = re.compile(r"[`*_~#>]+")
_MULTISPACE_RE = re.compile(r"\s+")
_CONNECTOR_AFTER_PHRASE_RE = re.compile(r"^[\s:,\-–—]+(?:(?:in|a|to|as|come)\s+)?", re.IGNORECASE)


def normalize_chat_title_config(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Validate and normalize chat title settings onto safe defaults."""
    cfg = copy.deepcopy(DEFAULT_CHAT_TITLE_CONFIG)
    if not isinstance(raw, dict):
        return cfg

    mode = str(raw.get("auto_title_mode") or cfg["auto_title_mode"]).strip().lower()
    cfg["auto_title_mode"] = mode if mode in VALID_AUTO_TITLE_MODES else "smart_local"

    trig = str(raw.get("trigger_after") or cfg["trigger_after"]).strip().lower()
    cfg["trigger_after"] = trig if trig in VALID_TRIGGERS else "first_exchange"

    try:
        cfg["max_length"] = max(16, min(100, int(raw.get("max_length", 48))))
    except Exception:
        cfg["max_length"] = 48

    cfg["ai_preset_id"] = str(raw.get("ai_preset_id") or "").strip()[:80]
    if "nl_rename_enabled" in raw:
        cfg["nl_rename_enabled"] = bool(raw.get("nl_rename_enabled"))
    if "emit_presenter_event" in raw:
        cfg["emit_presenter_event"] = bool(raw.get("emit_presenter_event"))

    raw_phrases = raw.get("trigger_phrases")
    if isinstance(raw_phrases, str):
        parsed = [p.strip() for p in re.split(r"[\n,;]+", raw_phrases) if p.strip()]
        cfg["trigger_phrases"] = list(dict.fromkeys(parsed))[:40]
    elif isinstance(raw_phrases, (list, tuple)):
        parsed = [str(p).strip() for p in raw_phrases if str(p or "").strip()]
        cfg["trigger_phrases"] = list(dict.fromkeys(parsed))[:40]

    return cfg


def get_chat_title_config() -> Dict[str, Any]:
    """Load persisted chat title configuration from disk (or defaults)."""
    try:
        if os.path.exists(DEFAULT_TITLE_CONFIG_PATH):
            with open(DEFAULT_TITLE_CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            return normalize_chat_title_config(data)
    except Exception as exc:
        logger.debug(f"[CHAT_TITLE] Could not read config: {exc}")
    return copy.deepcopy(DEFAULT_CHAT_TITLE_CONFIG)


def save_chat_title_config(updates: Dict[str, Any]) -> Dict[str, Any]:
    """Validate, merge, and persist chat title configuration."""
    current = get_chat_title_config()
    merged = dict(current)
    if isinstance(updates, dict):
        if updates.get("reset_phrases"):
            merged["trigger_phrases"] = list(DEFAULT_TRIGGER_PHRASES)
        for k in (
            "auto_title_mode",
            "trigger_after",
            "max_length",
            "ai_preset_id",
            "nl_rename_enabled",
            "emit_presenter_event",
        ):
            if k in updates and updates[k] is not None:
                merged[k] = updates[k]
        if "trigger_phrases" in updates and not updates.get("reset_phrases"):
            merged["trigger_phrases"] = updates["trigger_phrases"]
    clean = normalize_chat_title_config(merged)
    try:
        os.makedirs(os.path.dirname(DEFAULT_TITLE_CONFIG_PATH), exist_ok=True)
        with open(DEFAULT_TITLE_CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(clean, f, indent=2, ensure_ascii=False)
    except Exception as exc:
        logger.error(f"[CHAT_TITLE] Could not save config: {exc}")
    return clean


def is_default_chat_title(title: Optional[str]) -> bool:
    """Return True if *title* is empty or still matches Hecos's default timestamp label."""
    s = str(title or "").strip()
    if not s:
        return True
    return bool(DEFAULT_TITLE_RE.match(s))


def sanitize_title(raw_title: Optional[str], max_length: int = 48) -> str:
    """Clean a candidate chat title and trim neatly on a word boundary."""
    s = str(raw_title or "").strip()
    s = _URL_RE.sub("", s)
    s = _MD_SYNTAX_RE.sub("", s)
    s = s.strip("\"'`«»“”‘’.:;,!?-–— ")
    s = _MULTISPACE_RE.sub(" ", s).strip()
    # Keep first line only
    if "\n" in s:
        s = s.splitlines()[0].strip()
    if not s:
        return ""
    limit = max(16, min(100, int(max_length or 48)))
    if len(s) > limit:
        cut = s[:limit].rsplit(" ", 1)[0].strip()
        s = (cut if len(cut) >= max(8, limit // 2) else s[:limit]).rstrip(".,;:-–— ") + "…"
    return s


def generate_smart_title(user_text: str, max_length: int = 48) -> str:
    """Generate a clean, instant chat title with zero LLM calls."""
    txt = str(user_text or "").strip()
    if not txt:
        return ""
    # Drop leading slash command verb if present
    if txt.startswith("/"):
        parts = txt.split(maxsplit=1)
        txt = parts[1].strip() if len(parts) > 1 else parts[0].lstrip("/")
    txt = _URL_RE.sub("", txt)
    txt = _MD_SYNTAX_RE.sub("", txt)
    txt = _MULTISPACE_RE.sub(" ", txt).strip()
    txt = _FILLER_PREFIX_RE.sub("", txt).strip()
    # Take first sentence or clause if long
    clause = re.split(r"[.!?\n]+", txt, maxsplit=1)[0].strip()
    if clause:
        txt = clause
    # Keep at most ~7 words for crisp sidebar readability
    words = txt.split()
    if len(words) > 7:
        txt = " ".join(words[:7])
    txt = sanitize_title(txt, max_length=max_length)
    if txt and txt[0].islower():
        txt = txt[0].upper() + txt[1:]
    return txt


def match_nl_rename_phrase(user_text: str, cfg: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Match a user-configured natural-language/voice rename phrase.

    Returns the extracted new title string, or None when no configured phrase matches.
    """
    eff_cfg = normalize_chat_title_config(cfg) if cfg is not None else get_chat_title_config()
    if not eff_cfg.get("nl_rename_enabled", True):
        return None
    raw = str(user_text or "").strip()
    if not raw or raw.startswith("/"):
        return None

    low = raw.lower()
    # Sort longest-first so "rinomina questa chat" matches before "rinomina chat"
    phrases = sorted(
        [str(p).strip() for p in (eff_cfg.get("trigger_phrases") or []) if str(p).strip()],
        key=len,
        reverse=True,
    )
    for phrase in phrases:
        p_low = phrase.lower()
        if low.startswith(p_low):
            tail = raw[len(phrase):]
            if not tail:
                return ""
            if tail[0].isalnum():
                continue
            cleaned_tail = _CONNECTOR_AFTER_PHRASE_RE.sub("", tail).strip()
            cleaned_tail = sanitize_title(cleaned_tail, max_length=eff_cfg.get("max_length", 48))
            return cleaned_tail
    return None


def _resolve_ai_backend_config(base_config: Optional[Dict[str, Any]], preset_id: str) -> Dict[str, Any]:
    """Resolve backend config for background AI title generation without touching active chat."""
    cfg = copy.deepcopy(base_config) if isinstance(base_config, dict) else {}
    if preset_id:
        try:
            from hecos.core.global_presets import get_soul, merge_soul_into_config
            soul = get_soul(preset_id)
            if soul:
                cfg = merge_soul_into_config(cfg, soul)
        except Exception as exc:
            logger.debug(f"[CHAT_TITLE] Could not apply preset '{preset_id}': {exc}")
    cfg.setdefault("payload_control", {})
    cfg["payload_control"]["send_tools"] = False
    cfg["payload_control"]["send_slash_commands"] = False
    cfg["payload_control"]["send_memory"] = False
    cfg["payload_control"]["send_personality"] = False
    cfg["payload_control"]["enable_thinking"] = False
    cfg["disable_tools"] = True
    return cfg


def generate_ai_title(
    user_text: str,
    assistant_text: str = "",
    *,
    base_config: Optional[Dict[str, Any]] = None,
    max_length: int = 48,
    ai_preset_id: str = "",
) -> str:
    """Generate a concise GPT/Gemini-style title via a lightweight background LLM call."""
    fallback = generate_smart_title(user_text, max_length=max_length)
    try:
        from hecos.core.llm.client import LLMClient
        eff_cfg = _resolve_ai_backend_config(base_config, ai_preset_id)
        backend_type = str(eff_cfg.get("ai", {}).get("active_backend") or eff_cfg.get("backend", {}).get("type") or "ollama")
        backend_cfg = copy.deepcopy((eff_cfg.get("backend") or {}).get(backend_type, {}) or {})
        backend_cfg["backend_type"] = backend_type
        backend_cfg["_payload_scope"] = "background"
        backend_cfg["think"] = False
        backend_cfg["enable_thinking"] = False
        backend_cfg["payload_control"] = eff_cfg.get("payload_control", {})
        if not backend_cfg.get("model") or backend_cfg.get("model") == "N/D":
            return fallback

        snippet_u = str(user_text or "").strip()[:360]
        snippet_a = str(assistant_text or "").strip()[:280]
        sys_prompt = (
            "Generate a concise chat title (3 to 6 words, max 48 characters) in the SAME language as the user message. "
            "Output ONLY the title text — no quotes, no punctuation at the end, no explanations, no emojis."
        )
        prompt = f"User: {snippet_u}"
        if snippet_a:
            prompt += f"\nAssistant: {snippet_a}"
        prompt += "\nTitle:"

        llm_opts = {"max_tokens": 28, "temperature": 0.2, "num_predict": 28}
        raw = LLMClient().generate(sys_prompt, prompt, backend_cfg, llm_opts, tools=None, images=None)
        if not raw:
            return fallback
        # Strip any residual <think> blocks
        raw_clean = re.sub(r"<think>.*?</think>", "", str(raw), flags=re.DOTALL | re.IGNORECASE).strip()
        title = sanitize_title(raw_clean, max_length=max_length)
        return title or fallback
    except Exception as exc:
        logger.debug(f"[CHAT_TITLE] AI title generation fallback to smart_local: {exc}")
        return fallback


def rename_session_and_notify(
    session_id: str,
    new_title: str,
    *,
    source: str = "manual",
    emit_presenter: Optional[bool] = None,
) -> Dict[str, Any]:
    """Persist new session title, emit `sys.chat.renamed`, notify Presenter, and push live SSE."""
    cfg = get_chat_title_config()
    clean_title = sanitize_title(new_title, max_length=cfg.get("max_length", 48))
    if not session_id or not clean_title:
        return {"ok": False, "error": "session_id and non-empty title required"}

    try:
        from hecos.memory.session_crud import rename_session as _db_rename
        ok = bool(_db_rename(session_id, clean_title))
    except Exception as exc:
        logger.error(f"[CHAT_TITLE] rename_session failed for {session_id}: {exc}")
        return {"ok": False, "error": str(exc)}

    if not ok:
        return {"ok": False, "error": "Session not found"}

    should_presenter = cfg.get("emit_presenter_event", True) if emit_presenter is None else bool(emit_presenter)

    # 1. Core Event Bus (Proactive Companion, Flows, listeners)
    try:
        from hecos.core.events import bus as event_bus
        from hecos.core.proactive.events.catalog_system_events import EVT_SYS_CHAT_RENAMED
        event_bus.emit(
            EVT_SYS_CHAT_RENAMED,
            {
                "session_id": session_id,
                "title": clean_title,
                "source": source,
            },
            source="CHAT_TITLE",
            severity="info",
            offline_safe=True,
        )
    except Exception:
        pass

    # 2. Presenter feed (discreet operational line)
    if should_presenter:
        try:
            from hecos.modules.web_ui.extensions.presenter.feed import add_feed_entry
            mode_tag = "auto" if source in ("smart_local", "ai", "auto") else source
            add_feed_entry(
                "system_info",
                f"Chat renamed ({mode_tag}): '{clean_title}'",
                session_id=session_id,
                persist=True,
                force=False,
            )
        except Exception:
            pass

    # 3. Live SSE update for sidebar
    try:
        from hecos.modules.web_ui.server import get_state_manager
        sm = get_state_manager()
        if sm is not None:
            sm.add_event("session_renamed", {
                "session_id": session_id,
                "title": clean_title,
                "source": source,
            })
    except Exception:
        pass

    return {"ok": True, "session_id": session_id, "title": clean_title, "source": source}


def auto_rename_session_now(
    session_id: str,
    *,
    base_config: Optional[Dict[str, Any]] = None,
    user_text: str = "",
    assistant_text: str = "",
    mode_override: Optional[str] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """Compute and apply an automatic title immediately (sync)."""
    cfg = get_chat_title_config()
    mode = str(mode_override or cfg.get("auto_title_mode") or "smart_local").strip().lower()
    if mode not in VALID_AUTO_TITLE_MODES:
        mode = "smart_local"
    if mode == "off" and not force:
        return {"ok": False, "skipped": True, "reason": "disabled"}
    if mode == "off" and force:
        mode = "smart_local"

    try:
        from hecos.memory.session_crud import get_session, get_session_messages
        sess = get_session(session_id)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    if not sess:
        return {"ok": False, "error": "Session not found"}

    if not force and not is_default_chat_title(sess.get("title")):
        return {"ok": False, "skipped": True, "reason": "custom_title_kept", "title": sess.get("title")}

    u_txt = str(user_text or "").strip()
    a_txt = str(assistant_text or "").strip()
    if not u_txt:
        try:
            msgs = get_session_messages(session_id) or []
            for m in msgs:
                role = str(m.get("role") or "").lower()
                content = str(m.get("content") or "").strip()
                if not u_txt and role == "user" and content:
                    u_txt = content
                elif not a_txt and role == "assistant" and content:
                    a_txt = content
                if u_txt and a_txt:
                    break
        except Exception:
            pass

    if not u_txt:
        return {"ok": False, "skipped": True, "reason": "empty_session"}

    if mode == "ai":
        new_title = generate_ai_title(
            u_txt,
            a_txt,
            base_config=base_config,
            max_length=cfg.get("max_length", 48),
            ai_preset_id=cfg.get("ai_preset_id", ""),
        )
    else:
        new_title = generate_smart_title(u_txt, max_length=cfg.get("max_length", 48))

    if not new_title:
        return {"ok": False, "skipped": True, "reason": "no_title_generated"}

    return rename_session_and_notify(session_id, new_title, source=mode)


def maybe_auto_rename_session_async(
    session_id: str,
    user_text: str,
    assistant_text: str,
    base_config: Optional[Dict[str, Any]] = None,
) -> None:
    """Schedule background auto-rename after a chat turn when conditions match."""
    if not session_id or not str(user_text or "").strip():
        return
    cfg = get_chat_title_config()
    mode = str(cfg.get("auto_title_mode") or "smart_local").strip().lower()
    if mode == "off":
        return

    trigger = str(cfg.get("trigger_after") or "first_exchange").strip().lower()

    def _worker():
        try:
            from hecos.memory.session_crud import get_session, get_session_messages
            sess = get_session(session_id)
            if not sess or not is_default_chat_title(sess.get("title")):
                return
            msgs = get_session_messages(session_id) or []
            user_count = sum(1 for m in msgs if str(m.get("role") or "").lower() == "user")
            asst_count = sum(1 for m in msgs if str(m.get("role") or "").lower() == "assistant")
            if trigger == "first_message" and user_count < 1:
                return
            if trigger == "first_exchange" and (user_count < 1 or asst_count < 1):
                return
            if trigger == "second_exchange" and (user_count < 2 or asst_count < 2):
                return
            auto_rename_session_now(
                session_id,
                base_config=base_config,
                user_text=user_text,
                assistant_text=assistant_text,
                mode_override=mode,
                force=False,
            )
        except Exception as exc:
            logger.debug(f"[CHAT_TITLE] Background auto-rename skipped: {exc}")

    t = threading.Thread(target=_worker, name=f"chat-title-{session_id[:6]}", daemon=True)
    t.start()

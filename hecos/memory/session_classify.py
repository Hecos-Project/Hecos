"""
hecos/memory/session_classify.py
Helpers for classifying chat vs. proactive/vision messages and auto-titled
empty sessions, with configurable thresholds and source prefixes loaded from
`cognition` in system config.
"""
from __future__ import annotations

import json
import re
from typing import Any, Tuple

DEFAULT_MAX_CHAT_MESSAGES = 2000
DEFAULT_MAX_PROACTIVE_MESSAGES = 500
DEFAULT_PROACTIVE_SOURCE_PREFIXES = (
    "PROACTIVE_",
    "VISION_LIVE",
    "VISION_CORE",
    "HECOS_BOOT",
)

AUTO_TITLE_RE = re.compile(r"^Chat \d{2}/\d{2}/\d{4} \d{2}:\d{2}$")


def _load_cognition_cfg() -> dict:
    try:
        from hecos.core.llm.brain import load_config
        cfg = load_config() or {}
        cog = cfg.get("cognition")
        return cog if isinstance(cog, dict) else {}
    except Exception:
        return {}


def get_proactive_source_prefixes() -> Tuple[str, ...]:
    """Return configured proactive source prefixes (uppercased)."""
    cog = _load_cognition_cfg()
    raw = cog.get("proactive_source_prefixes")
    if isinstance(raw, (list, tuple)):
        cleaned = tuple(str(x).strip().upper() for x in raw if str(x).strip())
        if cleaned:
            return cleaned
    return DEFAULT_PROACTIVE_SOURCE_PREFIXES


def get_history_limits() -> Tuple[int, int]:
    """Return (max_chat_messages, max_proactive_messages) from config."""
    cog = _load_cognition_cfg()
    try:
        max_chat = int(cog.get("max_stored_chat_messages", DEFAULT_MAX_CHAT_MESSAGES))
    except Exception:
        max_chat = DEFAULT_MAX_CHAT_MESSAGES
    try:
        max_pro = int(cog.get("max_stored_proactive_messages", DEFAULT_MAX_PROACTIVE_MESSAGES))
    except Exception:
        max_pro = DEFAULT_MAX_PROACTIVE_MESSAGES
    return max(50, max_chat), max(0, max_pro)


def build_proactive_sql_expr(column: str = "model_info") -> Tuple[str, list]:
    """
    Build a parameterized SQL boolean expression matching proactive/vision rows.
    Keeps classification fast inside SQLite without transferring megabytes of JSON.
    """
    prefixes = get_proactive_source_prefixes()
    clauses = [
        f"{column} LIKE '%\"proactive\": true%'",
        f"{column} LIKE '%\"proactive\":true%'",
    ]
    params: list = []
    for pfx in prefixes:
        clauses.append(f"UPPER({column}) LIKE ?")
        params.append(f'%\"SOURCE\": \"{pfx}%')
        clauses.append(f"UPPER({column}) LIKE ?")
        params.append(f'%\"SOURCE\":\"{pfx}%')
    expr = f"CASE WHEN {column} IS NOT NULL AND ({' OR '.join(clauses)}) THEN 1 ELSE 0 END"
    return expr, params


def is_proactive_model_info(model_info: Any) -> bool:
    """Return True if a message's model_info JSON/dict represents a proactive event."""
    if not model_info:
        return False
    data = model_info
    if isinstance(model_info, str):
        try:
            data = json.loads(model_info)
        except Exception:
            return False
    if not isinstance(data, dict):
        return False
    if data.get("proactive") is True:
        return True
    src = str(data.get("source") or "").strip().upper()
    if src:
        return any(src.startswith(pfx) for pfx in get_proactive_source_prefixes())
    return False


def is_auto_titled_session(title: str | None) -> bool:
    """Return True if the session title matches Hecos's default timestamp template."""
    return bool(AUTO_TITLE_RE.match(str(title or "").strip()))

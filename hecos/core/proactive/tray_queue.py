"""
hecos/core/proactive/tray_queue.py
RAM-only, thread-safe notification queue feeding the `os_tray` channel to Hecos-Tray.
Zero disk writes (Incognito-safe). Decoupled from Hecos-Tray via a loopback JSON feed.
"""
from __future__ import annotations

import re
import threading
from collections import deque
from datetime import datetime
from typing import Any, Deque, Dict, List

from hecos.core.logging import logger

_MAX_QUEUE = 100
_MAX_TITLE_LEN = 64
_MAX_BODY_LEN = 240

_lock = threading.RLock()
_seq = 0
_queue: Deque[Dict[str, Any]] = deque(maxlen=_MAX_QUEUE)

_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_FMT_RE = re.compile(r"[*_`~#]+")
_WS_RE = re.compile(r"\s+")

_SEVERITY_PREFIX = {
    "critical": "CRITICAL",
    "important": "ALERT",
    "info": "HECOS",
}


def _clean_plain_text(text: str, max_len: int = _MAX_BODY_LEN) -> str:
    raw = str(text or "")
    raw = _MD_LINK_RE.sub(r"\1", raw)
    raw = _MD_FMT_RE.sub("", raw)
    raw = _WS_RE.sub(" ", raw).strip()
    if len(raw) > max_len:
        raw = raw[: max_len - 1].rstrip() + "…"
    return raw


def _format_title(event_type: str, severity: str) -> str:
    sev = str(severity or "info").strip().lower()
    prefix = _SEVERITY_PREFIX.get(sev, "HECOS")
    topic = str(event_type or "notification").strip()
    short_topic = topic.replace(".", " · ").replace("_", " ")
    if len(short_topic) > 36:
        short_topic = short_topic[:35].rstrip() + "…"
    title = f"{prefix} — {short_topic}"
    return title[:_MAX_TITLE_LEN]


def enqueue_tray_notification(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a ProactiveOutbox event payload into a native OS toast entry."""
    global _seq
    event_type = str(payload.get("event_type") or "companion.event").strip()
    severity = str(payload.get("severity") or "info").strip().lower()
    message = _clean_plain_text(payload.get("text") or "")
    if not message:
        return {}

    persona = str(payload.get("persona_name") or "").strip()
    title = _format_title(event_type, severity)
    if persona and severity == "info":
        title = f"{persona} — {event_type.split('.')[-1].replace('_', ' ').title()}"[:_MAX_TITLE_LEN]

    with _lock:
        _seq += 1
        item = {
            "seq": _seq,
            "event_id": str(payload.get("event_id") or ""),
            "event_type": event_type,
            "severity": severity,
            "title": title,
            "message": message,
            "ts": str(payload.get("ts") or datetime.now().astimezone().isoformat(timespec="seconds")),
        }
        _queue.append(item)

    logger.debug(
        f"[PROACTIVE:TRAY] Enqueued os_tray notification seq={item['seq']} "
        f"event='{event_type}' severity='{severity}'"
    )
    return dict(item)


def get_pending_tray_notifications(after_seq: int = 0) -> Dict[str, Any]:
    """Return notifications strictly newer than `after_seq` plus current head `seq`."""
    try:
        cursor = max(0, int(after_seq))
    except (TypeError, ValueError):
        cursor = 0

    with _lock:
        head = _seq
        items: List[Dict[str, Any]] = [dict(it) for it in _queue if it["seq"] > cursor]
    return {"seq": head, "items": items}


def clear_tray_queue() -> None:
    """Clear buffered tray notifications (useful for tests)."""
    global _seq
    with _lock:
        _queue.clear()
        _seq = 0

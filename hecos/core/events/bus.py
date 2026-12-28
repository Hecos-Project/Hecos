"""
hecos/core/events/bus.py
Lightweight, thread-safe Event Bus for Hecos Core and modular extensions.
Backward-compatible with existing subscribers while emitting standardized
envelopes with unique IDs, timestamps, source tags, severity, and offline_safe flags.
"""
from __future__ import annotations

import threading
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from hecos.core.logging import logger

_subscribers: Dict[str, List[Callable[[Dict[str, Any]], None]]] = {}
_recent_topics: Dict[str, Dict[str, Any]] = {}
_MAX_RECENT_TOPICS = 200
_lock = threading.RLock()


def _record_recent_topic(event_data: Dict[str, Any]) -> None:
    topic = str(event_data.get("type") or "").strip()
    if not topic:
        return
    payload = event_data.get("payload")
    keys = sorted(str(k) for k in payload.keys())[:24] if isinstance(payload, dict) else []
    with _lock:
        if len(_recent_topics) >= _MAX_RECENT_TOPICS and topic not in _recent_topics:
            oldest = next(iter(_recent_topics))
            _recent_topics.pop(oldest, None)
        _recent_topics[topic] = {
            "topic": topic,
            "source": str(event_data.get("source") or "HECOS_CORE"),
            "severity": str(event_data.get("severity") or "info"),
            "last_ts": str(event_data.get("ts") or ""),
            "payload_fields": keys,
        }


def get_recent_topics() -> List[Dict[str, Any]]:
    """Return passive RAM snapshot of topics recently emitted on the Event Bus."""
    with _lock:
        return [dict(v) for v in _recent_topics.values()]

VALID_SEVERITIES = ("info", "important", "critical")


def subscribe(event_type: str, callback: Callable[[Dict[str, Any]], None]) -> None:
    """Subscribe to a specific event_type. Use '*' to subscribe to all events."""
    with _lock:
        if event_type not in _subscribers:
            _subscribers[event_type] = []
        if callback not in _subscribers[event_type]:
            _subscribers[event_type].append(callback)


def unsubscribe(event_type: str, callback: Callable[[Dict[str, Any]], None]) -> None:
    """Remove a subscription."""
    with _lock:
        if event_type in _subscribers and callback in _subscribers[event_type]:
            _subscribers[event_type].remove(callback)


def build_event_envelope(
    event_type: str,
    payload: Optional[Dict[str, Any]] = None,
    *,
    source: str = "HECOS_CORE",
    severity: str = "info",
    offline_safe: bool = True,
    event_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Construct a standardized backward-compatible event envelope."""
    norm_sev = str(severity or "info").strip().lower()
    if norm_sev not in VALID_SEVERITIES:
        norm_sev = "info"
    return {
        "type": str(event_type),
        "id": event_id or f"evt_{uuid.uuid4().hex[:8]}",
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": str(source or "HECOS_CORE"),
        "severity": norm_sev,
        "offline_safe": bool(offline_safe),
        "payload": dict(payload) if isinstance(payload, dict) else (payload or {}),
    }


def emit(
    event_type: str,
    payload: Optional[Dict[str, Any]] = None,
    *,
    source: str = "HECOS_CORE",
    severity: str = "info",
    offline_safe: bool = True,
    event_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Emit an event synchronously to all matching subscribers."""
    event_data = build_event_envelope(
        event_type,
        payload=payload,
        source=source,
        severity=severity,
        offline_safe=offline_safe,
        event_id=event_id,
    )

    _record_recent_topic(event_data)

    with _lock:
        cbs = list(_subscribers.get(event_type, []))
        cbs_all = list(_subscribers.get("*", []))

    logger.info(
        f"[EVENTS] emit('{event_type}', source={event_data['source']}, severity={event_data['severity']}) "
        f"-> {len(cbs)} direct + {len(cbs_all)} wildcard subscribers"
    )

    for cb in cbs + cbs_all:
        try:
            cb(event_data)
        except Exception as exc:
            logger.error(f"[EVENTS] Error in subscriber for {event_type}: {exc}")

    return event_data


def emit_async(
    event_type: str,
    payload: Optional[Dict[str, Any]] = None,
    *,
    source: str = "HECOS_CORE",
    severity: str = "info",
    offline_safe: bool = True,
    event_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Emit an event on a daemon background thread without blocking the caller."""
    event_data = build_event_envelope(
        event_type,
        payload=payload,
        source=source,
        severity=severity,
        offline_safe=offline_safe,
        event_id=event_id,
    )

    _record_recent_topic(event_data)

    def _dispatch():
        with _lock:
            cbs = list(_subscribers.get(event_type, []))
            cbs_all = list(_subscribers.get("*", []))
        for cb in cbs + cbs_all:
            try:
                cb(event_data)
            except Exception as exc:
                logger.error(f"[EVENTS] Async error in subscriber for {event_type}: {exc}")

    threading.Thread(target=_dispatch, daemon=True, name=f"EventBus-{event_type[:20]}").start()
    return event_data


def list_subscribers() -> Dict[str, int]:
    """Return subscriber counts per topic (useful for diagnostics/testing)."""
    with _lock:
        return {topic: len(cbs) for topic, cbs in _subscribers.items()}


_critical_err_last_ts: Dict[str, float] = {}


def emit_critical_error(
    source_module: str,
    error_message: str,
    *,
    cooldown_sec: float = 60.0,
) -> Optional[Dict[str, Any]]:
    """Emit a rate-limited `sys.error.critical` event (prevents crash-loop alert storms)."""
    import time

    src = str(source_module or "HECOS_CORE").strip()
    msg = str(error_message or "").strip()[:500]
    if not msg:
        return None
    sig = f"{src}:{msg[:120]}"
    now = time.monotonic()
    with _lock:
        last = _critical_err_last_ts.get(sig, 0.0)
        if last > 0 and (now - last) < cooldown_sec:
            return None
        _critical_err_last_ts[sig] = now
        if len(_critical_err_last_ts) > 200:
            oldest = next(iter(_critical_err_last_ts))
            _critical_err_last_ts.pop(oldest, None)
    return emit_async(
        "sys.error.critical",
        {"source_module": src, "error_message": msg},
        source=src,
        severity="critical",
        offline_safe=True,
    )

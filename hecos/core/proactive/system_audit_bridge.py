"""
hecos/core/proactive/system_audit_bridge.py
Selective, rate-limited bridge from critical system lifecycle & ERROR/CRITICAL
log events into the official Proactive & System Audit Journal (`journal.db`).
Prevents debug/HTTP noise from polluting the official record and strictly
respects Incognito mode (via ProactiveJournal).
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import deque
from typing import Any, Deque, Dict, Optional

_SKIP_MARKERS = (
    "[Proactive:Journal]",
    "[SYSTEM:AUDIT]",
    "werkzeug",
    "favicon.ico",
)
_DEDUP_WINDOW_SEC = 60.0
_MAX_ERRORS_PER_MIN = 15


class SystemErrorAuditHandler(logging.Handler):
    """Forwards deduplicated, rate-limited ERROR/CRITICAL records into ProactiveJournal."""

    def __init__(self, journal: Any) -> None:
        super().__init__(level=logging.ERROR)
        self._journal = journal
        self._lock = threading.Lock()
        self._recent_msgs: Dict[str, float] = {}
        self._recent_ts: Deque[float] = deque(maxlen=_MAX_ERRORS_PER_MIN + 5)
        self._in_emit = threading.local()

    def emit(self, record: logging.LogRecord) -> None:
        if getattr(self._in_emit, "active", False):
            return
        try:
            msg = record.getMessage()
        except Exception:
            return
        if not msg or any(m in msg for m in _SKIP_MARKERS):
            return

        now = time.monotonic()
        dedup_key = f"{record.levelno}:{msg[:160]}"
        with self._lock:
            # Drop stale dedup entries
            stale = [k for k, ts in self._recent_msgs.items() if (now - ts) > _DEDUP_WINDOW_SEC]
            for k in stale:
                self._recent_msgs.pop(k, None)
            if dedup_key in self._recent_msgs:
                return
            while self._recent_ts and (now - self._recent_ts[0]) > 60.0:
                self._recent_ts.popleft()
            if record.levelno < logging.CRITICAL and len(self._recent_ts) >= _MAX_ERRORS_PER_MIN:
                return
            self._recent_msgs[dedup_key] = now
            self._recent_ts.append(now)

        self._in_emit.active = True
        try:
            is_crit = record.levelno >= logging.CRITICAL
            sev = "critical" if is_crit else "error"
            ev_type = "system.log.critical" if is_crit else "system.log.error"
            self._journal.record(
                event_id=f"sys_{uuid.uuid4().hex[:8]}",
                event_type=ev_type,
                source=f"SYSTEM:{record.name or 'root'}"[:48],
                severity=sev,
                payload={
                    "logger": record.name,
                    "module": record.module,
                    "lineno": record.lineno,
                    "level": record.levelname,
                },
                delivered_text=msg[:600],
                channels=["audit_journal"],
                status="audit",
                reason="system_error_bridge",
                afk_seen=True,
            )
        except Exception:
            pass
        finally:
            self._in_emit.active = False


def record_system_lifecycle(
    journal: Any,
    event_type: str,
    summary: str,
    *,
    severity: str = "info",
    payload: Optional[Dict[str, Any]] = None,
) -> None:
    """Record a clean system lifecycle milestone (e.g. server started/stopped) into journal.db."""
    try:
        journal.record(
            event_id=f"sys_{uuid.uuid4().hex[:8]}",
            event_type=event_type,
            source="HECOS_SYSTEM",
            severity=severity,
            payload=dict(payload or {}),
            delivered_text=summary,
            channels=["audit_journal"],
            status="audit",
            reason="system_lifecycle",
            afk_seen=True,
        )
    except Exception:
        pass

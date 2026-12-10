"""
hecos/core/proactive/journal.py
Persistent SQLite event journal for Hecos Proactive Companion with strict
3-Tier Privacy Enforcement: when Incognito mode is active, events remain
exclusively in an in-memory ring buffer and are NEVER written to disk.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from collections import deque
from datetime import datetime
from typing import Any, Deque, Dict, List, Optional

from hecos.core.constants import DATA_DIR
from hecos.core.logging import logger


def _is_incognito_active() -> bool:
    """Query Hecos privacy manager safely."""
    try:
        from hecos.core.privacy import privacy_manager
        return bool(privacy_manager.is_incognito())
    except Exception:
        return False


class ProactiveJournal:
    """Thread-safe event history and missed-event accumulator."""

    def __init__(self, db_path: Optional[str] = None, max_ram_entries: int = 200):
        self._db_path = db_path or os.path.join(DATA_DIR, "proactive", "journal.db")
        self._lock = threading.RLock()
        self._ram_ring: Deque[Dict[str, Any]] = deque(maxlen=max_ram_entries)
        self._db_ready = False

    def _ensure_db(self) -> None:
        if self._db_ready:
            return
        os.makedirs(os.path.dirname(self._db_path), exist_ok=True)
        with sqlite3.connect(self._db_path, check_same_thread=False) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS proactive_events (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id        TEXT NOT NULL,
                    event_type      TEXT NOT NULL,
                    source          TEXT NOT NULL,
                    severity        TEXT NOT NULL,
                    payload_json    TEXT NOT NULL,
                    delivered_text  TEXT NOT NULL,
                    channels_json   TEXT NOT NULL,
                    preset_used     TEXT NOT NULL DEFAULT '',
                    failover_mode   TEXT NOT NULL DEFAULT 'none',
                    status          TEXT NOT NULL DEFAULT 'delivered',
                    reason          TEXT NOT NULL DEFAULT '',
                    afk_seen        INTEGER NOT NULL DEFAULT 1,
                    created_at      TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_proactive_created ON proactive_events(created_at DESC)"
            )
            conn.commit()
        self._db_ready = True

    def record(
        self,
        *,
        event_id: str,
        event_type: str,
        source: str,
        severity: str,
        payload: Dict[str, Any],
        delivered_text: str,
        channels: List[str],
        preset_used: str = "",
        failover_mode: str = "none",
        status: str = "delivered",
        reason: str = "",
        afk_seen: bool = True,
    ) -> Dict[str, Any]:
        """Record an event. Writes to RAM only when Incognito mode is active."""
        ts = datetime.now().astimezone().isoformat(timespec="seconds")
        entry = {
            "event_id": event_id,
            "event_type": event_type,
            "source": source,
            "severity": severity,
            "payload": payload or {},
            "delivered_text": delivered_text or "",
            "channels": list(channels or []),
            "preset_used": preset_used or "",
            "failover_mode": failover_mode or "none",
            "status": status,
            "reason": reason or "",
            "afk_seen": bool(afk_seen),
            "created_at": ts,
            "ram_only": False,
        }

        with self._lock:
            if _is_incognito_active():
                entry["ram_only"] = True
                self._ram_ring.appendleft(entry)
                return entry

            self._ram_ring.appendleft(entry)
            try:
                self._ensure_db()
                with sqlite3.connect(self._db_path, check_same_thread=False) as conn:
                    conn.execute(
                        """
                        INSERT INTO proactive_events (
                            event_id, event_type, source, severity, payload_json,
                            delivered_text, channels_json, preset_used, failover_mode,
                            status, reason, afk_seen, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            entry["event_id"],
                            entry["event_type"],
                            entry["source"],
                            entry["severity"],
                            json.dumps(entry["payload"], ensure_ascii=False, default=str),
                            entry["delivered_text"],
                            json.dumps(entry["channels"], ensure_ascii=False),
                            entry["preset_used"],
                            entry["failover_mode"],
                            entry["status"],
                            entry["reason"],
                            1 if entry["afk_seen"] else 0,
                            entry["created_at"],
                        ),
                    )
                    # Keep the journal bounded to the last 1000 records
                    conn.execute(
                        """
                        DELETE FROM proactive_events
                        WHERE id NOT IN (
                            SELECT id FROM proactive_events ORDER BY id DESC LIMIT 1000
                        )
                        """
                    )
                    conn.commit()
            except Exception as exc:
                logger.error(f"[Proactive:Journal] SQLite write error: {exc}")

        return entry

    def get_recent(self, limit: int = 40) -> List[Dict[str, Any]]:
        """Return most recent proactive events (newest first)."""
        safe_limit = max(1, min(int(limit or 40), 200))
        with self._lock:
            if _is_incognito_active():
                return list(self._ram_ring)[:safe_limit]

            try:
                if not os.path.isfile(self._db_path):
                    return list(self._ram_ring)[:safe_limit]
                self._ensure_db()
                with sqlite3.connect(self._db_path, check_same_thread=False) as conn:
                    conn.row_factory = sqlite3.Row
                    rows = conn.execute(
                        "SELECT * FROM proactive_events ORDER BY id DESC LIMIT ?",
                        (safe_limit,),
                    ).fetchall()
                out: List[Dict[str, Any]] = []
                for row in rows:
                    try:
                        payload = json.loads(row["payload_json"] or "{}")
                    except Exception:
                        payload = {}
                    try:
                        channels = json.loads(row["channels_json"] or "[]")
                    except Exception:
                        channels = []
                    out.append(
                        {
                            "event_id": row["event_id"],
                            "event_type": row["event_type"],
                            "source": row["source"],
                            "severity": row["severity"],
                            "payload": payload,
                            "delivered_text": row["delivered_text"],
                            "channels": channels,
                            "preset_used": row["preset_used"],
                            "failover_mode": row["failover_mode"],
                            "status": row["status"],
                            "reason": row["reason"],
                            "afk_seen": bool(row["afk_seen"]),
                            "created_at": row["created_at"],
                            "ram_only": False,
                        }
                    )
                return out
            except Exception as exc:
                logger.error(f"[Proactive:Journal] SQLite read error: {exc}")
                return list(self._ram_ring)[:safe_limit]

    def get_unseen_afk_events(self, mark_seen: bool = False) -> List[Dict[str, Any]]:
        """Return events accumulated while the user was AFK (ready for Phase 2 briefing)."""
        with self._lock:
            if _is_incognito_active():
                unseen = [e for e in self._ram_ring if not e.get("afk_seen", True)]
                if mark_seen:
                    for e in unseen:
                        e["afk_seen"] = True
                return unseen

            if not os.path.isfile(self._db_path):
                return []
            try:
                self._ensure_db()
                with sqlite3.connect(self._db_path, check_same_thread=False) as conn:
                    conn.row_factory = sqlite3.Row
                    rows = conn.execute(
                        "SELECT * FROM proactive_events WHERE afk_seen = 0 ORDER BY id ASC"
                    ).fetchall()
                    if mark_seen and rows:
                        conn.execute("UPDATE proactive_events SET afk_seen = 1 WHERE afk_seen = 0")
                        conn.commit()
                result = []
                for row in rows:
                    result.append(
                        {
                            "event_id": row["event_id"],
                            "event_type": row["event_type"],
                            "severity": row["severity"],
                            "delivered_text": row["delivered_text"],
                            "created_at": row["created_at"],
                        }
                    )
                return result
            except Exception as exc:
                logger.error(f"[Proactive:Journal] Failed querying AFK events: {exc}")
                return []

    def clear(self) -> bool:
        """Clear both RAM ring buffer and persistent SQLite rows."""
        with self._lock:
            self._ram_ring.clear()
            if _is_incognito_active():
                return True
            try:
                if os.path.isfile(self._db_path):
                    self._ensure_db()
                    with sqlite3.connect(self._db_path, check_same_thread=False) as conn:
                        conn.execute("DELETE FROM proactive_events")
                        conn.commit()
                return True
            except Exception as exc:
                logger.error(f"[Proactive:Journal] Failed clearing journal: {exc}")
                return False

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
from datetime import datetime, timedelta
from typing import Any, Deque, Dict, List, Optional

from hecos.core.constants import DATA_DIR
from hecos.core.logging import logger

VALID_JOURNAL_RETENTIONS = ("today_only", "1_month", "3_months", "6_months", "forever")
RETENTION_DAYS: Dict[str, int] = {
    "1_month": 30,
    "3_months": 90,
    "6_months": 180,
}


def compute_retention_cutoff_date(
    retention: Optional[str],
    now_dt: Optional[datetime] = None,
) -> Optional[str]:
    """
    Return the inclusive earliest YYYY-MM-DD date allowed for `retention`.
    Returns None for `'forever'` (no age-based deletion).
    """
    mode = str(retention or "3_months").strip().lower()
    if mode == "forever":
        return None
    ref = now_dt or datetime.now().astimezone()
    if mode == "today_only":
        return ref.date().isoformat()
    days = RETENTION_DAYS.get(mode, 90)
    return (ref.date() - timedelta(days=days)).isoformat()


def _get_configured_retention() -> str:
    try:
        from hecos.core.proactive.config.store import load_companion_config
        val = str(getattr(load_companion_config(), "journal_retention", "3_months") or "3_months").strip().lower()
        return val if val in VALID_JOURNAL_RETENTIONS else "3_months"
    except Exception:
        return "3_months"


def _is_incognito_active() -> bool:
    """Query Hecos privacy manager safely."""
    try:
        from hecos.core.privacy import privacy_manager
        return bool(privacy_manager.is_incognito())
    except Exception:
        return False


class ProactiveJournal:
    """Thread-safe event history and missed-event accumulator."""

    def __init__(self, db_path: Optional[str] = None, max_ram_entries: int = 500):
        self._db_path = db_path or os.path.join(DATA_DIR, "proactive", "journal.db")
        self._lock = threading.RLock()
        self._ram_ring: Deque[Dict[str, Any]] = deque(maxlen=max_ram_entries)
        self._db_ready = False

    def _prune_ram_unlocked(self, cutoff_date: Optional[str]) -> int:
        if not cutoff_date:
            return 0
        kept = [
            e for e in self._ram_ring
            if str(e.get("created_at") or "")[:10] >= cutoff_date
        ]
        removed = len(self._ram_ring) - len(kept)
        if removed > 0:
            self._ram_ring.clear()
            self._ram_ring.extend(kept)
        return removed

    def _prune_conn(self, conn: sqlite3.Connection, cutoff_date: Optional[str]) -> int:
        if not cutoff_date:
            return 0
        cur = conn.execute(
            "DELETE FROM proactive_events WHERE substr(created_at, 1, 10) < ?",
            (cutoff_date,),
        )
        return int(cur.rowcount or 0)

    def apply_retention(
        self,
        retention: Optional[str] = None,
        *,
        now_dt: Optional[datetime] = None,
    ) -> int:
        """Immediately prune entries older than `retention` from RAM and SQLite."""
        mode = str(retention or _get_configured_retention()).strip().lower()
        cutoff = compute_retention_cutoff_date(mode, now_dt=now_dt)
        with self._lock:
            purged = self._prune_ram_unlocked(cutoff)
            if _is_incognito_active() or not cutoff or not os.path.isfile(self._db_path):
                return purged
            try:
                self._ensure_db()
                with sqlite3.connect(self._db_path, check_same_thread=False) as conn:
                    db_deleted = self._prune_conn(conn, cutoff)
                    conn.commit()
                return max(purged, db_deleted)
            except Exception as exc:
                logger.error(f"[Proactive:Journal] Retention prune error: {exc}")
                return purged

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
        created_at_override: Optional[str] = None,
        retention: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Record an event. Writes to RAM only when Incognito mode is active."""
        ts = created_at_override or datetime.now().astimezone().isoformat(timespec="seconds")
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
                    eff_ret = str(retention or _get_configured_retention()).strip().lower()
                    cutoff = compute_retention_cutoff_date(eff_ret)
                    self._prune_conn(conn, cutoff)
                    conn.commit()
            except Exception as exc:
                logger.error(f"[Proactive:Journal] SQLite write error: {exc}")

        return entry

    def get_recent(
        self,
        limit: int = 2000,
        *,
        retention: Optional[str] = None,
        now_dt: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """Return retained proactive events (newest first)."""
        safe_limit = max(1, min(int(limit or 2000), 10000))
        eff_ret = str(retention or _get_configured_retention()).strip().lower()
        cutoff = compute_retention_cutoff_date(eff_ret, now_dt=now_dt)

        with self._lock:
            if _is_incognito_active():
                items = list(self._ram_ring)
                if cutoff:
                    items = [e for e in items if str(e.get("created_at") or "")[:10] >= cutoff]
                return items[:safe_limit]

            try:
                if not os.path.isfile(self._db_path):
                    items = list(self._ram_ring)
                    if cutoff:
                        items = [e for e in items if str(e.get("created_at") or "")[:10] >= cutoff]
                    return items[:safe_limit]
                self._ensure_db()
                with sqlite3.connect(self._db_path, check_same_thread=False) as conn:
                    conn.row_factory = sqlite3.Row
                    if cutoff:
                        rows = conn.execute(
                            "SELECT * FROM proactive_events WHERE substr(created_at, 1, 10) >= ? ORDER BY id DESC LIMIT ?",
                            (cutoff, safe_limit),
                        ).fetchall()
                    else:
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

    def query_entries(
        self,
        *,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        severity: Optional[str] = None,
        status: Optional[str] = None,
        q: Optional[str] = None,
        limit: int = 5000,
        retention: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Filter retained entries by date range, severity, status, and keyword (Incognito-safe)."""
        safe_limit = max(1, min(int(limit or 5000), 20000))
        d_from = str(date_from or "").strip()[:10]
        d_to = str(date_to or "").strip()[:10]
        sev_f = str(severity or "").strip().lower()
        st_f = str(status or "").strip().lower()
        q_f = str(q or "").strip().lower()

        sev_rank = {"info": 1, "warning": 2, "error": 3, "critical": 4}
        min_sev = 0
        if sev_f.endswith("+"):
            min_sev = sev_rank.get(sev_f[:-1], 0)
            sev_f = ""

        items = self.get_recent(limit=safe_limit, retention=retention)
        out: List[Dict[str, Any]] = []
        for e in items:
            dk = str(e.get("created_at") or "")[:10]
            if d_from and dk < d_from:
                continue
            if d_to and dk > d_to:
                continue
            e_sev = str(e.get("severity") or "info").lower()
            if min_sev and sev_rank.get(e_sev, 1) < min_sev:
                continue
            if sev_f and e_sev != sev_f:
                continue
            e_st = str(e.get("status") or "").lower()
            if st_f and e_st != st_f:
                continue
            if q_f:
                hay = " ".join([
                    str(e.get("event_type") or ""),
                    str(e.get("source") or ""),
                    str(e.get("delivered_text") or ""),
                    str(e.get("reason") or ""),
                    json.dumps(e.get("payload") or {}, ensure_ascii=False, default=str),
                ]).lower()
                if q_f not in hay:
                    continue
            out.append(e)
        return out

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

"""
hecos/core/audio/perception/journal.py
Persistent SQLite journal for Shared Audio Perception Core matching ProactiveJournal:
  - Retention options: today_only | 1_day (default) | 1_month | 3_months | 6_months | forever
  - Strict Incognito privacy: keeps events strictly in RAM when Incognito is active.
"""
from __future__ import annotations

import os
import sqlite3
import threading
import uuid
from collections import deque
from contextlib import closing
from datetime import datetime, timedelta
from typing import Any, Deque, Dict, List, Optional

from hecos.core.constants import DATA_DIR
from hecos.core.logging import logger

VALID_PERCEPTION_RETENTIONS = ("today_only", "1_day", "1_month", "3_months", "6_months", "forever")
RETENTION_DAYS: Dict[str, int] = {
    "1_day": 1,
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
    mode = str(retention or "1_day").strip().lower()
    if mode not in VALID_PERCEPTION_RETENTIONS:
        mode = "1_day"
    if mode == "forever":
        return None
    ref = now_dt or datetime.now().astimezone()
    if mode == "today_only":
        return ref.date().isoformat()
    days = RETENTION_DAYS.get(mode, 1)
    return (ref.date() - timedelta(days=days)).isoformat()


def _is_incognito_active() -> bool:
    try:
        from hecos.core.vision_core.config.store import is_incognito
        return bool(is_incognito())
    except Exception:
        return False


def _get_configured_retention() -> str:
    try:
        from hecos.core.audio.device_manager import get_audio_config
        ap = (get_audio_config() or {}).get("ambient_perception") or {}
        val = str(ap.get("journal_retention") or "1_day").strip().lower()
        return val if val in VALID_PERCEPTION_RETENTIONS else "1_day"
    except Exception:
        return "1_day"


class AudioPerceptionJournal:
    """Thread-safe SQLite + RAM journal for Audio Perception decisions."""

    def __init__(self, db_path: Optional[str] = None, max_ram_entries: int = 1000) -> None:
        self._db_path = db_path or os.path.join(DATA_DIR, "audio_perception_journal.db")
        self._lock = threading.RLock()
        self._ram_ring: Deque[Dict[str, Any]] = deque(maxlen=max_ram_entries)
        self._db_ready = False

    def _ensure_db(self) -> None:
        if self._db_ready:
            return
        os.makedirs(os.path.dirname(self._db_path), exist_ok=True)
        with closing(sqlite3.connect(self._db_path, check_same_thread=False)) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audio_perception_events (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id      TEXT NOT NULL,
                    acoustic_kind TEXT NOT NULL,
                    transcript    TEXT NOT NULL DEFAULT '',
                    decision      TEXT NOT NULL,
                    reason        TEXT NOT NULL DEFAULT '',
                    mode          TEXT NOT NULL DEFAULT '',
                    vad_prob      REAL,
                    vad_used      INTEGER NOT NULL DEFAULT 0,
                    rms           REAL NOT NULL DEFAULT 0.0,
                    duration_sec  REAL NOT NULL DEFAULT 0.0,
                    is_ptt        INTEGER NOT NULL DEFAULT 0,
                    source_id     TEXT NOT NULL DEFAULT 'local:default',
                    source_label  TEXT NOT NULL DEFAULT '',
                    created_at    TEXT NOT NULL
                )
                """
            )
            # Safe idempotent migration for pre-existing databases
            cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(audio_perception_events)").fetchall()}
            if "source_id" not in cols:
                conn.execute("ALTER TABLE audio_perception_events ADD COLUMN source_id TEXT NOT NULL DEFAULT 'local:default'")
            if "source_label" not in cols:
                conn.execute("ALTER TABLE audio_perception_events ADD COLUMN source_label TEXT NOT NULL DEFAULT ''")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ap_events_created ON audio_perception_events(created_at DESC)"
            )
            conn.commit()
        self._db_ready = True

    def _prune_ram_unlocked(self, cutoff_date: Optional[str]) -> int:
        if not cutoff_date:
            return 0
        kept = [e for e in self._ram_ring if str(e.get("created_at") or "")[:10] >= cutoff_date]
        removed = len(self._ram_ring) - len(kept)
        if removed > 0:
            self._ram_ring.clear()
            self._ram_ring.extend(kept)
        return removed

    def _prune_conn(self, conn: sqlite3.Connection, cutoff_date: Optional[str]) -> int:
        if not cutoff_date:
            return 0
        cur = conn.execute(
            "DELETE FROM audio_perception_events WHERE substr(created_at, 1, 10) < ?",
            (cutoff_date,),
        )
        return int(cur.rowcount or 0)

    def apply_retention(
        self,
        retention: Optional[str] = None,
        *,
        now_dt: Optional[datetime] = None,
    ) -> int:
        """Immediately prune records older than `retention` from RAM and SQLite."""
        mode = str(retention or _get_configured_retention()).strip().lower()
        cutoff = compute_retention_cutoff_date(mode, now_dt=now_dt)
        with self._lock:
            purged = self._prune_ram_unlocked(cutoff)
            if _is_incognito_active() or not cutoff or not os.path.isfile(self._db_path):
                return purged
            try:
                self._ensure_db()
                with closing(sqlite3.connect(self._db_path, check_same_thread=False)) as conn:
                    db_deleted = self._prune_conn(conn, cutoff)
                    conn.commit()
                return max(purged, db_deleted)
            except Exception as exc:
                logger.error(f"[AUDIO:JOURNAL] Retention prune error: {exc}")
                return purged

    def record(
        self,
        *,
        acoustic_kind: str,
        transcript: str,
        decision: str,
        reason: str = "",
        mode: str = "",
        vad_prob: Optional[float] = None,
        vad_used: bool = False,
        rms: float = 0.0,
        duration_sec: float = 0.0,
        is_ptt: bool = False,
        source_id: str = "local:default",
        source_label: str = "",
        created_at_override: Optional[str] = None,
        retention: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Record one audio perception decision (RAM-only while Incognito is active)."""
        now_dt = datetime.now().astimezone()
        ts = created_at_override or now_dt.isoformat(timespec="seconds")
        entry = {
            "event_id": f"ap_{uuid.uuid4().hex[:8]}",
            "acoustic_kind": str(acoustic_kind or "speech"),
            "transcript": str(transcript or ""),
            "decision": str(decision or "ignore"),
            "reason": str(reason or ""),
            "mode": str(mode or ""),
            "vad_prob": round(float(vad_prob), 4) if vad_prob is not None else None,
            "vad_used": bool(vad_used),
            "rms": round(float(rms or 0.0), 4),
            "duration_sec": round(float(duration_sec or 0.0), 2),
            "is_ptt": bool(is_ptt),
            "source_id": str(source_id or "local:default"),
            "source_label": str(source_label or ""),
            "created_at": ts,
            "time_str": ts[11:19] if len(ts) >= 19 else now_dt.strftime("%H:%M:%S"),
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
                with closing(sqlite3.connect(self._db_path, check_same_thread=False)) as conn:
                    conn.execute(
                        """
                        INSERT INTO audio_perception_events (
                            event_id, acoustic_kind, transcript, decision, reason,
                            mode, vad_prob, vad_used, rms, duration_sec, is_ptt,
                            source_id, source_label, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            entry["event_id"],
                            entry["acoustic_kind"],
                            entry["transcript"],
                            entry["decision"],
                            entry["reason"],
                            entry["mode"],
                            entry["vad_prob"],
                            1 if entry["vad_used"] else 0,
                            entry["rms"],
                            entry["duration_sec"],
                            1 if entry["is_ptt"] else 0,
                            entry["source_id"],
                            entry["source_label"],
                            entry["created_at"],
                        ),
                    )
                    eff_ret = str(retention or _get_configured_retention()).strip().lower()
                    cutoff = compute_retention_cutoff_date(eff_ret)
                    self._prune_conn(conn, cutoff)
                    conn.commit()
            except Exception as exc:
                logger.error(f"[AUDIO:JOURNAL] SQLite write error: {exc}")

        return entry

    def get_recent(
        self,
        limit: int = 1000,
        *,
        retention: Optional[str] = None,
        now_dt: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """Return retained audio perception entries (newest first)."""
        safe_limit = max(1, min(int(limit or 1000), 10000))
        eff_ret = str(retention or _get_configured_retention()).strip().lower()
        cutoff = compute_retention_cutoff_date(eff_ret, now_dt=now_dt)

        with self._lock:
            if _is_incognito_active() or not os.path.isfile(self._db_path):
                items = list(self._ram_ring)
                if cutoff:
                    items = [e for e in items if str(e.get("created_at") or "")[:10] >= cutoff]
                return items[:safe_limit]

            try:
                self._ensure_db()
                with closing(sqlite3.connect(self._db_path, check_same_thread=False)) as conn:
                    conn.row_factory = sqlite3.Row
                    if cutoff:
                        rows = conn.execute(
                            "SELECT * FROM audio_perception_events WHERE substr(created_at, 1, 10) >= ? ORDER BY id DESC LIMIT ?",
                            (cutoff, safe_limit),
                        ).fetchall()
                    else:
                        rows = conn.execute(
                            "SELECT * FROM audio_perception_events ORDER BY id DESC LIMIT ?",
                            (safe_limit,),
                        ).fetchall()
                out: List[Dict[str, Any]] = []
                for row in rows:
                    ts = str(row["created_at"] or "")
                    out.append(
                        {
                            "event_id": row["event_id"],
                            "acoustic_kind": row["acoustic_kind"],
                            "transcript": row["transcript"],
                            "decision": row["decision"],
                            "reason": row["reason"],
                            "mode": row["mode"],
                            "vad_prob": row["vad_prob"],
                            "vad_used": bool(row["vad_used"]),
                            "rms": row["rms"],
                            "duration_sec": row["duration_sec"],
                            "is_ptt": bool(row["is_ptt"]),
                            "source_id": row["source_id"] if "source_id" in row.keys() else "local:default",
                            "source_label": row["source_label"] if "source_label" in row.keys() else "",
                            "created_at": ts,
                            "time_str": ts[11:19] if len(ts) >= 19 else ts,
                            "ram_only": False,
                        }
                    )
                return out
            except Exception as exc:
                logger.error(f"[AUDIO:JOURNAL] SQLite read error: {exc}")
                return list(self._ram_ring)[:safe_limit]

    def count_recent(self, *, retention: Optional[str] = None) -> int:
        """Fast COUNT(*) for the tab badge without loading/serializing hundreds of journal rows."""
        with self._lock:
            if _is_incognito_active():
                return len(self._ram_ring)
            eff_ret = retention or _get_configured_retention()
            cutoff = compute_retention_cutoff_date(eff_ret)
            try:
                self._ensure_db()
                with closing(sqlite3.connect(self._db_path, check_same_thread=False)) as conn:
                    if cutoff:
                        row = conn.execute(
                            "SELECT COUNT(*) FROM audio_perception_events WHERE substr(created_at, 1, 10) >= ?",
                            (cutoff,),
                        ).fetchone()
                    else:
                        row = conn.execute("SELECT COUNT(*) FROM audio_perception_events").fetchone()
                return int(row[0]) if row else 0
            except Exception:
                return len(self._ram_ring)

    def clear(self) -> bool:
        """Delete all entries from both RAM ring buffer and SQLite."""
        with self._lock:
            self._ram_ring.clear()
            if _is_incognito_active():
                return True
            try:
                if os.path.isfile(self._db_path):
                    self._ensure_db()
                    with closing(sqlite3.connect(self._db_path, check_same_thread=False)) as conn:
                        conn.execute("DELETE FROM audio_perception_events")
                        conn.commit()
                return True
            except Exception as exc:
                logger.error(f"[AUDIO:JOURNAL] Clear failed: {exc}")
                return False

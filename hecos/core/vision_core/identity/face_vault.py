"""
hecos/core/vision_core/identity/face_vault.py
Hermetic SQLite Face Identity Vault (hecos/memory/face_identities.db).
Privacy-first: stores ONLY 128-D float32 mathematical vectors — ZERO raw face photos on disk.
Supports linking profiles to AuthManager usernames (for Face Login & owner verification)
as well as named guests/family/friends (e.g. 'Bob').
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
from contextlib import closing
from datetime import datetime
from typing import Any, Dict, List, Optional

import numpy as np

from hecos.core.constants import MEMORY_DIR
from hecos.core.logging import logger
from hecos.core.vision_core.identity.face_engine import cosine_similarity, normalize_embedding

_SLUG_RE = re.compile(r"[^a-z0-9_-]+")


def _slugify(raw: str) -> str:
    cleaned = _SLUG_RE.sub("_", str(raw or "").strip().lower()).strip("_")
    return cleaned[:48] or "person"


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class FaceIdentityVault:
    """Thread-safe SQLite repository of enrolled face profiles and 128-D embeddings."""

    def __init__(self, db_path: Optional[str] = None):
        self._db_path = db_path or os.path.join(MEMORY_DIR, "face_identities.db")
        self._lock = threading.RLock()
        os.makedirs(os.path.dirname(self._db_path), exist_ok=True)
        self._init_db()

    @property
    def db_path(self) -> str:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_db(self) -> None:
        with self._lock:
            with closing(self._connect()) as conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS face_profiles (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        person_key TEXT UNIQUE NOT NULL,
                        display_name TEXT NOT NULL,
                        linked_username TEXT NOT NULL DEFAULT '',
                        relation TEXT NOT NULL DEFAULT 'guest',
                        can_face_login INTEGER NOT NULL DEFAULT 0,
                        notes TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS face_embeddings (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        profile_id INTEGER NOT NULL REFERENCES face_profiles(id) ON DELETE CASCADE,
                        vector_blob BLOB NOT NULL,
                        det_score REAL NOT NULL DEFAULT 0.0,
                        sample_label TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_face_emb_profile ON face_embeddings(profile_id);
                    """
                )
                conn.commit()

    def upsert_profile(
        self,
        *,
        person_key: str,
        display_name: str,
        linked_username: str = "",
        relation: str = "guest",
        can_face_login: bool = False,
        notes: str = "",
    ) -> Dict[str, Any]:
        key = _slugify(person_key or display_name)
        name = str(display_name or key).strip()[:80]
        uname = str(linked_username or "").strip()[:64]
        rel = str(relation or "guest").strip().lower()
        if rel not in ("owner", "family", "friend", "colleague", "guest"):
            rel = "guest"
        # Face Login strictly requires a linked AuthManager username
        login_flag = 1 if (can_face_login and bool(uname)) else 0
        now = _now_iso()

        with self._lock:
            with closing(self._connect()) as conn:
                row = conn.execute("SELECT id FROM face_profiles WHERE person_key = ?", (key,)).fetchone()
                if row:
                    conn.execute(
                        """
                        UPDATE face_profiles
                        SET display_name = ?, linked_username = ?, relation = ?,
                            can_face_login = ?, notes = ?, updated_at = ?
                        WHERE person_key = ?
                        """,
                        (name, uname, rel, login_flag, str(notes or "")[:300], now, key),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO face_profiles
                            (person_key, display_name, linked_username, relation, can_face_login, notes, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (key, name, uname, rel, login_flag, str(notes or "")[:300], now, now),
                    )
                conn.commit()
            return self.get_profile(key) or {}

    def get_profile(self, person_key: str) -> Optional[Dict[str, Any]]:
        key = _slugify(person_key)
        with self._lock:
            with closing(self._connect()) as conn:
                row = conn.execute(
                    """
                    SELECT p.*, COUNT(e.id) AS sample_count
                    FROM face_profiles p
                    LEFT JOIN face_embeddings e ON e.profile_id = p.id
                    WHERE p.person_key = ?
                    GROUP BY p.id
                    """,
                    (key,),
                ).fetchone()
                if not row:
                    return None
                return self._row_to_dict(row)

    def list_profiles(self) -> List[Dict[str, Any]]:
        with self._lock:
            with closing(self._connect()) as conn:
                rows = conn.execute(
                    """
                    SELECT p.*, COUNT(e.id) AS sample_count
                    FROM face_profiles p
                    LEFT JOIN face_embeddings e ON e.profile_id = p.id
                    GROUP BY p.id
                    ORDER BY CASE p.relation WHEN 'owner' THEN 0 WHEN 'family' THEN 1 ELSE 2 END, p.display_name ASC
                    """
                ).fetchall()
                return [self._row_to_dict(r) for r in rows]

    def has_face_login_profiles(self) -> bool:
        with self._lock:
            with closing(self._connect()) as conn:
                row = conn.execute(
                    """
                    SELECT COUNT(DISTINCT p.id) AS cnt
                    FROM face_profiles p
                    INNER JOIN face_embeddings e ON e.profile_id = p.id
                    WHERE p.can_face_login = 1 AND p.linked_username != ''
                    """
                ).fetchone()
                return bool(row and int(row["cnt"]) > 0)

    def add_embedding(
        self,
        person_key: str,
        embedding: np.ndarray,
        *,
        det_score: float = 0.0,
        sample_label: str = "",
    ) -> Dict[str, Any]:
        key = _slugify(person_key)
        vec = normalize_embedding(embedding)
        blob = vec.astype(np.float32).tobytes()
        now = _now_iso()
        with self._lock:
            with closing(self._connect()) as conn:
                row = conn.execute("SELECT id FROM face_profiles WHERE person_key = ?", (key,)).fetchone()
                if not row:
                    raise KeyError(f"Face profile '{key}' does not exist")
                conn.execute(
                    """
                    INSERT INTO face_embeddings (profile_id, vector_blob, det_score, sample_label, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (int(row["id"]), blob, float(det_score), str(sample_label or "")[:64], now),
                )
                conn.execute("UPDATE face_profiles SET updated_at = ? WHERE id = ?", (now, int(row["id"])))
                conn.commit()
            return self.get_profile(key) or {}

    def delete_profile(self, person_key: str) -> bool:
        key = _slugify(person_key)
        with self._lock:
            with closing(self._connect()) as conn:
                cur = conn.execute("DELETE FROM face_profiles WHERE person_key = ?", (key,))
                conn.commit()
                return cur.rowcount > 0

    def clear_samples(self, person_key: str) -> int:
        key = _slugify(person_key)
        with self._lock:
            with closing(self._connect()) as conn:
                row = conn.execute("SELECT id FROM face_profiles WHERE person_key = ?", (key,)).fetchone()
                if not row:
                    return 0
                cur = conn.execute("DELETE FROM face_embeddings WHERE profile_id = ?", (int(row["id"]),))
                conn.commit()
                return int(cur.rowcount)

    def match_embedding(
        self,
        query_embedding: np.ndarray,
        *,
        threshold: float = 0.38,
        require_face_login: bool = False,
        continuity_person_key: Optional[str] = None,
        continuity_threshold: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Compare a 128-D query embedding against enrolled profiles.
        Uses best cosine score per profile (with margin awareness against second-best profile).
        """
        q = normalize_embedding(query_embedding)
        with self._lock:
            with closing(self._connect()) as conn:
                sql = """
                    SELECT p.id, p.person_key, p.display_name, p.linked_username,
                           p.relation, p.can_face_login, p.notes, e.vector_blob
                    FROM face_profiles p
                    INNER JOIN face_embeddings e ON e.profile_id = p.id
                """
                if require_face_login:
                    sql += " WHERE p.can_face_login = 1 AND p.linked_username != ''"
                rows = conn.execute(sql).fetchall()

        if not rows:
            return {"matched": False, "confidence": 0.0, "reason": "no_enrolled_profiles"}

        per_profile: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            pkey = r["person_key"]
            vec = np.frombuffer(r["vector_blob"], dtype=np.float32)
            score = cosine_similarity(q, vec)
            entry = per_profile.get(pkey)
            if entry is None:
                entry = {
                    "person_key": pkey,
                    "display_name": r["display_name"],
                    "linked_username": r["linked_username"],
                    "relation": r["relation"],
                    "can_face_login": bool(r["can_face_login"]),
                    "notes": r["notes"],
                    "scores": [],
                }
                per_profile[pkey] = entry
            entry["scores"].append(score)

        ranked = []
        for entry in per_profile.values():
            scores_sorted = sorted(entry["scores"], reverse=True)
            best = scores_sorted[0]
            # Blend top-1 and top-2 when multiple angles exist for robust matching
            blended = (0.75 * best + 0.25 * scores_sorted[1]) if len(scores_sorted) >= 2 else best
            ranked.append((blended, best, entry))

        ranked.sort(key=lambda item: item[0], reverse=True)
        top_blended, top_best, winner = ranked[0]
        second_score = ranked[1][0] if len(ranked) >= 2 else 0.0

        # For biometric login with multiple users enrolled, require clear separation margin
        margin_ok = True
        if require_face_login and len(ranked) >= 2 and (top_blended - second_score) < 0.04:
            margin_ok = False

        continuity_hit = (
            not require_face_login
            and continuity_person_key
            and continuity_threshold is not None
            and winner["person_key"] == str(continuity_person_key)
            and top_blended >= float(continuity_threshold)
            and (len(ranked) < 2 or (top_blended - second_score) >= 0.04)
        )

        if (top_blended >= float(threshold) and margin_ok) or continuity_hit:
            return {
                "matched": True,
                "continuity_match": bool(continuity_hit and top_blended < float(threshold)),
                "person_key": winner["person_key"],
                "display_name": winner["display_name"],
                "linked_username": winner["linked_username"],
                "relation": winner["relation"],
                "can_face_login": winner["can_face_login"],
                "notes": winner["notes"],
                "confidence": round(float(top_blended), 4),
                "best_score": round(float(top_best), 4),
                "second_best_score": round(float(second_score), 4),
            }

        return {
            "matched": False,
            "confidence": round(float(top_blended), 4),
            "best_score": round(float(top_best), 4),
            "second_best_score": round(float(second_score), 4),
            "reason": "ambiguous_match" if not margin_ok else "below_threshold",
        }

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": int(row["id"]),
            "person_key": row["person_key"],
            "display_name": row["display_name"],
            "linked_username": row["linked_username"] or "",
            "relation": row["relation"] or "guest",
            "can_face_login": bool(row["can_face_login"]),
            "notes": row["notes"] or "",
            "sample_count": int(row["sample_count"] or 0),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

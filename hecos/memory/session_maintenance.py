"""
hecos/memory/session_maintenance.py
Maintenance tasks for session management (cleanup, archiving, history limiting).
"""
import sqlite3
from datetime import datetime
from hecos.core.logging import logger
from hecos.memory.session_state import PATH_DB, _ram_sessions
from hecos.memory.session_db import _purge_vault_sessions


def delete_all_sessions(include_archived: bool = False) -> bool:
    """Deletes all ACTIVE sessions (archived are protected unless explicitly selected)."""
    _ram_sessions.clear()
    try:
        conn = sqlite3.connect(PATH_DB)
        cur  = conn.cursor()
        
        if include_archived:
            cur.execute("SELECT id FROM sessions")
        else:
            cur.execute("SELECT id FROM sessions WHERE is_archived = 0")
        active_ids = [r[0] for r in cur.fetchall()]
        if active_ids:
            holders = ",".join("?" for _ in active_ids)
            cur.execute(f"DELETE FROM history WHERE session_id IN ({holders})", active_ids)
            cur.execute(f"DELETE FROM sessions WHERE id IN ({holders})", active_ids)
        
        conn.commit()
        conn.close()

        if active_ids:
            _purge_vault_sessions(active_ids)

        conn2 = sqlite3.connect(PATH_DB)
        conn2.execute("VACUUM")
        conn2.close()
        logger.info("[SESSION] Deleted all active sessions (RAM & DB)")
        return True
    except Exception as e:
        logger.error(f"[SESSION] delete_all_sessions error: {e}")
        return False


def archive_all_sessions() -> bool:
    """Marks all non-pinned, non-RAM normal sessions as archived."""
    try:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn = sqlite3.connect(PATH_DB)
        cur  = conn.cursor()
        cur.execute(
            "UPDATE sessions SET is_archived = 1, updated_at = ? "
            "WHERE is_archived = 0 AND privacy_mode = 'normal' AND COALESCE(is_pinned, 0) = 0",
            (now,),
        )
        conn.commit()
        conn.close()
        logger.info("[SESSION] Archived all unpinned active DB sessions")
        return True
    except Exception as e:
        logger.error(f"[SESSION] archive_all_sessions error: {e}")
        return False


def delete_all_archived_sessions() -> bool:
    """Deletes only sessions that are currently marked as archived."""
    try:
        conn = sqlite3.connect(PATH_DB)
        cur  = conn.cursor()
        cur.execute("SELECT id FROM sessions WHERE is_archived = 1")
        archived_ids = [r[0] for r in cur.fetchall()]
        if not archived_ids:
            return True
        placeholders = ",".join("?" for _ in archived_ids)
        cur.execute(f"DELETE FROM history WHERE session_id IN ({placeholders})", archived_ids)
        cur.execute(f"DELETE FROM sessions WHERE id IN ({placeholders})", archived_ids)
        conn.commit()
        conn.close()
        _purge_vault_sessions(archived_ids)
        conn2 = sqlite3.connect(PATH_DB)
        conn2.execute("VACUUM")
        conn2.close()
        logger.info(f"[SESSION] Deleted {len(archived_ids)} archived DB sessions")
        return True
    except Exception as e:
        logger.error(f"[SESSION] delete_all_archived_sessions error: {e}")
        return False


def wipe_session_messages(session_id: str) -> bool:
    """
    Wipes messages from a session.
    For RAM sessions: clears the messages list.
    For DB sessions: deletes history rows.
    """
    if session_id in _ram_sessions:
        _ram_sessions[session_id]["messages"] = []
        logger.info(f"[SESSION] Wiped RAM messages for session {session_id}")
        return True
    try:
        conn = sqlite3.connect(PATH_DB)
        cur  = conn.cursor()
        cur.execute("DELETE FROM history WHERE session_id = ?", (session_id,))
        conn.commit()
        conn.close()
        logger.info(f"[SESSION] Wiped DB messages for session {session_id}")
        return True
    except Exception as e:
        logger.error(f"[SESSION] wipe_session_messages error: {e}")
        return False


from hecos.memory.session_classify import (
    build_proactive_sql_expr,
    get_history_limits,
    is_auto_titled_session,
)


def _find_empty_auto_session_ids(
    *,
    exclude_session_id: str | None = None,
    include_archived: bool = True,
) -> tuple[list[str], list[str]]:
    """
    Return (active_empty_ids, archived_empty_ids) for auto-titled, unpinned,
    normal DB sessions that contain zero messages.
    Custom-renamed, pinned, and excluded (active) sessions are always spared.
    """
    from hecos.memory.session_crud import _get_session_message_counts

    counts = _get_session_message_counts()
    active_ids: list[str] = []
    archived_ids: list[str] = []
    with sqlite3.connect(PATH_DB) as conn:
        conn.row_factory = sqlite3.Row
        where = "privacy_mode = 'normal' AND COALESCE(is_pinned, 0) = 0"
        if not include_archived:
            where += " AND is_archived = 0"
        rows = conn.execute(f"SELECT id, title, is_archived FROM sessions WHERE {where}").fetchall()
    for row in rows:
        sid = row["id"]
        if exclude_session_id and sid == exclude_session_id:
            continue
        chat_cnt, pro_cnt = counts.get(sid, (0, 0))
        if chat_cnt == 0 and pro_cnt == 0 and is_auto_titled_session(row["title"]):
            if int(row["is_archived"] or 0):
                archived_ids.append(sid)
            else:
                active_ids.append(sid)
    return active_ids, archived_ids


def count_empty_auto_sessions(
    exclude_session_id: str | None = None,
    include_archived: bool = True,
) -> dict:
    """Return counts of safely removable empty auto-titled sessions."""
    try:
        active_ids, archived_ids = _find_empty_auto_session_ids(
            exclude_session_id=exclude_session_id,
            include_archived=include_archived,
        )
        return {
            "active_empty": len(active_ids),
            "archived_empty": len(archived_ids),
            "total_empty": len(active_ids) + len(archived_ids),
        }
    except Exception as e:
        logger.error(f"[SESSION] count_empty_auto_sessions error: {e}")
        return {"active_empty": 0, "archived_empty": 0, "total_empty": 0}


def clean_empty_auto_sessions(
    exclude_session_id: str | None = None,
    include_archived: bool = True,
) -> int:
    """Delete only empty, unpinned, auto-titled normal sessions (spares renamed & active)."""
    try:
        active_ids, archived_ids = _find_empty_auto_session_ids(
            exclude_session_id=exclude_session_id,
            include_archived=include_archived,
        )
        target_ids = active_ids + archived_ids
        if not target_ids:
            return 0
        with sqlite3.connect(PATH_DB) as conn:
            cur = conn.cursor()
            # Chunk deletes to stay well below SQLite's variable limit
            for i in range(0, len(target_ids), 400):
                chunk = target_ids[i:i + 400]
                holders = ",".join("?" for _ in chunk)
                cur.execute(f"DELETE FROM history WHERE session_id IN ({holders})", chunk)
                cur.execute(f"DELETE FROM sessions WHERE id IN ({holders})", chunk)
            conn.commit()
        logger.info(
            f"[SESSION] Cleaned {len(target_ids)} empty auto-titled sessions "
            f"(active={len(active_ids)}, archived={len(archived_ids)})"
        )
        return len(target_ids)
    except Exception as e:
        logger.error(f"[SESSION] clean_empty_auto_sessions error: {e}")
        return 0


def auto_limit_history(
    user_id: str = "admin",
    max_messages: int | None = None,
    max_proactive_messages: int | None = None,
):
    """
    Trims the user's chat history using SEPARATE quotas for normal chat messages
    and proactive/vision messages so high-volume proactive commentary never wipes
    real user conversations.
    """
    try:
        from hecos.memory.brain_interface import _db_path
        cfg_chat, cfg_pro = get_history_limits()
        chat_limit = int(max_messages) if max_messages is not None else cfg_chat
        pro_limit = int(max_proactive_messages) if max_proactive_messages is not None else cfg_pro
        pro_expr, pro_params = build_proactive_sql_expr("model_info")

        db = _db_path(user_id)
        with sqlite3.connect(db, timeout=10) as conn:
            cur = conn.cursor()
            trimmed_chat = 0
            trimmed_pro = 0

            chat_total = cur.execute(
                f"SELECT COUNT(*) FROM history WHERE ({pro_expr}) = 0",
                pro_params,
            ).fetchone()[0]
            if chat_total > chat_limit:
                excess = chat_total - chat_limit
                cur.execute(
                    f"DELETE FROM history WHERE id IN ("
                    f"SELECT id FROM history WHERE ({pro_expr}) = 0 ORDER BY id ASC LIMIT ?)",
                    (*pro_params, excess),
                )
                trimmed_chat = excess

            pro_total = cur.execute(
                f"SELECT COUNT(*) FROM history WHERE ({pro_expr}) = 1",
                pro_params,
            ).fetchone()[0]
            if pro_total > pro_limit:
                excess = pro_total - pro_limit
                cur.execute(
                    f"DELETE FROM history WHERE id IN ("
                    f"SELECT id FROM history WHERE ({pro_expr}) = 1 ORDER BY id ASC LIMIT ?)",
                    (*pro_params, excess),
                )
                trimmed_pro = excess

            if trimmed_chat or trimmed_pro:
                conn.commit()
                logger.debug(
                    f"[SESSION] auto_limit_history: trimmed chat={trimmed_chat}, "
                    f"proactive={trimmed_pro} for '{user_id}' "
                    f"(limits: chat={chat_limit}, proactive={pro_limit})"
                )
    except Exception as e:
        logger.debug(f"[SESSION] auto_limit_history error (non-critical): {e}")

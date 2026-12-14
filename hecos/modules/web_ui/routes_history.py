"""
MODULE: Chat History Routes
DESCRIPTION: Flask blueprint for managing named chat sessions.
             Provides CRUD API for session list, messages, rename, delete, wipe.
"""

import uuid
from flask import Blueprint, jsonify, request
from hecos.core.logging import logger

history_bp = Blueprint("history", __name__)
_SERVER_BOOT_ID = uuid.uuid4().hex[:12]


def _sm():
    """Lazy-load session_manager to avoid circular imports."""
    from hecos.memory import session_manager
    return session_manager


def _pm():
    """Lazy-load privacy_manager."""
    from hecos.core.privacy import privacy_manager
    return privacy_manager


# ──────────────────────────────────────────────────────────────────────────────
# SESSION ENDPOINTS
# ──────────────────────────────────────────────────────────────────────────────

@history_bp.route("/api/chat/sessions", methods=["GET"])
def list_sessions():
    """Returns all saved chat sessions."""
    try:
        show_archived = request.args.get("archived", "0") == "1"
        sessions = _sm().get_sessions(include_archived=show_archived)
        return jsonify({"ok": True, "sessions": sessions})
    except Exception as e:
        logger.error(f"[HISTORY] list_sessions error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/sessions", methods=["POST"])
def create_session():
    """Creates a new chat session. Body: {title?, privacy_mode?}"""
    try:
        data = request.get_json(silent=True) or {}
        title        = data.get("title")
        privacy_mode = _pm().normalize_mode(data.get("privacy_mode", "normal"))
        
        session_id = _sm().create_session(title=title, privacy_mode=privacy_mode)
        # Set the new session as active in the privacy manager
        _pm().set_session(session_id, privacy_mode)
        
        # Notify Presenter about new chat
        try:
            from hecos.core.events import emit
            emit("new_chat", {"session_id": session_id})
        except Exception:
            pass
        
        return jsonify({"ok": True, "session_id": session_id})
    except Exception as e:
        logger.error(f"[HISTORY] create_session error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/sessions/active", methods=["GET"])
def get_active_session():
    """Returns the currently active session ID, mode, and server boot_id."""
    try:
        pm = _pm()
        return jsonify({
            "ok": True,
            "session_id": pm.get_session_id(),
            "mode": pm.get_mode(),
            "boot_id": _SERVER_BOOT_ID,
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/sessions/active", methods=["POST"])
def set_active_session():
    """Activates an existing session. Body: {session_id, privacy_mode?}"""
    try:
        data = request.get_json(silent=True) or {}
        session_id   = data.get("session_id")
        if not session_id:
            return jsonify({"ok": False, "error": "session_id required"}), 400
        
        session = _sm().get_session(session_id)
        if not session:
            return jsonify({"ok": False, "error": "Session not found"}), 404
        
        mode = _pm().normalize_mode(data.get("privacy_mode", session.get("privacy_mode", "normal")))
        _pm().set_session(session_id, mode)
        return jsonify({"ok": True, "session_id": session_id, "mode": mode})
    except Exception as e:
        logger.error(f"[HISTORY] set_active_session error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/sessions/<session_id>/messages", methods=["GET"])
def get_session_messages(session_id):
    """Returns all messages for a given session."""
    try:
        messages = _sm().get_session_messages(session_id)
        return jsonify({"ok": True, "messages": messages, "count": len(messages)})
    except Exception as e:
        logger.error(f"[HISTORY] get_session_messages error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/sessions/<session_id>", methods=["PATCH"])
def rename_session(session_id):
    """Renames a session. Body: {title}"""
    try:
        data = request.get_json(silent=True) or {}
        new_title = data.get("title", "").strip()
        if not new_title:
            return jsonify({"ok": False, "error": "title required"}), 400
        ok = _sm().rename_session(session_id, new_title)
        return jsonify({"ok": ok})
    except Exception as e:
        logger.error(f"[HISTORY] rename_session error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/sessions/all", methods=["DELETE"])
def delete_all_sessions():
    """Deletes all ACTIVE sessions completely."""
    try:
        ok = _sm().delete_all_sessions()
        return jsonify({"ok": ok})
    except Exception as e:
        logger.error(f"[HISTORY] delete_all_sessions error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/sessions/archive-all", methods=["POST"])
def archive_all_sessions():
    """Archives all active sessions."""
    try:
        ok = _sm().archive_all_sessions()
        return jsonify({"ok": ok})
    except Exception as e:
        logger.error(f"[HISTORY] archive_all_sessions error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/sessions/delete-archived", methods=["DELETE"])
def delete_all_archived_sessions():
    """Deletes completely all ARCHIVED sessions."""
    try:
        ok = _sm().delete_all_archived_sessions()
        return jsonify({"ok": ok})
    except Exception as e:
        logger.error(f"[HISTORY] delete_all_archived_sessions error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/sessions/<session_id>/archive", methods=["POST"])
def archive_session(session_id):
    """Archives or restores a session. Body: {archived: bool}"""
    try:
        data = request.get_json(silent=True) or {}
        state = data.get("archived", True)
        ok = _sm().archive_session(session_id, archived=state)
        return jsonify({"ok": ok})
    except Exception as e:
        logger.error(f"[HISTORY] archive_session error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/sessions/<session_id>", methods=["DELETE"])
def delete_session(session_id):
    """Deletes a session and all its messages."""
    try:
        ok = _sm().delete_session(session_id)
        return jsonify({"ok": ok})
    except Exception as e:
        logger.error(f"[HISTORY] delete_session error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/sessions/<session_id>/wipe", methods=["POST"])
def wipe_session(session_id):
    """Wipes messages from a session (auto-wipe mode). Keeps session entry."""
    try:
        ok = _sm().wipe_session_messages(session_id)
        return jsonify({"ok": ok})
    except Exception as e:
        logger.error(f"[HISTORY] wipe_session error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


# ──────────────────────────────────────────────────────────────────────────────
# PRIVACY MODE ENDPOINT
# ──────────────────────────────────────────────────────────────────────────────

@history_bp.route("/api/chat/privacy", methods=["GET"])
def get_privacy():
    """Returns current privacy mode for the active session."""
    try:
        pm = _pm()
        return jsonify({
            "ok": True,
            "mode": pm.get_mode(),
            "is_incognito": pm.is_incognito(),
            "is_auto_wipe": pm.is_auto_wipe(),
            "session_id": pm.get_session_id()
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/privacy", methods=["POST"])
def set_privacy():
    """Sets the privacy mode for the current session. Body: {mode}"""
    try:
        data = request.get_json(silent=True) or {}
        raw_mode = data.get("mode", "normal")
        if raw_mode not in ("normal", "auto_wipe", "incognito"):
            return jsonify({"ok": False, "error": "Invalid mode"}), 400
        pm = _pm()
        mode = pm.normalize_mode(raw_mode)
        session_id = pm.get_session_id() or "default"
        
        # 1. Instruct session_manager to move it between DB/RAM if necessary
        if session_id != "default":
            _sm().change_session_mode(session_id, mode)
            
        # 2. Update privacy tracking
        pm.set_session(session_id, mode)
        return jsonify({"ok": True, "mode": mode})
    except Exception as e:
        logger.error(f"[HISTORY] set_privacy error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/sessions/wipe-all", methods=["POST"])
def wipe_all_sessions():
    """Deletes ALL sessions and their messages."""
    try:
        sessions = _sm().get_sessions()
        for s in sessions:
            _sm().delete_session(s["id"])
        return jsonify({"ok": True, "deleted": len(sessions)})
    except Exception as e:
        logger.error(f"[HISTORY] wipe_all_sessions error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/sessions/wipe-old", methods=["POST"])
def wipe_old_sessions():
    """Deletes messages older than N days (via memory clear_history)."""
    try:
        days = int(request.args.get("days", 30))
        from hecos.memory import clear_history
        ok = clear_history(days=days)
        return jsonify({"ok": ok})
    except Exception as e:
        logger.error(f"[HISTORY] wipe_old_sessions error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


# ──────────────────────────────────────────────────────────────────────────────
# CHAT HISTORY BACKUP / RESTORE
# ──────────────────────────────────────────────────────────────────────────────

@history_bp.route("/api/chat/sessions/backup", methods=["GET"])
def backup_chat_history():
    """
    Exports ALL normal (persisted) sessions and their messages as a JSON backup.
    Query params:
        session_id=<id>   → export only one session (optional)
    """
    from datetime import datetime, timezone
    try:
        sm = _sm()
        sid = request.args.get("session_id")

        if sid:
            # Single-session export
            session = sm.get_session(sid)
            if not session:
                return jsonify({"ok": False, "error": "Session not found"}), 404
            messages = sm.get_session_messages(sid)
            sessions_data = [{**session, "messages": messages}]
        else:
            # Full export: all active + archived normal sessions
            active   = sm.get_sessions(include_archived=False)
            archived = sm.get_sessions(include_archived=True)
            all_sessions = {s["id"]: s for s in active + archived}.values()
            sessions_data = []
            for s in all_sessions:
                msgs = sm.get_session_messages(s["id"])
                sessions_data.append({**s, "messages": msgs})

        return jsonify({
            "ok": True,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "session_count": len(sessions_data),
            "sessions": sessions_data
        })
    except Exception as e:
        logger.error(f"[HISTORY] backup_chat_history error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/sessions/restore", methods=["POST"])
def restore_chat_history():
    """
    Imports sessions and their messages from a JSON backup.
    Body: { sessions: [...], mode: "duplicate" | "replace" }
    mode=replace  → wipes all existing sessions first.
    mode=duplicate → appends (creates new IDs for every session).
    """
    import sqlite3, uuid as _uuid
    from datetime import datetime
    from hecos.memory.session_manager import PATH_DB, _is_ram_mode

    try:
        data = request.get_json(force=True) or {}
        sessions_payload = data.get("sessions", [])
        mode = data.get("mode", "duplicate")

        sm = _sm()

        if mode == "replace":
            sm.delete_all_sessions()

        restored_sessions = 0
        restored_messages = 0

        for s in sessions_payload:
            # Skip RAM-mode sessions from backup (they can't be restored meaningfully)
            if _is_ram_mode(s.get("privacy_mode", "normal")):
                continue

            # Always create a new ID to avoid collisions in duplicate mode
            new_sid = str(_uuid.uuid4())
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            conn = sqlite3.connect(PATH_DB)
            cur  = conn.cursor()
            cur.execute(
                "INSERT OR IGNORE INTO sessions (id, title, created_at, updated_at, privacy_mode, is_incognito, is_archived) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    new_sid,
                    s.get("title", "Restored Session"),
                    s.get("created_at", now),
                    s.get("updated_at", now),
                    "normal",
                    0,
                    int(s.get("is_archived", 0))
                )
            )
            conn.commit()
            conn.close()
            restored_sessions += 1

            # Restore messages into the per-user vault DB
            try:
                try:
                    from flask_login import current_user
                    uid = current_user.username if current_user and current_user.is_authenticated else "admin"
                except Exception:
                    uid = "admin"

                from hecos.memory.brain_interface import _db_path
                import os
                db_path = _db_path(uid)
                if not os.path.exists(db_path):
                    continue

                with sqlite3.connect(db_path) as vconn:
                    vcur = vconn.cursor()
                    for msg in s.get("messages", []):
                        vcur.execute(
                            "INSERT INTO history (timestamp, role, message, session_id) VALUES (?, ?, ?, ?)",
                            (msg.get("timestamp", now), msg.get("role", "user"), msg.get("message", ""), new_sid)
                        )
                    vconn.commit()
                    restored_messages += len(s.get("messages", []))
            except Exception as msg_err:
                logger.error(f"[HISTORY] restore messages error for session {new_sid}: {msg_err}")

        return jsonify({
            "ok": True,
            "restored_sessions": restored_sessions,
            "restored_messages": restored_messages
        }), 201

    except Exception as e:
        logger.error(f"[HISTORY] restore_chat_history error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


# ──────────────────────────────────────────────────────────────────────────────
# SINGLE MESSAGE DELETE / EDIT (Inline Chat Actions)
# ──────────────────────────────────────────────────────────────────────────────

@history_bp.route("/api/chat/messages/delete", methods=["POST"])
def delete_single_message():
    """Deletes a single message from the active session (DB or RAM)."""
    import os
    import sqlite3
    from hecos.memory.session_state import _ram_sessions
    from hecos.memory.brain_interface import _db_path

    try:
        data = request.get_json(silent=True) or {}
        session_id = data.get("session_id") or _pm().get_session_id()
        idx = data.get("index")
        role = data.get("role")
        if role == "ai":
            role = "assistant"
        content = (data.get("content") or "").strip()

        if not session_id:
            return jsonify({"ok": False, "error": "session_id required"}), 400

        # 1. RAM session check
        if session_id in _ram_sessions:
            msgs = _ram_sessions[session_id].get("messages", [])
            if isinstance(idx, int) and 0 <= idx < len(msgs):
                msgs.pop(idx)
                return jsonify({"ok": True, "deleted": True})
            if content:
                for i in range(len(msgs) - 1, -1, -1):
                    m_role = "assistant" if msgs[i].get("role") in ("ai", "assistant") else "user"
                    if (not role or m_role == role) and (msgs[i].get("message") or "").strip() == content:
                        msgs.pop(i)
                        return jsonify({"ok": True, "deleted": True})
            return jsonify({"ok": True, "deleted": False})

        # 2. SQLite DB check
        try:
            from flask_login import current_user
            uid = current_user.username if current_user and current_user.is_authenticated else "admin"
        except Exception:
            uid = "admin"

        db_path = _db_path(uid)
        if not os.path.exists(db_path):
            return jsonify({"ok": True, "deleted": False})

        deleted = False
        with sqlite3.connect(db_path, timeout=15) as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT id, role, message FROM history WHERE session_id = ? ORDER BY id ASC",
                (session_id,)
            )
            rows = cur.fetchall()
            target_id = None

            if isinstance(idx, int) and 0 <= idx < len(rows):
                row_id, row_role, _ = rows[idx]
                norm_row_role = "assistant" if row_role in ("ai", "assistant") else "user"
                if not role or norm_row_role == role:
                    target_id = row_id

            if target_id is None and content:
                for row_id, row_role, row_msg in reversed(rows):
                    norm_row_role = "assistant" if row_role in ("ai", "assistant") else "user"
                    if (not role or norm_row_role == role) and (row_msg or "").strip() == content:
                        target_id = row_id
                        break

            if target_id is not None:
                cur.execute("DELETE FROM history WHERE id = ?", (target_id,))
                conn.commit()
                deleted = True

        return jsonify({"ok": True, "deleted": deleted})
    except Exception as e:
        logger.error(f"[HISTORY] delete_single_message error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/messages/edit", methods=["POST"])
def edit_single_message():
    """Updates the text of a single message in the active session (DB or RAM)."""
    import os
    import sqlite3
    from hecos.memory.session_state import _ram_sessions
    from hecos.memory.brain_interface import _db_path

    try:
        data = request.get_json(silent=True) or {}
        session_id = data.get("session_id") or _pm().get_session_id()
        idx = data.get("index")
        role = data.get("role")
        if role == "ai":
            role = "assistant"
        new_content = (data.get("content") or "").strip()

        if not session_id or not new_content:
            return jsonify({"ok": False, "error": "session_id and content required"}), 400

        if session_id in _ram_sessions:
            msgs = _ram_sessions[session_id].get("messages", [])
            if isinstance(idx, int) and 0 <= idx < len(msgs):
                msgs[idx]["message"] = new_content
                return jsonify({"ok": True, "updated": True})
            return jsonify({"ok": True, "updated": False})

        try:
            from flask_login import current_user
            uid = current_user.username if current_user and current_user.is_authenticated else "admin"
        except Exception:
            uid = "admin"

        db_path = _db_path(uid)
        if not os.path.exists(db_path):
            return jsonify({"ok": True, "updated": False})

        updated = False
        with sqlite3.connect(db_path, timeout=15) as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT id, role FROM history WHERE session_id = ? ORDER BY id ASC",
                (session_id,)
            )
            rows = cur.fetchall()
            if isinstance(idx, int) and 0 <= idx < len(rows):
                row_id, row_role = rows[idx]
                norm_row_role = "assistant" if row_role in ("ai", "assistant") else "user"
                if not role or norm_row_role == role:
                    cur.execute("UPDATE history SET message = ? WHERE id = ?", (new_content, row_id))
                    conn.commit()
                    updated = True

        return jsonify({"ok": True, "updated": updated})
    except Exception as e:
        logger.error(f"[HISTORY] edit_single_message error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


# ──────────────────────────────────────────────────────────────────────────────
# CHAT MESSAGE & CONVERSATION EXPORT (MD / HTML / TXT / JSON + Native OS Dialog)
# ──────────────────────────────────────────────────────────────────────────────

def _build_chat_export(body: dict, *, force_fmt: str | None = None) -> tuple[dict, int]:
    """Shared export builder used by `/api/chat/export` and `/api/chat/export-native`."""
    from hecos.modules.web_ui.chat_export_utils import (
        normalize_export_format,
        render_export_content,
    )

    scope = str(body.get("scope") or "conversation").strip().lower()
    if scope not in ("message", "conversation"):
        scope = "conversation"

    fmt = normalize_export_format(force_fmt or body.get("format") or "md")
    session_id = str(body.get("session_id") or "").strip()
    title = str(body.get("title") or "").strip()
    messages = body.get("messages")
    session_meta: dict = {}

    if not isinstance(messages, list) or not messages:
        if not session_id:
            session_id = _pm().get_session_id()
        if not session_id:
            return {"ok": False, "error": "session_id or messages required"}, 400
        sm = _sm()
        sess = sm.get_session(session_id)
        if not sess:
            return {"ok": False, "error": "Session not found"}, 404
        session_meta = {
            "id": sess.get("id"),
            "title": sess.get("title"),
            "privacy_mode": sess.get("privacy_mode", "normal"),
            "created_at": sess.get("created_at"),
            "updated_at": sess.get("updated_at"),
        }
        if not title:
            title = str(sess.get("title") or "").strip()
        messages = sm.get_session_messages(session_id)
    else:
        if session_id:
            try:
                sess = _sm().get_session(session_id)
                if sess:
                    session_meta = {
                        "id": sess.get("id"),
                        "title": sess.get("title"),
                        "privacy_mode": sess.get("privacy_mode", "normal"),
                    }
                    if not title:
                        title = str(sess.get("title") or "").strip()
            except Exception:
                pass

    res = render_export_content(
        scope=scope,
        title=title or ("Hecos Saved Response" if scope == "message" else "Hecos Conversation"),
        messages=messages,
        fmt=fmt,
        session_meta=session_meta,
        include_meta=bool(body.get("include_meta", True)),
        include_trace=bool(body.get("include_trace", True)),
        include_thinking=bool(body.get("include_thinking", False)),
        ai_only=bool(body.get("ai_only", False)),
    )
    if not res.get("ok"):
        return res, 400
    return res, 200


def _resolve_default_export_dir(explicit_dir: str = "") -> str:
    import os

    cand = str(explicit_dir or "").strip()
    if not cand:
        try:
            import sys as _sys
            cfg_mgr = getattr(_sys, "hecos_config_manager", None)
            wui = (getattr(cfg_mgr, "config", None) or {}).get("plugins", {}).get("WEB_UI", {}) if cfg_mgr else {}
            cand = str(wui.get("chatui_export_default_dir") or "").strip()
        except Exception:
            cand = ""
    if cand and os.path.isdir(cand):
        return cand
    for fallback in (os.path.join(os.path.expanduser("~"), "Downloads"), os.path.join(os.path.expanduser("~"), "Documents")):
        if os.path.isdir(fallback):
            return fallback
    return os.path.expanduser("~")


@history_bp.route("/api/chat/export", methods=["POST"])
def export_chat_content():
    """
    Exports a single message or an entire conversation as `.md`, `.html`, `.txt`, or `.json`.
    Returns JSON by default or attachment download if `?download=1` / `body.download=True`.
    """
    from flask import Response

    try:
        body = request.get_json(silent=True) or {}
        res, status = _build_chat_export(body)
        if not res.get("ok"):
            return jsonify(res), status

        wants_download = (
            request.args.get("download", "0") == "1"
            or bool(body.get("download"))
        )
        if wants_download:
            return Response(
                res["content"].encode("utf-8"),
                status=200,
                mimetype=res["mime"],
                headers={
                    "Content-Disposition": f'attachment; filename="{res["filename"]}"',
                    "Cache-Control": "no-store",
                },
            )
        return jsonify(res), 200
    except Exception as e:
        logger.error(f"[HISTORY] export_chat_content error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@history_bp.route("/api/chat/export-native", methods=["POST"])
def export_chat_native():
    """
    Opens a native OS Save dialog on the host via `pick_native_os_path(mode='save')`
    and writes the formatted single post or full conversation to disk.
    """
    import os
    from hecos.modules.web_ui.chat_export_utils import format_from_filename, normalize_export_format
    from hecos.modules.web_ui.routes_explorer import pick_native_os_path

    try:
        body = request.get_json(silent=True) or {}
        req_fmt = normalize_export_format(body.get("format") or "md")
        res, status = _build_chat_export(body, force_fmt=req_fmt)
        if not res.get("ok"):
            return jsonify(res), status

        all_filters = {
            "md": ["Markdown Document", "*.md"],
            "html": ["Printable HTML Report", "*.html *.htm"],
            "txt": ["Plain Text", "*.txt"],
            "json": ["Structured JSON", "*.json"],
        }
        ordered_keys = [req_fmt] + [k for k in ("md", "html", "txt", "json") if k != req_fmt]
        filetypes = [all_filters[k] for k in ordered_keys] + [["All Files", "*.*"]]

        init_dir = _resolve_default_export_dir(body.get("initialdir", ""))
        scope = str(body.get("scope") or "conversation").strip().lower()
        dialog_title = str(
            body.get("dialog_title")
            or ("Hecos — Save Message / Post" if scope == "message" else "Hecos — Export Conversation")
        )

        chosen_path = pick_native_os_path(
            mode="save",
            title=dialog_title,
            initialdir=init_dir,
            filetypes=filetypes,
            default_name=res["filename"],
            default_ext=req_fmt,
        )
        if not chosen_path:
            return jsonify({"ok": True, "cancelled": True}), 200

        eff_fmt = format_from_filename(chosen_path, fallback=req_fmt)
        if eff_fmt != res["format"]:
            res2, status2 = _build_chat_export(body, force_fmt=eff_fmt)
            if not res2.get("ok"):
                return jsonify(res2), status2
            res = res2

        parent_dir = os.path.dirname(os.path.abspath(chosen_path))
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        with open(chosen_path, "w", encoding="utf-8") as fh:
            fh.write(res["content"])

        return jsonify({
            "ok": True,
            "cancelled": False,
            "path": chosen_path,
            "directory": parent_dir,
            "filename": os.path.basename(chosen_path),
            "format": eff_fmt,
            "message_count": res.get("message_count", 0),
        }), 200
    except Exception as e:
        logger.error(f"[HISTORY] export_chat_native error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500




"""
MODULE: Chat History Export Routes
DESCRIPTION: Standalone chat message/conversation export builders and endpoints
             registered onto history_bp.
"""

from flask import jsonify, request
from hecos.core.logging import logger


def _sm():
    """Lazy-load session_manager cleanly."""
    from hecos.memory import session_manager
    return session_manager


def _pm():
    """Lazy-load privacy_manager cleanly."""
    from hecos.core.privacy import privacy_manager
    return privacy_manager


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


def register_history_export_routes(history_bp) -> None:
    """Attach `/api/chat/export` and `/api/chat/export-native` to history_bp."""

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

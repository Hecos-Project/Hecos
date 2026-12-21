"""
MODULE: Chat Export Formatter Utilities
DESCRIPTION: Clean serialization helpers for exporting single chat messages ("posts")
             or full conversations into Markdown (.md), printable standalone HTML (.html),
             plain text (.txt), and structured JSON (.json).
"""
from __future__ import annotations

from datetime import datetime, timezone
import html as _html
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple


_VALID_FORMATS = ("md", "html", "txt", "json")

_MIME_MAP = {
    "md": "text/markdown;charset=utf-8",
    "html": "text/html;charset=utf-8",
    "txt": "text/plain;charset=utf-8",
    "json": "application/json;charset=utf-8",
}

_THINK_RE = re.compile(r"<think>([\s\S]*?)</think>", re.IGNORECASE)
_HSEARCH_TOKEN_RE = re.compile(r"\[\[H(?:SEARCH|MEDIA):[a-zA-Z0-9_-]+\]\]")
_IMG_TOKEN_RE = re.compile(r"\[\[IMG:([^\]]+)\]\]")

from hecos.modules.web_ui.chat_export_formats import (
    _extract_think_and_clean_body,
    _format_trace_lines,
    _markdown_to_safe_html,
    _normalize_message,
    _parse_model_info,
    _slugify,
    _strip_markdown_to_txt,
    format_from_filename,
    normalize_export_format,
    render_export_content,
    suggest_chat_export_filename,
)


def resolve_active_session_context(
    session_id: Optional[str] = None,
    config: Optional[dict] = None,
) -> Tuple[str, dict]:
    """Resolve current chat session_id and WEB_UI export defaults without Flask."""
    sid = str(session_id or "").strip()
    if not sid:
        try:
            from hecos.core.agent.trace_session import get_active_session
            tsess = get_active_session()
            if tsess and getattr(tsess, "session_id", None):
                sid = str(tsess.session_id).strip()
        except Exception:
            pass
    if not sid:
        try:
            from hecos.core.privacy import privacy_manager
            sid = str(privacy_manager.get_session_id() or "").strip()
        except Exception:
            pass

    cfg = config if isinstance(config, dict) else None
    if cfg is None:
        try:
            import sys as _sys
            mgr = getattr(_sys, "hecos_config_manager", None)
            if mgr is not None and isinstance(getattr(mgr, "config", None), dict):
                cfg = mgr.config
        except Exception:
            pass
    if cfg is None:
        try:
            from hecos.app.config import ConfigManager
            cfg = ConfigManager().config
        except Exception:
            cfg = {}

    wui = (cfg or {}).get("plugins", {}).get("WEB_UI", {}) or {}
    return sid, {
        "default_format": normalize_export_format(wui.get("chatui_export_default_format") or "md"),
        "include_meta": bool(wui.get("chatui_export_include_meta", True)),
        "include_trace": bool(wui.get("chatui_export_include_trace", True)),
        "include_thinking": bool(wui.get("chatui_export_include_thinking", False)),
        "default_dir": str(wui.get("chatui_export_default_dir") or "").strip(),
    }


def resolve_export_target_dir(explicit_dir: str = "", config_dir: str = "") -> str:
    """Resolve destination folder (explicit -> Chat Interface default -> hecos/media/documents)."""
    for cand in (explicit_dir, config_dir):
        clean = str(cand or "").strip()
        if clean:
            os.makedirs(clean, exist_ok=True)
            return os.path.abspath(clean)

    try:
        from hecos.core.constants import MEDIA_DIR
        docs_dir = os.path.join(MEDIA_DIR, "documents")
    except Exception:
        hecos_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        docs_dir = os.path.join(hecos_root, "media", "documents")
    os.makedirs(docs_dir, exist_ok=True)
    return os.path.abspath(docs_dir)


def _ensure_unique_filepath(path: str) -> str:
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    idx = 1
    while idx < 1000:
        cand = f"{stem}_{idx}{ext}"
        if not os.path.exists(cand):
            return cand
        idx += 1
    return path


def save_chat_export_to_disk(
    *,
    scope: str = "message",
    fmt: str = "",
    title: str = "",
    filename: str = "",
    text: str = "",
    ai_only: bool = False,
    session_id: Optional[str] = None,
    config: Optional[dict] = None,
    target_dir: str = "",
) -> Dict[str, Any]:
    """
    Save the last AI post / custom text (`scope='message'`) or full active conversation
    (`scope='conversation'`) to disk using `chat_export_utils` and Chat Interface defaults.
    Used by both `MEMORY__*` LLM tools and `/save_post` / `/export_chat` HDCS commands.
    """
    eff_scope = "message" if str(scope or "").lower() == "message" else "conversation"
    sid, prefs = resolve_active_session_context(session_id=session_id, config=config)

    raw_fname = str(filename or "").strip().strip('"').strip("'")
    explicit_fmt = str(fmt or "").strip()
    if explicit_fmt:
        eff_fmt = normalize_export_format(explicit_fmt)
    elif raw_fname and os.path.splitext(raw_fname)[1]:
        eff_fmt = format_from_filename(raw_fname, fallback=prefs["default_format"])
    else:
        eff_fmt = prefs["default_format"]

    session_meta: Dict[str, Any] = {}
    export_title = str(title or "").strip()
    target_msgs: List[Dict[str, Any]] = []

    if eff_scope == "message" and str(text or "").strip():
        target_msgs = [{"role": "assistant", "raw_content": str(text).strip()}]
        if not export_title:
            first_line = str(text).strip().splitlines()[0].lstrip("#").strip()
            export_title = first_line[:64] or "Hecos Saved Post"
    else:
        if not sid:
            return {
                "ok": False,
                "error": "No active chat session ID found. Pass `text` explicitly when saving outside a chat session.",
            }
        from hecos.memory import session_manager
        sess = session_manager.get_session(sid) or {}
        if sess:
            session_meta = {
                "id": sess.get("id"),
                "title": sess.get("title"),
                "privacy_mode": sess.get("privacy_mode", "normal"),
                "created_at": sess.get("created_at"),
                "updated_at": sess.get("updated_at"),
            }
            if not export_title:
                export_title = str(sess.get("title") or "").strip()

        raw_msgs = session_manager.get_session_messages(sid) or []
        if eff_scope == "message":
            chosen = None
            for msg in reversed(raw_msgs):
                role_val = str(msg.get("role") or "").strip().lower()
                body_val = str(msg.get("message") or msg.get("content") or "").strip()
                if role_val in ("assistant", "ai") and body_val:
                    chosen = msg
                    break
            if not chosen and raw_msgs:
                for msg in reversed(raw_msgs):
                    if str(msg.get("message") or msg.get("content") or "").strip():
                        chosen = msg
                        break
            if not chosen:
                return {
                    "ok": False,
                    "error": "No saved assistant post found in this session yet. Pass `text` explicitly to save content.",
                }
            target_msgs = [chosen]
            if not export_title or export_title == str(sess.get("title") or "").strip():
                body_str, _ = _extract_think_and_clean_body(chosen.get("message") or chosen.get("content") or "")
                first_line = body_str.splitlines()[0].lstrip("#").strip() if body_str else ""
                export_title = first_line[:64] or export_title or "Hecos Saved Post"
        else:
            if not raw_msgs:
                return {"ok": False, "error": "The active conversation has no messages to export yet."}
            target_msgs = raw_msgs

    rendered = render_export_content(
        scope=eff_scope,
        title=export_title or ("Hecos Saved Post" if eff_scope == "message" else "Hecos Conversation"),
        messages=target_msgs,
        fmt=eff_fmt,
        session_meta=session_meta,
        include_meta=prefs["include_meta"],
        include_trace=prefs["include_trace"],
        include_thinking=prefs["include_thinking"],
        ai_only=bool(ai_only) and eff_scope == "conversation",
    )
    if not rendered.get("ok"):
        return rendered

    dest_dir = resolve_export_target_dir(target_dir, prefs["default_dir"])
    if raw_fname and os.path.isabs(raw_fname):
        out_path = os.path.abspath(raw_fname)
        parent = os.path.dirname(out_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        if not os.path.splitext(out_path)[1]:
            out_path = f"{out_path}.{eff_fmt}"
    elif raw_fname:
        safe_name = os.path.basename(raw_fname.replace("\\", "/"))
        safe_name = re.sub(r'[<>:"/|?*]+', "_", safe_name).strip(" .") or rendered["filename"]
        if not os.path.splitext(safe_name)[1]:
            safe_name = f"{safe_name}.{eff_fmt}"
        out_path = _ensure_unique_filepath(os.path.join(dest_dir, safe_name))
    else:
        out_path = _ensure_unique_filepath(os.path.join(dest_dir, rendered["filename"]))

    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(rendered["content"])

    size_bytes = os.path.getsize(out_path)
    norm_path = os.path.normpath(out_path).replace("\\", "/")
    from urllib.parse import quote
    url_path = f"/api/local_file?path={quote(norm_path)}"

    return {
        "ok": True,
        "scope": eff_scope,
        "format": eff_fmt,
        "filename": os.path.basename(out_path),
        "path": out_path,
        "norm_path": norm_path,
        "url_path": url_path,
        "message_count": rendered.get("message_count", 1),
        "size_bytes": size_bytes,
    }


def format_export_result_message(res: Dict[str, Any]) -> str:
    """Build a crisp Markdown confirmation with clickable `/api/local_file` link."""
    if not res or not res.get("ok"):
        return f"❌ Export error: {(res or {}).get('error', 'Unknown error')}"
    size_kb = res.get("size_bytes", 0) / 1024.0
    size_str = f"{size_kb:.1f} KB" if size_kb >= 1.0 else f"{res.get('size_bytes', 0)} B"
    fmt_up = str(res.get("format", "md")).upper()
    kind_lbl = "Post saved" if res.get("scope") == "message" else f"Conversation exported ({res.get('message_count', 0)} messages)"
    return (
        f"✅ **{kind_lbl}** (`{fmt_up}`, {size_str})\n"
        f"- File: [{res['filename']}]({res['url_path']})\n"
        f"- Path: `{res['norm_path']}`"
    )

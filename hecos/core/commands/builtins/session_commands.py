"""
hecos/core/commands/builtins/session_commands.py
Built-in direct commands for chat session management:
  /rename <new title | auto> (aliases: /rinomina, /title, /chatname)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


def _resolve_sid(session_id: Optional[str] = None) -> str:
    if session_id:
        return str(session_id)
    try:
        from hecos.core.privacy import privacy_manager
        sid = privacy_manager.get_session_id()
        if sid:
            return str(sid)
    except Exception:
        pass
    try:
        from hecos.memory.session_crud import get_sessions
        sessions = get_sessions()
        if sessions:
            return str(sessions[0].get("id") or "")
    except Exception:
        pass
    return ""


def _cmd_rename(
    raw_args_str: str = "",
    config=None,
    session_id: Optional[str] = None,
    **kwargs,
) -> str:
    """Rename the active chat session directly or trigger automatic title generation."""
    from hecos.core.chat_title import auto_rename_session_now, rename_session_and_notify
    from hecos.memory.session_crud import get_session

    sid = _resolve_sid(session_id)
    if not sid:
        return "⚠️ No active chat session found."

    arg = (raw_args_str or "").strip()
    if not arg:
        sess = get_session(sid) or {}
        cur = sess.get("title") or "—"
        return (
            f"💬 **Current chat title:** `{cur}`\n\n"
            "**Usage:**\n"
            "- `/rename <new name>` — Rename this chat immediately (zero LLM)\n"
            "- `/rename auto` — Auto-generate a title from the conversation"
        )

    if arg.lower() in ("auto", "ai", "smart", "smart_local", "rigenera", "regenerate"):
        mode_ov = "ai" if arg.lower() == "ai" else ("smart_local" if arg.lower() in ("smart", "smart_local") else None)
        res = auto_rename_session_now(sid, base_config=config, mode_override=mode_ov, force=True)
        if res.get("ok"):
            return f"✅ Chat auto-renamed (`{res.get('source')}`): **`{res.get('title')}`**"
        return f"⚠️ Could not auto-rename chat: {res.get('reason') or res.get('error') or 'empty session'}"

    res = rename_session_and_notify(sid, arg, source="command")
    if res.get("ok"):
        return f"✅ Chat renamed to: **`{res.get('title')}`**"
    return f"⚠️ Could not rename chat: {res.get('error') or 'unknown error'}"


SESSION_COMMANDS: List[Dict[str, Any]] = [
    {
        "id": "rename",
        "aliases": ["/rename", "/rinomina", "/title", "/chatname"],
        "description": "Rename the current chat session immediately (zero LLM) or regenerate its title automatically (/rename auto)",
        "usage": "/rename <new title | auto>",
        "example": "/rename Test foto Urania",
        "icon": "fa-pen",
        "category": "CORE",
        "requires_auth": "any",
        "requires_args": False,
        "save_to_memory": False,
        "_handler": _cmd_rename,
    },
]

"""
hecos/core/copilot/history_store.py
Pure-Python persistent session history store for Hecos Copilot Dock & CLI.
Each context (`general`, `flows`, `netsearch`, ...) keeps its own isolated JSON store
under `hecos/config/data/copilot_history/<context_id>.json`.
"""
from __future__ import annotations

import json
import os
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

_LOCK = threading.RLock()
_HISTORY_DIR = Path(__file__).resolve().parents[2] / "config" / "data" / "copilot_history"
_MAX_SESSIONS_PER_CTX = 40
_MAX_MESSAGES_PER_SESSION = 120
_CTX_RE = re.compile(r"[^a-z0-9_-]+")


def _safe_ctx(context_id: str) -> str:
    cleaned = _CTX_RE.sub("_", str(context_id or "general").strip().lower()).strip("_")
    return cleaned[:40] or "general"


def _ctx_path(context_id: str) -> Path:
    return _HISTORY_DIR / f"{_safe_ctx(context_id)}.json"


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _make_title(messages: List[Dict[str, Any]]) -> str:
    for m in messages:
        if isinstance(m, dict) and str(m.get("role") or "") == "user":
            txt = re.sub(r"\s+", " ", str(m.get("content") or "").strip())
            if txt:
                return txt[:56] + ("..." if len(txt) > 56 else "")
    return "New Session"


def _sanitize_messages(messages: Any) -> List[Dict[str, Any]]:
    if not isinstance(messages, list):
        return []
    out: List[Dict[str, Any]] = []
    for m in messages[-_MAX_MESSAGES_PER_SESSION:]:
        if not isinstance(m, dict):
            continue
        role = str(m.get("role") or "").strip().lower()
        if role not in ("user", "assistant", "system"):
            continue
        content = str(m.get("content") or "")
        entry: Dict[str, Any] = {"role": role, "content": content}
        if isinstance(m.get("meta"), dict):
            entry["meta"] = m["meta"]
        if m.get("ts"):
            entry["ts"] = str(m["ts"])
        out.append(entry)
    return out


def _read_store(context_id: str) -> Dict[str, Any]:
    path = _ctx_path(context_id)
    if not path.exists():
        return {"active_session_id": "", "sessions": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"active_session_id": "", "sessions": []}
        if not isinstance(data.get("sessions"), list):
            data["sessions"] = []
        return data
    except Exception:
        return {"active_session_id": "", "sessions": []}


def _write_store(context_id: str, data: Dict[str, Any]) -> None:
    _HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    path = _ctx_path(context_id)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _session_summary(s: Dict[str, Any]) -> Dict[str, Any]:
    msgs = s.get("messages") or []
    return {
        "id": s.get("id", ""),
        "title": s.get("title") or _make_title(msgs),
        "message_count": len(msgs),
        "created_at": s.get("created_at", ""),
        "updated_at": s.get("updated_at", ""),
    }


def list_sessions(context_id: str) -> Dict[str, Any]:
    cid = _safe_ctx(context_id)
    with _LOCK:
        data = _read_store(cid)
        sessions = data["sessions"]
        active_id = str(data.get("active_session_id") or "")
        active = next((s for s in sessions if s.get("id") == active_id), None)
        if active is None and sessions:
            active = sessions[0]
            active_id = str(active.get("id") or "")
        return {
            "context_id": cid,
            "active_session_id": active_id,
            "active_session": active,
            "sessions": [_session_summary(s) for s in sessions],
        }


def create_session(context_id: str, *, title: str = "") -> Dict[str, Any]:
    cid = _safe_ctx(context_id)
    now = _now_iso()
    sid = f"cp_{uuid.uuid4().hex[:10]}"
    sess: Dict[str, Any] = {
        "id": sid,
        "title": title.strip()[:60] if title else "New Session",
        "created_at": now,
        "updated_at": now,
        "messages": [],
    }
    with _LOCK:
        data = _read_store(cid)
        # Drop any leading empty "New Session" only if already empty to avoid clutter
        data["sessions"] = [s for s in data["sessions"] if (s.get("messages") or [])]
        data["sessions"].insert(0, sess)
        data["sessions"] = data["sessions"][:_MAX_SESSIONS_PER_CTX]
        data["active_session_id"] = sid
        _write_store(cid, data)
    return sess


def get_session(context_id: str, session_id: str, *, activate: bool = True) -> Optional[Dict[str, Any]]:
    cid = _safe_ctx(context_id)
    with _LOCK:
        data = _read_store(cid)
        found = next((s for s in data["sessions"] if s.get("id") == session_id), None)
        if found and activate:
            data["active_session_id"] = session_id
            _write_store(cid, data)
        return found


def save_session_messages(context_id: str, session_id: str, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
    cid = _safe_ctx(context_id)
    clean_msgs = _sanitize_messages(messages)
    now = _now_iso()
    with _LOCK:
        data = _read_store(cid)
        sid = str(session_id or "").strip() or f"cp_{uuid.uuid4().hex[:10]}"
        idx = next((i for i, s in enumerate(data["sessions"]) if s.get("id") == sid), -1)
        if idx >= 0:
            sess = data["sessions"].pop(idx)
            sess["messages"] = clean_msgs
            sess["updated_at"] = now
            sess["title"] = _make_title(clean_msgs)
        else:
            sess = {
                "id": sid,
                "title": _make_title(clean_msgs),
                "created_at": now,
                "updated_at": now,
                "messages": clean_msgs,
            }
        data["sessions"].insert(0, sess)
        data["sessions"] = data["sessions"][:_MAX_SESSIONS_PER_CTX]
        data["active_session_id"] = sid
        _write_store(cid, data)
        return sess


def delete_session(context_id: str, session_id: str) -> Dict[str, Any]:
    cid = _safe_ctx(context_id)
    with _LOCK:
        data = _read_store(cid)
        data["sessions"] = [s for s in data["sessions"] if s.get("id") != session_id]
        if data.get("active_session_id") == session_id:
            data["active_session_id"] = data["sessions"][0]["id"] if data["sessions"] else ""
        _write_store(cid, data)
        return list_sessions(cid)

"""
hecos/core/action_plans/events.py
Unified event broadcaster for Action Plans across WebUI SSE, StateManager, and EventBus.
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Optional


def _infer_plan_required_tags(plan: Optional[Dict[str, Any]], payload_ctrl: Dict[str, Any]) -> List[str]:
    """Infer minimal tool tags needed to execute *plan* without exposing all 200+ tools."""
    tags: List[str] = ["ACTION_PLANS"]
    seen = {"ACTION_PLANS"}

    # Respect preset's explicit custom selection if configured
    sel_mode = str(payload_ctrl.get("tool_selection_mode") or "all").strip().lower()
    if sel_mode == "custom":
        raw_sel = payload_ctrl.get("selected_tools") or []
        if isinstance(raw_sel, (list, tuple, set)):
            for item in raw_sel:
                s = str(item or "").strip()
                tag = s.split("__", 1)[0].strip().upper() if "__" in s else ""
                if tag and tag not in seen:
                    tags.append(tag)
                    seen.add(tag)
        if len(tags) > 1:
            return tags

    if not isinstance(plan, dict):
        return tags

    # Dynamically match known registry tags mentioned inside the plan blueprint or steps
    parts = [str(plan.get("title") or ""), str(plan.get("goal") or ""), str(plan.get("plan_markdown") or "")]
    for st in (plan.get("steps") or []):
        if isinstance(st, dict):
            parts.append(str(st.get("title") or ""))
            parts.append(str(st.get("details") or ""))
            for f in (st.get("files") or []):
                parts.append(str(f or ""))
    blob = " ".join(parts).upper()

    try:
        from hecos.core.llm.prompting.paths import REGISTRY_PATH
        if os.path.exists(REGISTRY_PATH):
            with open(REGISTRY_PATH, "r", encoding="utf-8") as rf:
                reg = json.load(rf)
            for tag in reg.keys():
                t_up = str(tag).strip().upper()
                if not t_up or t_up in seen or t_up in ("MEMORY", "MODELS", "PERSONALITY", "WEB_UI", "HELP"):
                    continue
                if re.search(rf"\b{re.escape(t_up)}\b", blob):
                    tags.append(t_up)
                    seen.add(t_up)
    except Exception:
        pass

    return tags


def activate_scoped_tools_for_turn(
    cfg: Any,
    *,
    reason: str,
    session_id: Optional[str] = None,
    plan: Optional[Dict[str, Any]] = None,
    module_name: str = "ACTION_PLANS",
    required_tags: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Temporarily scope-enable ONLY required tools for this turn when Tools is OFF.

    Never mutates `payload_control['send_tools']`; emits `sys.tools.auto_scoped` on the
    central Event Bus and logs a concise operational entry in Presenter.
    """
    if not isinstance(cfg, dict):
        return None
    pctrl = cfg.get("payload_control") or {}
    if pctrl.get("send_tools", True):
        return None

    # Deduplicate if already scoped in the same turn
    existing_meta = cfg.get("_turn_scoped_tools_meta")
    if isinstance(existing_meta, dict) and existing_meta.get("active"):
        return existing_meta

    if required_tags:
        tags = [str(t).strip().upper() for t in required_tags if str(t).strip()]
    elif reason == "fast_code":
        tags = ["EXECUTOR"]
    elif reason == "execute_plan":
        tags = _infer_plan_required_tags(plan, pctrl)
    else:
        tags = ["ACTION_PLANS"]

    tags = list(dict.fromkeys(tags)) or ["ACTION_PLANS"]
    meta: Dict[str, Any] = {
        "active": True,
        "module": module_name,
        "reason": reason,
        "enabled_tags": tags,
        "previous_send_tools": False,
        "session_id": str(session_id or ""),
    }
    cfg["_turn_scoped_tools"] = tags
    cfg["_turn_scoped_tools_meta"] = meta

    # Localized Presenter message
    tags_label = ", ".join(tags)
    try:
        from hecos.core.i18n import translator as _tr_mod
        is_it = str(getattr(_tr_mod.get_translator(), "language", "en") or "en").lower().startswith("it")
    except Exception:
        is_it = False

    if is_it:
        msg = (
            f"⚙️ {module_name} richiede i tool per questo turno ({reason}): "
            f"attivati temporaneamente solo [{tags_label}]. "
            "Il tuo blocco Tools OFF nei Quick Controls resta invariato."
        )
    else:
        msg = (
            f"⚙️ {module_name} requires tools for this turn ({reason}): "
            f"temporarily enabled only [{tags_label}]. "
            "Your Tools OFF toggle in Quick Controls remains unchanged."
        )

    # 1. Central Hecos Event Bus (Proactive Companion, Flows, listeners)
    try:
        from hecos.core.events import bus as event_bus
        from hecos.core.proactive.events.catalog_system_events import EVT_SYS_TOOLS_AUTO_SCOPED
        event_bus.emit(
            EVT_SYS_TOOLS_AUTO_SCOPED,
            {
                "module": module_name,
                "reason": reason,
                "enabled_tags": tags,
                "previous_send_tools": False,
                "session_id": str(session_id or ""),
                "message": msg,
            },
            source=module_name,
            severity="info",
            offline_safe=True,
        )
    except Exception:
        pass

    # 2. Presenter operational feed (non-intrusive, survives AI response streaming)
    try:
        from hecos.modules.web_ui.extensions.presenter.feed import add_feed_entry
        add_feed_entry("system_info", msg, session_id=session_id or "global", persist=True, force=True)
    except Exception:
        pass

    # 3. Active SSE session (if called mid-turn from natural-language plan detection)
    try:
        from hecos.core.agent.trace_session import get_active_session
        sess = get_active_session()
        if sess is not None and sess.trace_callback is not None:
            sess.trace_callback({"type": "tools_override_state", **meta}, "info")
    except Exception:
        pass

    return meta


def emit_plan_event(event_kind: str, plan: Dict[str, Any]) -> None:
    """Emit structured `action_plan` updates to active chat SSE and global Hecos events."""
    payload: Dict[str, Any] = {
        "type": "action_plan",
        "event": str(event_kind or "updated"),
        "plan_id": plan.get("plan_id"),
        "source_id": plan.get("source_id"),
        "scope": plan.get("scope", "agent"),
        "status": plan.get("status", "running"),
        "plan": plan,
        "ts": time.time(),
    }

    # 1. Active AgentExecutor turn SSE callback (keeps inference watchdog alive too)
    try:
        from hecos.core.agent.trace_session import get_active_session
        sess = get_active_session()
        if sess is not None and sess.trace_callback is not None:
            sess.trace_callback(payload, "info")
        elif sess is not None and sess.state_manager is not None and hasattr(sess.state_manager, "add_event"):
            sess.state_manager.add_event("action_plan", payload)
    except Exception:
        pass

    # 2. Central Hecos event bus (for WebUI extensions, Flows UI, or listeners)
    try:
        from hecos.core.events import emit
        emit("action_plan_updated", payload)
    except Exception:
        pass

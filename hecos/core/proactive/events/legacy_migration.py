"""
hecos/core/proactive/events/legacy_migration.py
Transparent in-memory migration helper converting legacy `context_action` and
hardcoded `generate_image` definitions into the unified dynamic `execution_action`
+ `execution_mode` model. Never loses user customizations on load.
"""
from __future__ import annotations

from typing import Any, Dict


def migrate_legacy_execution_action(data: Dict[str, Any]) -> Dict[str, Any]:
    """Upgrade legacy `generate_image` to generic `/img` slash command."""
    out = dict(data)
    exec_act = str(out.get("execution_action") or "").strip().lower()
    if exec_act == "generate_image":
        params = dict(out.get("execution_params") or {})
        prompt = str(params.get("prompt") or "{text}").strip() or "{text}"
        out["execution_action"] = "run_slash_command"
        out["execution_params"] = {"command": f"/img {prompt}"}
        out.setdefault("execution_mode", "after_append")
    return out


def migrate_legacy_context_action(data: Dict[str, Any]) -> Dict[str, Any]:
    """Translate legacy `context_action` into `execution_action` (`before_context`)."""
    out = migrate_legacy_execution_action(data)
    ctx_act = str(out.get("context_action") or "none").strip().lower()
    if ctx_act in ("", "none"):
        return out

    exec_act = str(out.get("execution_action") or "none").strip().lower()
    a_params = dict(out.get("action_params") or {})

    # Do not overwrite an already-configured modern execution_action
    if exec_act and exec_act != "none":
        out["context_action"] = "none"
        return out

    if ctx_act == "useful_contacts":
        raw_tags = a_params.get("tags_filter")
        tag_str = ", ".join(str(x).strip() for x in raw_tags) if isinstance(raw_tags, list) else str(raw_tags or "")
        out["execution_action"] = "run_module_tool"
        out["execution_mode"] = "before_context"
        out["execution_params"] = {"module": "CONTACTS", "method": "get_emergency_contacts", "args": {"tag": tag_str}}
    elif ctx_act == "contacts_birthdays":
        out["execution_action"] = "run_module_tool"
        out["execution_mode"] = "before_context"
        out["suppress_if_empty"] = True
        out["execution_params"] = {
            "module": "CONTACTS",
            "method": "get_upcoming_birthdays",
            "args": {"upcoming_days": int(a_params.get("upcoming_days", 3))},
        }
    elif ctx_act == "targeted_web_search":
        q = str(a_params.get("query") or "").strip()
        if q:
            out["execution_action"] = "run_module_tool"
            out["execution_mode"] = "before_context"
            out["execution_params"] = {
                "module": "NETSEARCH",
                "method": "web_search",
                "args": {"query": q, "max_results": int(a_params.get("max_results") or 3)},
            }
    elif ctx_act == "system_health":
        out["execution_action"] = "run_module_tool"
        out["execution_mode"] = "before_context"
        out["execution_params"] = {"module": "EXECUTOR", "method": "get_system_health", "args": {}}
    elif ctx_act == "vision_scene_checkin":
        out["execution_action"] = "run_module_tool"
        out["execution_mode"] = "before_context"
        out["suppress_if_empty"] = True
        out["execution_params"] = {"module": "WEBCAM", "method": "scene_checkin", "args": {}}
    # interactive_question simply uses llm_directive + templates

    out["context_action"] = "none"
    return out

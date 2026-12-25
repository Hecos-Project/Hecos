"""
hecos/core/proactive/actions/targets_registry.py
Dynamic discovery of installed execution targets for the Proactive Event Editor:
  1. Direct Slash Commands (`CommandRegistry` — 380+ Core & HPM commands)
  2. Installed Module Tools (`hecos/core/registry.json` + optional parameter schemas)
  3. Installed Hecos Flows (`storage.list_flows()` when Flows is installed)
Zero hardcoded module or command lists.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional


def _discover_slash_commands(config: Optional[Dict[str, Any]] = None) -> tuple[List[Dict[str, str]], List[Dict[str, Any]]]:
    try:
        from hecos.core.commands.registry import get_registry
        cr = get_registry(config=config)
        raw_cmds = cr.get_all() or []
    except Exception:
        return [], []

    commands: List[Dict[str, Any]] = []
    mod_set: Dict[str, str] = {}
    for c in raw_cmds:
        if not isinstance(c, dict):
            continue
        aliases = c.get("aliases") or []
        primary = str(aliases[0] if aliases else f"/{c.get('id', '')}").strip()
        if not primary.startswith("/"):
            continue
        mod = str(c.get("plugin_tag") or c.get("category") or "CORE").strip().upper()
        mod_set.setdefault(mod, mod)
        commands.append({
            "id": str(c.get("id") or primary.lstrip("/")),
            "module": mod,
            "alias": primary,
            "aliases": [str(a) for a in aliases[:6]],
            "description": str(c.get("description") or "").strip(),
            "usage": str(c.get("usage") or primary).strip(),
            "example": str(c.get("example") or "").strip(),
            "requires_args": bool(c.get("requires_args")),
            "args_schema": dict(c.get("args_schema") or {}) if isinstance(c.get("args_schema"), dict) else {},
        })

    commands.sort(key=lambda x: (x["module"], x["alias"]))
    modules = [{"id": k, "label": k} for k in sorted(mod_set.keys())]
    return modules, commands


def _discover_module_tools() -> tuple[List[Dict[str, str]], List[Dict[str, Any]]]:
    try:
        from hecos.core.system.module_loader import REGISTRY_PATH
        if not REGISTRY_PATH or not os.path.isfile(REGISTRY_PATH):
            return [], []
        with open(REGISTRY_PATH, "r", encoding="utf-8") as f:
            reg = json.load(f) or {}
    except Exception:
        return [], []

    # Optional rich parameter schema enrichment (best-effort)
    param_hints: Dict[str, Dict[str, Any]] = {}
    try:
        from hecos.core.system.module_loader import get_tools_schema
        for item in (get_tools_schema() or []):
            fn = item.get("function") if isinstance(item, dict) else None
            if not isinstance(fn, dict):
                continue
            fname = str(fn.get("name") or "")
            props = (fn.get("parameters") or {}).get("properties") or {}
            req = set((fn.get("parameters") or {}).get("required") or [])
            if fname and isinstance(props, dict):
                param_hints[fname] = {
                    "params": sorted(props.keys()),
                    "required": sorted(req),
                    "sample": {k: ("{text}" if k in ("prompt", "text", "query", "message") else "") for k in props.keys()},
                }
    except Exception:
        pass

    tools: List[Dict[str, Any]] = []
    mod_set: Dict[str, str] = {}
    for mod_tag, mod_info in sorted(reg.items()):
        if not isinstance(mod_info, dict):
            continue
        cmds = mod_info.get("commands") or {}
        if not isinstance(cmds, dict) or not cmds:
            continue
        tag_up = str(mod_tag).strip().upper()
        mod_set.setdefault(tag_up, tag_up)
        for method_name, method_desc in sorted(cmds.items()):
            # Filter internal slash-command wrappers (already listed under Direct Slash Commands)
            if str(method_name).startswith("slash_") or str(method_name).startswith("_"):
                continue
            full_name = f"{tag_up}__{method_name}"
            hint = param_hints.get(full_name) or {}
            tools.append({
                "module": tag_up,
                "method": str(method_name),
                "full_name": full_name,
                "description": str(method_desc or "").strip(),
                "params": list(hint.get("params") or []),
                "required": list(hint.get("required") or []),
                "sample": dict(hint.get("sample") or {}),
            })

    modules = [{"id": k, "label": k} for k in sorted(mod_set.keys())]
    return modules, tools


def _discover_flows() -> tuple[bool, List[Dict[str, Any]]]:
    try:
        from hecos.modules.flows.core_logic import storage
        raw = storage.list_flows() or []
        flows = [
            {
                "id": str(fl.get("id") or ""),
                "name": str(fl.get("name") or fl.get("id") or ""),
                "description": str(fl.get("description") or ""),
                "group": str(fl.get("group") or ""),
            }
            for fl in raw
            if isinstance(fl, dict) and fl.get("id")
        ]
        flows.sort(key=lambda x: x["name"].lower())
        return True, flows
    except Exception:
        return False, []


def list_execution_targets(config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Return dynamic lists of installed slash commands, module tools, and Flows."""
    cmd_mods, commands = _discover_slash_commands(config=config)
    tool_mods, tools = _discover_module_tools()
    flows_installed, flows = _discover_flows()
    return {
        "command_modules": cmd_mods,
        "commands": commands,
        "tool_modules": tool_mods,
        "tools": tools,
        "flows_installed": flows_installed,
        "flows": flows,
    }

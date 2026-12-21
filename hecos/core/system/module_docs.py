"""
MODULE: Plugin Docs & Runtime Tool Assembly
DESCRIPTION: Coordinates dynamic AI function calling catalog/schema generation
and re-exports guide/documentation & schema helpers for compatibility:
  - module_guide.py: terminal capability summary & dynamic F1 guide
  - module_tool_schemas.py: method introspection, sanitization & selection helpers
"""

import json

from .module_guide import (
    generate_dynamic_guide,
    get_formatted_capabilities,
)
from .module_state import (
    _lazy_llm_callable,
    _lazy_plugins_paths,
    _lazy_tool_schemas,
    _loaded_plugins,
)
from .module_tool_schemas import (
    _annotation_to_json_type,
    _apply_docs_overrides,
    _build_builtin_core_author_tool,
    _build_builtin_night_mode_tool,
    _build_builtin_system_tool,
    _ensure_registry_populated,
    _extract_module_tools,
    _is_tool_selected,
    _load_registry_metadata_by_tag,
    _parse_tool_docstring,
    _parse_tool_selection,
    _resolve_plugins_cfg,
    _sanitize_tool_schema,
)

__all__ = [
    "_annotation_to_json_type",
    "_apply_docs_overrides",
    "_build_builtin_core_author_tool",
    "_build_builtin_system_tool",
    "_ensure_registry_populated",
    "_extract_module_tools",
    "_is_tool_selected",
    "_load_registry_metadata_by_tag",
    "_parse_tool_docstring",
    "_parse_tool_selection",
    "_resolve_plugins_cfg",
    "_sanitize_tool_schema",
    "generate_dynamic_guide",
    "get_available_tools_catalog",
    "get_formatted_capabilities",
    "get_tools_schema",
]

_PLAN_ONLY_BLOCKED_MUTATING = {
    "EXECUTOR__write_file",
    "EXECUTOR__patch_file",
    "EXECUTOR__run_aider_task",
    "EXECUTOR__delete_file",
    "EXECUTOR__move_path",
    "EXECUTOR__create_dir",
    "EXECUTOR__start_app",
    "EXECUTOR__stop_app",
    "EXECUTOR__git_restore",
    "EXECUTOR__execute_shell_command",
    "EXECUTOR__run_python_code",
    "IMAGE_GEN__generate_image",
    "ACTION_PLANS__update_step",
    "ACTION_PLANS__complete_plan",
}

_ACTION_PLAN_TRIGGER_PREFIXES = (
    "EXECUTOR__",
    "CODER__",
    "IMAGE_GEN__",
    "NETSEARCH__",
    "DOCS__",
    "DRIVE__",
    "FLOWS__",
    "BROWSER__",
    "PC_AUTOMATION__",
)


def get_available_tools_catalog(config=None):
    """
    Build a live, dynamic catalog of all currently installed/active LLM-callable
    modules and their tools (including dormant lazy plugins via _lazy_tool_schemas).
    Used by Quick Config (Soul Forge) to populate granular per-chat/per-preset tool selectors.
    """
    _ensure_registry_populated()
    _plugins_cfg = _resolve_plugins_cfg(config)
    registry_by_tag = _load_registry_metadata_by_tag()

    modules_out = []

    def _finalize_module_entry(
        tag,
        schemas,
        is_lazy,
        loaded_in_ram,
        source_override=None,
        name_override=None,
        desc_override=None,
    ):
        if not schemas:
            return
        _apply_docs_overrides(schemas)

        reg = registry_by_tag.get(tag, {})
        mod_id = reg.get("id") or tag.lower()
        mod_name = name_override or reg.get("name") or mod_id.replace("_", " ").title()
        mod_desc = desc_override or reg.get("description") or ""
        mod_source = source_override or reg.get("source") or ("hpm" if tag in _lazy_plugins_paths else "core")

        tools_meta = []
        mod_chars = 0
        for tool in schemas:
            func = tool.get("function", tool)
            fname = func.get("name", "")
            if not fname:
                continue
            fdesc = func.get("description", "")
            params_obj = func.get("parameters", {}) or {}
            props = params_obj.get("properties", {}) or {}
            required = params_obj.get("required", []) or []

            t_chars = len(json.dumps(tool, ensure_ascii=False))
            mod_chars += t_chars
            short_method = fname.split("__", 1)[1] if "__" in fname else fname
            tools_meta.append({
                "name": fname,
                "method": short_method,
                "description": fdesc,
                "params": list(props.keys()),
                "required": list(required),
                "chars": t_chars,
                "est_tokens": max(1, round(t_chars / 4)),
            })

        if not tools_meta:
            return

        tools_meta.sort(key=lambda t: t["name"])
        modules_out.append({
            "tag": tag,
            "id": mod_id,
            "name": mod_name,
            "description": mod_desc,
            "source": mod_source,
            "is_lazy": bool(is_lazy),
            "loaded_in_ram": bool(loaded_in_ram),
            "tool_count": len(tools_meta),
            "chars": mod_chars,
            "est_tokens": max(1, round(mod_chars / 4)),
            "tools": tools_meta,
        })

    # 1. Currently loaded plugins in RAM (core + awakened lazy plugins)
    seen_tags = set()
    for tag, module in list(_loaded_plugins.items()):
        if not _plugins_cfg.get(tag, {}).get("llm_callable", True):
            continue
        seen_tags.add(tag)
        schemas = _sanitize_tool_schema(_extract_module_tools(tag, module))
        reg = registry_by_tag.get(tag, {})
        is_lazy = bool(reg.get("lazy_load", False) or tag in _lazy_plugins_paths)
        _finalize_module_entry(tag, schemas, is_lazy=is_lazy, loaded_in_ram=True)

    # 2. Dormant lazy plugins (schemas cached in _lazy_tool_schemas during scan)
    for tag, lazy_schemas in list(_lazy_tool_schemas.items()):
        if tag in seen_tags:
            continue
        if not _lazy_llm_callable.get(tag, True):
            continue
        if not _plugins_cfg.get(tag, {}).get("llm_callable", True):
            continue
        schemas = _sanitize_tool_schema(lazy_schemas or [])
        _finalize_module_entry(tag, schemas, is_lazy=True, loaded_in_ram=False)

    # 3. Built-in SYSTEM inspection tool
    _finalize_module_entry(
        "SYSTEM",
        [_build_builtin_system_tool()],
        is_lazy=False,
        loaded_in_ram=True,
        source_override="builtin",
        name_override="System Inspection",
        desc_override="Inspect installed Hecos modules and capability cards.",
    )

    modules_out.sort(key=lambda m: (0 if not m["is_lazy"] else 1, m["tag"]))
    total_tools = sum(m["tool_count"] for m in modules_out)
    total_chars = sum(m["chars"] for m in modules_out)

    return {
        "modules": modules_out,
        "total_modules": len(modules_out),
        "total_tools": total_tools,
        "total_chars": total_chars,
        "total_est_tokens": max(1, round(total_chars / 4)) if total_chars else 0,
    }


def _resolve_action_plan_context(config):
    """Resolve turn-level Action Plans flags and any active session pending plan."""
    is_plan_only_turn = False
    is_execute_or_fast_code = False
    is_explicit_ap_turn = False
    ap_mode = "manual"
    active_session_id = ""
    has_pending_session_plan = False
    ap_cfg = {}

    try:
        from hecos.core.action_plans import get_action_plan_manager, get_action_plans_config

        ap_cfg = get_action_plans_config(raw_config=config)
        ap_mode = str(ap_cfg.get("plan_mode") or "manual").strip().lower()
        if isinstance(config, dict):
            is_execute_or_fast_code = bool(config.get("_turn_execute_plan") or config.get("_turn_fast_code"))
            is_plan_only_turn = bool(config.get("_turn_plan_only") or config.get("_turn_revise_plan_id")) or (
                not is_execute_or_fast_code and ap_mode == "plan_only"
            )
            is_explicit_ap_turn = bool(
                is_plan_only_turn
                or is_execute_or_fast_code
                or config.get("_turn_allow_action_plan")
            )
            active_session_id = str(config.get("_session_id") or config.get("session_id") or "").strip()

        if not active_session_id:
            try:
                from hecos.core.agent.trace_session import get_active_session
                _ts = get_active_session()
                active_session_id = str(getattr(_ts, "session_id", "") or "").strip() if _ts else ""
            except Exception:
                active_session_id = ""

        if active_session_id and ap_mode not in ("off", "manual"):
            pending_ap = get_action_plan_manager().resolve_plan(source_id=active_session_id)
            if pending_ap and str(pending_ap.get("status") or "").lower() in ("awaiting_approval", "draft", "running"):
                has_pending_session_plan = True
    except Exception:
        ap_cfg = {}

    return ap_cfg, ap_mode, is_plan_only_turn, is_execute_or_fast_code, is_explicit_ap_turn, has_pending_session_plan


def _inject_fast_code_executor_tools(tools_list, plugins_cfg, config):
    """Ensure EXECUTOR tools are exposed on explicit /fastcode turns without dropping other tools."""
    is_fast_code_only = bool(isinstance(config, dict) and config.get("_turn_fast_code"))
    if not is_fast_code_only or not plugins_cfg.get("EXECUTOR", {}).get("llm_callable", True):
        return
    existing_exec = {
        (t.get("function") or t).get("name", "")
        for t in tools_list
        if (t.get("function") or t).get("name", "").startswith("EXECUTOR__")
    }
    if existing_exec:
        return

    exec_schemas = []
    if "EXECUTOR" in _loaded_plugins:
        exec_schemas = _sanitize_tool_schema(_extract_module_tools("EXECUTOR", _loaded_plugins["EXECUTOR"]))
    elif "EXECUTOR" in _lazy_tool_schemas:
        exec_schemas = _sanitize_tool_schema(_lazy_tool_schemas.get("EXECUTOR") or [])
    tools_list.extend(exec_schemas)


def _maybe_append_action_plan_tools(
    tools_list,
    plugins_cfg,
    mode,
    ap_cfg,
    ap_mode,
    is_plan_only_turn,
    is_execute_or_fast_code,
    is_explicit_ap_turn,
    has_pending_session_plan,
):
    """Auto-expose ACTION_PLANS tools when triggered by turn flags, pending plans, or preset rules."""
    if "ACTION_PLANS" not in _loaded_plugins or not plugins_cfg.get("ACTION_PLANS", {}).get("llm_callable", True):
        return
    try:
        should_expose_ap = bool(is_explicit_ap_turn or (ap_mode not in ("off", "manual") and has_pending_session_plan))
        if not should_expose_ap and mode == "custom" and ap_mode != "off":
            if (
                ap_cfg.get("enabled", True)
                and ap_mode in ("auto", "confirm", "plan_only")
                and ap_cfg.get("expose_tools_in_custom_presets", True)
            ):
                existing_names_check = {(t.get("function") or t).get("name", "") for t in tools_list}
                should_expose_ap = any(n.startswith(_ACTION_PLAN_TRIGGER_PREFIXES) for n in existing_names_check)

        if should_expose_ap and (ap_mode != "off" or is_plan_only_turn or is_execute_or_fast_code):
            existing_names = {(t.get("function") or t).get("name", "") for t in tools_list}
            _ap_skip = {"ACTION_PLANS__update_step", "ACTION_PLANS__complete_plan"} if is_plan_only_turn else set()
            for ap_tool in _sanitize_tool_schema(_extract_module_tools("ACTION_PLANS", _loaded_plugins["ACTION_PLANS"])):
                ap_name = (ap_tool.get("function") or ap_tool).get("name", "")
                if ap_name and ap_name not in existing_names and ap_name not in _ap_skip:
                    tools_list.append(ap_tool)
                    existing_names.add(ap_name)
    except Exception:
        pass


def get_tools_schema(payload_control=None, config=None):
    """
    Scans loaded class-based plugins (and explicitly selected lazy plugins in custom mode)
    and generates a list of tools in the JSON Schema format expected by LiteLLM / OpenAI.
    """
    _ensure_registry_populated()
    _plugins_cfg = _resolve_plugins_cfg(config)
    mode, selected_set, wildcard_tags = _parse_tool_selection(payload_control)

    (
        ap_cfg,
        ap_mode,
        is_plan_only_turn,
        is_execute_or_fast_code,
        is_explicit_ap_turn,
        has_pending_session_plan,
    ) = _resolve_action_plan_context(config)

    if mode == "custom" and not selected_set and not wildcard_tags and not (is_plan_only_turn or is_execute_or_fast_code):
        return None

    tools_list = []

    # 1. Loaded plugins in RAM
    for tag, module in list(_loaded_plugins.items()):
        if not _plugins_cfg.get(tag, {}).get("llm_callable", True):
            continue

        # Ecosystem Self-Awareness gate: respect awareness.yaml / Global Preset enabled toggle
        if tag == "AWARENESS":
            try:
                from hecos.core.agent.module_awareness.config import resolve_effective_awareness_config
                if not resolve_effective_awareness_config(config).enabled:
                    continue
            except Exception:
                pass

        # Action Plans gate: in 'manual' or 'off' mode, NEVER advertise ACTION_PLANS__*
        # unless explicitly invoked for this turn (/plan, Plan First, Execute Plan, Revise Plan).
        if tag == "ACTION_PLANS" and ap_mode in ("off", "manual") and not is_explicit_ap_turn:
            continue

        extracted = _sanitize_tool_schema(_extract_module_tools(tag, module))
        if mode == "custom":
            for tool in extracted:
                fname = tool.get("function", {}).get("name", "")
                if _is_tool_selected(fname, tag, mode, selected_set, wildcard_tags):
                    tools_list.append(tool)
        else:
            tools_list.extend(extracted)

    # 2. Dormant lazy plugins explicitly selected in custom mode (JIT-loaded on invoke)
    if mode == "custom":
        for tag, lazy_schemas in list(_lazy_tool_schemas.items()):
            if tag in _loaded_plugins or not _lazy_llm_callable.get(tag, True):
                continue
            if not _plugins_cfg.get(tag, {}).get("llm_callable", True):
                continue
            for tool in _sanitize_tool_schema(lazy_schemas or []):
                fname = tool.get("function", {}).get("name", "")
                if _is_tool_selected(fname, tag, mode, selected_set, wildcard_tags):
                    tools_list.append(tool)

    # 3. Built-in SYSTEM inspection & runtime control tools
    if _is_tool_selected("SYSTEM__describe_module", "SYSTEM", mode, selected_set, wildcard_tags):
        tools_list.append(_build_builtin_system_tool())
    if _is_tool_selected("SYSTEM__night_mode", "SYSTEM", mode, selected_set, wildcard_tags):
        tools_list.append(_build_builtin_night_mode_tool())

    if mode == "custom" and not tools_list and not (is_plan_only_turn or is_execute_or_fast_code):
        return None

    if is_plan_only_turn:
        tools_list = [
            t for t in tools_list
            if (t.get("function") or t).get("name", "") not in _PLAN_ONLY_BLOCKED_MUTATING
        ]

    _inject_fast_code_executor_tools(tools_list, _plugins_cfg, config)
    _maybe_append_action_plan_tools(
        tools_list,
        _plugins_cfg,
        mode,
        ap_cfg,
        ap_mode,
        is_plan_only_turn,
        is_execute_or_fast_code,
        is_explicit_ap_turn,
        has_pending_session_plan,
    )

    _apply_docs_overrides(tools_list)
    tools_list.append(_build_builtin_core_author_tool())

    return tools_list if tools_list else None

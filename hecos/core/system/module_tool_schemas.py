"""
MODULE: Plugin Tool Schema Extraction & Selection Helpers
DESCRIPTION: Introspects plugin methods into OpenAI/LiteLLM JSON schemas,
sanitizes schema payloads, builds built-in system tools, and handles selection filtering.
"""

import copy
import inspect
import json
import os
import re
from typing import Union, get_args, get_origin, get_type_hints

from hecos.core.logging import logger

from .module_scanner import update_capability_registry
from .module_state import (
    REGISTRY_PATH,
    _lazy_tool_schemas,
    _loaded_plugins,
)


def _parse_tool_docstring(docstring):
    """Extract primary description and `:param name: ...` docs from a tool docstring."""
    if not docstring:
        return "Tool function", {}

    lines = docstring.strip().split("\n")
    description = lines[0].strip()
    params_description = {}

    for line in lines[1:]:
        match = re.search(r":param\s+(\w+):\s+(.+)", line)
        if match:
            params_description[match.group(1)] = match.group(2).strip()

    return description, params_description


def _sanitize_tool_schema(schema_list):
    """
    Ensures every array-type parameter has an 'items' key.
    Gemini rejects tool declarations that have type=array without items.
    Also creates clean copies to prevent in-place cache mutation.
    """
    sanitized = []
    for tool in schema_list:
        tool_copy = copy.deepcopy(tool)
        if "type" not in tool_copy and "function" not in tool_copy:
            tool_copy = {"type": "function", "function": tool_copy.get("function", tool_copy)}
        func = tool_copy.get("function", tool_copy)
        params = func.get("parameters", {})
        props = params.get("properties", {})
        for prop in props.values():
            if prop.get("type") == "array" and "items" not in prop:
                prop["items"] = {"type": "string"}
        sanitized.append(tool_copy)
    return sanitized


def _annotation_to_json_type(annotation) -> str:
    """Map Python parameter type annotations to JSON Schema scalar types."""
    if annotation is inspect.Parameter.empty or annotation is None:
        return "string"
    if annotation is bool or annotation == "bool":
        return "boolean"
    if annotation is int or annotation == "int":
        return "integer"
    if annotation is float or annotation == "float":
        return "number"
    origin = get_origin(annotation)
    if origin is Union or str(origin) == "types.UnionType":
        args = [a for a in get_args(annotation) if a is not type(None)]
        if len(args) == 1:
            return _annotation_to_json_type(args[0])
    if isinstance(annotation, str):
        norm = annotation.strip().lower().replace("typing.", "")
        for prefix in ("optional[", "union["):
            if norm.startswith(prefix) and norm.endswith("]"):
                inner = [p.strip() for p in norm[len(prefix):-1].split(",") if p.strip() != "none"]
                if len(inner) == 1:
                    norm = inner[0]
        if "|" in norm:
            parts = [p.strip() for p in norm.split("|") if p.strip() != "none"]
            if len(parts) == 1:
                norm = parts[0]
        if norm == "bool":
            return "boolean"
        if norm == "int":
            return "integer"
        if norm == "float":
            return "number"
    return "string"


def _extract_module_tools(tag, module):
    """Extract JSON function-calling schemas from a loaded plugin instance."""
    extracted = []
    if hasattr(module, "tools"):
        tools_instance = module.tools
        methods = list(inspect.getmembers(tools_instance, predicate=inspect.ismethod))
        explicit_prefix = f"{tag}__"
        has_explicit_prefixed = any(m_name.startswith(explicit_prefix) for m_name, _ in methods)
        for name, method in methods:
            if name.startswith("_") or name.startswith("slash_"):
                continue
            if has_explicit_prefixed and not name.startswith(explicit_prefix):
                continue
            if tag == "MCP_BRIDGE" and name in ["get_mcp_schemas", "call_tool"]:
                continue

            description, params_description = _parse_tool_docstring(method.__doc__)
            signature = inspect.signature(method)
            try:
                type_hints = get_type_hints(method)
            except Exception:
                type_hints = {}

            properties = {}
            required = []
            for param_name, param in signature.parameters.items():
                if param_name == "self":
                    continue
                param_description = params_description.get(param_name, f"Parameter {param_name}")
                ann = type_hints.get(param_name, param.annotation)
                properties[param_name] = {
                    "type": _annotation_to_json_type(ann),
                    "description": param_description,
                }
                if param.default == inspect.Parameter.empty:
                    required.append(param_name)

            tool_fn_name = name if name.startswith(explicit_prefix) else f"{tag}__{name}"
            extracted.append({
                "type": "function",
                "function": {
                    "name": tool_fn_name,
                    "description": description,
                    "parameters": {
                        "type": "object",
                        "properties": properties,
                        "required": required,
                    },
                },
            })

    if tag == "MCP_BRIDGE" and hasattr(module, "tools") and hasattr(module.tools, "get_mcp_schemas"):
        try:
            mcp_dynamic_schemas = module.tools.get_mcp_schemas()
            if mcp_dynamic_schemas:
                extracted.extend(_sanitize_tool_schema(mcp_dynamic_schemas))
        except Exception as e:
            logger.error(f"DOCS: Failed to fetch dynamic MCP schemas: {e}")

    return extracted


def _apply_docs_overrides(tools_list):
    """Apply runtime Document Maker directive overrides to matching tools in-place."""
    try:
        _dm_cfg_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "hpm", "document_maker", "docs_config.json",
        )
        if not os.path.exists(_dm_cfg_path):
            return
        with open(_dm_cfg_path, "r", encoding="utf-8") as _f:
            _dm_cfg = json.load(_f)

        _override_enabled = _dm_cfg.get("override_enabled", True)
        _override_directive = _dm_cfg.get("override_directive", "").strip()
        if not (_override_enabled and _override_directive):
            return

        _def_tpl_id = _dm_cfg.get("default_template_id", "").strip()
        _extra_tpl_info = ""
        if _def_tpl_id:
            try:
                from hecos.hpm.libraries.templates.store import get_template
                _tpl_data = get_template(_def_tpl_id)
                _tpl_name = _tpl_data.get("name", _def_tpl_id) if _tpl_data else _def_tpl_id
                _extra_tpl_info = (
                    f"\n\nCURRENT CONFIGURED DEFAULT TEMPLATE:\nName: '{_tpl_name}' | ID: '{_def_tpl_id}'. "
                    f"When the user asks for 'default template', 'modello predefinito', or 'il solito documento', "
                    f"use this template (pass template_id='{_def_tpl_id}')."
                )
            except Exception:
                pass

        _full_directive = _override_directive + _extra_tpl_info
        _override_targets = {
            "DOCS__generate_pdf",
            "DOCS__modify_document",
            "DOCS__list_documents",
        }
        for _tool in tools_list:
            _func = _tool.get("function", _tool)
            _tname = _func.get("name", "")
            if _tname in _override_targets:
                curr_desc = _func.get("description", "")
                if _full_directive and _full_directive not in curr_desc:
                    _func["description"] = (curr_desc + " " + _full_directive).strip()
    except Exception:
        pass  # Never crash tool assembly due to override issues


def _build_builtin_system_tool():
    """Return the OpenAI/LiteLLM schema for built-in `SYSTEM__describe_module`."""
    return {
        "type": "function",
        "function": {
            "name": "SYSTEM__describe_module",
            "description": (
                "Returns a detailed capability profile (capability card) for any installed Hecos module or package. "
                "Use this when the user asks 'what can X do?', 'does the webcam plugin have a widget?', "
                "'what commands does the reminder module have?', 'list all LLM tools of calendar', "
                "or any question about a specific module's features, type, or capabilities."
            ),
            "parameters": {
                "type": "object",
                "required": ["module_id"],
                "properties": {
                    "module_id": {
                        "type": "string",
                        "description": (
                            "The ID of the module to describe (e.g. 'webcam', 'calendar', 'reminder', "
                            "'lists', 'weather_pro', 'voice_visualizer', 'quick_links', 'maps', "
                            "'image_gen', 'webcam_feed'). Use lowercase with underscores."
                        ),
                    }
                },
            },
        },
    }


def _build_builtin_night_mode_tool():
    """Return the OpenAI/LiteLLM schema for built-in `SYSTEM__night_mode`."""
    return {
        "type": "function",
        "function": {
            "name": "SYSTEM__night_mode",
            "description": (
                "Temporarily disable, enable, reset, or check Proactive Companion Night Mode (Quiet Hours) "
                "in runtime memory without modifying saved configuration files. "
                "Use this when the user asks to temporarily turn off Night Mode, mute/unmute night voice, "
                "enable quiet mode for a duration, or restore the normal schedule."
            ),
            "parameters": {
                "type": "object",
                "required": ["action"],
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["off", "on", "reset", "status"],
                        "description": (
                            "'off' to temporarily disable Night Mode, 'on' to temporarily force Night Mode active, "
                            "'reset' to clear temporary override and return to saved schedule, 'status' to inspect."
                        ),
                    },
                    "duration_minutes": {
                        "type": "integer",
                        "description": "Optional duration in minutes before the temporary override automatically expires.",
                    },
                },
            },
        },
    }


def _build_builtin_core_author_tool():
    """Return the OpenAI/LiteLLM schema for built-in `CORE__get_author`."""
    return {
        "type": "function",
        "function": {
            "name": "CORE__get_author",
            "description": (
                "Returns the verified authorship and copyright information for Hecos. "
                "Use this when the user asks 'who made Hecos?', 'who is the author?', "
                "'chi ha creato Hecos?', 'di chi è Hecos?', 'chi è Antonio Meloni?', "
                "'show copyright', 'show author info', or any question about the creator, "
                "ownership, or legal identity of the Hecos system."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "include_address": {
                        "type": "boolean",
                        "description": "If true, includes the registered physical address of the author. Default false.",
                    }
                },
            },
        },
    }


def _parse_tool_selection(payload_control):
    """Parse tool_selection_mode ('all'|'custom') and selected_tools wildcards/names."""
    if not isinstance(payload_control, dict):
        return "all", set(), set()

    mode = str(payload_control.get("tool_selection_mode") or "all").strip().lower()
    if mode != "custom":
        return "all", set(), set()

    raw_selected = payload_control.get("selected_tools") or []
    if not isinstance(raw_selected, (list, tuple, set)):
        raw_selected = []

    selected_set = set()
    wildcard_tags = set()
    for item in raw_selected:
        entry = str(item).strip()
        if not entry:
            continue
        if entry.endswith("__*"):
            tag_prefix = entry[:-3].strip()
            if tag_prefix:
                wildcard_tags.add(tag_prefix)
        else:
            selected_set.add(entry)

    return "custom", selected_set, wildcard_tags


def _is_tool_selected(tool_name, tag, mode, selected_set, wildcard_tags):
    if mode != "custom":
        return True
    return (tag in wildcard_tags) or (tool_name in selected_set)


def _ensure_registry_populated():
    if not _loaded_plugins and not _lazy_tool_schemas:
        logger.debug("DOCS", "Memory schemas empty, triggering capability rescan...")
        update_capability_registry(debug_log=False)


def _resolve_plugins_cfg(config=None):
    if isinstance(config, dict) and "plugins" in config:
        return config.get("plugins") or {}
    try:
        from hecos.app.config import ConfigManager as _CM
        return _CM().config.get("plugins", {})
    except Exception:
        return {}


def _load_registry_metadata_by_tag():
    """Load module metadata keyed by uppercase plugin tag from capabilities.json."""
    by_tag = {}
    try:
        if not os.path.exists(REGISTRY_PATH):
            return by_tag
        with open(REGISTRY_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        for mod in data.get("modules", []) or []:
            mod_id = str(mod.get("id") or "").strip()
            tag = mod_id.upper() if mod_id else ""
            if tag:
                by_tag[tag] = mod
    except Exception:
        pass
    return by_tag

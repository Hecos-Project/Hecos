"""
hecos/core/processing/tool_call_parser.py
Tag mappings and native structured LLM tool-call parser extracted from tool_dispatcher.py.
"""

import json
from typing import Any, List, Tuple

from hecos.core.logging import logger


# Blacklist of tags to ignore

BLACKLIST = ["titolo", "anima", "regole", "database", "status", "tag", "block"]



# Mapping for generic tags to the correct module

TAG_MAPPING = {

    "terminal": "system",

    "cmd": "system",

    "instruction": "system",

    "open": "system",

    "notepad": "system",

    "chrome": "system",

    "visual studio": "system",

    "sillytavern": "system",

    "desktop": "system",

    "download": "system",

    "documents": "system",

    "core": "drive",

    "plugins": "drive",

    "memory": "drive",

    "personality": "drive",

    "logs": "drive",

    "config": "drive",

    "main": "drive",

    # Legacy fallbacks

    "terminale": "system",

    "istruzione": "system",

    "apri": "system",

    "documenti": "drive",

}





def _extract_native_tool_calls(raw_response: Any) -> Tuple[List[Tuple], bool]:

    """Extracts function/tool calls from structured LLM response objects."""

    tool_calls = getattr(raw_response, 'tool_calls', None)

    if not tool_calls and isinstance(raw_response, dict):

        tool_calls = raw_response.get('tool_calls')



    single_call = getattr(raw_response, 'function_call', None)

    if not tool_calls and single_call:

        tool_calls = [single_call] if not isinstance(single_call, list) else single_call



    is_tool_call_object = bool(tool_calls)

    tags_found: List[Tuple] = []



    if is_tool_call_object:

        logger.info("[PROCESSOR] Native Function Calling detected.")

        for call in tool_calls:

            f_obj = getattr(call, 'function', None) or getattr(call, 'function_call', None)

            if not f_obj and isinstance(call, dict):

                f_obj = call.get('function') or call.get('function_call')



            if not f_obj:

                continue



            f_name = getattr(f_obj, 'name', '') if not isinstance(f_obj, dict) else f_obj.get('name', '')

            f_args_raw = getattr(f_obj, 'arguments', '{}') if not isinstance(f_obj, dict) else f_obj.get('arguments', '{}')

            tag = None
            method = None

            try:
                args = f_args_raw if isinstance(f_args_raw, dict) else json.loads(f_args_raw)
            except Exception:
                args = {}

            if "__" in f_name:
                tag, method = f_name.split("__", 1)
            else:
                clean_name = f_name.strip().lower()
                # 1. Check if args wraps the method, e.g. {"generate_image": {"prompt": "..."}}
                if isinstance(args, dict):
                    for k, v in list(args.items()):
                        if isinstance(v, dict):
                            method = k
                            args = v
                            tag = clean_name
                            break
                        elif k.lower() in ("params", "arguments", "parameters", "input") and isinstance(v, dict):
                            args = v

                # 2. Known standard module/method mappings if not yet resolved
                if not method or not tag:
                    KNOWN_METHODS = {
                        "generate_image": ("image_gen", "generate_image"),
                        "probe_providers": ("image_gen", "probe_providers"),
                        "check_local_status": ("image_gen", "check_local_status"),
                        "web_search": ("netsearch", "web_search"),
                        "deep_search": ("netsearch", "deep_search"),
                        "search": ("netsearch", "web_search"),
                        "take_photo": ("webcam", "take_snapshot"),
                        "take_snapshot": ("webcam", "take_snapshot"),
                        "desktop_screenshot": ("webcam", "desktop_screenshot"),
                        "add_event": ("calendar", "add_event"),
                        "list_events": ("calendar", "list_events"),
                        "add_item": ("lists", "add_item"),
                        "get_items": ("lists", "get_items"),
                        "set_reminder": ("reminder", "set_reminder"),
                        "describe_module": ("system", "describe_module"),
                    }
                    if clean_name in KNOWN_METHODS:
                        tag, method = KNOWN_METHODS[clean_name]
                    elif clean_name in ("image_gen", "image_generator", "imagen"):
                        tag = "image_gen"
                        method = "generate_image"
                    elif clean_name in ("netsearch", "search_engine", "websearch"):
                        tag = "netsearch"
                        method = "web_search"
                    elif clean_name in ("webcam", "camera"):
                        tag = "webcam"
                        method = "take_snapshot"
                    else:
                        # Dynamic introspection fallback from get_tools_schema
                        try:
                            from hecos.core.system.module_docs import get_tools_schema
                            for t in get_tools_schema():
                                fn = t.get("function", {}).get("name", "")
                                if "__" in fn:
                                    t_tag, t_method = fn.split("__", 1)
                                    if clean_name == t_method.lower():
                                        tag, method = t_tag, t_method
                                        break
                                    elif clean_name == t_tag.lower():
                                        tag, method = t_tag, t_method
                                        break
                        except Exception:
                            pass

            if tag and method:
                call_id = getattr(call, 'id', None) if not isinstance(call, dict) else call.get('id')
                tags_found.append((tag.lower(), args, "function_call", method, call_id))
            else:
                logger.debug("PROCESSOR", f"Unknown function format: {f_name}")

    return tags_found, is_tool_call_object

"""
hecos/core/processing/tool_dispatcher.py
Orchestrates tool extraction and execution from AI responses.
Delegates limit checks to tool_limits.py, runtime guards/tracing to tool_guards.py,
and execution to tool_invoker.py.
"""

import json
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from hecos.core.processing.parsers.json_fallback_parser import JsonFallbackParser
from hecos.core.processing.parsers.legacy_tag_parser import LegacyTagParser
from hecos.core.processing.parsers.reasoning_parser import ReasoningParser
from hecos.core.processing.tool_call_parser import (
    BLACKLIST,
    TAG_MAPPING,
    _extract_native_tool_calls,
)
from hecos.core.processing.tool_guards import (
    check_runtime_plan_guards,
    finish_tool_trace,
    is_execution_aborted,
    start_tool_trace,
    update_tool_trace_method,
)
from hecos.core.processing.tool_invoker import (
    build_missing_plugin_result,
    execute_core_tool,
    execute_mcp_tool,
    execute_plugin_tool,
    execute_slash_command,
    execute_system_tool,
)
from hecos.core.processing.tool_limits import (
    NUMBER_WORDS,
    build_image_limit_exceeded_result,
    get_requested_image_limit,
    is_image_tool_call,
    update_image_turn_counters,
)

# Backward-compatible aliases for internal helpers
_handle_system_tool = execute_system_tool
_handle_core_tool = execute_core_tool
_update_image_turn_counters = update_image_turn_counters


def _extract_base_text(raw_response: Any) -> str:
    if isinstance(raw_response, dict):
        return raw_response.get("content", "") or ""
    if not isinstance(raw_response, str):
        return getattr(raw_response, "content", "") or ""
    return raw_response


def _resolve_tag_module(original_tag: str, action_or_args: Any, method_name: Optional[str]) -> Optional[str]:
    module_to_call = original_tag
    if original_tag == "tag" and not method_name and isinstance(action_or_args, str):
        clean_action = action_or_args.strip().lower()
        for keyword, module in TAG_MAPPING.items():
            if keyword in clean_action:
                module_to_call = module
                break
        else:
            return None
    if module_to_call in BLACKLIST:
        return None
    return module_to_call


def _dispatch_single_tool(
    tag_info: Tuple,
    current_config: dict,
    sm: Any,
    image_limit: int,
    images_already_done: int,
    tool_results: List[Dict[str, Any]],
) -> int:
    original_tag, action_or_args, _, method_name = tag_info[:4]
    call_id = tag_info[4] if len(tag_info) > 4 else f"call_{int(time.time())}"

    module_to_call = _resolve_tag_module(original_tag, action_or_args, method_name)
    if module_to_call is None:
        return images_already_done

    guard_res = check_runtime_plan_guards(module_to_call, method_name, call_id, current_config)
    if guard_res is not None:
        tool_results.append(guard_res)
        return images_already_done

    is_image_call = is_image_tool_call(original_tag, action_or_args, module_to_call, method_name)
    if is_image_call and images_already_done >= image_limit:
        tool_results.append(build_image_limit_exceeded_result(call_id, original_tag, image_limit, sm=sm))
        return images_already_done

    tool_step = start_tool_trace(original_tag, module_to_call, method_name, action_or_args)
    resolved_method_for_trace = method_name
    prev_results_count = len(tool_results)

    try:
        if original_tag == "direct_command":
            res_dict, images_already_done = execute_slash_command(
                action_or_args, call_id, current_config, is_image_call, image_limit, images_already_done, sm=sm
            )
            tool_results.append(res_dict)
            return images_already_done

        if module_to_call.upper() == "SYSTEM":
            res_sys = execute_system_tool(method_name, action_or_args, call_id, current_config)
            if res_sys is not None:
                tool_results.append({"id": call_id, "output": str(res_sys), "tag": "SYSTEM"})
            return images_already_done

        if module_to_call.upper() == "CORE":
            res_core = execute_core_tool(method_name, action_or_args, call_id)
            if res_core is not None:
                tool_results.append({"id": call_id, "output": str(res_core), "tag": "CORE"})
            return images_already_done

        from hecos.core.system import module_loader
        if not module_loader.get_active_tags():
            logger.info("[PROCESSOR] Plugin registry empty; performing lazy initialization...")
            module_loader.update_capability_registry(current_config, debug_log=False)

        mcp_res = execute_mcp_tool(module_to_call, method_name, action_or_args, call_id)
        if mcp_res is not None:
            tool_results.append(mcp_res)
            return images_already_done

        plugin_obj = module_loader.get_plugin_module(module_to_call.upper(), legacy=False)
        is_legacy_oop = False
        if not plugin_obj:
            plugin_obj = module_loader.get_plugin_module(module_to_call.upper(), legacy=True)
            if plugin_obj:
                is_legacy_oop = True
                logger.debug("PROCESSOR", f"Found legacy OOP plugin for {module_to_call}")
        else:
            logger.debug("PROCESSOR", f"Found native plugin for {module_to_call}")

        if plugin_obj:
            res_dict, resolved_method, images_already_done = execute_plugin_tool(
                plugin_obj=plugin_obj,
                is_legacy_oop=is_legacy_oop,
                module_to_call=module_to_call,
                method_name=method_name,
                action_or_args=action_or_args,
                call_id=call_id,
                is_image_call=is_image_call,
                image_limit=image_limit,
                images_already_done=images_already_done,
                sm=sm,
            )
            tool_results.append(res_dict)
            if resolved_method and resolved_method != method_name:
                resolved_method_for_trace = resolved_method
                if not method_name:
                    update_tool_trace_method(tool_step, module_to_call, resolved_method, action_or_args)
        else:
            missing_res, images_already_done = build_missing_plugin_result(
                module_to_call, call_id, is_image_call, image_limit, images_already_done, sm=sm
            )
            tool_results.append(missing_res)
    finally:
        finish_tool_trace(tool_step, module_to_call, resolved_method_for_trace, tool_results, prev_results_count)

    return images_already_done


def extract_and_execute_tools(
    raw_response: Any,
    current_config: dict,
    sm: Any = None,
) -> Tuple[bool, List[Dict[str, Any]], str, Optional[str]]:
    """
    Analyzes raw response, detects tools/tags, executes them, and returns results.
    Returns: (tools_called: bool, tool_results: list, base_text: str, think_block: str | None)
    """
    if isinstance(raw_response, str) and raw_response.startswith("⚠️"):
        logger.debug("PROCESSOR", "Ignoring internal HECOS error message for tag processing")
        return False, [], raw_response, None

    tags_found, is_tool_call_object = _extract_native_tool_calls(raw_response)
    base_text, think_block = ReasoningParser.extract_reasoning(_extract_base_text(raw_response))
    logger.debug("PROCESSOR", f"Processing text for tags: '{base_text[:200]}...'")

    if current_config.get("disable_tools", False):
        logger.debug("PROCESSOR", "Tools execution disabled by config. Returning text response.")
        return False, [], base_text, think_block

    pctrl = (current_config.get("payload_control") or {}) if isinstance(current_config, dict) else {}
    allow_direct_slash = bool(pctrl.get("send_slash_commands", True))
    allow_native_tools = bool(pctrl.get("send_tools", True))

    malformed_inline_calls: List[str] = []
    if not is_tool_call_object:
        if allow_native_tools:
            base_text, think_block, malformed_inline_calls = JsonFallbackParser.parse_with_diagnostics(
                base_text, tags_found, think_block
            )
        LegacyTagParser.parse(base_text, raw_response, tags_found)
        base_text = re.sub(r"<tool_response>[\s\S]*?(?:</tool_response>|$)", "", base_text, flags=re.IGNORECASE).strip()

    if not allow_direct_slash and tags_found:
        tags_found = [t for t in tags_found if t[0] != "direct_command"]
    if not allow_native_tools and tags_found:
        tags_found = [t for t in tags_found if t[0] == "direct_command"]

    if not tags_found and not malformed_inline_calls:
        return False, [], base_text, think_block

    tool_results: List[Dict[str, Any]] = []
    image_limit = getattr(sm, "requested_image_limit", 1) if sm else 1
    images_already_done = getattr(sm, "total_images_in_turn", 0) if sm else 0

    for tag_info in tags_found:
        if is_execution_aborted(sm):
            logger.warning("[PROCESSOR] Tool execution aborted by user / newer turn.")
            break
        images_already_done = _dispatch_single_tool(
            tag_info, current_config, sm, image_limit, images_already_done, tool_results
        )

    if malformed_inline_calls:
        tool_results.append({
            "id": f"malformed_{int(time.time())}",
            "output": (
                f"[PROCESSOR ERROR] Malformed or truncated inline <tool_call> JSON dropped: "
                f"{', '.join(malformed_inline_calls)}. "
                "Your JSON broke on unescaped characters or exceeded output token budget. "
                "Write ONE concise file per turn with EXECUTOR__write_file, or delegate multi-file generation to EXECUTOR__run_aider_task."
            ),
            "tag": "EXECUTOR",
            "action": "malformed_tool_call",
        })

    return bool(tool_results), tool_results, base_text, think_block

"""
hecos/core/agent/hallucination_guards.py
Facade for intent checks and anti-hallucination guards across Image Gen,
NetSearch, Streaming, Executor, Messenger, Awareness, Reminder, Lists, Weather Pro, and Mermaid.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from hecos.core.agent.guards import (
    _FILE_CLAIM_RE,
    _IMAGE_GEN_INTENT_RE,
    _NEGATIVE_FILE_CLAIM_RE,
    _NETSEARCH_REQUEST_RE,
    _WEB_SEARCH_EXCLUSION_RE,
    _WRITE_EXECUTOR_ACTIONS,
    _has_nonexistent_file_uri,
    _is_image_only_user_request,
    append_verified_file_links,
    are_executor_write_tools_enabled,
    are_image_gen_tools_enabled,
    are_messenger_tools_enabled,
    are_netsearch_tools_enabled,
    check_executor_guard,
    check_image_gen_guard,
    check_lists_guard,
    check_mermaid_guard,
    check_messenger_guard,
    check_netsearch_guard,
    check_reminder_guard,
    check_stream_guard,
    check_vision_guard,
    check_weather_pro_guard,
    detect_unexecuted_file_claim,
    detect_unexecuted_messenger_claim,
    detect_unexecuted_netsearch_request,
    detect_unexecuted_vision_request,
    are_webcam_tools_enabled,
    emit_missing_image_gen_warning,
    extract_verified_files_from_results,
    get_messenger_unexecuted_guard_message,
    get_netsearch_unexecuted_guard_message,
    is_executor_anti_hallucination_enabled,
    is_uninstalled_image_gen_request,
)

__all__ = [
    "is_uninstalled_image_gen_request",
    "emit_missing_image_gen_warning",
    "are_image_gen_tools_enabled",
    "check_image_gen_guard",
    "are_netsearch_tools_enabled",
    "detect_unexecuted_netsearch_request",
    "get_netsearch_unexecuted_guard_message",
    "are_webcam_tools_enabled",
    "detect_unexecuted_vision_request",
    "check_vision_guard",
    "are_messenger_tools_enabled",
    "detect_unexecuted_messenger_claim",
    "get_messenger_unexecuted_guard_message",
    "extract_verified_files_from_results",
    "are_executor_write_tools_enabled",
    "is_executor_anti_hallucination_enabled",
    "detect_unexecuted_file_claim",
    "append_verified_file_links",
    "_FILE_CLAIM_RE",
    "_NEGATIVE_FILE_CLAIM_RE",
    "_WRITE_EXECUTOR_ACTIONS",
    "_IMAGE_GEN_INTENT_RE",
    "_NETSEARCH_REQUEST_RE",
    "_WEB_SEARCH_EXCLUSION_RE",
    "_is_image_only_user_request",
    "_has_nonexistent_file_uri",
    "is_llm_error_response",
    "evaluate_plain_text_guards",
]

_LLM_ERROR_PREFIXES = ("⚠️", "❌", "⛔", "🔌", "🔑", "🚫", "[SYSTEM")


def is_llm_error_response(text: Optional[str]) -> bool:
    """Return True if text is a system/LLM error notice rather than a real model completion."""
    stripped = str(text or "").lstrip()
    return bool(stripped and stripped.startswith(_LLM_ERROR_PREFIXES))


def evaluate_plain_text_guards(
    *,
    user_text: str,
    raw_response: Any,
    extracted_text: Optional[str],
    accumulated_tool_results: List[Dict[str, Any]],
    current_cfg: Optional[dict],
    iteration: int,
    max_iterations: int,
    retries_state: Dict[str, int],
    images: Optional[List[Any]] = None,
    agent_context: Optional[List[Dict[str, Any]]] = None,
    image_gen_failed: bool = False,
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Evaluate streaming, Vision/Webcam, Executor, NetSearch, Messenger, Ecosystem Awareness,
    Reminder, Lists, Weather Pro, and Mermaid anti-hallucination guards when a turn produced plain text.
    Mutates `retries_state` counters in place.
    Returns `(guard_prompt_to_retry, step_trace_preview, unverified_file_notice)`.
    """
    if is_llm_error_response(extracted_text):
        return None, None, None

    vision_hit = check_vision_guard(
        user_text,
        extracted_text,
        accumulated_tool_results,
        current_cfg,
        iteration,
        max_iterations,
        retries_state,
        images=images,
        agent_context=agent_context,
    )
    if vision_hit:
        return vision_hit[0], vision_hit[1], None

    stream_hit = check_stream_guard(
        extracted_text, accumulated_tool_results, iteration, max_iterations, retries_state
    )
    if stream_hit:
        return stream_hit[0], stream_hit[1], None

    igen_hit = check_image_gen_guard(
        user_text,
        extracted_text,
        accumulated_tool_results,
        current_cfg,
        iteration,
        max_iterations,
        retries_state,
        images=images,
        image_gen_failed=image_gen_failed,
    )
    if igen_hit:
        return igen_hit[0], igen_hit[1], None

    exec_retry, exec_trace, unverified_file_notice = check_executor_guard(
        user_text=user_text,
        raw_response=raw_response,
        extracted_text=extracted_text,
        accumulated_tool_results=accumulated_tool_results,
        current_cfg=current_cfg,
        iteration=iteration,
        max_iterations=max_iterations,
        retries_state=retries_state,
    )
    if exec_retry:
        return exec_retry, exec_trace, None

    net_hit = check_netsearch_guard(
        user_text, extracted_text, accumulated_tool_results, current_cfg,
        iteration, max_iterations, retries_state,
    )
    if net_hit:
        return net_hit[0], net_hit[1], None

    msg_retry, msg_trace, unverified_file_notice = check_messenger_guard(
        user_text, extracted_text, accumulated_tool_results, current_cfg,
        iteration, max_iterations, retries_state, unverified_file_notice,
    )
    if msg_retry:
        return msg_retry, msg_trace, None

    try:
        from hecos.core.agent.module_awareness.guards import evaluate_ecosystem_and_live_action_guards
        aw_guard_msg, aw_trace_preview = evaluate_ecosystem_and_live_action_guards(
            user_text=user_text,
            extracted_text=extracted_text,
            accumulated_tool_results=accumulated_tool_results,
            current_cfg=current_cfg,
            iteration=iteration,
            max_iterations=max_iterations,
            retries_state=retries_state,
        )
        if aw_guard_msg:
            return aw_guard_msg, aw_trace_preview, None
    except Exception as _awg_err:
        logger.debug(f"[AGENT] Awareness guard check skipped: {_awg_err}")

    for guard_fn in (check_reminder_guard, check_lists_guard, check_weather_pro_guard, check_mermaid_guard):
        hit = guard_fn(
            user_text, extracted_text, accumulated_tool_results, current_cfg,
            iteration, max_iterations, retries_state,
        )
        if hit:
            return hit[0], hit[1], None

    return None, None, unverified_file_notice

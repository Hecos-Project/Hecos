"""
hecos/core/llm/backends/ollama_direct.py
Direct HTTP communication with Ollama /v1/chat/completions and /api/chat.
Preserves reasoning/thinking fields, supports native & fallback tool calling,
and monitors GPU residency. Delegates transport, message adaptation, and VRAM
telemetry to `hecos.core.llm.backends.ollama_helpers`.

NOTE on think parameter:
  - /v1/chat/completions does NOT honor think=false (Ollama limitation as of 2024)
  - /api/chat DOES honor think=false at root level
  - When think=False or runner options are requested, we route to /api/chat
    and normalize the response format.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict

from hecos.core.llm.backends.ollama_helpers import (
    HIST_STREAM_BADGE_RE as _HIST_STREAM_BADGE_RE,
    OllamaAbortedError as _OllamaAbortedError,
    SyntheticAssistantMessage,
    _SyntheticCall,
    emit_streaming_heartbeat as _emit_streaming_heartbeat,
    evict_other_resident_models as _evict_other_resident_models,
    normalize_messages_for_ollama as _normalize_messages_for_ollama,
    post_json_cancellable as _post_json_cancellable,
    post_ollama_chat_stream_cancellable as _post_ollama_chat_stream_cancellable,
    record_usage_and_vram as _record_usage_and_vram,
    resolve_active_cancel_event as _resolve_active_cancel_event,
    rewrite_assistant_stream_badges as _rewrite_assistant_stream_badges,
    to_native_ollama_messages as _to_native_ollama_messages,
)
from hecos.core.logging.logger import (
    debug as zlog_debug,
    error as zlog_error,
    info as zlog_info,
)

__all__ = [
    "_OllamaAbortedError",
    "_resolve_active_cancel_event",
    "_post_json_cancellable",
    "_emit_streaming_heartbeat",
    "_post_ollama_chat_stream_cancellable",
    "_SyntheticCall",
    "SyntheticAssistantMessage",
    "_to_native_ollama_messages",
    "_HIST_STREAM_BADGE_RE",
    "_rewrite_assistant_stream_badges",
    "_normalize_messages_for_ollama",
    "_evict_other_resident_models",
    "_call_api_chat",
    "execute_ollama_direct",
]

_NAME_PREFIX_RE = re.compile(r"^(HECOS|Hecos|hecos)\s*:\s*", re.IGNORECASE)
_FALLBACK_TC_RE = re.compile(r'\{[^{}]*"tool_calls"\s*:\s*\[.*?\]\s*\}', re.DOTALL)


def _call_api_chat(ollama_base: str, ollama_body_v1: Dict[str, Any], params: Dict[str, Any]) -> Dict[str, Any]:
    """
    Calls /api/chat (Ollama native format) and normalizes response to OpenAI-like format.
    Used when think=False or runner options (num_ctx, num_gpu) are required.
    """
    api_chat_url = f"{ollama_base}/api/chat"

    native_body: Dict[str, Any] = {
        "model": ollama_body_v1.get("model", ""),
        "messages": _to_native_ollama_messages(ollama_body_v1.get("messages", [])),
        "stream": False,
    }
    if "think" in ollama_body_v1 and ollama_body_v1.get("think") is not None:
        native_body["think"] = ollama_body_v1["think"]

    native_opts = dict(ollama_body_v1.get("options") or {})
    if "temperature" in ollama_body_v1 and "temperature" not in native_opts:
        native_opts["temperature"] = ollama_body_v1["temperature"]
    if "top_p" in ollama_body_v1 and "top_p" not in native_opts:
        native_opts["top_p"] = ollama_body_v1["top_p"]
    if "keep_alive" in native_opts:
        native_body["keep_alive"] = native_opts.pop("keep_alive")
    if native_opts:
        native_body["options"] = native_opts

    if ollama_body_v1.get("tools"):
        native_body["tools"] = ollama_body_v1["tools"]

    zlog_debug(
        "LiteLLM",
        f"[OLLAMA-DIRECT] /api/chat (streaming NDJSON) with think={ollama_body_v1.get('think')} model={native_body['model']}",
    )
    native_data = _post_ollama_chat_stream_cancellable(
        api_chat_url,
        native_body,
        timeout=float(params.get("timeout", 900) or 900),
    )

    native_msg = native_data.get("message", {})
    return {
        "choices": [{
            "message": {
                "role": native_msg.get("role", "assistant"),
                "content": native_msg.get("content", ""),
                "reasoning": native_msg.get("thinking", ""),
                "tool_calls": native_msg.get("tool_calls"),
            },
            "finish_reason": "stop" if native_data.get("done") else None,
        }],
        "usage": {
            "prompt_tokens": native_data.get("prompt_eval_count", 0),
            "completion_tokens": native_data.get("eval_count", 0),
            "total_tokens": native_data.get("prompt_eval_count", 0) + native_data.get("eval_count", 0),
        },
    }


def _retry_without_thinking(
    ollama_base: str,
    ollama_body: Dict[str, Any],
    params: Dict[str, Any],
    reasoning: str,
) -> str:
    """Retry once with think=False when reasoning consumed the entire token budget."""
    zlog_info("LiteLLM", "[REASONING] content=0 after thinking — retrying without thinking for actual response")
    try:
        retry_body = dict(ollama_body)
        retry_body["think"] = False
        retry_data = _call_api_chat(ollama_base, retry_body, params)
        c2 = (retry_data.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
        if c2:
            zlog_info("LiteLLM", f"[REASONING] Retry succeeded — got {len(c2)} chars")
            c2 = _NAME_PREFIX_RE.sub("", c2)
            return f"<think>\n{reasoning}\n</think>\n\n{c2}"
        zlog_info("LiteLLM", "[REASONING] Retry also empty — returning thinking-only block")
    except _OllamaAbortedError as _abort_err2:
        zlog_info("LiteLLM", f"[OLLAMA-DIRECT] Retry aborted: {_abort_err2}")
        return "⛔ Generation aborted."
    except Exception as _retry_err:
        zlog_error(f"LiteLLM: [REASONING] Retry failed: {_retry_err}")
    return f"<think>\n{reasoning}\n</think>\n\n"


def execute_ollama_direct(params: Dict[str, Any], stream: bool = False) -> Any:
    """
    Directly invokes Ollama's /v1/chat/completions endpoint (or /api/chat when think=False).
    Bypasses LiteLLM to preserve reasoning fields, avoid dropped tools,
    and accurately record GPU residency metrics.
    """
    ollama_base = params.get("api_base", "http://localhost:11434").rstrip("/")
    if "localhost" in ollama_base:
        ollama_base = ollama_base.replace("localhost", "127.0.0.1")
    ollama_url = f"{ollama_base}/v1/chat/completions"

    has_native_tools = bool(params.get("tools"))
    target_model = params["model"].replace("ollama/", "", 1)
    ollama_body: Dict[str, Any] = {
        "model": target_model,
        "messages": _normalize_messages_for_ollama(params["messages"], has_native_tools),
        "temperature": params.get("temperature", 0.7),
        "top_p": params.get("top_p", 0.9),
        "stream": False,
    }

    _evict_other_resident_models(ollama_base, target_model)

    if params.get("tools"):
        ollama_body["tools"] = params["tools"]
        zlog_debug("LiteLLM", f"[OLLAMA-DIRECT] Sending {len(params['tools'])} tools to Ollama")

    extra_body = params.get("extra_body")
    if extra_body and "options" in extra_body:
        ollama_body["options"] = extra_body["options"]
    if extra_body and "think" in extra_body:
        ollama_body["think"] = extra_body["think"]

    use_api_chat = (ollama_body.get("think") is False) or bool(ollama_body.get("options"))
    try:
        if use_api_chat:
            zlog_info(
                "LiteLLM",
                f"[OLLAMA-DIRECT] Routing to native /api/chat (options={list((ollama_body.get('options') or {}).keys())}, think={ollama_body.get('think')})",
            )
            data = _call_api_chat(ollama_base, ollama_body, params)
        else:
            zlog_debug("LiteLLM", f"[OLLAMA-DIRECT] POST {ollama_url} model={ollama_body['model']}")
            data = _post_json_cancellable(
                ollama_url,
                ollama_body,
                timeout=float(params.get("timeout", 900) or 900),
            )
    except _OllamaAbortedError as abort_exc:
        zlog_info("LiteLLM", f"[OLLAMA-DIRECT] {abort_exc}")
        return "⛔ Generation aborted."

    msg = data.get("choices", [{}])[0].get("message", {})
    content = (msg.get("content") or "").strip()
    reasoning = msg.get("reasoning") or msg.get("reasoning_content") or ""

    _record_usage_and_vram(ollama_base, params["model"], data)

    # 1. Native tool calls
    tool_calls = msg.get("tool_calls")
    if tool_calls:
        zlog_debug("LiteLLM", f"[OLLAMA-DIRECT] Tool calls detected ({len(tool_calls)}): {tool_calls}")
        return SyntheticAssistantMessage(tool_calls, content)

    # 2. Fallback JSON tool_calls parsed from text
    if not tool_calls and content:
        tc_match = _FALLBACK_TC_RE.search(content)
        if tc_match:
            try:
                parsed_tc = json.loads(tc_match.group())
                if parsed_tc.get("tool_calls"):
                    zlog_info("LiteLLM", "[OLLAMA-DIRECT] Recovered tool_calls from text output (fallback JSON parser)")
                    return SyntheticAssistantMessage(parsed_tc["tool_calls"], "")
            except json.JSONDecodeError:
                pass

    zlog_debug("LiteLLM", f"[OLLAMA-DIRECT] content={len(content)} chars | reasoning={len(reasoning)} chars")

    if reasoning:
        zlog_info("LiteLLM", f"[REASONING] Captured {len(reasoning)} chars of thinking from Ollama reasoning field")
        content = _NAME_PREFIX_RE.sub("", content)
        if not content.strip():
            return _retry_without_thinking(ollama_base, ollama_body, params, reasoning)
        return f"<think>\n{reasoning}\n</think>\n\n{content}"

    if not content:
        finish = data.get("choices", [{}])[0].get("finish_reason")
        if finish == "content_filter":
            zlog_error("LiteLLM: Response BLOCKED by safety filter.")
            return "!!!BLOCK_SAFETY!!!"
        return ""

    return _NAME_PREFIX_RE.sub("", content)

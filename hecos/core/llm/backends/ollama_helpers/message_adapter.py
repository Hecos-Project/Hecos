"""
MODULE: hecos/core/llm/backends/ollama_helpers/message_adapter.py
PURPOSE: OpenAI <-> native Ollama message conversion, orphan tool normalization,
         and synthetic assistant tool-call objects.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, List


HIST_STREAM_BADGE_RE = re.compile(
    r"(?m)^\s*(?:>\s*)?(?:📺\s*Tuned to|⏹️\s*Live Stream stopped|⏯️\s*Playback)[^\r\n]*$"
)


class _SyntheticCall:
    def __init__(self, tc_dict: dict):
        self.id = tc_dict.get("id", f"call_{int(time.time())}")

        class _Fn:
            pass

        self.function = _Fn()
        self.function.name = tc_dict.get("function", {}).get("name", "")
        raw_args = tc_dict.get("function", {}).get("arguments", {})
        self.function.arguments = json.dumps(raw_args) if isinstance(raw_args, dict) else (raw_args or "{}")


class SyntheticAssistantMessage:
    """Synthetic assistant message object for tool calls dispatched to tool_dispatcher."""

    def __init__(self, tool_calls_raw: list, content: str = ""):
        self.role = "assistant"
        self.content = content or ""
        self.tool_calls = [_SyntheticCall(tc) for tc in tool_calls_raw]

    def model_dump(self) -> dict:
        return {
            "role": self.role,
            "content": self.content,
            "tool_calls": [
                {
                    "id": c.id,
                    "type": "function",
                    "function": {"name": c.function.name, "arguments": c.function.arguments},
                }
                for c in self.tool_calls
            ],
        }


def _convert_multipart_content(m_copy: Dict[str, Any]) -> None:
    """Convert OpenAI multipart user content list into native Ollama text + base64 images."""
    text_parts: List[str] = []
    img_b64_list: List[str] = list(m_copy.get("images") or [])
    for part in m_copy["content"]:
        if isinstance(part, dict):
            ptype = part.get("type")
            if ptype == "text":
                text_parts.append(str(part.get("text") or ""))
            elif ptype == "image_url":
                img_obj = part.get("image_url")
                url = img_obj.get("url", "") if isinstance(img_obj, dict) else str(img_obj or "")
                if url:
                    raw_b64 = url.split(",", 1)[1] if ("," in url and url.lower().startswith("data:image")) else url
                    if raw_b64:
                        img_b64_list.append(raw_b64)
        elif isinstance(part, str):
            text_parts.append(part)
    m_copy["content"] = "\n".join(p for p in text_parts if p).strip()
    if img_b64_list:
        m_copy["images"] = img_b64_list


def _normalize_native_tool_calls(tool_calls: list) -> List[Dict[str, Any]]:
    """Parse assistant tool_calls string arguments into JSON dicts for native /api/chat."""
    fixed_tcs: List[Dict[str, Any]] = []
    for tc in tool_calls:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        raw_args = fn.get("arguments", {})
        if isinstance(raw_args, str):
            try:
                parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                if not isinstance(parsed_args, dict):
                    parsed_args = {"value": parsed_args}
            except Exception:
                parsed_args = {}
        elif isinstance(raw_args, dict):
            parsed_args = raw_args
        else:
            parsed_args = {}
        tc_out: Dict[str, Any] = {
            "function": {
                "name": str(fn.get("name") or ""),
                "arguments": parsed_args,
            }
        }
        if tc.get("id"):
            tc_out["id"] = tc["id"]
        if tc.get("type"):
            tc_out["type"] = tc["type"]
        fixed_tcs.append(tc_out)
    return fixed_tcs


def to_native_ollama_messages(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Converts OpenAI-format messages into native Ollama /api/chat format:
    - Parses assistant `tool_calls[].function.arguments` from JSON string into dict
      (Ollama /api/chat rejects string arguments with 400).
    - Converts OpenAI multipart user content (text + image_url data URIs) into
      Ollama's native string `content` + `images: [raw_b64, ...]`.
    - Ensures tool result messages carry clean string content without mutating caller history.
    """
    native_msgs: List[Dict[str, Any]] = []
    for m in messages or []:
        if not isinstance(m, dict):
            native_msgs.append(m)
            continue
        m_copy = dict(m)
        if isinstance(m_copy.get("content"), list):
            _convert_multipart_content(m_copy)
        if m_copy.get("role") == "assistant" and isinstance(m_copy.get("tool_calls"), list):
            fixed_tcs = _normalize_native_tool_calls(m_copy["tool_calls"])
            if fixed_tcs:
                m_copy["tool_calls"] = fixed_tcs
            else:
                m_copy.pop("tool_calls", None)
        elif m_copy.get("role") == "tool" and m_copy.get("content") is not None and not isinstance(m_copy.get("content"), str):
            m_copy["content"] = str(m_copy["content"])
        native_msgs.append(m_copy)
    return native_msgs


def rewrite_assistant_stream_badges(content: str) -> str:
    """Replaces stored UI stream status blockquotes with explicit tool-call context for text-mode LLMs."""
    if not content or not any(tok in content for tok in ("📺 Tuned to", "⏹️ Live Stream stopped", "⏯️ Playback")):
        return content

    def _repl(match: re.Match) -> str:
        line = re.sub(r"^\s*>\s*", "", match.group(0)).strip()
        return f"[System Note: You previously executed NETSEARCH__stream_control(...) which returned -> {line}]"

    return HIST_STREAM_BADGE_RE.sub(_repl, content)


def normalize_messages_for_ollama(messages: List[Dict[str, Any]], has_tools: bool) -> List[Dict[str, Any]]:
    """
    Normalizes OpenAI-style history cleanly for Ollama:
    1. Converts orphan `role='tool'` entries (when native tools are off OR when the preceding
       assistant turn used inline text/JSON fallback without structured `tool_calls`) into clean
       `role='user'` execution summaries so ChatML never emits stray `<tool_response>` loops.
    2. Rewrites stored assistant '📺 Tuned to ...' UI badges into explicit tool execution reminders
       so text-mode models do not mimic the badge directly instead of calling NETSEARCH__stream_control(...).
    """
    out: List[Dict[str, Any]] = []
    last_asst_had_tool_calls = False
    for m in messages or []:
        if not isinstance(m, dict):
            out.append(m)
            continue
        role = m.get("role")
        if role == "tool":
            if has_tools and last_asst_had_tool_calls:
                out.append(m)
                continue
            t_name = m.get("name") or "TOOL"
            t_content = m.get("content") or ""
            guidance = (
                "Based strictly on this real tool result above, run the next required tool call "
                "(or summarize concisely once all deliverables are verified). Never echo <tool_response> tags."
                if has_tools
                else (
                    "Now reply in character to the user based strictly on this real tool result. "
                    "Do not print raw function call syntax unless invoking another required action."
                )
            )
            out.append({
                "role": "user",
                "content": f"[TOOL EXECUTION RESULT · {t_name}]:\n{t_content}\n\n{guidance}",
            })
        elif role == "assistant":
            last_asst_had_tool_calls = bool(m.get("tool_calls"))
            if not has_tools and isinstance(m.get("content"), str):
                rewritten = rewrite_assistant_stream_badges(m["content"])
                if rewritten != m["content"]:
                    m_copy = dict(m)
                    m_copy["content"] = rewritten
                    out.append(m_copy)
                    continue
            out.append(m)
        else:
            last_asst_had_tool_calls = False
            out.append(m)
    return out

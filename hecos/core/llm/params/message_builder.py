"""LLM conversation message builder with VisionAdapter delegation and history splicing."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from hecos.core.logging.logger import debug as zlog_debug, error as zlog_error


def build_messages(
    system_prompt: str,
    user_message: str,
    images: Optional[List[Any]],
    extra_messages: Optional[List[Dict[str, Any]]],
    model_name: str,
    backend_type: str,
    history_turns: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Build the OpenAI-compatible message list, delegating to VisionAdapter when images exist."""
    if images:
        try:
            from hecos.core.llm.vision.factory import get_vision_adapter

            adapter = get_vision_adapter(model_name, backend_type)
            if adapter:
                messages = adapter.build_messages(system_prompt, user_message, images)
                zlog_debug("LiteLLM", f"Vision adapter used: {adapter.__class__.__name__} ({len(images)} image(s))")
                if history_turns and len(messages) >= 2:
                    history_msgs = [{"role": t.get("role", "user"), "content": t.get("content", "")} for t in history_turns]
                    messages = [messages[0]] + history_msgs + messages[1:]
                if extra_messages:
                    messages.extend(extra_messages)
                return messages
            zlog_debug("LiteLLM", "No vision adapter for this model; falling back to text-only")
        except Exception as ve:
            zlog_error(f"LiteLLM: Vision adapter error: {ve}")

    messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    if history_turns:
        for t in history_turns:
            messages.append({"role": t.get("role", "user"), "content": t.get("content", "")})
    messages.append({"role": "user", "content": user_message})
    if extra_messages:
        messages.extend(extra_messages)
    return messages

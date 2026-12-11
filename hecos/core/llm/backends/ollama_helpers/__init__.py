"""
MODULE: hecos/core/llm/backends/ollama_helpers/__init__.py
PURPOSE: Re-export modular helpers for direct Ollama HTTP communication.
"""

from .transport import (
    OllamaAbortedError,
    emit_streaming_heartbeat,
    post_json_cancellable,
    post_ollama_chat_stream_cancellable,
    resolve_active_cancel_event,
)
from .message_adapter import (
    HIST_STREAM_BADGE_RE,
    SyntheticAssistantMessage,
    _SyntheticCall,
    normalize_messages_for_ollama,
    rewrite_assistant_stream_badges,
    to_native_ollama_messages,
)
from .vram_telemetry import (
    evict_other_resident_models,
    record_usage_and_vram,
)

__all__ = [
    "OllamaAbortedError",
    "resolve_active_cancel_event",
    "emit_streaming_heartbeat",
    "post_json_cancellable",
    "post_ollama_chat_stream_cancellable",
    "_SyntheticCall",
    "SyntheticAssistantMessage",
    "HIST_STREAM_BADGE_RE",
    "to_native_ollama_messages",
    "rewrite_assistant_stream_badges",
    "normalize_messages_for_ollama",
    "evict_other_resident_models",
    "record_usage_and_vram",
]

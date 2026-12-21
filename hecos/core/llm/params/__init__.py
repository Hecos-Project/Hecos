"""
hecos.core.llm.params
Modular LLM request parameter builders:
- backend_resolver: backend/model extraction and HTTP inference timeouts
- message_builder: system/history/user message assembly & VisionAdapter delegation
- tool_hints: Gemma4 native-tool detection, dynamic text-mode catalog, tool attachment
- provider_routing: provider-specific parameters (Ollama, Kobold, llama_cpp, Cloud)
"""

from .backend_resolver import (
    resolve_backend_and_model,
    resolve_cloud_timeout,
    resolve_local_llm_timeout,
)
from .message_builder import build_messages
from .provider_routing import apply_provider_routing
from .tool_hints import (
    attach_tools_for_backend,
    build_dynamic_text_mode_catalog,
    inject_local_tool_hints,
    is_gemma4_model,
    model_family_cache,
)

__all__ = [
    "resolve_backend_and_model",
    "resolve_local_llm_timeout",
    "resolve_cloud_timeout",
    "build_messages",
    "is_gemma4_model",
    "model_family_cache",
    "build_dynamic_text_mode_catalog",
    "inject_local_tool_hints",
    "attach_tools_for_backend",
    "apply_provider_routing",
]

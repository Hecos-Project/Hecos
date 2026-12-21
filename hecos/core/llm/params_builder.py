"""
hecos/core/llm/params_builder.py
Orchestrator facade that constructs provider-specific LLM request dictionaries.
Delegates to modular components under `hecos.core.llm.params` while preserving
the full public and backwards-compatible symbol surface.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from hecos.core.llm.params import (
    apply_provider_routing,
    attach_tools_for_backend,
    build_dynamic_text_mode_catalog as _build_dynamic_text_mode_catalog,
    build_messages,
    inject_local_tool_hints,
    is_gemma4_model as _is_gemma4_model,
    model_family_cache as _model_family_cache,
    resolve_backend_and_model,
    resolve_cloud_timeout,
    resolve_local_llm_timeout as _resolve_local_llm_timeout,
)


def build_llm_params(
    system_prompt: str,
    user_message: str,
    config_or_subconfig: Dict[str, Any],
    llm_config: Optional[Dict[str, Any]] = None,
    tools: Optional[List[Dict[str, Any]]] = None,
    stream: bool = False,
    images: Optional[List[Any]] = None,
    extra_messages: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Optional[Dict[str, Any]], str, str, str, Dict[str, Any]]:
    """Construct full request dictionary for LiteLLM or Ollama.

    Returns `(params, backend_type, model_name, provider, specific_config)`.
    """
    backend_type, model_name, specific_config = resolve_backend_and_model(config_or_subconfig)
    if not model_name:
        return None, backend_type, "", "", specific_config

    provider = model_name.split("/")[0] if "/" in model_name else ""
    history_turns = specific_config.get("history_turns")

    messages = build_messages(
        system_prompt=system_prompt,
        user_message=user_message,
        images=images,
        extra_messages=extra_messages,
        model_name=model_name,
        backend_type=backend_type,
        history_turns=history_turns,
    )

    timeout = (
        _resolve_local_llm_timeout(specific_config)
        if backend_type in ("ollama", "kobold", "llama_cpp")
        else resolve_cloud_timeout()
    )

    params: Dict[str, Any] = {
        "model": model_name,
        "messages": messages,
        "temperature": specific_config.get("temperature", 0.7),
        "top_p": specific_config.get("top_p", 0.9),
        "num_retries": 0,
        "stream": stream,
        "timeout": timeout,
    }

    attach_tools_for_backend(
        params=params,
        tools=tools,
        backend_type=backend_type,
        model_name=model_name,
        specific_config=specific_config,
        messages=messages,
        config_or_subconfig=config_or_subconfig,
    )

    specific_config = apply_provider_routing(
        params=params,
        backend_type=backend_type,
        model_name=model_name,
        provider=provider,
        specific_config=specific_config,
        config_or_subconfig=config_or_subconfig,
    )

    return params, backend_type, model_name, provider, specific_config


__all__ = [
    "build_llm_params",
    "resolve_backend_and_model",
    "build_messages",
    "inject_local_tool_hints",
    "_build_dynamic_text_mode_catalog",
    "_is_gemma4_model",
    "_resolve_local_llm_timeout",
    "_model_family_cache",
]

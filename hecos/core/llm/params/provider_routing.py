"""Provider-specific LLM routing configuration (Ollama, Kobold, LlamaCPP, Cloud)."""

from __future__ import annotations

import json
import os
from typing import Any, Dict

from hecos.core.logging.logger import debug as zlog_debug, error as zlog_error, info as zlog_info


def _configure_ollama(
    params: Dict[str, Any],
    model_name: str,
    specific_config: Dict[str, Any],
    config_or_subconfig: Dict[str, Any],
) -> Dict[str, Any]:
    if not model_name.startswith("ollama/"):
        params["model"] = f"ollama/{model_name}"

    api_url = specific_config.get("url", "http://127.0.0.1:11434").rstrip("/")
    params["api_base"] = api_url.replace("localhost", "127.0.0.1")

    try:
        from hecos.core.llm.adaptive import get_optimal_num_ctx

        adaptive_ctx = get_optimal_num_ctx(specific_config)
        if adaptive_ctx is not None:
            specific_config = dict(specific_config)
            specific_config["num_ctx"] = adaptive_ctx
    except Exception:
        pass

    ollama_options: Dict[str, Any] = {}
    pctrl = config_or_subconfig.get("payload_control") or specific_config.get("payload_control") or {}
    thinking_enabled = pctrl.get("enable_thinking")
    if thinking_enabled is None:
        thinking_enabled = specific_config.get("enable_thinking")

    think_root = None
    if thinking_enabled is False:
        think_root = False
        zlog_info("LiteLLM", "[OLLAMA GPU] Thinking DISABLED (think=false at root level) for this session.")

    for opt_key in ("num_gpu", "num_ctx", "num_predict", "repeat_penalty", "keep_alive"):
        val = specific_config.get(opt_key)
        if val is not None:
            ollama_options[opt_key] = float(val) if opt_key == "repeat_penalty" else (int(val) if opt_key != "keep_alive" else val)

    if ollama_options or think_root is not None:
        params["extra_body"] = {"options": ollama_options}
        if think_root is not None:
            params["extra_body"]["think"] = think_root

    zlog_info("LiteLLM", f"[OLLAMA GPU] Model: {params['model']}")
    zlog_info("LiteLLM", f"[OLLAMA GPU] Options being sent: {json.dumps(ollama_options)}")
    return specific_config


def _configure_kobold(
    params: Dict[str, Any],
    model_name: str,
    specific_config: Dict[str, Any],
) -> Dict[str, Any]:
    if not model_name.startswith("openai/"):
        params["model"] = f"openai/{model_name}"
    params["api_base"] = specific_config.get("url", "http://localhost:5001").rstrip("/") + "/v1"
    params["api_key"] = "sk-dummy"
    return specific_config


def _configure_llama_cpp(
    params: Dict[str, Any],
    model_name: str,
    specific_config: Dict[str, Any],
) -> Dict[str, Any]:
    try:
        from hecos.core.llm.backends.llama_cpp.server import server_manager

        n_gpu = specific_config.get("n_gpu_layers", -1)
        n_ctx = specific_config.get("n_ctx", 4096)
        threads = specific_config.get("threads", 4)
        zlog_info("LiteLLM", f"[LlamaCPP] Ensuring server is running for {model_name}...")
        server_manager.start_server(model_name, n_gpu_layers=int(n_gpu), n_ctx=int(n_ctx), threads=int(threads))
        port = server_manager.port
    except Exception as e:
        zlog_error(f"LiteLLM: Error auto-starting LlamaCPP server: {e}")
        port = 8080

    if not model_name.startswith("openai/"):
        params["model"] = f"openai/{model_name}"
    params["api_base"] = f"http://127.0.0.1:{port}/v1"
    params["api_key"] = "sk-dummy"
    return specific_config


def _configure_cloud(
    params: Dict[str, Any],
    model_name: str,
    provider: str,
    specific_config: Dict[str, Any],
) -> Dict[str, Any]:
    if "/" not in model_name and provider:
        params["model"] = f"{provider}/{model_name}"
    else:
        params["model"] = model_name

    api_key = None
    try:
        from hecos.core.keys import get_key_manager

        km = get_key_manager()
        api_key = km.get_key(provider)
        if api_key:
            masked = f"{api_key[:4]}...{api_key[-4:]}" if len(api_key) > 8 else "***"
            zlog_info("LiteLLM", f"API key for '{provider}' from KeyManager ({masked})")
        else:
            zlog_error(f"LiteLLM: No available API key for provider '{provider}' in KeyManager.")
    except Exception as km_err:
        zlog_debug("LiteLLM", f"KeyManager not available ({km_err}), falling back to legacy lookup")

    if api_key:
        params["api_key"] = api_key
        if provider == "gemini":
            os.environ["GEMINI_API_KEY"] = api_key
            params["safety_settings"] = [
                {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
                {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
                {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
                {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
            ]
    else:
        zlog_error(f"LiteLLM: No API key found for provider '{provider}'. Call may fail.")

    return specific_config


def apply_provider_routing(
    params: Dict[str, Any],
    backend_type: str,
    model_name: str,
    provider: str,
    specific_config: Dict[str, Any],
    config_or_subconfig: Dict[str, Any],
) -> Dict[str, Any]:
    """Mutate `params` with provider endpoint, keys, and runtime options; return updated `specific_config`."""
    if backend_type == "ollama":
        return _configure_ollama(params, model_name, specific_config, config_or_subconfig)
    if backend_type == "kobold":
        return _configure_kobold(params, model_name, specific_config)
    if backend_type == "llama_cpp":
        return _configure_llama_cpp(params, model_name, specific_config)
    if backend_type == "cloud":
        return _configure_cloud(params, model_name, provider, specific_config)
    return specific_config

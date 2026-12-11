"""
MODULE: hecos/core/llm/lifecycle/__init__.py
PURPOSE: Modular Ollama lifecycle management submodules.
"""

from .process import (
    DEFAULT_TIMEOUT,
    OLLAMA_HEALTH_URL,
    RETRY_INTERVAL,
    SERVER_READY_TRIES,
    find_ollama_executable,
    get_loaded_model_status,
    is_ollama_process,
    is_ollama_running,
    normalize_model_tags,
    normalize_ollama_base,
    reap_orphan_ollama_runners,
    start_server_process,
    stop_server_processes,
)
from .target_resolver import (
    build_warmup_options,
    resolve_effective_ollama_target,
)
from .warmup import (
    WARMUP_ENDPOINT,
    WARMUP_TIMEOUT,
    run_warmup_bg,
    unload_all_models,
)

__all__ = [
    "OLLAMA_HEALTH_URL",
    "WARMUP_ENDPOINT",
    "DEFAULT_TIMEOUT",
    "WARMUP_TIMEOUT",
    "RETRY_INTERVAL",
    "SERVER_READY_TRIES",
    "normalize_ollama_base",
    "normalize_model_tags",
    "is_ollama_process",
    "reap_orphan_ollama_runners",
    "get_loaded_model_status",
    "is_ollama_running",
    "find_ollama_executable",
    "start_server_process",
    "stop_server_processes",
    "resolve_effective_ollama_target",
    "build_warmup_options",
    "unload_all_models",
    "run_warmup_bg",
]

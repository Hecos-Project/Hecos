"""
MODULE: hecos/core/llm/lifecycle/target_resolver.py
PURPOSE: Resolve effective Ollama backend/model target (respecting Global Preset or CLI mode)
         and runner options (`num_ctx`, `num_gpu`) for consistent warm-up.
"""

from __future__ import annotations

from typing import Optional
from hecos.core.logging import logger


def resolve_effective_ollama_target(
    config: dict,
    session_id: Optional[str] = None,
    use_global_preset: bool = True,
) -> tuple:
    """
    Resolve `(effective_backend, effective_model, effective_ollama_cfg)`.
    When `use_global_preset=True`, merges active Global Preset overrides; when `False`,
    stays strictly on base config.
    """
    base_cfg = config or {}
    merged_cfg = base_cfg
    if use_global_preset:
        try:
            from hecos.config.session_config_manager import merge_session_config
            merged_cfg = merge_session_config(base_cfg, session_id=session_id) or base_cfg
        except Exception as e:
            logger.debug(f"[OllamaLifecycle] Soul merge skipped during target resolution: {e}")

    base_ollama = base_cfg.get("backend", {}).get("ollama", {}) or {}
    merged_ollama = dict(merged_cfg.get("backend", {}).get("ollama", {}) or {})
    for flag_key in (
        "auto_start_server", "auto_stop_server", "warmup_model",
        "warmup_keep_alive", "binary_path", "url", "keep_alive",
    ):
        if flag_key not in merged_ollama and flag_key in base_ollama:
            merged_ollama[flag_key] = base_ollama[flag_key]

    effective_backend = merged_cfg.get("backend", {}).get("type", "ollama")
    effective_model = merged_ollama.get("model", "")
    try:
        from hecos.app.model_manager import ModelManager
        eb, em = ModelManager.get_effective_model_info(merged_cfg)
        if eb:
            effective_backend = eb
        if eb == "ollama" and em and em != "N/D":
            effective_model = em
    except Exception as e:
        logger.debug(f"[OllamaLifecycle] ModelManager resolution fallback: {e}")
        if effective_backend == "hybrid":
            src = merged_cfg.get("backend", {}).get("active_model_source", "cloud")
            effective_backend = "ollama" if src == "ollama" else src

    return effective_backend, (effective_model or "").strip(), merged_ollama


def build_warmup_options(ollama_cfg: dict) -> dict:
    """
    Extract runner-level options (`num_gpu`, `num_ctx`) matching params_builder.py
    so warm-up creates the exact runner instance chat inference will reuse.
    """
    opts = {}
    for opt_key in ("num_gpu", "num_ctx"):
        val = ollama_cfg.get(opt_key)
        if val is not None and val != "":
            try:
                opts[opt_key] = int(val)
            except (TypeError, ValueError):
                pass
    return opts

"""
MODULE: hecos/core/llm/ollama_lifecycle.py
PURPOSE: Facade and singleton coordinator (`OllamaLifecycleManager`) for Ollama server
         auto-start, target resolution, VRAM warm-up, and shutdown teardown.
         Delegates core helpers to `hecos.core.llm.lifecycle`.
"""

from __future__ import annotations

import subprocess
import threading
from typing import Optional

from hecos.core.llm.lifecycle import (
    DEFAULT_TIMEOUT as _DEFAULT_TIMEOUT,
    OLLAMA_HEALTH_URL as _OLLAMA_HEALTH_URL,
    RETRY_INTERVAL as _RETRY_INTERVAL,
    SERVER_READY_TRIES as _SERVER_READY_TRIES,
    WARMUP_ENDPOINT as _WARMUP_ENDPOINT,
    WARMUP_TIMEOUT as _WARMUP_TIMEOUT,
    build_warmup_options as _build_warmup_options,
    find_ollama_executable,
    get_loaded_model_status,
    is_ollama_process as _is_ollama_process,
    is_ollama_running,
    normalize_ollama_base as _normalize_ollama_base,
    reap_orphan_ollama_runners,
    resolve_effective_ollama_target,
    run_warmup_bg,
    start_server_process,
    stop_server_processes,
    unload_all_models as _unload_all_models_helper,
)
from hecos.core.logging import logger

__all__ = [
    "_OLLAMA_HEALTH_URL",
    "_WARMUP_ENDPOINT",
    "_DEFAULT_TIMEOUT",
    "_WARMUP_TIMEOUT",
    "_RETRY_INTERVAL",
    "_SERVER_READY_TRIES",
    "_normalize_ollama_base",
    "_is_ollama_process",
    "reap_orphan_ollama_runners",
    "resolve_effective_ollama_target",
    "_build_warmup_options",
    "get_loaded_model_status",
    "is_ollama_running",
    "find_ollama_executable",
    "OllamaLifecycleManager",
    "run_ollama_startup_sequence",
]


class OllamaLifecycleManager:
    """Singleton coordinator for Ollama server auto-start, model warm-up, and shutdown."""

    _instance: Optional["OllamaLifecycleManager"] = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        self._server_proc: Optional[subprocess.Popen] = None
        self._started_by_us: bool = False
        self._server_stopped: bool = False
        self._warmup_lock = threading.Lock()
        self._warmup_generation: int = 0
        self._active_warmup_key: Optional[tuple] = None

    @classmethod
    def get_instance(cls) -> "OllamaLifecycleManager":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def maybe_auto_start_server(self, config: dict) -> bool:
        """Start local Ollama server in the background if enabled and not already running."""
        ollama_cfg = (config or {}).get("backend", {}).get("ollama", {}) or {}
        if not ollama_cfg.get("auto_start_server", False):
            return False

        ollama_url = ollama_cfg.get("url", "http://localhost:11434")
        if is_ollama_running(ollama_url, timeout=1.5):
            logger.debug(f"[OllamaLifecycle] Ollama already running at {ollama_url} — auto-start skipped.")
            return True

        exe = find_ollama_executable(ollama_cfg.get("binary_path"))
        if not exe:
            logger.warning(
                "[OllamaLifecycle] auto_start_server=True but no Ollama executable could be found."
            )
            return False

        threading.Thread(
            target=self._start_server_bg,
            args=(exe, ollama_url),
            daemon=True,
            name="OllamaAutoStart",
        ).start()
        return True

    def _start_server_bg(self, exe: str, ollama_url: str) -> None:
        def _on_spawned(proc: subprocess.Popen) -> None:
            self._server_proc = proc
            self._started_by_us = True
            self._server_stopped = False

        start_server_process(exe, ollama_url, on_spawned=_on_spawned)

    def maybe_warmup_model(
        self,
        config: dict,
        delay: float = 2.0,
        session_id: Optional[str] = None,
        use_global_preset: bool = True,
    ) -> bool:
        """Pre-warm the effective Ollama model into GPU VRAM in a background thread."""
        effective_backend, effective_model, effective_ollama = resolve_effective_ollama_target(
            config,
            session_id=session_id,
            use_global_preset=use_global_preset,
        )
        if effective_backend != "ollama":
            return False
        if not effective_ollama.get("warmup_model", False):
            return False
        if not effective_model:
            return False

        ollama_url = effective_ollama.get("url", "http://localhost:11434")
        keep_alive = str(
            effective_ollama.get("warmup_keep_alive")
            or effective_ollama.get("keep_alive", "10m")
        )
        warmup_options = _build_warmup_options(effective_ollama)
        warmup_key = (
            _normalize_ollama_base(ollama_url),
            effective_model,
            keep_alive,
            tuple(sorted(warmup_options.items())),
        )

        with self._warmup_lock:
            if self._active_warmup_key == warmup_key:
                logger.debug(f"[OllamaLifecycle] Warm-up already active for '{effective_model}' — skipped.")
                return False
            self._warmup_generation += 1
            gen_id = self._warmup_generation
            self._active_warmup_key = warmup_key

        threading.Thread(
            target=self._warmup_bg,
            args=(
                ollama_url,
                effective_model,
                keep_alive,
                warmup_options,
                delay,
                gen_id,
                warmup_key,
            ),
            daemon=True,
            name="OllamaWarmup",
        ).start()
        return True

    def _warmup_bg(
        self,
        ollama_url: str,
        model: str,
        keep_alive: str,
        warmup_options: dict,
        delay: float,
        gen_id: int,
        warmup_key: tuple,
    ) -> None:
        run_warmup_bg(
            self,
            ollama_url,
            model,
            keep_alive,
            warmup_options,
            delay,
            gen_id,
            warmup_key,
        )

    def unload_all_models(self, ollama_url: str, timeout: int = 10) -> None:
        """Evict all currently loaded Ollama models from VRAM."""
        _unload_all_models_helper(ollama_url, timeout=timeout)

    def stop_server(self) -> None:
        """Stop managed/active Ollama server processes idempotently and cancel pending warm-ups."""
        if getattr(self, "_server_stopped", False):
            return
        self._server_stopped = True
        with self._warmup_lock:
            self._warmup_generation += 1
            self._active_warmup_key = None
        stop_server_processes(self._server_proc)

    def on_application_exit(self, config: Optional[dict] = None) -> None:
        """Cleanup hook executed on application exit. Only stops Ollama when auto-managed by Hecos."""
        ollama_cfg = (config or {}).get("backend", {}).get("ollama", {}) or {}
        auto_start = bool(ollama_cfg.get("auto_start_server", False))
        auto_stop = bool(ollama_cfg.get("auto_stop_server", False))
        ollama_url = ollama_cfg.get("url", "http://localhost:11434")

        if not auto_start:
            logger.info("[OllamaLifecycle] Manual mode (auto_start_server=False) — leaving Ollama running.")
            return

        if not auto_stop:
            logger.info("[OllamaLifecycle] auto_stop_server=False — leaving Ollama server running.")
            return

        if not self._started_by_us:
            logger.info("[OllamaLifecycle] Ollama was not started by Hecos — leaving external server running.")
            reap_orphan_ollama_runners()
            return

        self.unload_all_models(ollama_url, timeout=8)
        self.stop_server()


def run_ollama_startup_sequence(config: dict, use_global_preset: bool = True) -> None:
    """Coordinate background auto-start and model warm-up when launching HeCoS."""
    effective_backend, _, effective_ollama = resolve_effective_ollama_target(
        config,
        session_id=None,
        use_global_preset=use_global_preset,
    )
    auto_start = bool(effective_ollama.get("auto_start_server", False))
    warmup = bool(effective_ollama.get("warmup_model", False))

    if not (auto_start or warmup):
        return
    if effective_backend != "ollama":
        return

    ollama_url = effective_ollama.get("url", "http://localhost:11434")

    def _seq() -> None:
        mgr = OllamaLifecycleManager.get_instance()
        already_up = is_ollama_running(ollama_url, timeout=1.2)
        if auto_start and not already_up:
            mgr.maybe_auto_start_server(config)
        warmup_delay = 4.5 if (auto_start and not already_up) else 2.5
        if warmup:
            mgr.maybe_warmup_model(
                config,
                delay=warmup_delay,
                use_global_preset=use_global_preset,
            )

    threading.Thread(target=_seq, daemon=True, name="OllamaStartupSeq").start()

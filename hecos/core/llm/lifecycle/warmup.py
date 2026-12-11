"""
MODULE: hecos/core/llm/lifecycle/warmup.py
PURPOSE: Background model VRAM pre-warming, interruptible HTTP wait, conflicting runner eviction,
         and bulk unload on shutdown.
"""

from __future__ import annotations

import http.client
import json
import select
import socket
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

from hecos.core.logging import logger
from .process import (
    RETRY_INTERVAL,
    SERVER_READY_TRIES,
    get_loaded_model_status,
    is_ollama_running,
    normalize_model_tags,
    normalize_ollama_base,
    reap_orphan_ollama_runners,
)

WARMUP_ENDPOINT = "/api/generate"
WARMUP_TIMEOUT = 120


def _format_vram_residency(ps_entry: dict) -> tuple[float, float, float]:
    sz_mb = (ps_entry.get("size") or 0) / (1024 * 1024)
    vr_mb = (ps_entry.get("size_vram") or 0) / (1024 * 1024)
    pct = (vr_mb / sz_mb * 100) if sz_mb > 0 else 0.0
    return vr_mb, sz_mb, pct


def unload_all_models(ollama_url: str, timeout: int = 10) -> None:
    """Evict every loaded model from GPU VRAM by sending keep_alive=0 to /api/generate."""
    try:
        base = (ollama_url or "http://127.0.0.1:11434").rstrip("/")
        base_4 = normalize_ollama_base(base)
        candidates = [base_4] if base_4 == base else [base_4, base]

        loaded_models = []
        for ps_base in candidates:
            try:
                req = urllib.request.Request(f"{ps_base}/api/ps", method="GET")
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    data = json.loads(resp.read())
                    loaded_models = [m["name"] for m in data.get("models", [])]
                break
            except Exception:
                pass

        if not loaded_models:
            logger.info("[OllamaLifecycle] No models loaded in VRAM — nothing to unload.")
            return

        logger.info(f"[OllamaLifecycle] Unloading {len(loaded_models)} model(s) from VRAM: {loaded_models}")
        for model in loaded_models:
            payload = json.dumps({
                "model": model,
                "prompt": "",
                "keep_alive": 0,
                "stream": False,
            }).encode()
            for gen_base in candidates:
                try:
                    req = urllib.request.Request(
                        f"{gen_base}{WARMUP_ENDPOINT}",
                        data=payload,
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=timeout) as _:
                        pass
                    logger.info(f"[OllamaLifecycle] ✅ Model '{model}' unloaded from VRAM.")
                    break
                except Exception as e:
                    logger.debug(f"[OllamaLifecycle] Could not unload '{model}' via {gen_base}: {e}")
    except Exception as e:
        logger.warning(f"[OllamaLifecycle] unload_all_models error (non-fatal): {e}")


def _evict_other_resident_models(base_4: str, target_model: str) -> None:
    """Unload any different resident model cleanly before warming `target_model`."""
    try:
        m_clean, m_latest = normalize_model_tags(target_model)
        with urllib.request.urlopen(urllib.request.Request(f"{base_4}/api/ps", method="GET"), timeout=2.0) as ps_r:
            ps_models = json.loads(ps_r.read().decode("utf-8", errors="replace")).get("models", []) or []
        for pm in ps_models:
            pm_name = str(pm.get("name") or pm.get("model") or "").strip()
            _, pm_latest = normalize_model_tags(pm_name)
            if pm_name and pm_name not in (m_clean, m_latest) and pm_latest not in (m_clean, m_latest):
                logger.info(f"[OllamaLifecycle] Unloading previous model '{pm_name}' before warming '{target_model}'...")
                unload_body = json.dumps({"model": pm_name, "prompt": "", "keep_alive": 0, "stream": False}).encode("utf-8")
                u_req = urllib.request.Request(
                    f"{base_4}{WARMUP_ENDPOINT}",
                    data=unload_body,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(u_req, timeout=3.0) as _:
                        pass
                except Exception:
                    pass
    except Exception:
        pass


def _post_interruptible_warmup(base_4: str, payload: bytes, should_abort_fn: Callable[[], bool], model: str) -> Optional[dict]:
    """Send `/api/generate` warm-up request, aborting immediately via RST if superseded."""
    parsed_w = urllib.parse.urlsplit(f"{base_4}{WARMUP_ENDPOINT}")
    w_conn_cls = http.client.HTTPSConnection if parsed_w.scheme == "https" else http.client.HTTPConnection
    w_conn = w_conn_cls(
        parsed_w.hostname,
        parsed_w.port or (443 if parsed_w.scheme == "https" else 80),
        timeout=WARMUP_TIMEOUT,
    )
    try:
        w_conn.connect()
        w_conn.request(
            "POST",
            parsed_w.path or WARMUP_ENDPOINT,
            body=payload,
            headers={"Content-Type": "application/json", "Content-Length": str(len(payload))},
        )
        w_deadline = time.monotonic() + float(WARMUP_TIMEOUT)
        while True:
            if should_abort_fn():
                w_sock = getattr(w_conn, "sock", None)
                if w_sock is not None:
                    try:
                        w_sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                    except Exception:
                        pass
                    try:
                        w_sock.shutdown(socket.SHUT_RDWR)
                    except Exception:
                        pass
                w_conn.close()
                logger.info(f"[OllamaLifecycle] Warm-up socket closed for '{model}' (superseded/active chat).")
                return None
            w_sock = getattr(w_conn, "sock", None)
            if w_sock is None:
                break
            if hasattr(w_sock, "pending") and w_sock.pending() > 0:
                break
            rem_w = w_deadline - time.monotonic()
            if rem_w <= 0:
                raise TimeoutError(f"Warm-up timed out after {WARMUP_TIMEOUT}s")
            rdy_w, _, _ = select.select([w_sock], [], [], min(0.25, rem_w))
            if rdy_w:
                break
        w_resp = w_conn.getresponse()
        raw = w_resp.read().decode("utf-8", errors="replace").strip()
        if w_resp.status >= 400:
            raise urllib.error.HTTPError(
                f"{base_4}{WARMUP_ENDPOINT}", w_resp.status, raw[:200], w_resp.headers, None
            )
        return json.loads(raw) if raw else {}
    finally:
        try:
            w_conn.close()
        except Exception:
            pass


def run_warmup_bg(
    manager,
    ollama_url: str,
    model: str,
    keep_alive: str,
    warmup_options: dict,
    delay: float,
    gen_id: int,
    warmup_key: tuple,
) -> None:
    """Background worker that waits for server readiness, pre-warms model, and verifies /api/ps residency."""
    def _is_superseded() -> bool:
        with manager._warmup_lock:
            return gen_id != manager._warmup_generation

    def _should_abort_warmup() -> bool:
        if _is_superseded():
            return True
        try:
            from hecos.core.agent.turn_control import has_active_turns
            if has_active_turns():
                return True
        except Exception:
            pass
        return False

    try:
        if delay > 0:
            time.sleep(delay)
        if _is_superseded():
            return

        for _ in range(SERVER_READY_TRIES):
            if _is_superseded():
                return
            if is_ollama_running(ollama_url, timeout=2):
                break
            time.sleep(RETRY_INTERVAL)
        else:
            logger.warning("[OllamaLifecycle] Warm-up aborted: server not reachable.")
            return

        base_4 = normalize_ollama_base(ollama_url)
        expected_ctx = warmup_options.get("num_ctx")

        existing = get_loaded_model_status(base_4, model, timeout=2.0)
        if existing and (not expected_ctx or existing.get("context_length") == expected_ctx):
            vr_mb, sz_mb, pct = _format_vram_residency(existing)
            logger.info(
                f"[OllamaLifecycle] ✅ Model '{model}' already resident in memory "
                f"(VRAM: {vr_mb:.0f}/{sz_mb:.0f} MB [{pct:.0f}%], ctx={existing.get('context_length')})."
            )
            return

        req_body = {"model": model, "prompt": "", "keep_alive": keep_alive, "stream": False}
        if warmup_options:
            req_body["options"] = warmup_options
        payload = json.dumps(req_body).encode("utf-8")

        max_attempts = 2
        retry_delays = (3.0,)
        for attempt_idx in range(max_attempts):
            if _should_abort_warmup():
                logger.info(
                    f"[OllamaLifecycle] Yielding background warm-up for '{model}' (superseded or active chat turn)."
                )
                return

            reap_orphan_ollama_runners()
            _evict_other_resident_models(base_4, model)

            t_start = time.time()
            attempt_tag = f" (attempt {attempt_idx + 1}/{max_attempts})" if attempt_idx > 0 else ""
            logger.info(
                f"[OllamaLifecycle] 🔥 Warming up '{model}' "
                f"(keep_alive={keep_alive}, options={warmup_options}){attempt_tag}…"
            )

            try:
                data = _post_interruptible_warmup(base_4, payload, _should_abort_warmup, model)
                if data is None:
                    return
                elapsed = time.time() - t_start
                load_ns = data.get("load_duration", 0)
                load_s = load_ns / 1e9 if load_ns else elapsed

                ps_entry = get_loaded_model_status(base_4, model, timeout=2.5)
                if ps_entry:
                    vr_mb, sz_mb, pct = _format_vram_residency(ps_entry)
                    ctx_len = ps_entry.get("context_length", expected_ctx or "default")
                    logger.info(
                        f"[OllamaLifecycle] ✅ Model '{model}' preloaded in {load_s:.1f}s — "
                        f"resident VRAM: {vr_mb:.0f}/{sz_mb:.0f} MB ({pct:.0f}%), ctx={ctx_len}. "
                        f"First response will be instant."
                    )
                    return

                if attempt_idx + 1 < max_attempts:
                    logger.warning(
                        f"[OllamaLifecycle] Warm-up call returned OK for '{model}' but /api/ps did not confirm "
                        f"residency yet; retrying in {retry_delays[attempt_idx]:.1f}s..."
                    )
                    time.sleep(retry_delays[attempt_idx])
                    continue
                logger.info(f"[OllamaLifecycle] ✅ Warm-up call completed for '{model}' in {load_s:.1f}s.")
                return

            except Exception as req_err:
                err_detail = str(req_err)
                if isinstance(req_err, urllib.error.HTTPError):
                    try:
                        err_body = req_err.read().decode("utf-8", errors="replace").strip()
                        if err_body:
                            err_detail = f"{req_err} — {err_body[:240]}"
                    except Exception:
                        pass
                is_timeout_err = (
                    isinstance(req_err, (TimeoutError, socket.timeout))
                    or "timed out" in err_detail.lower()
                    or "timeout" in err_detail.lower()
                )
                if is_timeout_err:
                    logger.warning(
                        f"[OllamaLifecycle] Warm-up timed out for '{model}' ({err_detail}) — "
                        f"aborting warm-up retries so Ollama stays free for live chat."
                    )
                    return
                if attempt_idx + 1 < max_attempts:
                    wait_s = retry_delays[attempt_idx]
                    logger.warning(
                        f"[OllamaLifecycle] Warm-up transient error on attempt {attempt_idx + 1}/{max_attempts}: "
                        f"{err_detail}. Retrying in {wait_s:.1f}s..."
                    )
                    time.sleep(wait_s)
                else:
                    logger.warning(
                        f"[OllamaLifecycle] Model warm-up failed after {max_attempts} attempts (non-fatal): {err_detail}"
                    )
    except Exception as e:
        logger.warning(f"[OllamaLifecycle] Model warm-up error (non-fatal): {e}")
    finally:
        with manager._warmup_lock:
            if manager._active_warmup_key == warmup_key:
                manager._active_warmup_key = None

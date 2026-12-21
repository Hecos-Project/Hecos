"""
MODULE: hecos/core/llm/backends/ollama_helpers/vram_telemetry.py
PURPOSE: Pre-inference resident model eviction and post-inference usage / GPU VRAM telemetry.
"""

from __future__ import annotations

from typing import Any, Dict, List
import requests

from hecos.core.llm.payload_tracker import update_usage_telemetry
from hecos.core.logging.logger import debug as zlog_debug, info as zlog_info


def evict_other_resident_models(ollama_base: str, target_model: str) -> List[str]:
    """
    Unload any OTHER Ollama model currently pinned in VRAM (e.g. from keep_alive=120m)
    before running inference with `target_model`. Prevents Ollama's scheduler from
    deadlocking behind a 17+ GB model when switching presets.
    """
    evicted: List[str] = []
    base = ollama_base.replace("localhost", "127.0.0.1") if "localhost" in ollama_base else ollama_base
    target_clean = str(target_model or "").replace("ollama/", "", 1).strip()
    target_with_latest = f"{target_clean}:latest" if target_clean and ":" not in target_clean else target_clean
    if not target_clean:
        return evicted

    try:
        ps_resp = requests.get(f"{base}/api/ps", timeout=1.5)
        if ps_resp.status_code != 200:
            return evicted
        models = ps_resp.json().get("models", []) or []
    except Exception:
        return evicted

    for pm in models:
        pm_name = str(pm.get("name") or pm.get("model") or "").strip()
        if not pm_name:
            continue
        pm_with_latest = f"{pm_name}:latest" if ":" not in pm_name else pm_name
        if pm_name in (target_clean, target_with_latest) or pm_with_latest in (target_clean, target_with_latest):
            continue
        try:
            zlog_info("LiteLLM", f"[OLLAMA-DIRECT] Swapping model: unloading '{pm_name}' before '{target_clean}'...")
            requests.post(
                f"{base}/api/generate",
                json={"model": pm_name, "prompt": "", "keep_alive": 0, "stream": False},
                timeout=3.0,
            )
            evicted.append(pm_name)
        except Exception as _ue:
            zlog_debug("LiteLLM", f"[OLLAMA-DIRECT] Non-fatal unload error for '{pm_name}': {_ue}")
    return evicted


def record_usage_and_vram(ollama_base: str, model_param: str, data: Dict[str, Any]) -> None:
    """Update token telemetry and log GPU VRAM residency ratio from /api/ps."""
    try:
        usage = data.get("usage", {})
        if usage:
            update_usage_telemetry(usage)

        try:
            ps_resp = requests.get(f"{ollama_base}/api/ps", timeout=1.0).json()
            m_clean = model_param.replace("ollama/", "")
            for pm in ps_resp.get("models", []):
                pm_name = pm.get("name", "")
                if pm_name == m_clean or pm_name.startswith(m_clean.split(":")[0]):
                    sz_mb = pm.get("size", 0) / (1024 * 1024)
                    vr_mb = pm.get("size_vram", 0) / (1024 * 1024)
                    pct = (vr_mb / sz_mb * 100) if sz_mb > 0 else 0
                    zlog_info(
                        "LiteLLM",
                        f"[GPU MONITOR] Model '{pm_name}' resident in VRAM: "
                        f"{vr_mb:.0f} MB / {sz_mb:.0f} MB ({pct:.1f}%)",
                    )
        except Exception:
            pass
    except Exception:
        pass

"""
hecos/core/onnx_registry/service.py
Unified facade for querying, checking updates, downloading, and removing local ONNX models.
"""
from __future__ import annotations

from typing import Any, Dict

from .downloader import download_model, remove_model
from .runtime_control import get_runtime_info, set_all_runtime, set_model_runtime
from .scanner import list_catalog_models
from .updater import check_all_updates, load_state


def get_registry_payload() -> Dict[str, Any]:
    state = load_state()
    models, registries = list_catalog_models(state)
    for m in models:
        m.update(get_runtime_info(m["id"], bool(m.get("installed"))))
    installed_cnt = sum(1 for m in models if m["installed"])
    active_cnt = sum(1 for m in models if m["runtime_state"] == "active")
    updates_cnt = sum(1 for m in models if m["update_status"] == "update_available")
    total_mb = round(sum(float(m.get("size_mb") or 0.0) for m in models if m["installed"]), 2)
    return {
        "ok": True,
        "summary": {
            "total": len(models),
            "installed": installed_cnt,
            "active": active_cnt,
            "available": len(models) - installed_cnt,
            "updates_available": updates_cnt,
            "disk_mb": total_mb,
        },
        "official_registries": registries,
        "models": models,
    }


__all__ = [
    "get_registry_payload",
    "check_all_updates",
    "download_model",
    "remove_model",
    "set_model_runtime",
    "set_all_runtime",
]

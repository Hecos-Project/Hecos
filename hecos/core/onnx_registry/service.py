"""
hecos/core/onnx_registry/service.py
Unified facade for querying, adding custom/local models, inspecting graphs,
checking updates, downloading, and removing local ONNX models.
"""
from __future__ import annotations

from typing import Any, Dict

from .downloader import download_model, get_download_status, remove_model, start_download_async
from .runtime_control import get_runtime_info, set_all_runtime, set_model_runtime
from .scanner import list_all_entries, list_catalog_models, resolve_model_path
from .telemetry import check_runtime_dependencies, log_onnx
from .updater import check_all_updates, load_state
from .user_models import add_user_url_model, import_local_model, probe_onnx_graph, remove_user_model


def inspect_model_graph(model_id: str) -> Dict[str, Any]:
    """Run a live CPU ONNX Runtime graph probe for any installed catalog/user/discovered model."""
    target = str(model_id or "").strip()
    entry = next((e for e in list_all_entries() if e.get("id") == target), None)
    if not entry:
        return {"ok": False, "error": f"Unknown ONNX model id: {target}"}
    abs_path = resolve_model_path(entry)
    res = probe_onnx_graph(abs_path)
    res["id"] = target
    res["name"] = entry.get("name", target)
    if res.get("ok"):
        log_onnx(
            "info",
            f"[{target}] Inspected ONNX graph: {res['size_mb']} MB, load={res['load_ms']}ms, "
            f"inputs={len(res['inputs'])}, outputs={len(res['outputs'])}",
        )
    else:
        log_onnx("warning", f"[{target}] Graph inspection failed: {res.get('error')}")
    return res


def get_registry_payload() -> Dict[str, Any]:
    state = load_state()
    models, registries = list_catalog_models(state)
    for m in models:
        m.update(get_runtime_info(m["id"], bool(m.get("installed"))))
    installed_cnt = sum(1 for m in models if m["installed"])
    active_cnt = sum(1 for m in models if m["runtime_state"] == "active")
    updates_cnt = sum(1 for m in models if m["update_status"] == "update_available")
    custom_cnt = sum(1 for m in models if m.get("origin") in ("user_url", "user_local", "user_linked", "discovered"))
    total_mb = round(sum(float(m.get("size_mb") or 0.0) for m in models if m["installed"]), 2)
    return {
        "ok": True,
        "summary": {
            "total": len(models),
            "installed": installed_cnt,
            "active": active_cnt,
            "available": len(models) - installed_cnt,
            "updates_available": updates_cnt,
            "custom": custom_cnt,
            "disk_mb": total_mb,
        },
        "dependencies": check_runtime_dependencies(),
        "active_downloads": get_download_status(),
        "official_registries": registries,
        "models": models,
    }


__all__ = [
    "get_registry_payload",
    "check_all_updates",
    "download_model",
    "start_download_async",
    "get_download_status",
    "remove_model",
    "set_model_runtime",
    "set_all_runtime",
    "check_runtime_dependencies",
    "add_user_url_model",
    "import_local_model",
    "remove_user_model",
    "inspect_model_graph",
]

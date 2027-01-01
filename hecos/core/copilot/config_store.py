"""
hecos/core/copilot/config_store.py
Atomic JSON persistence for per-context Copilot Dock preferences
(Global Preset ID, local Voice toggle, dock mode, floating geometry).
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Dict

_LOCK = threading.RLock()
_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "data" / "copilot_dock.json"

_DEFAULT_CONTEXT_CFG: Dict[str, Any] = {
    "preset_id": "default",
    "voice_enabled": False,
}

_DEFAULT_STATE: Dict[str, Any] = {
    "active_context": "general",
    "contexts": {
        "general": {"preset_id": "default", "voice_enabled": False},
        "flows": {"preset_id": "default", "voice_enabled": False},
        "netsearch": {"preset_id": "default", "voice_enabled": False},
    },
    "floating": {
        "width": 410,
        "height": 640,
        "right": 24,
        "top": 72,
    },
}


def _read_raw() -> Dict[str, Any]:
    if not _CONFIG_PATH.exists():
        return json.loads(json.dumps(_DEFAULT_STATE))
    try:
        data = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return json.loads(json.dumps(_DEFAULT_STATE))
        ctxs = data.setdefault("contexts", {})
        if not isinstance(ctxs, dict):
            data["contexts"] = dict(_DEFAULT_STATE["contexts"])
        else:
            for k, v in _DEFAULT_STATE["contexts"].items():
                ctxs.setdefault(k, dict(v))
        flt = data.get("floating")
        if not isinstance(flt, dict):
            data["floating"] = dict(_DEFAULT_STATE["floating"])
        return data
    except Exception:
        return json.loads(json.dumps(_DEFAULT_STATE))


def _write_raw(data: Dict[str, Any]) -> None:
    _CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = _CONFIG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, _CONFIG_PATH)


def get_all_context_configs() -> Dict[str, Any]:
    with _LOCK:
        return _read_raw()


def get_context_config(context_id: str) -> Dict[str, Any]:
    cid = str(context_id or "general").strip().lower() or "general"
    with _LOCK:
        data = _read_raw()
        cfg = dict(_DEFAULT_CONTEXT_CFG)
        cfg.update(data.get("contexts", {}).get(cid) or {})
        return cfg


def save_context_config(context_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
    cid = str(context_id or "general").strip().lower() or "general"
    with _LOCK:
        data = _read_raw()
        ctxs = data.setdefault("contexts", {})
        cur = dict(_DEFAULT_CONTEXT_CFG)
        cur.update(ctxs.get(cid) or {})
        if "preset_id" in patch:
            cur["preset_id"] = str(patch.get("preset_id") or "default").strip() or "default"
        if "voice_enabled" in patch:
            cur["voice_enabled"] = bool(patch.get("voice_enabled"))
        if "dock_open" in patch:
            cur["dock_open"] = bool(patch.get("dock_open"))
        if "dock_mode" in patch:
            dm = str(patch.get("dock_mode") or "docked").strip().lower()
            if dm in ("docked", "floating"):
                cur["dock_mode"] = dm
        ctxs[cid] = cur
        if "floating" in patch and isinstance(patch["floating"], dict):
            flt = dict(_DEFAULT_STATE["floating"])
            flt.update(data.get("floating") or {})
            for key in ("width", "height", "left", "top", "right"):
                if key in patch["floating"] and patch["floating"][key] is not None:
                    try:
                        flt[key] = int(patch["floating"][key])
                    except (TypeError, ValueError):
                        pass
            data["floating"] = flt
        if patch.get("set_active"):
            data["active_context"] = cid
        _write_raw(data)
        return dict(cur)

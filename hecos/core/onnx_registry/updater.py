"""
hecos/core/onnx_registry/updater.py
Atomic sidecar metadata store and HTTP HEAD update checker (ETag / Content-Length)
for local ONNX sensor models. Offline-safe and non-blocking on failures.
"""
from __future__ import annotations

import json
import os
import threading
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .scanner import get_models_root, load_catalog, scan_entry
from .telemetry import emit_presenter, log_onnx

_STATE_FILE = os.path.join(get_models_root(), "onnx_registry_state.json")
_state_lock = threading.RLock()


def load_state() -> Dict[str, Any]:
    with _state_lock:
        if not os.path.isfile(_STATE_FILE):
            return {}
        try:
            with open(_STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}


def save_state(state: Dict[str, Any]) -> None:
    with _state_lock:
        os.makedirs(os.path.dirname(_STATE_FILE), exist_ok=True)
        tmp = f"{_STATE_FILE}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
        os.replace(tmp, _STATE_FILE)


def update_entry_state(model_id: str, updates: Dict[str, Any]) -> None:
    with _state_lock:
        state = load_state()
        cur = dict(state.get(model_id) or {})
        cur.update(updates)
        state[model_id] = cur
        save_state(state)


def probe_remote_headers(download_urls: List[str], timeout_sec: float = 7.0) -> Optional[Dict[str, Any]]:
    """Run HTTP HEAD on candidate URLs and return ETag / Content-Length / URL."""
    for url in download_urls:
        try:
            req = urllib.request.Request(
                url,
                method="HEAD",
                headers={"User-Agent": "Hecos-ONNX-Registry/1.0"},
            )
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                etag = str(resp.headers.get("ETag") or "").strip().strip('"')
                raw_len = resp.headers.get("Content-Length")
                length = int(raw_len) if raw_len and str(raw_len).isdigit() else 0
                return {
                    "url": url,
                    "etag": etag,
                    "content_length": length,
                }
        except Exception:
            continue
    return None


def check_all_updates(timeout_sec: float = 7.0) -> Dict[str, Any]:
    """Check upstream headers for every catalog model and persist comparison metadata."""
    cat = load_catalog()
    state = load_state()
    now_iso = datetime.now(timezone.utc).isoformat()
    results: List[Dict[str, Any]] = []
    updates_found = 0
    offline_count = 0

    for entry in cat.get("models") or []:
        mid = entry["id"]
        urls = list(entry.get("download_urls") or [])
        local = scan_entry(entry, state)
        cur = dict(state.get(mid) or {})
        cur["last_checked_iso"] = now_iso

        probe = probe_remote_headers(urls, timeout_sec=timeout_sec) if urls else None
        if not probe:
            offline_count += 1
            if local["installed"]:
                cur["update_status"] = "unknown_offline"
            else:
                cur["update_status"] = "not_installed"
        else:
            r_etag = probe.get("etag") or ""
            r_len = int(probe.get("content_length") or 0)
            if r_etag:
                cur["remote_etag"] = r_etag
            if r_len:
                cur["remote_length"] = r_len
            if local["installed"]:
                inst_etag = cur.get("installed_etag") or ""
                if inst_etag and r_etag:
                    is_diff = inst_etag != r_etag
                elif r_len and local["size_bytes"]:
                    is_diff = r_len != local["size_bytes"]
                else:
                    is_diff = False
                if is_diff:
                    cur["update_status"] = "update_available"
                    updates_found += 1
                else:
                    cur["update_status"] = "up_to_date"
                    # Baseline ETag for pre-existing local installs whose bytes match upstream
                    if r_etag and not inst_etag and (not r_len or r_len == local["size_bytes"]):
                        cur["installed_etag"] = r_etag
            else:
                cur["update_status"] = "not_installed"

        state[mid] = cur
        results.append(scan_entry(entry, state))

    save_state(state)
    log_onnx(
        "info",
        f"Upstream update check finished: {updates_found} update(s) available, {offline_count} offline/unreachable.",
    )
    if updates_found > 0:
        emit_presenter("onnx_updates_available", f"ONNX update check: {updates_found} model update(s) available.", persist=True)
    return {
        "ok": True,
        "checked_at": now_iso,
        "updates_available": updates_found,
        "offline_count": offline_count,
        "models": results,
    }

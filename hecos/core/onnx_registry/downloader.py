"""
hecos/core/onnx_registry/downloader.py
Safe atomic download and removal operations for local ONNX models.
Strictly scoped inside `hecos/data/models/`.
"""
from __future__ import annotations

import hashlib
import os
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict

from .scanner import load_catalog, resolve_model_path
from .updater import load_state, save_state


def _find_entry(model_id: str) -> Dict[str, Any]:
    target = str(model_id or "").strip()
    for entry in load_catalog().get("models") or []:
        if entry.get("id") == target:
            return entry
    raise KeyError(f"Unknown ONNX model id: {target}")


def download_model(model_id: str, timeout_sec: float = 120.0) -> Dict[str, Any]:
    """Download an ONNX model atomically (*.tmp -> os.replace) and persist ETag/SHA-256."""
    entry = _find_entry(model_id)
    dest_path = resolve_model_path(entry)
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    urls = list(entry.get("download_urls") or [])
    if not urls:
        return {"ok": False, "error": f"No download URLs configured for {model_id}."}

    last_err = ""
    tmp_path = f"{dest_path}.tmp"
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Hecos-ONNX-Registry/1.0"})
            h = hashlib.sha256()
            total = 0
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                etag = str(resp.headers.get("ETag") or "").strip().strip('"')
                raw_len = resp.headers.get("Content-Length")
                remote_len = int(raw_len) if raw_len and str(raw_len).isdigit() else 0
                with open(tmp_path, "wb") as out:
                    while True:
                        chunk = resp.read(1024 * 256)
                        if not chunk:
                            break
                        out.write(chunk)
                        h.update(chunk)
                        total += len(chunk)
            if total <= 0:
                raise IOError("Downloaded empty file.")
            os.replace(tmp_path, dest_path)

            state = load_state()
            cur = dict(state.get(model_id) or {})
            cur.update({
                "installed_etag": etag,
                "remote_etag": etag or cur.get("remote_etag", ""),
                "remote_length": remote_len or total,
                "installed_sha256": h.hexdigest(),
                "update_status": "up_to_date",
                "last_downloaded_iso": datetime.now(timezone.utc).isoformat(),
            })
            state[model_id] = cur
            save_state(state)

            return {
                "ok": True,
                "id": model_id,
                "path": dest_path.replace("\\", "/"),
                "size_bytes": total,
                "size_mb": round(total / (1024 * 1024), 2),
                "sha256": h.hexdigest(),
                "source_url": url,
            }
        except Exception as exc:
            last_err = str(exc)
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass

    return {"ok": False, "error": f"Failed to download {model_id}: {last_err}"}


def remove_model(model_id: str) -> Dict[str, Any]:
    """Delete an installed ONNX model file safely and clear its installed state metadata."""
    entry = _find_entry(model_id)
    dest_path = resolve_model_path(entry)
    existed = os.path.isfile(dest_path)
    if existed:
        os.remove(dest_path)

    state = load_state()
    cur = dict(state.get(model_id) or {})
    cur.pop("installed_etag", None)
    cur.pop("installed_sha256", None)
    cur["update_status"] = "not_installed"
    state[model_id] = cur
    save_state(state)

    return {"ok": True, "id": model_id, "removed": existed}

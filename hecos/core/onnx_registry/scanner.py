"""
hecos/core/onnx_registry/scanner.py
Catalog loader, local disk status scanner, and cached SHA-256 inspector for ONNX models.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
_CATALOG_PATH = os.path.join(_HERE, "catalog.json")
_REPO_ROOT = os.path.abspath(os.path.join(_HERE, "..", "..", ".."))
_MODELS_ROOT = os.path.join(_REPO_ROOT, "hecos", "data", "models")

_hash_lock = threading.Lock()
_hash_cache: Dict[str, Tuple[int, int, str]] = {}


def get_repo_root() -> str:
    return _REPO_ROOT


def get_models_root() -> str:
    return _MODELS_ROOT


def load_catalog() -> Dict[str, Any]:
    with open(_CATALOG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def resolve_model_path(entry: Dict[str, Any]) -> str:
    ext = str(entry.get("external_abs_path") or "").strip()
    if ext:
        return os.path.abspath(ext)
    rel = str(entry.get("local_rel_path") or "").replace("/", os.sep)
    abs_path = os.path.abspath(os.path.join(_REPO_ROOT, rel))
    # Strict containment check inside hecos/data/models
    models_abs = os.path.abspath(_MODELS_ROOT)
    if not abs_path.startswith(models_abs + os.sep):
        raise ValueError(f"Model path escapes models root: {rel}")
    return abs_path


def _compute_sha256_cached(abs_path: str, size_bytes: int, mtime_ns: int) -> str:
    with _hash_lock:
        cached = _hash_cache.get(abs_path)
        if cached and cached[0] == size_bytes and cached[1] == mtime_ns:
            return cached[2]
    h = hashlib.sha256()
    with open(abs_path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    digest = h.hexdigest()
    with _hash_lock:
        _hash_cache[abs_path] = (size_bytes, mtime_ns, digest)
    return digest


def scan_entry(entry: Dict[str, Any], sidecar_state: Dict[str, Any]) -> Dict[str, Any]:
    abs_path = resolve_model_path(entry)
    installed = os.path.isfile(abs_path)
    size_bytes = 0
    mtime_iso = ""
    sha256 = ""

    if installed:
        st = os.stat(abs_path)
        size_bytes = int(st.st_size)
        mtime_iso = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat()
        if size_bytes > 0:
            try:
                sha256 = _compute_sha256_cached(abs_path, size_bytes, int(st.st_mtime_ns))
            except Exception:
                sha256 = ""
        else:
            installed = False

    rec = dict(sidecar_state.get(entry["id"]) or {})
    status = "installed" if installed else "not_installed"
    update_status = rec.get("update_status") or ("unknown" if installed else "not_installed")
    if installed and rec.get("remote_etag") and rec.get("installed_etag"):
        update_status = "up_to_date" if rec["remote_etag"] == rec["installed_etag"] else "update_available"
    elif installed and rec.get("remote_length") and size_bytes:
        if int(rec["remote_length"]) != size_bytes:
            update_status = "update_available"
        elif update_status not in ("update_available", "unknown_offline"):
            update_status = "up_to_date"

    return {
        "id": entry["id"],
        "name": entry.get("name", entry["id"]),
        "category": entry.get("category", "vision"),
        "task": entry.get("task", ""),
        "filename": entry.get("filename", ""),
        "local_rel_path": entry.get("local_rel_path", ""),
        "local_abs_path": abs_path.replace("\\", "/"),
        "approx_mb": entry.get("approx_mb", 0),
        "size_bytes": size_bytes,
        "size_mb": round(size_bytes / (1024 * 1024), 2) if size_bytes else 0.0,
        "mtime_iso": mtime_iso,
        "sha256": sha256,
        "sha256_short": sha256[:12] if sha256 else "",
        "license": entry.get("license", ""),
        "integration_status": entry.get("integration_status", "staged"),
        "origin": entry.get("origin", "official"),
        "is_external_link": bool(entry.get("external_abs_path")),
        "used_by": entry.get("used_by", ""),
        "classes_info": entry.get("classes_info", ""),
        "official_url": entry.get("official_url", ""),
        "download_urls": list(entry.get("download_urls") or []),
        "description": entry.get("description", ""),
        "installed": installed,
        "status": status,
        "update_status": update_status,
        "last_checked_iso": rec.get("last_checked_iso", ""),
        "remote_size_mb": round(int(rec["remote_length"]) / (1024 * 1024), 2) if rec.get("remote_length") else 0.0,
    }


def list_all_entries() -> List[Dict[str, Any]]:
    """Return merged catalog entries: official + user-added + auto-discovered on disk."""
    from .user_models import discover_untracked_models, load_user_models

    cat = load_catalog()
    official = [dict(e, origin="official") for e in (cat.get("models") or [])]
    user_entries = load_user_models()
    merged = official + user_entries

    known_paths = set()
    for e in merged:
        try:
            known_paths.add(resolve_model_path(e))
        except Exception:
            pass

    discovered = discover_untracked_models(known_paths)
    return merged + discovered


def list_catalog_models(sidecar_state: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    cat = load_catalog()
    models = [scan_entry(entry, sidecar_state) for entry in list_all_entries()]
    registries = list(cat.get("official_registries") or [])
    return models, registries

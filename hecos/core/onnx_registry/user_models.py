"""
hecos/core/onnx_registry/user_models.py
Persistent user-defined ONNX model registry (`user_catalog.json`), local `.onnx`
import/linking, folder auto-discovery, and ONNX Runtime graph inspection.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from typing import Any, Dict, List, Optional, Set
from urllib.parse import urlparse

from .scanner import get_models_root, resolve_model_path
from .telemetry import emit_presenter, log_onnx

_USER_CAT_PATH = os.path.join(get_models_root(), "user_catalog.json")
_user_lock = threading.RLock()
_VALID_CATEGORIES = {"vision", "audio", "safety", "custom"}
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(text: str) -> str:
    s = _SLUG_RE.sub("_", str(text or "").strip().lower()).strip("_")
    return s[:48] or f"model_{int(time.time())}"


def load_user_models() -> List[Dict[str, Any]]:
    with _user_lock:
        if not os.path.isfile(_USER_CAT_PATH):
            return []
        try:
            with open(_USER_CAT_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            models = data.get("models") if isinstance(data, dict) else data
            return list(models) if isinstance(models, list) else []
        except Exception as exc:
            log_onnx("warning", f"Could not read user_catalog.json: {exc}")
            return []


def save_user_models(models: List[Dict[str, Any]]) -> None:
    with _user_lock:
        os.makedirs(os.path.dirname(_USER_CAT_PATH), exist_ok=True)
        tmp = f"{_USER_CAT_PATH}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"schema_version": "1.0", "models": models}, f, indent=2, ensure_ascii=False)
        os.replace(tmp, _USER_CAT_PATH)


def probe_onnx_graph(abs_path: str) -> Dict[str, Any]:
    """Run a fast CPU ONNX Runtime session load to inspect inputs/outputs and timing."""
    if not abs_path or not os.path.isfile(abs_path):
        return {"ok": False, "error": f"File not found: {abs_path}"}
    size_bytes = os.path.getsize(abs_path)
    if size_bytes < 1024:
        return {"ok": False, "error": f"File too small ({size_bytes} bytes) to be a valid ONNX model."}
    with open(abs_path, "rb") as fh:
        head = fh.read(128)
    if head.startswith(b"version https://git-lfs.github.com/spec/") or head.lstrip().lower().startswith((b"<!doctype", b"<html")):
        return {"ok": False, "error": "File is a Git LFS pointer or HTML page, not a binary ONNX model."}
    t0 = time.monotonic()
    try:
        import onnxruntime as ort
        sess = ort.InferenceSession(abs_path, providers=["CPUExecutionProvider"])
        elapsed_ms = round((time.monotonic() - t0) * 1000.0, 1)
        inputs = [{"name": i.name, "shape": [str(d) for d in i.shape], "type": str(i.type)} for i in sess.get_inputs()]
        outputs = [{"name": o.name, "shape": [str(d) for d in o.shape], "type": str(o.type)} for o in sess.get_outputs()]
        providers = list(sess.get_providers())
        del sess
        return {
            "ok": True,
            "path": abs_path.replace("\\", "/"),
            "size_mb": round(size_bytes / (1024 * 1024), 2),
            "load_ms": elapsed_ms,
            "providers": providers,
            "inputs": inputs,
            "outputs": outputs,
        }
    except Exception as exc:
        return {"ok": False, "error": f"ONNX Runtime failed to load model: {exc}"}


def add_user_url_model(
    name: str,
    url: str,
    category: str = "custom",
    task: str = "",
    description: str = "",
    license_name: str = "custom",
) -> Dict[str, Any]:
    """Register a user-supplied direct .onnx download URL in user_catalog.json."""
    clean_name = str(name or "").strip()
    clean_url = str(url or "").strip()
    if not clean_name:
        return {"ok": False, "error": "Model name is required."}
    parsed = urlparse(clean_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return {"ok": False, "error": "URL must start with http:// or https://."}

    cat = str(category or "custom").strip().lower()
    if cat not in _VALID_CATEGORIES:
        cat = "custom"

    slug = _slugify(clean_name)
    url_tail = os.path.basename(parsed.path or "")
    filename = url_tail if url_tail.lower().endswith(".onnx") else f"{slug}.onnx"
    filename = re.sub(r"[^A-Za-z0-9._-]", "_", filename)

    with _user_lock:
        models = load_user_models()
        existing_ids = {m.get("id") for m in models}
        model_id = f"user_{slug}"
        n = 2
        while model_id in existing_ids:
            model_id = f"user_{slug}_{n}"
            n += 1

        entry = {
            "id": model_id,
            "name": clean_name,
            "category": cat,
            "task": str(task or "Custom ONNX Model").strip(),
            "filename": filename,
            "local_rel_path": f"hecos/data/models/custom/{cat}/{filename}",
            "approx_mb": 0.0,
            "license": str(license_name or "custom").strip(),
            "integration_status": "custom",
            "origin": "user_url",
            "used_by": "User-added (staged — no runtime adapter bound yet)",
            "classes_info": "Use Inspect to view tensor inputs/outputs.",
            "official_url": clean_url,
            "download_urls": [clean_url],
            "description": str(description or f"Custom ONNX model added from URL ({parsed.netloc}).").strip(),
        }
        models.append(entry)
        save_user_models(models)

    log_onnx("info", f"[{model_id}] Added custom URL model '{clean_name}' ({cat}) -> {clean_url}")
    emit_presenter("onnx_custom_added", f"ONNX custom model added: {clean_name} (from URL)", persist=True)
    return {"ok": True, "entry": entry}


def import_local_model(
    source_path: str,
    name: str = "",
    category: str = "custom",
    task: str = "",
    description: str = "",
    copy_file: bool = True,
) -> Dict[str, Any]:
    """Validate and import (copy or non-destructively link) a local `.onnx` file."""
    src = os.path.abspath(str(source_path or "").strip().strip('"'))
    if not src or not os.path.isfile(src):
        return {"ok": False, "error": f"File not found: {src}"}
    if not src.lower().endswith(".onnx"):
        return {"ok": False, "error": "Selected file must have a .onnx extension."}

    probe = probe_onnx_graph(src)
    if not probe.get("ok"):
        log_onnx("error", f"[import] Rejected local ONNX file '{src}': {probe.get('error')}")
        return {"ok": False, "error": probe.get("error", "Invalid ONNX file.")}

    cat = str(category or "custom").strip().lower()
    if cat not in _VALID_CATEGORIES:
        cat = "custom"
    base_name = os.path.basename(src)
    clean_name = str(name or os.path.splitext(base_name)[0].replace("_", " ")).strip()
    slug = _slugify(clean_name)

    if copy_file:
        dest_dir = os.path.join(get_models_root(), "custom", cat)
        os.makedirs(dest_dir, exist_ok=True)
        dest_path = os.path.join(dest_dir, re.sub(r"[^A-Za-z0-9._-]", "_", base_name))
        if os.path.normcase(src) != os.path.normcase(dest_path):
            tmp = f"{dest_path}.tmp"
            shutil.copy2(src, tmp)
            os.replace(tmp, dest_path)
        local_rel = f"hecos/data/models/custom/{cat}/{os.path.basename(dest_path)}"
        external_abs = ""
        origin = "user_local"
        used_by = "Imported into hecos/data/models (staged)"
    else:
        dest_path = src
        local_rel = ""
        external_abs = src.replace("\\", "/")
        origin = "user_linked"
        used_by = "Linked external file (read-only reference)"

    with _user_lock:
        models = load_user_models()
        existing_ids = {m.get("id") for m in models}
        model_id = f"user_{slug}"
        n = 2
        while model_id in existing_ids:
            model_id = f"user_{slug}_{n}"
            n += 1

        in_summary = ", ".join(f"{x['name']}{x['shape']}" for x in probe.get("inputs", [])[:3])
        out_summary = ", ".join(f"{x['name']}{x['shape']}" for x in probe.get("outputs", [])[:3])
        entry = {
            "id": model_id,
            "name": clean_name,
            "category": cat,
            "task": str(task or "Local ONNX Model").strip(),
            "filename": os.path.basename(dest_path),
            "local_rel_path": local_rel,
            "external_abs_path": external_abs,
            "approx_mb": probe.get("size_mb", 0.0),
            "license": "local",
            "integration_status": "custom",
            "origin": origin,
            "used_by": used_by,
            "classes_info": f"Inputs: {in_summary or '—'} · Outputs: {out_summary or '—'}",
            "official_url": "",
            "download_urls": [],
            "description": str(description or f"Local ONNX model ({'copied' if copy_file else 'linked'}).").strip(),
        }
        models.append(entry)
        save_user_models(models)

    log_onnx(
        "info",
        f"[{model_id}] Imported local ONNX '{clean_name}' ({'copied' if copy_file else 'linked'}, "
        f"{probe.get('size_mb')} MB, load={probe.get('load_ms')}ms) -> {dest_path}",
    )
    emit_presenter("onnx_custom_added", f"ONNX local model imported: {clean_name} ({probe.get('size_mb')} MB · verified)", persist=True)
    return {"ok": True, "entry": entry, "probe": probe}


def remove_user_model(model_id: str, delete_file: bool = True) -> Dict[str, Any]:
    """Remove a user-registered model from user_catalog.json (never deletes externally linked files)."""
    target = str(model_id or "").strip()
    removed_entry: Optional[Dict[str, Any]] = None
    with _user_lock:
        models = load_user_models()
        kept = []
        for m in models:
            if m.get("id") == target:
                removed_entry = m
            else:
                kept.append(m)
        if not removed_entry:
            return {"ok": False, "error": f"User model not found: {target}"}
        save_user_models(kept)

    deleted_file = False
    if delete_file and not removed_entry.get("external_abs_path"):
        try:
            abs_path = resolve_model_path(removed_entry)
            if os.path.isfile(abs_path):
                os.remove(abs_path)
                deleted_file = True
        except Exception as exc:
            log_onnx("warning", f"[{target}] Could not delete model file: {exc}")

    log_onnx("info", f"[{target}] Removed custom catalog entry '{removed_entry.get('name')}' (deleted_file={deleted_file})")
    emit_presenter("onnx_removed", f"ONNX custom model removed: {removed_entry.get('name')}", persist=True)
    return {"ok": True, "id": target, "deleted_file": deleted_file}


def discover_untracked_models(known_abs_paths: Set[str]) -> List[Dict[str, Any]]:
    """Auto-discover any `.onnx` file dropped manually inside `hecos/data/models/`."""
    root = get_models_root()
    if not os.path.isdir(root):
        return []
    known_norm = {os.path.normcase(os.path.abspath(p)) for p in known_abs_paths if p}
    repo_root = os.path.abspath(os.path.join(root, "..", "..", ".."))
    found: List[Dict[str, Any]] = []
    for r, _dirs, files in os.walk(root):
        for fn in sorted(files):
            if not fn.lower().endswith(".onnx"):
                continue
            abs_p = os.path.abspath(os.path.join(r, fn))
            if os.path.normcase(abs_p) in known_norm:
                continue
            rel = os.path.relpath(abs_p, repo_root).replace("\\", "/")
            rel_inside = os.path.relpath(abs_p, root).replace("\\", "/")
            parts = rel_inside.split("/")
            cat = parts[0].lower() if len(parts) > 1 and parts[0].lower() in _VALID_CATEGORIES else "custom"
            stem = os.path.splitext(fn)[0]
            found.append({
                "id": f"disc_{_slugify(rel_inside)}",
                "name": stem.replace("_", " "),
                "category": cat,
                "task": "Detected ONNX File",
                "filename": fn,
                "local_rel_path": rel,
                "external_abs_path": "",
                "approx_mb": round(os.path.getsize(abs_p) / (1024 * 1024), 2),
                "license": "local",
                "integration_status": "custom",
                "origin": "discovered",
                "used_by": "Manually placed in hecos/data/models (auto-discovered)",
                "classes_info": "Click Inspect to view tensor inputs/outputs.",
                "official_url": "",
                "download_urls": [],
                "description": f"Auto-discovered on disk at `{rel}`.",
            })
    return found

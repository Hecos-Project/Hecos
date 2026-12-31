"""
hecos/core/onnx_registry/downloader.py
Safe, atomic, integrity-validated download and removal operations for local ONNX models.
Reports live progress to the UI, Log Command Center (`ONNX`), and Presenter feed.
Strictly scoped inside `hecos/data/models/`.
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict

from .scanner import list_all_entries, resolve_model_path
from .telemetry import emit_presenter, log_onnx
from .updater import load_state, save_state

_MIN_MODEL_BYTES = 16 * 1024  # Reject empty or Git LFS pointer text files
_LFS_SIGNATURE = b"version https://git-lfs.github.com/spec/"

_jobs_lock = threading.RLock()
_jobs: Dict[str, Dict[str, Any]] = {}


def _find_entry(model_id: str) -> Dict[str, Any]:
    target = str(model_id or "").strip()
    for entry in list_all_entries():
        if entry.get("id") == target:
            return entry
    raise KeyError(f"Unknown ONNX model id: {target}")


def get_download_status(model_id: str | None = None) -> Dict[str, Any]:
    """Return a snapshot of active/recent ONNX model downloads."""
    with _jobs_lock:
        if model_id:
            return dict(_jobs.get(model_id) or {"model_id": model_id, "running": False, "state": "idle"})
        return {k: dict(v) for k, v in _jobs.items()}


def _set_job(model_id: str, **fields: Any) -> Dict[str, Any]:
    with _jobs_lock:
        cur = dict(_jobs.get(model_id) or {"model_id": model_id})
        cur.update(fields)
        _jobs[model_id] = cur
        return dict(cur)


def _validate_onnx_file(tmp_path: str, model_id: str) -> Dict[str, Any]:
    """Verify the downloaded file is a real binary ONNX graph (not HTML or LFS pointer)."""
    size = os.path.getsize(tmp_path)
    if size < _MIN_MODEL_BYTES:
        raise IOError(f"Downloaded file is too small ({size} bytes) — possible LFS pointer or broken URL.")
    with open(tmp_path, "rb") as fh:
        head = fh.read(128)
    if head.startswith(_LFS_SIGNATURE) or head.lstrip().lower().startswith((b"<!doctype", b"<html")):
        raise IOError("Downloaded content is HTML or a Git LFS pointer, not an ONNX binary.")

    info: Dict[str, Any] = {"verified_ort": False, "inputs": [], "outputs": []}
    try:
        import onnxruntime as ort
        sess = ort.InferenceSession(tmp_path, providers=["CPUExecutionProvider"])
        info["verified_ort"] = True
        info["inputs"] = [f"{i.name}{i.shape}" for i in sess.get_inputs()[:4]]
        info["outputs"] = [f"{o.name}{o.shape}" for o in sess.get_outputs()[:4]]
        del sess
    except Exception as exc:
        # Log warning but don't block valid models that require custom ops / newer ORT
        log_onnx("warning", f"[{model_id}] ONNX Runtime probe warning (file kept if binary): {exc}")
        raise IOError(f"ONNX Runtime validation failed: {exc}") from exc
    return info


def download_model(model_id: str, timeout_sec: float = 120.0) -> Dict[str, Any]:
    """Download an ONNX model atomically (*.tmp -> validate -> os.replace) with full logging & Presenter updates."""
    entry = _find_entry(model_id)
    model_name = entry.get("name", model_id)
    dest_path = resolve_model_path(entry)
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    urls = list(entry.get("download_urls") or [])
    if not urls:
        msg = f"No download URLs configured for {model_id}."
        log_onnx("error", f"[{model_id}] {msg}")
        return {"ok": False, "error": msg}

    t0 = time.monotonic()
    _set_job(
        model_id,
        name=model_name,
        running=True,
        state="downloading",
        downloaded_bytes=0,
        total_bytes=int(float(entry.get("approx_mb") or 0) * 1024 * 1024),
        percent=0,
        speed_kbps=0.0,
        error="",
        source_url="",
        updated_at=time.time(),
    )
    log_onnx("info", f"[{model_id}] Starting download of '{model_name}' (~{entry.get('approx_mb', 0)} MB) -> {dest_path}")
    emit_presenter("onnx_download_started", f"ONNX download started: {model_name} (~{entry.get('approx_mb', 0)} MB)", persist=True)

    last_err = ""
    tmp_path = f"{dest_path}.tmp"
    for idx, url in enumerate(urls):
        try:
            if idx > 0:
                log_onnx("warning", f"[{model_id}] Retrying fallback URL ({idx + 1}/{len(urls)}): {url}")
            req = urllib.request.Request(url, headers={"User-Agent": "Hecos-ONNX-Registry/1.1"})
            h = hashlib.sha256()
            total = 0
            last_pct_logged = -1
            last_ui_ts = 0.0
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                etag = str(resp.headers.get("ETag") or "").strip().strip('"')
                raw_len = resp.headers.get("Content-Length")
                remote_len = int(raw_len) if raw_len and str(raw_len).isdigit() else 0
                expected = remote_len or int(float(entry.get("approx_mb") or 0) * 1024 * 1024)
                _set_job(model_id, total_bytes=expected, source_url=url)
                with open(tmp_path, "wb") as out:
                    while True:
                        chunk = resp.read(1024 * 128)
                        if not chunk:
                            break
                        out.write(chunk)
                        h.update(chunk)
                        total += len(chunk)
                        now = time.monotonic()
                        if now - last_ui_ts >= 0.3 or (expected > 0 and total >= expected):
                            last_ui_ts = now
                            elapsed = max(0.05, now - t0)
                            pct = min(99, int(total * 100 / expected)) if expected > 0 else 0
                            spd = round((total / 1024.0) / elapsed, 1)
                            _set_job(
                                model_id,
                                downloaded_bytes=total,
                                total_bytes=max(expected, total),
                                percent=pct,
                                speed_kbps=spd,
                                updated_at=time.time(),
                            )
                            if pct >= last_pct_logged + 25 and pct < 100:
                                last_pct_logged = pct
                                log_onnx("debug", f"[{model_id}] Download progress: {pct}% ({total / 1024 / 1024:.2f} MB, {spd} KB/s)")

            if total <= 0:
                raise IOError("Downloaded empty file.")

            _set_job(model_id, state="validating", percent=99, downloaded_bytes=total, updated_at=time.time())
            log_onnx("debug", f"[{model_id}] Validating ONNX binary with ONNX Runtime (CPUExecutionProvider)...")
            probe = _validate_onnx_file(tmp_path, model_id)
            os.replace(tmp_path, dest_path)

            digest = h.hexdigest()
            size_mb = round(total / (1024 * 1024), 2)
            elapsed_s = round(time.monotonic() - t0, 2)
            state = load_state()
            cur = dict(state.get(model_id) or {})
            cur.update({
                "installed_etag": etag,
                "remote_etag": etag or cur.get("remote_etag", ""),
                "remote_length": remote_len or total,
                "installed_sha256": digest,
                "update_status": "up_to_date",
                "last_downloaded_iso": datetime.now(timezone.utc).isoformat(),
            })
            state[model_id] = cur
            save_state(state)

            _set_job(
                model_id,
                running=False,
                state="completed",
                downloaded_bytes=total,
                total_bytes=total,
                percent=100,
                speed_kbps=round((total / 1024.0) / max(0.05, elapsed_s), 1),
                error="",
                updated_at=time.time(),
            )
            log_onnx(
                "info",
                f"[{model_id}] Download COMPLETED: '{model_name}' ({size_mb} MB in {elapsed_s}s, "
                f"sha256={digest[:12]}, ort_verified={probe['verified_ort']}, "
                f"inputs={probe['inputs']}, outputs={probe['outputs']})",
            )
            emit_presenter(
                "onnx_download_completed",
                f"ONNX ready: {model_name} ({size_mb} MB in {elapsed_s}s · verified)",
                persist=True,
            )

            return {
                "ok": True,
                "id": model_id,
                "path": dest_path.replace("\\", "/"),
                "size_bytes": total,
                "size_mb": size_mb,
                "sha256": digest,
                "source_url": url,
                "verified_ort": probe["verified_ort"],
                "inputs": probe["inputs"],
                "outputs": probe["outputs"],
            }
        except Exception as exc:
            last_err = str(exc)
            log_onnx("warning", f"[{model_id}] Download attempt failed ({url}): {last_err}")
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass

    err_msg = f"Failed to download {model_id}: {last_err}"
    _set_job(model_id, running=False, state="error", error=err_msg, updated_at=time.time())
    log_onnx("error", f"[{model_id}] {err_msg}")
    emit_presenter("onnx_download_failed", f"ONNX download failed: {model_name} — {last_err}", persist=True)
    return {"ok": False, "error": err_msg}


def start_download_async(model_id: str, timeout_sec: float = 180.0) -> Dict[str, Any]:
    """Start downloading an ONNX model in a background thread and return immediate status."""
    entry = _find_entry(model_id)
    with _jobs_lock:
        existing = _jobs.get(model_id)
        if existing and existing.get("running"):
            return {"ok": True, "already_running": True, "job": dict(existing)}
    job = _set_job(
        model_id,
        name=entry.get("name", model_id),
        running=True,
        state="starting",
        downloaded_bytes=0,
        total_bytes=int(float(entry.get("approx_mb") or 0) * 1024 * 1024),
        percent=0,
        speed_kbps=0.0,
        error="",
        updated_at=time.time(),
    )

    def _runner():
        download_model(model_id, timeout_sec=timeout_sec)

    threading.Thread(target=_runner, daemon=True, name=f"OnnxDownload-{model_id}").start()
    return {"ok": True, "started": True, "job": job}


def remove_model(model_id: str) -> Dict[str, Any]:
    """Delete an installed ONNX model file safely (never deletes externally linked files)."""
    entry = _find_entry(model_id)
    model_name = entry.get("name", model_id)
    if entry.get("external_abs_path"):
        from .user_models import remove_user_model
        return remove_user_model(model_id, delete_file=False)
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

    with _jobs_lock:
        _jobs.pop(model_id, None)

    if existed:
        log_onnx("info", f"[{model_id}] Removed local ONNX file: {dest_path}")
        emit_presenter("onnx_removed", f"ONNX model removed: {model_name}", persist=True)
    return {"ok": True, "id": model_id, "removed": existed}

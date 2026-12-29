"""
hecos/core/logging/rotation.py
Windows-safe size-based log rotation with human-readable timestamped archives
and configurable time retention (matching Proactive Companion Live Journal):
  today_only | 1_month | 3_months | 6_months | forever
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import threading
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

VALID_LOG_RETENTIONS = ("today_only", "1_month", "3_months", "6_months", "forever")
DEFAULT_LOG_RETENTION = "3_months"
DEFAULT_MAX_FILE_MB = 10

_RETENTION_DAYS: Dict[str, int] = {
    "1_month": 30,
    "3_months": 90,
    "6_months": 180,
}

_ARCHIVE_DATE_RE = re.compile(r"_(\d{4}-\d{2}-\d{2})_\d{2}-\d{2}-\d{2}(?:_\d+)?\.(?:log|txt)$")
_LEGACY_ROT_RE = re.compile(r"\.(?:log|txt)\.\d+$")
_TEXT_LOCKS: Dict[str, threading.Lock] = {}
_TEXT_LOCKS_GUARD = threading.Lock()


def normalize_retention(val: Optional[str]) -> str:
    mode = str(val or DEFAULT_LOG_RETENTION).strip().lower()
    return mode if mode in VALID_LOG_RETENTIONS else DEFAULT_LOG_RETENTION


def compute_retention_cutoff(retention: Optional[str], now_dt: Optional[datetime] = None) -> Optional[datetime]:
    """Return inclusive earliest local datetime allowed, or None for 'forever'."""
    mode = normalize_retention(retention)
    if mode == "forever":
        return None
    ref = now_dt or datetime.now()
    if mode == "today_only":
        return ref.replace(hour=0, minute=0, second=0, microsecond=0)
    days = _RETENTION_DAYS.get(mode, 90)
    return (ref - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)


def build_dated_archive_path(filepath: str, now_dt: Optional[datetime] = None) -> str:
    """Return e.g. `logs/hecos_main_2026-12-29_12-19-05.log` without colliding."""
    folder = os.path.dirname(filepath)
    base = os.path.basename(filepath)
    stem, ext = os.path.splitext(base)
    if not ext:
        ext = ".log"
    stamp = (now_dt or datetime.now()).strftime("%Y-%m-%d_%H-%M-%S")
    cand = os.path.join(folder, f"{stem}_{stamp}{ext}")
    idx = 1
    while os.path.exists(cand):
        cand = os.path.join(folder, f"{stem}_{stamp}_{idx}{ext}")
        idx += 1
    return cand


def _archive_timestamp(path: str) -> Optional[datetime]:
    name = os.path.basename(path)
    m = _ARCHIVE_DATE_RE.search(name)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y-%m-%d")
        except Exception:
            pass
    try:
        return datetime.fromtimestamp(os.path.getmtime(path))
    except Exception:
        return None


def prune_rotated_logs(
    logs_dir: str,
    retention: Optional[str] = DEFAULT_LOG_RETENTION,
    *,
    stem_filter: Optional[str] = None,
    now_dt: Optional[datetime] = None,
) -> Tuple[int, int]:
    """Delete archived dated/legacy rotated log files older than `retention`.
    Returns `(deleted_count, freed_bytes)`. Never deletes active un-dated `.log` files.
    """
    cutoff = compute_retention_cutoff(retention, now_dt=now_dt)
    if cutoff is None or not os.path.isdir(logs_dir):
        return 0, 0

    deleted = 0
    freed = 0
    for name in os.listdir(logs_dir):
        is_dated = bool(_ARCHIVE_DATE_RE.search(name))
        is_legacy = bool(_LEGACY_ROT_RE.search(name))
        if not (is_dated or is_legacy):
            continue
        if stem_filter and not (name.startswith(f"{stem_filter}_") or name.startswith(f"{stem_filter}.log.")):
            continue
        full = os.path.join(logs_dir, name)
        if not os.path.isfile(full):
            continue
        ts = _archive_timestamp(full)
        if ts is None or ts >= cutoff:
            continue
        try:
            sz = os.path.getsize(full)
            os.remove(full)
            deleted += 1
            freed += sz
        except OSError:
            pass
    return deleted, freed


def rotate_file_safely(filepath: str, *, retention: Optional[str] = DEFAULT_LOG_RETENTION) -> Optional[str]:
    """Windows-safe rotation: atomic rename first, copy+truncate fallback on WinError 32."""
    if not os.path.isfile(filepath):
        return None
    try:
        if os.path.getsize(filepath) <= 0:
            return None
    except OSError:
        return None

    archive = build_dated_archive_path(filepath)
    try:
        os.replace(filepath, archive)
    except OSError:
        # Fallback for Windows file-sharing locks (e.g. PowerShell Get-Content -Wait)
        try:
            shutil.copy2(filepath, archive)
            with open(filepath, "w", encoding="utf-8"):
                pass
        except OSError:
            try:
                if os.path.exists(archive):
                    os.remove(archive)
            except OSError:
                pass
            return None

    stem = os.path.splitext(os.path.basename(filepath))[0]
    prune_rotated_logs(os.path.dirname(filepath), retention=retention, stem_filter=stem)
    return archive


class DatedRotatingFileHandler(logging.FileHandler):
    """Size-based rotating FileHandler creating timestamped archives & pruning by retention."""

    def __init__(
        self,
        filename: str,
        max_bytes: int = DEFAULT_MAX_FILE_MB * 1024 * 1024,
        retention: str = DEFAULT_LOG_RETENTION,
        encoding: str = "utf-8",
    ) -> None:
        self.max_bytes = max(256 * 1024, int(max_bytes))
        self.retention = normalize_retention(retention)
        os.makedirs(os.path.dirname(os.path.abspath(filename)), exist_ok=True)
        super().__init__(filename, mode="a", encoding=encoding, delay=False)

    def set_policy(self, *, max_bytes: Optional[int] = None, retention: Optional[str] = None) -> None:
        self.acquire()
        try:
            if max_bytes is not None:
                self.max_bytes = max(256 * 1024, int(max_bytes))
            if retention is not None:
                self.retention = normalize_retention(retention)
        finally:
            self.release()

    def _should_rollover(self, msg_len: int) -> bool:
        if self.max_bytes <= 0:
            return False
        try:
            if self.stream is None:
                self.stream = self._open()
            self.stream.seek(0, os.SEEK_END)
            return (self.stream.tell() + msg_len) >= self.max_bytes
        except OSError:
            return False

    def doRollover(self) -> None:
        if self.stream:
            try:
                self.stream.close()
            except OSError:
                pass
            self.stream = None

        archived = rotate_file_safely(self.baseFilename, retention=self.retention)
        if archived is None:
            # Hard Windows lock: switch to a fresh dated file so active file never grows forever
            try:
                if os.path.isfile(self.baseFilename) and os.path.getsize(self.baseFilename) >= self.max_bytes:
                    self.baseFilename = build_dated_archive_path(self.baseFilename)
            except OSError:
                pass

        self.stream = self._open()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record) + self.terminator
            if self._should_rollover(len(msg.encode(self.encoding or "utf-8", errors="replace"))):
                self.doRollover()
            if self.stream is None:
                self.stream = self._open()
            self.stream.write(msg)
            self.flush()
        except Exception:
            self.handleError(record)


def _get_text_lock(filepath: str) -> threading.Lock:
    key = os.path.abspath(filepath).lower()
    with _TEXT_LOCKS_GUARD:
        lock = _TEXT_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _TEXT_LOCKS[key] = lock
        return lock


def append_rotated_text(
    filepath: str,
    text: str,
    *,
    max_bytes: int = DEFAULT_MAX_FILE_MB * 1024 * 1024,
    retention: str = DEFAULT_LOG_RETENTION,
) -> None:
    """Thread-safe append to raw log files (e.g. payloads.log) with dated size rotation."""
    lock = _get_text_lock(filepath)
    with lock:
        os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
        try:
            if os.path.isfile(filepath) and os.path.getsize(filepath) >= max(256 * 1024, int(max_bytes)):
                rotate_file_safely(filepath, retention=retention)
        except OSError:
            pass
        with open(filepath, "a", encoding="utf-8") as fh:
            fh.write(text)


def rotate_and_prune_directory(
    logs_dir: str,
    *,
    max_file_mb: int = DEFAULT_MAX_FILE_MB,
    retention: str = DEFAULT_LOG_RETENTION,
    force_rotate: bool = False,
) -> Dict[str, object]:
    """Rotate oversized (or all active, if force_rotate) logs and prune expired archives."""
    max_bytes = max(1, int(max_file_mb or DEFAULT_MAX_FILE_MB)) * 1024 * 1024
    norm_ret = normalize_retention(retention)
    rotated: List[str] = []
    if os.path.isdir(logs_dir):
        for name in sorted(os.listdir(logs_dir)):
            if not (name.endswith(".log") or name.endswith(".txt")):
                continue
            if _ARCHIVE_DATE_RE.search(name):
                continue
            full = os.path.join(logs_dir, name)
            if not os.path.isfile(full):
                continue
            try:
                sz = os.path.getsize(full)
            except OSError:
                continue
            if sz <= 0:
                continue
            if force_rotate or sz >= max_bytes:
                arch = rotate_file_safely(full, retention=norm_ret)
                if arch:
                    rotated.append(os.path.basename(arch))

    deleted, freed_bytes = prune_rotated_logs(logs_dir, retention=norm_ret)
    return {
        "rotated_count": len(rotated),
        "rotated": rotated,
        "pruned_count": deleted,
        "freed_mb": round(freed_bytes / (1024 * 1024), 2),
        "retention": norm_ret,
        "max_file_mb": max(1, int(max_file_mb or DEFAULT_MAX_FILE_MB)),
    }

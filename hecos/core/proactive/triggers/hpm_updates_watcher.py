"""
hecos/core/proactive/triggers/hpm_updates_watcher.py
Periodic lightweight checker comparing installed HPM package versions against
the cached/local HPM Store index and emitting `hpm.updates_available`.
"""
from __future__ import annotations

import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

from hecos.core.events import bus as event_bus
from hecos.core.logging import logger
from hecos.core.proactive.events_catalog import EVT_HPM_UPDATES


def _parse_version_tuple(raw: str) -> Tuple[int, ...]:
    nums: List[int] = []
    for part in str(raw or "").strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    return tuple(nums) if nums else (0,)


def _is_newer_version(candidate: str, current: str) -> bool:
    c_t = _parse_version_tuple(candidate)
    cur_t = _parse_version_tuple(current)
    max_len = max(len(c_t), len(cur_t))
    c_pad = c_t + (0,) * (max_len - len(c_t))
    cur_pad = cur_t + (0,) * (max_len - len(cur_t))
    return c_pad > cur_pad


class HpmUpdatesSensor:
    """Checks for newer package versions in local/cached HPM Store catalogs."""

    def __init__(
        self,
        *,
        check_interval_sec: float = 21600.0,
        startup_delay_sec: float = 45.0,
        packages_data_dir: Optional[str] = None,
        hecos_root: Optional[str] = None,
        emit_fn: Optional[Callable[..., Any]] = None,
    ) -> None:
        self._interval_sec = max(60.0, float(check_interval_sec))
        self._startup_delay = max(1.0, float(startup_delay_sec))
        self._data_dir = packages_data_dir
        self._hecos_root = hecos_root
        self._emit_fn = emit_fn or event_bus.emit

        self._lock = threading.RLock()
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._last_reported_sig: Tuple[Tuple[str, str], ...] = ()

    def is_running(self) -> bool:
        with self._lock:
            return self._running

    def start(self) -> bool:
        with self._lock:
            if self._running:
                return True
            self._stop_evt.clear()
            self._running = True
            self._thread = threading.Thread(
                target=self._loop,
                daemon=True,
                name="ProactiveHpmUpdates",
            )
            self._thread.start()
            logger.info("[PROACTIVE:HPM_WATCHER] HPM updates watcher started.")
            return True

    def stop(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._running = False
            self._stop_evt.set()
        logger.info("[PROACTIVE:HPM_WATCHER] HPM updates watcher stopped.")

    def _loop(self) -> None:
        if self._stop_evt.wait(self._startup_delay):
            return
        while not self._stop_evt.is_set():
            try:
                self.check_once()
            except Exception as exc:
                logger.debug(f"[PROACTIVE:HPM_WATCHER] Check skipped: {exc}")
            if self._stop_evt.wait(self._interval_sec):
                break

    def check_once(self) -> List[Dict[str, str]]:
        """Compare installed HPM packages against Store index; emit if new updates found."""
        try:
            from hecos.core.package_manager.registry import PackageRegistry
            from hecos.core.proactive.presets.dependencies import (
                _default_hecos_root,
                _load_store_catalog_map,
            )

            root = self._hecos_root or _default_hecos_root()
            reg = PackageRegistry(data_dir=self._data_dir)
            store_map = _load_store_catalog_map(root)
            if not store_map:
                return []

            updates: List[Dict[str, str]] = []
            for rec in reg.list_all():
                if rec.get("status") != "installed":
                    continue
                pid = str(rec.get("id") or "")
                installed_ver = str(rec.get("version") or "0.0.0")
                s_entry = store_map.get(pid)
                if not s_entry:
                    continue
                avail_ver = str(s_entry.get("version") or "")
                if avail_ver and _is_newer_version(avail_ver, installed_ver):
                    updates.append({
                        "id": pid,
                        "name": str(rec.get("name") or pid),
                        "installed": installed_ver,
                        "available": avail_ver,
                    })

            if not updates:
                with self._lock:
                    self._last_reported_sig = ()
                return []

            sig = tuple(sorted((u["id"], u["available"]) for u in updates))
            with self._lock:
                if sig == self._last_reported_sig:
                    return []
                self._last_reported_sig = sig

            self._emit_fn(
                EVT_HPM_UPDATES,
                {"update_count": len(updates), "updates": updates},
                source="PROACTIVE_HPM_WATCHER",
                severity="info",
                offline_safe=False,
            )
            return updates
        except Exception as exc:
            logger.debug(f"[PROACTIVE:HPM_WATCHER] Update scan error: {exc}")
            return []

"""
hecos/core/proactive/triggers/system_guardian.py
Lightweight, hysteresis-protected, live-reconfigurable hardware sentinel for Proactive Companion.
Pure OS probes live in `triggers/hardware_probes.py`.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from hecos.core.events import bus as event_bus
from hecos.core.logging import logger
from hecos.core.proactive.events_catalog import (
    EVT_SYS_DISK_LOW,
    EVT_SYS_ON_BATTERY,
    EVT_SYS_THERMAL_HIGH,
    EVT_SYS_USB_MOUNTED,
    EVT_SYS_VRAM_CRITICAL,
)
from hecos.core.proactive.triggers.hardware_probes import (
    default_battery_probe as _default_battery_probe,
    default_disk_probe as _default_disk_probe,
    default_gpu_probe as _default_gpu_probe,
    default_usb_probe as _default_usb_probe,
    parse_drive_csv as _parse_drive_csv,
)


class SystemGuardianSensor:
    """Periodic hardware monitor with clean edge-triggered alerts, hysteresis, and live config."""

    def __init__(
        self,
        *,
        poll_interval_sec: float = 30.0,
        disk_low_pct: float = 10.0,
        disk_low_gb: float = 8.0,
        disk_match_mode: str = "both",
        disk_hysteresis_gb: float = 2.0,
        drives_filter: str = "all",
        vram_critical_pct: float = 92.0,
        vram_hysteresis_pct: float = 7.0,
        thermal_high_c: int = 85,
        thermal_hysteresis_c: int = 7,
        battery_notify_below_pct: int = 100,
        usb_ignore_drives: str = "",
        emit_fn: Optional[Callable[..., Any]] = None,
        disk_probe_fn: Optional[Callable[[], List[Dict[str, Any]]]] = None,
        battery_probe_fn: Optional[Callable[[], Optional[Dict[str, Any]]]] = None,
        usb_probe_fn: Optional[Callable[[], Set[Tuple[str, str]]]] = None,
        gpu_probe_fn: Optional[Callable[[], List[Dict[str, Any]]]] = None,
    ) -> None:
        self._poll_sec = max(10.0, float(poll_interval_sec))
        self._emit_fn = emit_fn or event_bus.emit
        self._disk_probe = disk_probe_fn or _default_disk_probe
        self._battery_probe = battery_probe_fn or _default_battery_probe
        self._usb_probe = usb_probe_fn or _default_usb_probe
        self._gpu_probe = gpu_probe_fn or _default_gpu_probe

        self._lock = threading.RLock()
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._running = False

        self._disk_low_pct = float(disk_low_pct)
        self._disk_low_gb = float(disk_low_gb)
        self._disk_match_mode = "either" if str(disk_match_mode).lower() == "either" else "both"
        self._disk_hyst_gb = max(0.5, float(disk_hysteresis_gb))
        self._drives_filter: Optional[Set[str]] = _parse_drive_csv(drives_filter)
        self._vram_crit_pct = float(vram_critical_pct)
        self._vram_hyst_pct = max(1.0, float(vram_hysteresis_pct))
        self._thermal_high_c = int(thermal_high_c)
        self._thermal_hyst_c = max(1, int(thermal_hysteresis_c))
        self._battery_below_pct = max(5, min(100, int(battery_notify_below_pct)))
        self._usb_ignore: Set[str] = _parse_drive_csv(usb_ignore_drives) or set()

        self._low_disk_drives: Set[str] = set()
        self._prev_plugged: Optional[bool] = None
        self._known_usb: Optional[Set[Tuple[str, str]]] = None
        self._vram_alerted: Set[str] = set()
        self._thermal_alerted: Set[str] = set()
        self._last_gpu_poll_ts: float = 0.0

    def configure(self, cfg: Any) -> None:
        """Live-apply per-rule params from CompanionConfig without restarting."""
        rules = getattr(cfg, "rules", None) or {}
        disk_p = dict(getattr(rules.get(EVT_SYS_DISK_LOW), "params", None) or {})
        vram_p = dict(getattr(rules.get(EVT_SYS_VRAM_CRITICAL), "params", None) or {})
        therm_p = dict(getattr(rules.get(EVT_SYS_THERMAL_HIGH), "params", None) or {})
        bat_p = dict(getattr(rules.get(EVT_SYS_ON_BATTERY), "params", None) or {})
        usb_p = dict(getattr(rules.get(EVT_SYS_USB_MOUNTED), "params", None) or {})

        with self._lock:
            if "min_free_gb" in disk_p:
                self._disk_low_gb = max(0.5, float(disk_p["min_free_gb"]))
            if "min_free_pct" in disk_p:
                self._disk_low_pct = max(0.0, min(95.0, float(disk_p["min_free_pct"])))
            if "match_mode" in disk_p:
                self._disk_match_mode = "either" if str(disk_p["match_mode"]).lower() == "either" else "both"
            if "hysteresis_gb" in disk_p:
                self._disk_hyst_gb = max(0.5, float(disk_p["hysteresis_gb"]))
            if "drives" in disk_p:
                self._drives_filter = _parse_drive_csv(disk_p["drives"])
            if "max_vram_pct" in vram_p:
                self._vram_crit_pct = max(50.0, min(99.0, float(vram_p["max_vram_pct"])))
            if "hysteresis_pct" in vram_p:
                self._vram_hyst_pct = max(1.0, float(vram_p["hysteresis_pct"]))
            if "max_temp_c" in therm_p:
                self._thermal_high_c = max(55, min(105, int(therm_p["max_temp_c"])))
            if "hysteresis_c" in therm_p:
                self._thermal_hyst_c = max(1, int(therm_p["hysteresis_c"]))
            if "notify_below_pct" in bat_p:
                self._battery_below_pct = max(5, min(100, int(bat_p["notify_below_pct"])))
            if "ignore_drives" in usb_p:
                self._usb_ignore = _parse_drive_csv(usb_p["ignore_drives"]) or set()

    def is_running(self) -> bool:
        with self._lock:
            return self._running

    def start(self) -> bool:
        with self._lock:
            if self._running:
                return True
            self._stop_evt.clear()
            self._running = True
            self._thread = threading.Thread(target=self._loop, daemon=True, name="ProactiveSystemGuardian")
            self._thread.start()
            logger.info("[PROACTIVE:SYS_GUARDIAN] System hardware guardian started.")
            return True

    def stop(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._running = False
            self._stop_evt.set()
        logger.info("[PROACTIVE:SYS_GUARDIAN] System hardware guardian stopped.")

    def _loop(self) -> None:
        try:
            self.poll_once(include_gpu=False)
        except Exception:
            pass
        while not self._stop_evt.wait(self._poll_sec):
            try:
                self.poll_once()
            except Exception as exc:
                logger.debug(f"[PROACTIVE:SYS_GUARDIAN] Poll error: {exc}")

    def poll_once(self, *, now_ts: Optional[float] = None, include_gpu: bool = True) -> List[str]:
        """Run one deterministic hardware health pass and return emitted topics."""
        ts = now_ts if now_ts is not None else time.monotonic()
        emitted: List[str] = []

        with self._lock:
            d_gb, d_pct, d_mode, d_hyst = self._disk_low_gb, self._disk_low_pct, self._disk_match_mode, self._disk_hyst_gb
            d_filter = set(self._drives_filter) if self._drives_filter else None
            v_crit, v_hyst = self._vram_crit_pct, self._vram_hyst_pct
            t_high, t_hyst = self._thermal_high_c, self._thermal_hyst_c
            bat_below = self._battery_below_pct
            usb_ign = set(self._usb_ignore)

        # 1. Disk Space
        try:
            for d in self._disk_probe():
                drv = str(d.get("drive") or "C:")
                if d_filter is not None and drv.rstrip("\\").upper() not in d_filter:
                    continue
                free_gb = float(d.get("free_gb") or 0.0)
                total_gb = float(d.get("total_gb") or 0.0)
                free_pct = float(d.get("free_pct") or 0.0)
                used_pct = float(d.get("used_pct") if d.get("used_pct") is not None else round(100.0 - free_pct, 1))
                gb_low = free_gb < d_gb
                pct_active = d_pct > 0.0
                pct_low = free_pct < d_pct if pct_active else gb_low
                is_low = (gb_low and pct_low) if d_mode == "both" else (gb_low or (pct_active and free_pct < d_pct))
                gb_ok = free_gb >= (d_gb + d_hyst)
                pct_ok = (free_pct >= (d_pct + 2.0)) if pct_active else gb_ok
                recovered = (gb_ok and pct_ok) if d_mode == "either" else (gb_ok or pct_ok)

                with self._lock:
                    was_low = drv in self._low_disk_drives
                    if is_low and not was_low:
                        self._low_disk_drives.add(drv)
                        should_emit = True
                    elif recovered and was_low:
                        self._low_disk_drives.discard(drv)
                        should_emit = False
                    else:
                        should_emit = False
                if should_emit:
                    self._emit_fn(
                        EVT_SYS_DISK_LOW,
                        {"drive": drv, "free_gb": free_gb, "total_gb": total_gb, "free_pct": free_pct, "used_pct": used_pct, "threshold_gb": d_gb, "threshold_pct": d_pct, "match_mode": d_mode},
                        source="PROACTIVE_SYS_GUARDIAN",
                        severity="important",
                        offline_safe=True,
                    )
                    emitted.append(EVT_SYS_DISK_LOW)
        except Exception as exc:
            logger.debug(f"[PROACTIVE:SYS_GUARDIAN] Disk check skipped: {exc}")

        # 2. AC -> Battery Transition
        try:
            bat = self._battery_probe()
            if bat is not None:
                plugged = bool(bat.get("power_plugged"))
                pct = int(bat.get("percent", 100))
                with self._lock:
                    prev = self._prev_plugged
                    self._prev_plugged = plugged
                if prev is True and not plugged and pct <= bat_below:
                    self._emit_fn(EVT_SYS_ON_BATTERY, {"battery_percent": pct, "threshold_pct": bat_below}, source="PROACTIVE_SYS_GUARDIAN", severity="important", offline_safe=True)
                    emitted.append(EVT_SYS_ON_BATTERY)
        except Exception as exc:
            logger.debug(f"[PROACTIVE:SYS_GUARDIAN] Battery check skipped: {exc}")

        # 3. Newly Connected Removable USB Storage
        try:
            cur_usb = set(self._usb_probe() or set())
            added: List[Tuple[str, str]] = []
            with self._lock:
                if self._known_usb is None:
                    self._known_usb = cur_usb
                else:
                    added = sorted(cur_usb - self._known_usb)
                    self._known_usb = cur_usb
            for drv, label in added:
                if drv.rstrip("\\").upper() not in usb_ign:
                    self._emit_fn(EVT_SYS_USB_MOUNTED, {"drive": drv, "device_name": label}, source="PROACTIVE_SYS_GUARDIAN", severity="info", offline_safe=True)
                    emitted.append(EVT_SYS_USB_MOUNTED)
        except Exception as exc:
            logger.debug(f"[PROACTIVE:SYS_GUARDIAN] USB check skipped: {exc}")

        # 4. GPU VRAM Pressure & Thermal Temperature (every 60s)
        if include_gpu and (self._last_gpu_poll_ts == 0.0 or (ts - self._last_gpu_poll_ts) >= 60.0):
            with self._lock:
                self._last_gpu_poll_ts = ts
            try:
                for g in self._gpu_probe():
                    comp = str(g.get("component") or "GPU")
                    vram_pct = float(g.get("vram_percent") or 0.0)
                    temp_c = int(g.get("temp_c") or 0)
                    with self._lock:
                        v_hit = vram_pct >= v_crit and comp not in self._vram_alerted
                        if v_hit:
                            self._vram_alerted.add(comp)
                        elif vram_pct < (v_crit - v_hyst):
                            self._vram_alerted.discard(comp)
                        t_hit = temp_c >= t_high and comp not in self._thermal_alerted
                        if t_hit:
                            self._thermal_alerted.add(comp)
                        elif temp_c < (t_high - t_hyst):
                            self._thermal_alerted.discard(comp)
                    if v_hit:
                        self._emit_fn(EVT_SYS_VRAM_CRITICAL, {"component": comp, "vram_percent": vram_pct, "used_mb": g.get("used_mb"), "total_mb": g.get("total_mb"), "threshold_pct": v_crit}, source="PROACTIVE_SYS_GUARDIAN", severity="important", offline_safe=True)
                        emitted.append(EVT_SYS_VRAM_CRITICAL)
                    if t_hit:
                        self._emit_fn(EVT_SYS_THERMAL_HIGH, {"component": comp, "temp_c": temp_c, "threshold_c": t_high}, source="PROACTIVE_SYS_GUARDIAN", severity="important", offline_safe=True)
                        emitted.append(EVT_SYS_THERMAL_HIGH)
            except Exception as exc:
                logger.debug(f"[PROACTIVE:SYS_GUARDIAN] GPU probe skipped: {exc}")

        return emitted

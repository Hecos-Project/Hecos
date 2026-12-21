"""
hecos/core/proactive/triggers/system_guardian.py
Lightweight, hysteresis-protected hardware sentinel for Proactive Companion:
  - sys.storage.disk_low
  - sys.power.on_battery
  - sys.usb.volume_mounted
  - sys.gpu.vram_critical
  - sys.thermal.high
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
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


def _default_disk_probe() -> List[Dict[str, Any]]:
    drive = os.path.abspath(os.sep)
    if sys.platform == "win32":
        drive = os.path.splitdrive(os.path.abspath(__file__))[0] or "C:"
        path = drive + os.sep
    else:
        path = "/"
    usage = shutil.disk_usage(path)
    total = max(1, usage.total)
    free_gb = round(usage.free / (1024 ** 3), 1)
    free_pct = round((usage.free / total) * 100.0, 1)
    return [{"drive": drive, "free_gb": free_gb, "free_pct": free_pct}]


def _default_battery_probe() -> Optional[Dict[str, Any]]:
    try:
        import psutil
        bat = psutil.sensors_battery()
        if bat is None:
            return None
        return {
            "percent": int(round(float(bat.percent))),
            "power_plugged": bool(bat.power_plugged),
        }
    except Exception:
        return None


def _default_usb_probe() -> Set[Tuple[str, str]]:
    found: Set[Tuple[str, str]] = set()
    if sys.platform == "win32":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            buf = ctypes.create_unicode_buffer(512)
            length = kernel32.GetLogicalDriveStringsW(len(buf), buf)
            if length > 0:
                drives = buf.value.split("\x00")
                for drv in drives:
                    if not drv:
                        continue
                    # DRIVE_REMOVABLE == 2
                    if kernel32.GetDriveTypeW(drv) == 2:
                        vol_buf = ctypes.create_unicode_buffer(128)
                        ok = kernel32.GetVolumeInformationW(drv, vol_buf, len(vol_buf), None, None, None, None, 0)
                        label = vol_buf.value.strip() if ok and vol_buf.value else "USB"
                        clean_drv = drv.rstrip("\\")
                        found.add((clean_drv, f"{label} ({clean_drv})"))
            return found
        except Exception:
            pass
    try:
        import psutil
        for part in psutil.disk_partitions(all=False):
            opts = str(part.opts or "").lower()
            if "removable" in opts or "/media/" in part.mountpoint or "/run/media/" in part.mountpoint:
                found.add((part.mountpoint, os.path.basename(part.mountpoint.rstrip("/")) or part.mountpoint))
    except Exception:
        pass
    return found


def _default_gpu_probe() -> List[Dict[str, Any]]:
    """Query NVIDIA GPU VRAM and temperature without spawning visible console windows."""
    if not shutil.which("nvidia-smi"):
        return []
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.total,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            errors="replace",
            stderr=subprocess.DEVNULL,
            timeout=2.5,
            creationflags=creationflags,
        )
        gpus: List[Dict[str, Any]] = []
        for line in (out or "").splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 4:
                continue
            name = parts[0] or "GPU"
            used_mb = float(parts[1])
            total_mb = max(1.0, float(parts[2]))
            temp_c = int(float(parts[3]))
            gpus.append({
                "component": name,
                "vram_percent": round((used_mb / total_mb) * 100.0, 1),
                "temp_c": temp_c,
            })
        return gpus
    except Exception:
        return []


class SystemGuardianSensor:
    """Periodic hardware monitor with clean edge-triggered alerts and hysteresis."""

    def __init__(
        self,
        *,
        poll_interval_sec: float = 30.0,
        disk_low_pct: float = 10.0,
        disk_low_gb: float = 8.0,
        vram_critical_pct: float = 92.0,
        thermal_high_c: int = 85,
        emit_fn: Optional[Callable[..., Any]] = None,
        disk_probe_fn: Optional[Callable[[], List[Dict[str, Any]]]] = None,
        battery_probe_fn: Optional[Callable[[], Optional[Dict[str, Any]]]] = None,
        usb_probe_fn: Optional[Callable[[], Set[Tuple[str, str]]]] = None,
        gpu_probe_fn: Optional[Callable[[], List[Dict[str, Any]]]] = None,
    ) -> None:
        self._poll_sec = max(10.0, float(poll_interval_sec))
        self._disk_low_pct = float(disk_low_pct)
        self._disk_low_gb = float(disk_low_gb)
        self._vram_crit_pct = float(vram_critical_pct)
        self._thermal_high_c = int(thermal_high_c)
        self._emit_fn = emit_fn or event_bus.emit
        self._disk_probe = disk_probe_fn or _default_disk_probe
        self._battery_probe = battery_probe_fn or _default_battery_probe
        self._usb_probe = usb_probe_fn or _default_usb_probe
        self._gpu_probe = gpu_probe_fn or _default_gpu_probe

        self._lock = threading.RLock()
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._running = False

        # Edge/hysteresis states
        self._low_disk_drives: Set[str] = set()
        self._prev_plugged: Optional[bool] = None
        self._known_usb: Optional[Set[Tuple[str, str]]] = None
        self._vram_alerted: Set[str] = set()
        self._thermal_alerted: Set[str] = set()
        self._last_gpu_poll_ts: float = 0.0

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
                name="ProactiveSystemGuardian",
            )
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
        # Establish USB & battery baselines quietly on boot
        try:
            self.poll_once(include_gpu=False)
        except Exception:
            pass
        while not self._stop_evt.wait(self._poll_sec):
            try:
                self.poll_once()
            except Exception as exc:
                logger.debug(f"[PROACTIVE:SYS_GUARDIAN] Poll error: {exc}")

    def poll_once(
        self,
        *,
        now_ts: Optional[float] = None,
        include_gpu: bool = True,
    ) -> List[str]:
        """Run one deterministic hardware health pass and return emitted topics."""
        ts = now_ts if now_ts is not None else time.monotonic()
        emitted: List[str] = []

        # 1. Disk Space
        try:
            for d in self._disk_probe():
                drv = str(d.get("drive") or "C:")
                free_gb = float(d.get("free_gb") or 0.0)
                free_pct = float(d.get("free_pct") or 0.0)
                is_low = (free_pct < self._disk_low_pct) or (free_gb < self._disk_low_gb)
                recovered = (free_pct >= self._disk_low_pct + 2.0) and (free_gb >= self._disk_low_gb + 2.0)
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
                        {"drive": drv, "free_gb": free_gb, "free_pct": free_pct},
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
                if prev is True and not plugged:
                    self._emit_fn(
                        EVT_SYS_ON_BATTERY,
                        {"battery_percent": pct},
                        source="PROACTIVE_SYS_GUARDIAN",
                        severity="important",
                        offline_safe=True,
                    )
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
                self._emit_fn(
                    EVT_SYS_USB_MOUNTED,
                    {"drive": drv, "device_name": label},
                    source="PROACTIVE_SYS_GUARDIAN",
                    severity="info",
                    offline_safe=True,
                )
                emitted.append(EVT_SYS_USB_MOUNTED)
        except Exception as exc:
            logger.debug(f"[PROACTIVE:SYS_GUARDIAN] USB check skipped: {exc}")

        # 4. GPU VRAM Pressure & Thermal Temperature (throttled every 60s)
        if include_gpu and (self._last_gpu_poll_ts == 0.0 or (ts - self._last_gpu_poll_ts) >= 60.0):
            with self._lock:
                self._last_gpu_poll_ts = ts
            try:
                for g in self._gpu_probe():
                    comp = str(g.get("component") or "GPU")
                    vram_pct = float(g.get("vram_percent") or 0.0)
                    temp_c = int(g.get("temp_c") or 0)

                    with self._lock:
                        v_hit = vram_pct >= self._vram_crit_pct and comp not in self._vram_alerted
                        if v_hit:
                            self._vram_alerted.add(comp)
                        elif vram_pct < (self._vram_crit_pct - 7.0):
                            self._vram_alerted.discard(comp)

                        t_hit = temp_c >= self._thermal_high_c and comp not in self._thermal_alerted
                        if t_hit:
                            self._thermal_alerted.add(comp)
                        elif temp_c < (self._thermal_high_c - 7):
                            self._thermal_alerted.discard(comp)

                    if v_hit:
                        self._emit_fn(
                            EVT_SYS_VRAM_CRITICAL,
                            {"component": comp, "vram_percent": vram_pct},
                            source="PROACTIVE_SYS_GUARDIAN",
                            severity="important",
                            offline_safe=True,
                        )
                        emitted.append(EVT_SYS_VRAM_CRITICAL)
                    if t_hit:
                        self._emit_fn(
                            EVT_SYS_THERMAL_HIGH,
                            {"component": comp, "temp_c": temp_c},
                            source="PROACTIVE_SYS_GUARDIAN",
                            severity="important",
                            offline_safe=True,
                        )
                        emitted.append(EVT_SYS_THERMAL_HIGH)
            except Exception as exc:
                logger.debug(f"[PROACTIVE:SYS_GUARDIAN] GPU probe skipped: {exc}")

        return emitted

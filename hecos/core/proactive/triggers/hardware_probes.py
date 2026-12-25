"""
hecos/core/proactive/triggers/hardware_probes.py
Pure, stateless OS hardware probe helpers shared by `SystemGuardianSensor` and `MetricWatcherSensor`.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional, Set, Tuple


def disk_entry(label: str, path: str) -> Optional[Dict[str, Any]]:
    try:
        usage = shutil.disk_usage(path)
        total = max(1, usage.total)
        free_gb = round(usage.free / (1024 ** 3), 1)
        total_gb = round(total / (1024 ** 3), 1)
        free_pct = round((usage.free / total) * 100.0, 1)
        return {
            "drive": label,
            "free_gb": free_gb,
            "total_gb": total_gb,
            "free_pct": free_pct,
            "used_pct": round(100.0 - free_pct, 1),
        }
    except Exception:
        return None


def default_disk_probe() -> List[Dict[str, Any]]:
    """Probe all fixed local drives (never hangs on empty optical/removable slots)."""
    results: List[Dict[str, Any]] = []
    if sys.platform == "win32":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            buf = ctypes.create_unicode_buffer(512)
            length = kernel32.GetLogicalDriveStringsW(len(buf), buf)
            if length > 0:
                for drv in buf.value.split("\x00"):
                    if drv and kernel32.GetDriveTypeW(drv) == 3:  # DRIVE_FIXED
                        entry = disk_entry(drv.rstrip("\\"), drv)
                        if entry:
                            results.append(entry)
            if results:
                return results
        except Exception:
            pass
        drive = os.path.splitdrive(os.path.abspath(__file__))[0] or "C:"
        entry = disk_entry(drive, drive + os.sep)
        return [entry] if entry else []

    try:
        import psutil
        seen: Set[str] = set()
        for part in psutil.disk_partitions(all=False):
            mp = part.mountpoint
            if not mp or mp in seen or mp.startswith(("/proc", "/sys", "/dev", "/run", "/snap")):
                continue
            seen.add(mp)
            entry = disk_entry(mp, mp)
            if entry:
                results.append(entry)
        if results:
            return results
    except Exception:
        pass
    entry = disk_entry("/", "/")
    return [entry] if entry else []


def default_battery_probe() -> Optional[Dict[str, Any]]:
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


def default_usb_probe() -> Set[Tuple[str, str]]:
    found: Set[Tuple[str, str]] = set()
    if sys.platform == "win32":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            buf = ctypes.create_unicode_buffer(512)
            length = kernel32.GetLogicalDriveStringsW(len(buf), buf)
            if length > 0:
                for drv in buf.value.split("\x00"):
                    if drv and kernel32.GetDriveTypeW(drv) == 2:  # DRIVE_REMOVABLE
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


def default_gpu_probe() -> List[Dict[str, Any]]:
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
            used_mb = round(float(parts[1]), 0)
            total_mb = max(1.0, round(float(parts[2]), 0))
            temp_c = int(float(parts[3]))
            gpus.append({
                "component": name,
                "used_mb": int(used_mb),
                "total_mb": int(total_mb),
                "vram_percent": round((used_mb / total_mb) * 100.0, 1),
                "temp_c": temp_c,
            })
        return gpus
    except Exception:
        return []


def parse_drive_csv(raw: Any) -> Optional[Set[str]]:
    """Parse 'all' -> None, or 'C:, D:' -> {'C:', 'D:'} (uppercase normalized)."""
    txt = str(raw or "").strip()
    if not txt or txt.lower() in ("all", "*"):
        return None
    out = {part.strip().rstrip("\\").upper() for part in txt.split(",") if part.strip()}
    return out or None

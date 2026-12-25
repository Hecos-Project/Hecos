"""
hecos/core/proactive/policy_quiet.py
Quiet Hours (Night Mode) schedule check and temporary RAM-only override state.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any, Dict, Optional

_NIGHT_OVERRIDE_LOCK = threading.RLock()
_NIGHT_OVERRIDE_MODE: Optional[bool] = None       # None=follow config, False=temp OFF, True=temp ON
_NIGHT_OVERRIDE_EXPIRES_TS: Optional[float] = None


def parse_hhmm(value: str) -> Optional[int]:
    try:
        parts = str(value or "").strip().split(":")
        if len(parts) != 2:
            return None
        hh, mm = int(parts[0]), int(parts[1])
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return hh * 60 + mm
    except Exception:
        pass
    return None


def is_within_quiet_hours(start_str: str, end_str: str, now_dt: Optional[datetime] = None) -> bool:
    """Return True if `now_dt` falls inside the configured [start, end) quiet window."""
    s_min = parse_hhmm(start_str)
    e_min = parse_hhmm(end_str)
    if s_min is None or e_min is None or s_min == e_min:
        return False
    dt = now_dt or datetime.now()
    cur = dt.hour * 60 + dt.minute
    if s_min < e_min:
        return s_min <= cur < e_min
    return cur >= s_min or cur < e_min


def set_night_mode_override(
    enabled: Optional[bool],
    duration_minutes: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Temporarily override Night Mode (Quiet Hours) in RAM without altering companion.yaml.
      - enabled=False: force Night Mode OFF temporarily (voice allowed 24h)
      - enabled=True:  force Night Mode ON temporarily (quiet mode active immediately)
      - enabled=None:  clear override and follow permanent companion.yaml schedule
    """
    global _NIGHT_OVERRIDE_MODE, _NIGHT_OVERRIDE_EXPIRES_TS
    with _NIGHT_OVERRIDE_LOCK:
        _NIGHT_OVERRIDE_MODE = None if enabled is None else bool(enabled)
        if _NIGHT_OVERRIDE_MODE is not None and duration_minutes is not None:
            mins = max(1.0, float(duration_minutes))
            _NIGHT_OVERRIDE_EXPIRES_TS = time.time() + (mins * 60.0)
        else:
            _NIGHT_OVERRIDE_EXPIRES_TS = None
    return get_night_mode_override()


def get_night_mode_override() -> Dict[str, Any]:
    """Return active temporary Night Mode override state, clearing if expired."""
    global _NIGHT_OVERRIDE_MODE, _NIGHT_OVERRIDE_EXPIRES_TS
    with _NIGHT_OVERRIDE_LOCK:
        if _NIGHT_OVERRIDE_MODE is not None and _NIGHT_OVERRIDE_EXPIRES_TS is not None:
            if time.time() >= _NIGHT_OVERRIDE_EXPIRES_TS:
                _NIGHT_OVERRIDE_MODE = None
                _NIGHT_OVERRIDE_EXPIRES_TS = None
        mode_str: Optional[str] = None
        if _NIGHT_OVERRIDE_MODE is False:
            mode_str = "off"
        elif _NIGHT_OVERRIDE_MODE is True:
            mode_str = "on"
        return {
            "mode": mode_str,
            "enabled": _NIGHT_OVERRIDE_MODE,
            "expires_at": int(_NIGHT_OVERRIDE_EXPIRES_TS) if _NIGHT_OVERRIDE_EXPIRES_TS else None,
        }


def resolve_quiet_hours_state(guards: Any, now_dt: Optional[datetime] = None) -> Dict[str, Any]:
    """Combine permanent companion.yaml quiet_hours config with any temporary RAM override."""
    cfg_enabled = bool(getattr(guards, "quiet_hours_enabled", False))
    start_str = str(getattr(guards, "quiet_hours_start", "23:30") or "23:30")
    end_str = str(getattr(guards, "quiet_hours_end", "08:00") or "08:00")
    ov = get_night_mode_override()
    ov_val = ov["enabled"]

    if ov_val is False:
        eff_enabled = False
        in_quiet = False
        quiet_window = f"{start_str}–{end_str}" if cfg_enabled else ""
    elif ov_val is True:
        eff_enabled = True
        in_quiet = True
        quiet_window = f"{start_str}–{end_str}" if cfg_enabled else "Manual"
    else:
        eff_enabled = cfg_enabled
        quiet_window = f"{start_str}–{end_str}" if cfg_enabled else ""
        in_quiet = bool(cfg_enabled and is_within_quiet_hours(start_str, end_str, now_dt=now_dt))

    return {
        "configured_enabled": cfg_enabled,
        "enabled": eff_enabled,
        "active": in_quiet,
        "window": quiet_window,
        "override": ov["mode"],
        "expires_at": ov["expires_at"],
    }

"""
hecos/core/proactive/triggers/afk_monitor.py
Detects OS-level user idle (AFK) periods followed by input return, emitting
`companion.afk.welcome_back` with downtime duration and missed AFK journal events.
"""
from __future__ import annotations

import sys
import threading
import time
from typing import Any, Callable, Optional

from hecos.core.events import bus as event_bus
from hecos.core.logging import logger
from hecos.core.proactive.events_catalog import (
    EVT_COMPANION_WELCOME_BACK,
    format_duration_human,
)


def _get_os_idle_seconds() -> float:
    """Return seconds since last keyboard/mouse input on Windows; 0.0 on unsupported hosts."""
    if sys.platform == "win32":
        try:
            import ctypes

            class _LASTINPUTINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

            lii = _LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
            if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
                tick = ctypes.windll.kernel32.GetTickCount64()
                # GetLastInputInfo dwTime is 32-bit tick count
                elapsed_ms = (tick & 0xFFFFFFFF) - lii.dwTime
                if elapsed_ms < 0:
                    elapsed_ms += 0x100000000
                return max(0.0, elapsed_ms / 1000.0)
        except Exception:
            pass
    return 0.0


class AfkReturnSensor:
    """Monitors OS idle transitions so Proactive Companion welcomes the user back from AFK."""

    def __init__(
        self,
        *,
        poll_interval_sec: float = 15.0,
        afk_threshold_sec: float = 600.0,
        active_reset_sec: float = 15.0,
        idle_probe_fn: Optional[Callable[[], float]] = None,
        emit_fn: Optional[Callable[..., Any]] = None,
        get_missed_fn: Optional[Callable[[], list]] = None,
    ) -> None:
        self._poll_sec = max(5.0, float(poll_interval_sec))
        self._afk_threshold = max(30.0, float(afk_threshold_sec))
        self._active_reset = max(2.0, float(active_reset_sec))
        self._max_items = 5
        self._include_info = True
        self._idle_probe = idle_probe_fn or _get_os_idle_seconds
        self._emit_fn = emit_fn or event_bus.emit
        self._get_missed_fn = get_missed_fn

        self._lock = threading.RLock()
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._was_afk = False
        self._afk_started_at: float = 0.0

    def is_running(self) -> bool:
        with self._lock:
            return self._running

    def is_user_afk(self) -> bool:
        """Return True if the user is currently detected as AFK."""
        with self._lock:
            return self._was_afk

    def configure(
        self,
        *,
        afk_threshold_sec: Optional[float] = None,
        max_items_in_summary: Optional[int] = None,
        include_info_events: Optional[bool] = None,
    ) -> None:
        """Update live AFK threshold and missed-event briefing settings without restart."""
        with self._lock:
            if afk_threshold_sec is not None:
                self._afk_threshold = max(30.0, float(afk_threshold_sec))
            if max_items_in_summary is not None:
                self._max_items = max(1, min(20, int(max_items_in_summary)))
            if include_info_events is not None:
                self._include_info = bool(include_info_events)

    def start(self) -> bool:
        with self._lock:
            if self._running:
                return True
            self._stop_evt.clear()
            self._running = True
            self._thread = threading.Thread(
                target=self._loop,
                daemon=True,
                name="ProactiveAfkMonitor",
            )
            self._thread.start()
            logger.info("[PROACTIVE:AFK] OS AFK/Welcome-back monitor started.")
            return True

    def stop(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._running = False
            self._stop_evt.set()
        logger.info("[PROACTIVE:AFK] OS AFK/Welcome-back monitor stopped.")

    def _loop(self) -> None:
        while not self._stop_evt.wait(self._poll_sec):
            try:
                self.poll_once()
            except Exception as exc:
                logger.debug(f"[PROACTIVE:AFK] Poll error: {exc}")

    def poll_once(self, *, now_ts: Optional[float] = None, lang: Optional[str] = None) -> bool:
        """Inspect idle time once. Returns True if `companion.afk.welcome_back` was emitted."""
        ts = now_ts if now_ts is not None else time.monotonic()
        idle_sec = float(self._idle_probe() or 0.0)
        away_sec = 0.0
        returned = False

        with self._lock:
            if idle_sec >= self._afk_threshold:
                if not self._was_afk:
                    self._was_afk = True
                    self._afk_started_at = max(0.0, ts - idle_sec)
            elif self._was_afk and idle_sec <= self._active_reset:
                away_sec = max(self._afk_threshold, ts - self._afk_started_at)
                self._was_afk = False
                self._afk_started_at = 0.0
                returned = True

        if not returned:
            return False

        resolved_lang = str(lang or "").strip().lower()[:2]
        if not resolved_lang:
            try:
                from hecos.core.proactive.config.store import load_companion_config
                from hecos.core.proactive.policy import resolve_effective_companion_config
                eff_cfg, _ = resolve_effective_companion_config(load_companion_config())
                resolved_lang = str(getattr(eff_cfg, "language", "") or "en").strip().lower()[:2] or "en"
            except Exception:
                resolved_lang = "en"

        missed = []
        if self._get_missed_fn is not None:
            try:
                missed = list(self._get_missed_fn() or [])
            except Exception:
                missed = []
        else:
            try:
                from hecos.core.proactive.engine import get_proactive_engine
                missed = get_proactive_engine().journal.get_unseen_afk_events(mark_seen=True)
            except Exception:
                missed = []

        with self._lock:
            max_items = self._max_items
            include_info = self._include_info

        filtered = [
            e for e in missed
            if isinstance(e, dict) and (include_info or str(e.get("severity") or "info").lower() in ("important", "critical"))
        ]
        sev_counts: dict[str, int] = {}
        summary_parts: list[str] = []
        md_lines: list[str] = []
        for idx, ev in enumerate(filtered):
            sev = str(ev.get("severity") or "info").upper()
            sev_counts[sev.lower()] = sev_counts.get(sev.lower(), 0) + 1
            raw_ts = str(ev.get("created_at") or "")
            hhmm = raw_ts[11:16] if len(raw_ts) >= 16 else ""
            ev_type = str(ev.get("event_type") or "event")
            txt = str(ev.get("delivered_text") or ev.get("reason") or ev_type).replace("\n", " ").strip()
            if len(txt) > 90:
                txt = txt[:87].rstrip() + "..."
            label = f"{hhmm} [{sev}] {txt}" if hhmm else f"[{sev}] {txt}"
            if idx < max_items:
                summary_parts.append(label)
            md_lines.append(f"- `{hhmm or '--:--'}` **[{sev}]** `{ev_type}` — {txt}")

        if len(filtered) > max_items:
            summary_parts.append(f"(+{len(filtered) - max_items} more)")

        missed_summary = "; ".join(summary_parts) if summary_parts else "none"
        sev_text = ", ".join(f"{k}={v}" for k, v in sorted(sev_counts.items())) if sev_counts else ""
        md_appendix = "\n".join(md_lines[:20]) if md_lines else ""

        self._emit_fn(
            EVT_COMPANION_WELCOME_BACK,
            {
                "downtime_sec": int(round(away_sec)),
                "downtime_human": format_duration_human(away_sec, lang=resolved_lang),
                "missed_count": len(filtered),
                "missed_by_severity": sev_text,
                "missed_summary": missed_summary,
                "append_markdown_to_chat": (f"**Events logged while away ({len(filtered)}):**\n{md_appendix}" if md_appendix else ""),
            },
            source="PROACTIVE_AFK",
            severity="info",
            offline_safe=True,
        )
        return True

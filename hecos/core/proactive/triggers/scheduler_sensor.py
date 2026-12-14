"""
hecos/core/proactive/triggers/scheduler_sensor.py
Lightweight background scheduler & daytime inactivity watcher for dynamic
Proactive Companion events (`daily_time`, `interval`, and `inactivity`).

Resolves the live active Companion Preset cascade (Global Preset -> Central Hub)
on every tick so switching Global Presets in Chat immediately switches active
scheduled routines without restarting Hecos.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any, Callable, Dict, Optional, Set, Tuple

from hecos.core.events import bus as event_bus
from hecos.core.logging import logger
from hecos.core.proactive.config.store import load_companion_config
from hecos.core.proactive.events.registry import get_merged_event_catalog
from hecos.core.proactive.events_catalog import format_duration_human
from hecos.core.proactive.policy import resolve_effective_companion_config

_WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

_ACTIVITY_EVENTS = (
    "user_message_sent",
    "vision.person.detected",
    "vision.identity.recognized",
    "vision.identity.changed",
    "vision.identity.unknown_person",
)


def _parse_hhmm(raw: str) -> Optional[int]:
    try:
        parts = str(raw or "").strip().split(":")
        if len(parts) != 2:
            return None
        hh, mm = int(parts[0]), int(parts[1])
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return hh * 60 + mm
    except Exception:
        pass
    return None


def _within_active_window(cfg_dict: Dict[str, Any], now_dt: datetime) -> bool:
    s_str = cfg_dict.get("active_start")
    e_str = cfg_dict.get("active_end")
    if not s_str or not e_str:
        return True
    s_min = _parse_hhmm(s_str)
    e_min = _parse_hhmm(e_str)
    if s_min is None or e_min is None or s_min == e_min:
        return True
    cur = now_dt.hour * 60 + now_dt.minute
    if s_min < e_min:
        return s_min <= cur < e_min
    return cur >= s_min or cur < e_min


class DynamicTriggerScheduler:
    """Evaluates dynamic `daily_time`, `interval`, and `inactivity` rules."""

    def __init__(
        self,
        poll_interval_sec: float = 20.0,
        emit_fn: Optional[Callable[..., Any]] = None,
    ) -> None:
        self._poll_sec = max(5.0, float(poll_interval_sec))
        self._emit_fn = emit_fn or event_bus.emit
        self._lock = threading.RLock()
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._fired_daily: Set[Tuple[str, str]] = set()
        self._last_interval_ts: Dict[str, float] = {}
        self._last_inactivity_fire_ts: Dict[str, float] = {}
        self._last_user_activity_ts: float = time.monotonic()

    def record_user_activity(self, _event: Any = None) -> None:
        with self._lock:
            self._last_user_activity_ts = time.monotonic()

    def is_running(self) -> bool:
        with self._lock:
            return self._running

    def start(self) -> bool:
        with self._lock:
            if self._running:
                return True
            self._stop_evt.clear()
            self._last_user_activity_ts = time.monotonic()
            for evt_name in _ACTIVITY_EVENTS:
                event_bus.subscribe(evt_name, self.record_user_activity)
            self._thread = threading.Thread(
                target=self._loop,
                daemon=True,
                name="ProactiveDynamicScheduler",
            )
            self._running = True
            self._thread.start()
            logger.info("[PROACTIVE:SCHEDULER] Dynamic trigger scheduler started.")
            return True

    def stop(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._running = False
            self._stop_evt.set()
            try:
                for evt_name in _ACTIVITY_EVENTS:
                    event_bus.unsubscribe(evt_name, self.record_user_activity)
            except Exception:
                pass
        logger.info("[PROACTIVE:SCHEDULER] Dynamic trigger scheduler stopped.")

    def _loop(self) -> None:
        while not self._stop_evt.is_set():
            try:
                self.tick()
            except Exception as exc:
                logger.debug(f"[PROACTIVE:SCHEDULER] Tick notice: {exc}")
            self._stop_evt.wait(self._poll_sec)

    def tick(self, *, now_dt: Optional[datetime] = None, now_mono: Optional[float] = None) -> int:
        """Evaluate all enabled dynamic rules once. Returns number of emitted triggers."""
        dt = now_dt or datetime.now()
        mono = now_mono if now_mono is not None else time.monotonic()

        base_cfg = load_companion_config()
        eff_cfg, _preset_id = resolve_effective_companion_config(base_cfg)
        if not eff_cfg.enabled or eff_cfg.session_paused:
            return 0

        catalog = get_merged_event_catalog(eff_cfg.custom_events)
        today_str = dt.strftime("%Y-%m-%d")
        weekday_str = _WEEKDAY_KEYS[dt.weekday()]
        cur_min = dt.hour * 60 + dt.minute
        emitted = 0
        interval_fired_this_tick = 0

        # Prune stale daily markers when day rolls over
        with self._lock:
            stale = [pair for pair in self._fired_daily if pair[1] != today_str]
            for pair in stale:
                self._fired_daily.discard(pair)

        for topic, rule in (eff_cfg.rules or {}).items():
            if not rule.enabled:
                continue
            meta = catalog.get(topic)
            if not meta:
                continue
            t_type = str(meta.get("trigger_type") or "bus_event").lower()
            t_cfg = dict(meta.get("trigger_config") or {})

            if t_type == "daily_time":
                target_min = _parse_hhmm(str(t_cfg.get("time") or ""))
                if target_min is None:
                    continue
                days = t_cfg.get("days")
                if isinstance(days, list) and days and weekday_str not in [str(d).lower()[:3] for d in days]:
                    continue
                # Fire within a [0, 2] minute window of scheduled HH:MM, at most once per day
                if 0 <= (cur_min - target_min) <= 2:
                    marker = (topic, today_str)
                    with self._lock:
                        if marker in self._fired_daily:
                            continue
                        self._fired_daily.add(marker)
                    self._emit_fn(
                        topic,
                        {"scheduled_time": t_cfg.get("time"), "current_time": dt.strftime("%H:%M")},
                        source="PROACTIVE_SCHEDULER",
                        severity=rule.severity,
                        offline_safe=bool(meta.get("offline_safe", True)),
                    )
                    emitted += 1

            elif t_type == "interval":
                every_min = int(t_cfg.get("every_minutes") or 0)
                if every_min < 1 or not _within_active_window(t_cfg, dt):
                    continue
                interval_sec = float(every_min * 60)
                with self._lock:
                    last = self._last_interval_ts.get(topic)
                    if last is None:
                        # Stagger initial interval baselines per topic so boot timers don't synchronize
                        slot = sum((idx + 1) * ord(ch) for idx, ch in enumerate(str(topic))) % 7
                        stagger_sec = min(float(slot) * 180.0, interval_sec * 0.35)
                        self._last_interval_ts[topic] = mono - stagger_sec
                        continue
                    if (mono - last) < interval_sec:
                        continue
                    if interval_fired_this_tick >= 1:
                        # Space out simultaneous overdue interval triggers so TTS/LLM bursts don't collide
                        self._last_interval_ts[topic] = mono - interval_sec + (90.0 * interval_fired_this_tick)
                        interval_fired_this_tick += 1
                        continue
                    self._last_interval_ts[topic] = mono
                interval_fired_this_tick += 1
                self._emit_fn(
                    topic,
                    {"interval_minutes": every_min, "current_time": dt.strftime("%H:%M")},
                    source="PROACTIVE_SCHEDULER",
                    severity=rule.severity,
                    offline_safe=bool(meta.get("offline_safe", True)),
                )
                emitted += 1

            elif t_type == "inactivity":
                inact_min = int(t_cfg.get("inactivity_minutes") or 0)
                if inact_min < 5 or not _within_active_window(t_cfg, dt):
                    continue
                with self._lock:
                    idle_sec = max(0.0, mono - self._last_user_activity_ts)
                    last_fire = self._last_inactivity_fire_ts.get(topic, 0.0)
                    if idle_sec < (inact_min * 60):
                        continue
                    if last_fire > 0 and (mono - last_fire) < max(inact_min * 60, rule.cooldown_sec):
                        continue
                    self._last_inactivity_fire_ts[topic] = mono
                self._emit_fn(
                    topic,
                    {
                        "inactive_minutes": int(idle_sec // 60),
                        "inactive_human": format_duration_human(idle_sec, lang=eff_cfg.language or "en"),
                        "current_time": dt.strftime("%H:%M"),
                    },
                    source="PROACTIVE_INACTIVITY",
                    severity=rule.severity,
                    offline_safe=bool(meta.get("offline_safe", True)),
                )
                emitted += 1

        return emitted

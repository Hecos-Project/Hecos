"""
hecos/core/proactive/engine.py
Lean lifecycle coordinator for Hecos Proactive Companion.
Subscribes to '*' on hecos.core.events.bus, orchestrates Policy -> Composer -> Outbox,
and delegates sensor management to SensorSupervisor and test payloads to test_fixtures.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, Optional

from hecos.core.events import bus as event_bus
from hecos.core.logging import logger
from hecos.core.proactive.composer import compose_announcement
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.config.store import (
    load_companion_config,
    save_companion_config,
    set_builtin_companion_enabled,
)
from hecos.core.proactive.events_catalog import (
    EVT_COMPANION_STARTUP,
    EVT_NET_LOST,
    EVT_NET_RESTORED,
    is_proactive_topic,
)
from hecos.core.proactive.failover import is_network_offline, set_network_offline
from hecos.core.proactive.journal import ProactiveJournal
from hecos.core.proactive.outbox import ProactiveOutbox
from hecos.core.proactive.policy import (
    PolicyEvaluator,
    get_night_mode_override,
    resolve_effective_companion_config,
    resolve_quiet_hours_state,
    set_night_mode_override,
)
from hecos.core.proactive.sensors import SensorSupervisor
from hecos.core.proactive.test_fixtures import build_test_payload


class ProactiveEngine:
    """Singleton proactive orchestrator decoupled from WebUI and Core kernel."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._started: bool = False
        self._journal = ProactiveJournal()
        self._policy = PolicyEvaluator()
        self._outbox = ProactiveOutbox(self._journal)
        self._sensors = SensorSupervisor()
        self._last_result: Optional[Dict[str, Any]] = None
        self._startup_announced: bool = False
        self._stats = {"received": 0, "delivered": 0, "suppressed": 0, "errors": 0}

    @property
    def journal(self) -> ProactiveJournal:
        return self._journal

    @property
    def policy(self) -> PolicyEvaluator:
        return self._policy

    @property
    def outbox(self) -> ProactiveOutbox:
        return self._outbox

    def is_running(self) -> bool:
        with self._lock:
            return self._started

    def start(self, start_sensors: bool = True) -> bool:
        """Start engine, subscribe to Event Bus, and optionally launch sentinels."""
        with self._lock:
            if not self._started:
                event_bus.subscribe("*", self._on_bus_event)
                self._started = True
                logger.info("[PROACTIVE] Engine started and subscribed to Event Bus.")

        if start_sensors:
            self._sensors.start_net_watchdog()
            self._sensors.start_dynamic_scheduler()
            self._sensors.start_system_guardian()
            self._sensors.start_afk_monitor()
            self._sensors.start_hpm_updates_watcher()
            self._maybe_schedule_boot_greeting()
        return True

    def stop(self) -> None:
        """Unsubscribe from Event Bus and gracefully stop all registered sensors."""
        with self._lock:
            if self._started:
                event_bus.unsubscribe("*", self._on_bus_event)
                self._started = False
        self._sensors.stop_all()
        logger.info("[PROACTIVE] Engine stopped.")

    def register_sensor(self, name: str, sensor_obj: Any) -> None:
        self._sensors.register(name, sensor_obj)

    def get_sensor(self, name: str) -> Any:
        return self._sensors.get(name)

    def sync_sensors_with_config(self, cfg: Optional[CompanionConfig] = None) -> None:
        self._sensors.sync_with_config(cfg)

    def _maybe_schedule_boot_greeting(self) -> None:
        """If voice_output targets PC speakers, greet once shortly after server startup."""
        try:
            cfg = load_companion_config()
            if not cfg.enabled or cfg.voice_output not in ("pc_speakers", "both"):
                return
            rule = cfg.rules.get(EVT_COMPANION_STARTUP)
            if not rule or not rule.enabled:
                return

            def _delayed():
                time.sleep(3.5)
                self.trigger_startup_checkin(from_browser=False)

            threading.Thread(target=_delayed, daemon=True, name="ProactiveBootGreeting").start()
        except Exception:
            pass

    def trigger_startup_checkin(self, *, from_browser: bool = True, dry_run: bool = False) -> Dict[str, Any]:
        """Fire `companion.system.startup` at most once per server boot if enabled."""
        with self._lock:
            if self._startup_announced:
                return {"ok": True, "delivered": False, "already_announced": True}
            cfg = load_companion_config()
            rule = cfg.rules.get(EVT_COMPANION_STARTUP)
            if not cfg.enabled or cfg.session_paused or not rule or not rule.enabled:
                return {"ok": True, "delivered": False, "reason": "startup_greeting_disabled"}
            self._startup_announced = True

        wd_status = self._sensors.get_watchdog_status()
        envelope = event_bus.build_event_envelope(
            EVT_COMPANION_STARTUP,
            payload={
                "watchdog_active": bool(wd_status.get("running")),
                "network_online": not is_network_offline(),
            },
            source="HECOS_BOOT",
            severity="info",
            offline_safe=True,
        )
        return self.process_event(envelope, is_interactive_test=from_browser, dry_run=dry_run)

    def set_master_enabled(self, enabled: bool) -> CompanionConfig:
        """Sync Built-in Module Manager toggle (`plugins.COMPANION.enabled`) with Engine & SSE."""
        set_builtin_companion_enabled(bool(enabled))
        cfg = load_companion_config(force_reload=True)
        cfg.enabled = bool(enabled)
        if cfg.enabled:
            cfg.session_paused = False
        save_companion_config(cfg)
        self._sensors.sync_with_config(cfg)
        self._broadcast_status(cfg)
        return cfg

    def set_session_paused(self, paused: bool) -> CompanionConfig:
        """Toggle session Do-Not-Disturb pause without altering Module Manager state."""
        cfg = load_companion_config()
        cfg.session_paused = bool(paused)
        save_companion_config(cfg)
        self._broadcast_status(cfg)
        return cfg

    def set_night_mode_temporary(
        self,
        enabled: Optional[bool],
        duration_minutes: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Temporarily enable/disable/reset Night Mode (Quiet Hours) in RAM only."""
        set_night_mode_override(enabled, duration_minutes=duration_minutes)
        cfg = load_companion_config()
        self._broadcast_status(cfg)
        return self.get_status()

    def _broadcast_status(self, cfg: Optional[CompanionConfig] = None) -> None:
        active_cfg = cfg or load_companion_config()
        guards = active_cfg.context_guards
        q_state = resolve_quiet_hours_state(guards)
        try:
            from hecos.modules.web_ui.server import get_state_manager
            sm = get_state_manager()
            if sm is not None:
                sm.add_event(
                    "companion_status_updated",
                    {
                        "enabled": active_cfg.enabled,
                        "session_paused": active_cfg.session_paused,
                        "quiet_hours_enabled": q_state["enabled"],
                        "quiet_hours_active": q_state["active"],
                        "quiet_hours_window": q_state["window"],
                        "quiet_hours_override": q_state["override"],
                        "quiet_hours_override_until": q_state["expires_at"],
                        "autonomy_profile": active_cfg.autonomy_profile,
                        "dedicated_preset_id": active_cfg.dedicated_preset_id,
                        "network_offline": is_network_offline(),
                    },
                )
        except Exception:
            pass

    def _on_bus_event(self, event: Dict[str, Any]) -> None:
        if not isinstance(event, dict):
            return
        event_type = str(event.get("type") or "")
        cfg_now = load_companion_config()
        eff_now, _ = resolve_effective_companion_config(cfg_now)
        if not is_proactive_topic(event_type, custom_events=eff_now.custom_events):
            return
        if event_type == EVT_NET_LOST:
            set_network_offline(True)
        elif event_type == EVT_NET_RESTORED:
            set_network_offline(False)

        threading.Thread(
            target=self.process_event,
            args=(event,),
            daemon=True,
            name=f"ProactiveWorker-{event_type[:20]}",
        ).start()

    def process_event(
        self,
        event: Dict[str, Any],
        *,
        cfg_override: Optional[CompanionConfig] = None,
        active_preset_override: Optional[Dict[str, Any]] = None,
        ignore_cooldowns: bool = False,
        ignore_rule_disabled: bool = False,
        ignore_quiet_hours: bool = False,
        is_interactive_test: bool = False,
        dry_run: bool = False,
        force_offline: Optional[bool] = None,
        llm_generate_fn=None,
        ollama_probe_fn=None,
        search_fn=None,
    ) -> Dict[str, Any]:
        """Synchronously evaluate, compose, and deliver a single proactive event."""
        t0 = time.perf_counter()
        event_type = str(event.get("type") or "")
        logger.info(
            f"[PROACTIVE] Event received: type='{event_type}', source='{event.get('source', 'HECOS_CORE')}', "
            f"severity='{event.get('severity', 'info')}', test={is_interactive_test}, force_offline={force_offline}"
        )
        logger.debug(f"[PROACTIVE] Event payload for '{event_type}': {event.get('payload')}")
        with self._lock:
            self._stats["received"] += 1

        try:
            raw_cfg = cfg_override or load_companion_config()
            cfg, _resolved_pack_id = resolve_effective_companion_config(
                raw_cfg,
                active_preset_override=active_preset_override,
            )

            if event_type == EVT_NET_LOST:
                set_network_offline(True)
            elif event_type == EVT_NET_RESTORED:
                set_network_offline(False)
                if not dry_run:
                    self._outbox.flush_offline_queue()

            decision = self._policy.evaluate(
                event,
                cfg,
                active_preset_override=active_preset_override,
                ignore_cooldowns=ignore_cooldowns,
                ignore_rule_disabled=ignore_rule_disabled,
                ignore_quiet_hours=ignore_quiet_hours,
            )
            logger.info(
                f"[PROACTIVE] Policy decision for '{event_type}': allowed={decision.allowed}, "
                f"reason='{decision.reason}', profile='{decision.autonomy_profile}', "
                f"style='{decision.effective_style_mode}', channels={decision.effective_channels}"
            )

            if not decision.allowed:
                with self._lock:
                    self._stats["suppressed"] += 1
                if event_type.startswith("vision.live.") and not dry_run:
                    try:
                        pl_sup = event.get("payload") or {}
                        pre_sup = str(pl_sup.get("precomposed_text") or "").strip()
                        if pre_sup:
                            from hecos.core.vision_core import get_vision_core
                            get_vision_core().live_watcher.rollback_suppressed_comment(
                                str(pl_sup.get("camera_id") or "default"),
                                pre_sup,
                            )
                    except Exception:
                        pass
                self._journal.record(
                    event_id=str(event.get("id") or ""),
                    event_type=event_type,
                    source=str(event.get("source") or "HECOS_CORE"),
                    severity=decision.severity,
                    payload=dict(event.get("payload") or {}),
                    delivered_text="",
                    channels=[],
                    status="suppressed",
                    reason=decision.reason,
                )
                res = {"ok": True, "delivered": False, "suppressed": True, "reason": decision.reason, "event_type": event_type}
                with self._lock:
                    self._last_result = res
                return res

            from contextlib import nullcontext
            guard_cm = nullcontext()
            if event_type.startswith("vision.live.") and not dry_run:
                try:
                    from hecos.core.vision_core.scene.live_runtime_guard import track_live_commentary
                    guard_cm = track_live_commentary()
                except Exception:
                    pass
            with guard_cm:
                composed = compose_announcement(
                    event,
                    decision,
                    cfg,
                    force_offline=force_offline,
                    dry_run=dry_run,
                    is_interactive_test=is_interactive_test,
                    llm_generate_fn=llm_generate_fn,
                    ollama_probe_fn=ollama_probe_fn,
                    search_fn=search_fn,
                )
            if (
                event_type.startswith("vision.live.")
                and not dry_run
                and not composed.suppress_delivery
                and composed.style_used != "single_pass_vlm"
                and (composed.spoken_text or composed.text)
            ):
                try:
                    from hecos.core.vision_core import get_vision_core
                    pl = event.get("payload") or {}
                    get_vision_core().live_watcher.record_spoken_line(
                        str(pl.get("camera_id") or "default"),
                        str(composed.spoken_text or composed.text),
                        category=str(pl.get("category") or ""),
                    )
                except Exception:
                    pass

            if composed.suppress_delivery:
                with self._lock:
                    self._stats["suppressed"] += 1
                res = {
                    "ok": True,
                    "delivered": False,
                    "suppressed": True,
                    "reason": composed.suppress_reason or "action_nothing_to_report",
                    "event_type": event_type,
                }
                with self._lock:
                    self._last_result = res
                return res

            afk_sensor = self._sensors.get("afk_monitor")
            user_is_afk = bool(
                not is_interactive_test
                and not dry_run
                and event_type != "companion.afk.welcome_back"
                and afk_sensor is not None
                and hasattr(afk_sensor, "is_user_afk")
                and afk_sensor.is_user_afk()
            )
            res = self._outbox.dispatch(
                event,
                decision,
                composed,
                voice_output=cfg.voice_output,
                is_interactive_test=is_interactive_test,
                dry_run=dry_run,
                afk_seen=not user_is_afk,
            )
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            ev_out = res.get("event") or {}
            logger.info(
                f"[PROACTIVE] Pipeline complete for '{event_type}' in {elapsed_ms}ms | "
                f"lang='{ev_out.get('language')}', style='{ev_out.get('style_used')}', "
                f"preset='{ev_out.get('preset_name') or ev_out.get('preset_id')}', "
                f"failover='{ev_out.get('failover_mode')}', audio='{ev_out.get('audio_url') or 'none'}'"
            )
            with self._lock:
                self._stats["delivered"] += 1
                self._last_result = res
            return res

        except Exception as exc:
            with self._lock:
                self._stats["errors"] += 1
            logger.error(f"[PROACTIVE] Failed processing event '{event_type}': {exc}")
            return {"ok": False, "delivered": False, "error": str(exc), "event_type": event_type}

    def trigger_test_event(
        self,
        event_type: str = EVT_NET_RESTORED,
        payload: Optional[Dict[str, Any]] = None,
        *,
        dry_run: bool = False,
        simulate_offline: Optional[bool] = None,
        ignore_rule_disabled: bool = True,
    ) -> Dict[str, Any]:
        """Emit and synchronously process a synthetic test alert for any catalog rule."""
        envelope = event_bus.build_event_envelope(
            event_type,
            payload=build_test_payload(event_type, payload),
            source="COMPANION_TEST",
            severity="important",
            offline_safe=True,
        )
        return self.process_event(
            envelope,
            ignore_cooldowns=True,
            ignore_rule_disabled=ignore_rule_disabled,
            ignore_quiet_hours=True,
            is_interactive_test=True,
            dry_run=dry_run,
            force_offline=simulate_offline,
        )

    def get_status(self) -> Dict[str, Any]:
        """Return live telemetry snapshot for Central Hub & Topbar pill."""
        cfg = load_companion_config()
        guards = cfg.context_guards
        q_state = resolve_quiet_hours_state(guards)
        with self._lock:
            stats_copy = dict(self._stats)
            started = self._started
        return {
            "engine_running": started,
            "enabled": cfg.enabled,
            "session_paused": cfg.session_paused,
            "quiet_hours_enabled": q_state["enabled"],
            "quiet_hours_active": q_state["active"],
            "quiet_hours_window": q_state["window"],
            "quiet_hours_configured_enabled": q_state["configured_enabled"],
            "quiet_hours_override": q_state["override"],
            "quiet_hours_override_until": q_state["expires_at"],
            "active_companion_preset": cfg.active_companion_preset,
            "autonomy_profile": cfg.autonomy_profile,
            "dedicated_preset_id": cfg.dedicated_preset_id,
            "language": cfg.language,
            "default_style_mode": cfg.default_style_mode,
            "network_offline": is_network_offline(),
            "offline_queue_size": self._outbox.get_offline_queue_size(),
            "cloud_failover_locked": not (cfg.failover.cloud_failover_unlocked and cfg.failover.allow_local_to_cloud_failover),
            "watchdog": self._sensors.get_watchdog_status(),
            "scheduler": self._sensors.get_scheduler_status(),
            "sensors": self._sensors.get_sensors_summary(),
            "stats": stats_copy,
            "timestamp": int(time.time()),
        }


_engine_singleton: Optional[ProactiveEngine] = None
_singleton_lock = threading.Lock()


def get_proactive_engine() -> ProactiveEngine:
    global _engine_singleton
    with _singleton_lock:
        if _engine_singleton is None:
            _engine_singleton = ProactiveEngine()
        return _engine_singleton


def start_proactive(start_sensors: bool = True) -> ProactiveEngine:
    eng = get_proactive_engine()
    eng.start(start_sensors=start_sensors)
    return eng


def stop_proactive() -> None:
    global _engine_singleton
    with _singleton_lock:
        if _engine_singleton is not None:
            _engine_singleton.stop()


def apply_night_mode_action(action: str = "status", duration_minutes: Optional[int] = None) -> str:
    """Shared handler for temporary Night Mode (Quiet Hours) controls via command or LLM tool."""
    act = str(action or "status").strip().lower()
    alias_map = {
        "off": "off",
        "disable": "off",
        "disabled": "off",
        "false": "off",
        "0": "off",
        "disattiva": "off",
        "spegni": "off",
        "on": "on",
        "enable": "on",
        "enabled": "on",
        "true": "on",
        "1": "on",
        "attiva": "on",
        "accendi": "on",
        "reset": "reset",
        "auto": "reset",
        "default": "reset",
        "restore": "reset",
        "ripristina": "reset",
        "status": "status",
        "stato": "status",
    }
    norm = alias_map.get(act, act)
    eng = get_proactive_engine()

    if norm == "off":
        status = eng.set_night_mode_temporary(False, duration_minutes=duration_minutes)
        dur_txt = f" for {int(duration_minutes)}m" if duration_minutes else " for this session"
        return f"🌞 Night Mode temporarily **OFF**{dur_txt} (config untouched; non-critical voice alerts allowed)."
    if norm == "on":
        status = eng.set_night_mode_temporary(True, duration_minutes=duration_minutes)
        dur_txt = f" for {int(duration_minutes)}m" if duration_minutes else " for this session"
        return f"🌙 Night Mode temporarily **ON**{dur_txt} (config untouched; non-critical proactive TTS muted)."
    if norm == "reset":
        status = eng.set_night_mode_temporary(None)
        state_lbl = "ACTIVE" if status.get("quiet_hours_active") else "INACTIVE"
        win = status.get("quiet_hours_window") or "disabled"
        return f"🔄 Night Mode temporary override cleared — following config ({win}, currently **{state_lbl}**)."
    if norm == "status":
        status = eng.get_status()
        ov = status.get("quiet_hours_override")
        win = status.get("quiet_hours_window") or "not configured"
        active_lbl = "ACTIVE (voice muted)" if status.get("quiet_hours_active") else "INACTIVE (voice active)"
        ov_txt = f" | Temporary override: **{ov.upper()}**" if ov else " | Mode: Schedule (config)"
        return f"🌙 Night Mode status: **{active_lbl}** · Window: `{win}`{ov_txt}."

    return "❌ Unknown Night Mode action. Use: `off [minutes]`, `on [minutes]`, `reset`, or `status`."

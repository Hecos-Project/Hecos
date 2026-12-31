"""
hecos/core/proactive/engine.py
Lean lifecycle coordinator for Hecos Proactive Companion.
Subscribes to '*' on hecos.core.events.bus, manages sensors & runtime status,
and delegates event fan-out / processing pipeline to `engine_dispatch.py`.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, Optional

from hecos.core.events import bus as event_bus
from hecos.core.logging import logger
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.config.store import (
    load_companion_config,
    save_companion_config,
    set_builtin_companion_enabled,
)
from hecos.core.proactive.engine_dispatch import (
    apply_night_mode_action_impl,
    collect_bus_dispatch_events,
    execute_event_pipeline,
)
from hecos.core.proactive.events_catalog import (
    EVT_COMPANION_STARTUP,
    EVT_NET_RESTORED,
)
from hecos.core.proactive.failover import is_network_offline
from hecos.core.proactive.journal import ProactiveJournal
from hecos.core.proactive.outbox import ProactiveOutbox
from hecos.core.proactive.system_audit_bridge import (
    SystemErrorAuditHandler,
    record_system_lifecycle,
)
from hecos.core.proactive.policy import (
    PolicyEvaluator,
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
        self._shutdown_announced: bool = False
        self._ext_listener_registered: bool = False
        self._tray_listener_registered: bool = False
        self._audit_log_handler: Optional[SystemErrorAuditHandler] = None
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
            if not self._ext_listener_registered:
                from hecos.core.proactive.external_dispatcher import dispatch_external_notification
                self._outbox.register_external_notification_listener(dispatch_external_notification)
                self._ext_listener_registered = True
            if not self._tray_listener_registered:
                from hecos.core.proactive.tray_queue import enqueue_tray_notification
                self._outbox.register_tray_listener(enqueue_tray_notification)
                self._tray_listener_registered = True
            if not self._started:
                event_bus.subscribe("*", self._on_bus_event)
                self._started = True
                if self._audit_log_handler is None:
                    self._audit_log_handler = SystemErrorAuditHandler(self._journal)
                    logging.getLogger().addHandler(self._audit_log_handler)
                record_system_lifecycle(
                    self._journal,
                    "system.lifecycle.started",
                    "Hecos Proactive & System Audit Engine started.",
                    severity="info",
                )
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
                record_system_lifecycle(
                    self._journal,
                    "system.lifecycle.stopped",
                    "Hecos Proactive & System Audit Engine stopped.",
                    severity="info",
                )
            if self._audit_log_handler is not None:
                try:
                    logging.getLogger().removeHandler(self._audit_log_handler)
                except Exception:
                    pass
                self._audit_log_handler = None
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

            def _delayed() -> None:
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

    def trigger_shutdown_notice(self, reason: str = "normal", *, timeout_sec: float = 3.0) -> Dict[str, Any]:
        """Fire `sys.shutdown` once synchronously (with a short join timeout) before process exit."""
        with self._lock:
            if self._shutdown_announced:
                return {"ok": True, "delivered": False, "already_announced": True}
            self._shutdown_announced = True

        cfg = load_companion_config()
        rule = (cfg.rules or {}).get("sys.shutdown")
        if not cfg.enabled or not rule or not rule.enabled:
            return {"ok": True, "delivered": False, "reason": "shutdown_rule_disabled"}

        envelope = event_bus.build_event_envelope(
            "sys.shutdown",
            payload={"reason": str(reason or "normal")},
            source="HECOS_SHUTDOWN",
            severity=rule.severity,
            offline_safe=True,
        )
        result_box: Dict[str, Any] = {}

        def _send_sync() -> None:
            result_box["res"] = self.process_event(
                envelope,
                ignore_cooldowns=True,
                ignore_quiet_hours=True,
            )

        t = threading.Thread(target=_send_sync, daemon=True, name="ProactiveShutdownNotice")
        t.start()
        t.join(timeout=max(0.5, float(timeout_sec)))
        return result_box.get("res") or {"ok": True, "delivered": False, "reason": "shutdown_timeout"}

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
        q_state = resolve_quiet_hours_state(active_cfg.context_guards)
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
        eff_now, _ = resolve_effective_companion_config(load_companion_config())
        for ev_item in collect_bus_dispatch_events(event, eff_now):
            threading.Thread(
                target=self.process_event,
                args=(ev_item,),
                daemon=True,
                name=f"ProactiveWorker-{str(ev_item.get('type') or '')[:20]}",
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
        slash_exec_fn=None,
        tool_exec_fn=None,
        shell_exec_fn=None,
        flow_run_fn=None,
    ) -> Dict[str, Any]:
        """Synchronously evaluate, compose, and deliver a single proactive event."""
        return execute_event_pipeline(
            self,
            event,
            cfg_override=cfg_override,
            active_preset_override=active_preset_override,
            ignore_cooldowns=ignore_cooldowns,
            ignore_rule_disabled=ignore_rule_disabled,
            ignore_quiet_hours=ignore_quiet_hours,
            is_interactive_test=is_interactive_test,
            dry_run=dry_run,
            force_offline=force_offline,
            llm_generate_fn=llm_generate_fn,
            ollama_probe_fn=ollama_probe_fn,
            search_fn=search_fn,
            slash_exec_fn=slash_exec_fn,
            tool_exec_fn=tool_exec_fn,
            shell_exec_fn=shell_exec_fn,
            flow_run_fn=flow_run_fn,
        )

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
        q_state = resolve_quiet_hours_state(cfg.context_guards)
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
    return apply_night_mode_action_impl(get_proactive_engine, action=action, duration_minutes=duration_minutes)

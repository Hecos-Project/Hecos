"""
hecos/core/proactive/sensors.py
Isolated background sentinel registry and lifecycle supervisor for Proactive Companion
(e.g. Sys Net Watchdog & future Phase 2 sensors like sys_guardian / presence).
"""
from __future__ import annotations

import threading
from typing import Any, Dict, Optional

from hecos.core.logging import logger
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.config.store import load_companion_config


class SensorSupervisor:
    """Manages startup, live reconfiguration, and clean shutdown of proactive sensors."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sensors: Dict[str, Any] = {}

    def register(self, name: str, sensor_obj: Any) -> None:
        with self._lock:
            self._sensors[name] = sensor_obj

    def get(self, name: str) -> Any:
        with self._lock:
            return self._sensors.get(name)

    @staticmethod
    def _check_sys_net_dependency() -> tuple[bool, str]:
        """Check whether required `sys_net` (>= 2.1.0 with watchdog) is available."""
        import importlib.util
        import os
        try:
            if importlib.util.find_spec("hecos.hpm.sys_net.watchdog") is not None:
                return True, ""
        except Exception:
            pass
        pkg_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "hpm", "sys_net"))
        if os.path.isdir(pkg_dir):
            return False, "outdated"
        return False, "missing"

    def start_net_watchdog(self, cfg: Optional[CompanionConfig] = None) -> bool:
        """Start the isolated Sys Net Watchdog sentinel if installed and enabled."""
        try:
            active_cfg = cfg or load_companion_config()
            if not active_cfg.enabled or not active_cfg.network_watchdog.enabled:
                return False
            with self._lock:
                existing = self._sensors.get("sys_net_watchdog")
                if existing and getattr(existing, "is_running", lambda: False)():
                    return True

            avail, dep_reason = self._check_sys_net_dependency()
            if not avail:
                detail = (
                    "installed version is outdated (< 2.1.0, missing watchdog/)"
                    if dep_reason == "outdated"
                    else "package is not installed"
                )
                logger.warning(
                    f"[PROACTIVE:SENSORS] Network Watchdog is enabled, but required dependency "
                    f"'sys_net' (>= 2.1.0) is unavailable ({detail}). "
                    f"Install or update 'Sys Net' in Package Manager to enable connectivity, IP, VPN, and LAN MAC alerts."
                )
                return False

            from hecos.hpm.sys_net.watchdog import get_network_watchdog
            wd = get_network_watchdog()
            wd.configure(active_cfg.network_watchdog.model_dump())
            wd.start()
            self.register("sys_net_watchdog", wd)
            logger.info("[PROACTIVE:SENSORS] Sys Net Watchdog sentinel started.")
            return True
        except Exception as exc:
            logger.warning(f"[PROACTIVE:SENSORS] Sys Net Watchdog start skipped: {exc}")
            return False

    def _start_named_sensor(self, key: str, factory: Any, cfg: Optional[CompanionConfig] = None) -> bool:
        try:
            active_cfg = cfg or load_companion_config()
            if not active_cfg.enabled:
                return False
            with self._lock:
                existing = self._sensors.get(key)
                if existing and getattr(existing, "is_running", lambda: False)():
                    return True
            sensor_obj = factory()
            sensor_obj.start()
            self.register(key, sensor_obj)
            return True
        except Exception as exc:
            logger.debug(f"[PROACTIVE:SENSORS] {key} start skipped: {exc}")
            return False

    def start_dynamic_scheduler(self, cfg: Optional[CompanionConfig] = None) -> bool:
        """Start the dynamic temporal & inactivity trigger scheduler."""
        from hecos.core.proactive.triggers.scheduler_sensor import DynamicTriggerScheduler
        return self._start_named_sensor("dynamic_scheduler", DynamicTriggerScheduler, cfg=cfg)

    def start_system_guardian(self, cfg: Optional[CompanionConfig] = None) -> bool:
        """Start hardware monitor (disk, battery, USB, GPU VRAM, thermal) with live rule thresholds."""
        from hecos.core.proactive.triggers.system_guardian import SystemGuardianSensor
        active_cfg = cfg or load_companion_config()

        def _make_guardian():
            g = SystemGuardianSensor()
            g.configure(active_cfg)
            return g

        return self._start_named_sensor("system_guardian", _make_guardian, cfg=active_cfg)

    def start_metric_watcher(self, cfg: Optional[CompanionConfig] = None) -> bool:
        """Start safe custom condition watcher for `trigger_type='metric_watch'` events."""
        from hecos.core.proactive.triggers.metric_watcher import MetricWatcherSensor
        return self._start_named_sensor("metric_watcher", MetricWatcherSensor, cfg=cfg)

    def start_afk_monitor(self, cfg: Optional[CompanionConfig] = None) -> bool:
        """Start OS idle / return monitor for `companion.afk.welcome_back`."""
        from hecos.core.proactive.triggers.afk_monitor import AfkReturnSensor
        active_cfg = cfg or load_companion_config()
        threshold_sec = float(max(1, int(active_cfg.context_guards.afk_threshold_minutes or 15)) * 60)
        return self._start_named_sensor(
            "afk_monitor",
            lambda: AfkReturnSensor(afk_threshold_sec=threshold_sec),
            cfg=active_cfg,
        )

    def start_hpm_updates_watcher(self, cfg: Optional[CompanionConfig] = None) -> bool:
        """Start periodic Store version watcher for `hpm.updates_available`."""
        from hecos.core.proactive.triggers.hpm_updates_watcher import HpmUpdatesSensor
        return self._start_named_sensor("hpm_updates_watcher", HpmUpdatesSensor, cfg=cfg)

    def _sync_simple_sensor(self, key: str, starter_fn: Any, active_cfg: CompanionConfig) -> None:
        s_obj = self.get(key)
        if active_cfg.enabled:
            if s_obj is None:
                starter_fn(active_cfg)
            elif not getattr(s_obj, "is_running", lambda: False)():
                try:
                    s_obj.start()
                except Exception:
                    pass
        elif s_obj is not None:
            try:
                s_obj.stop()
            except Exception:
                pass

    def sync_with_config(self, cfg: Optional[CompanionConfig] = None) -> None:
        """Apply live configuration changes (start, reconfigure, or stop sensors)."""
        active_cfg = cfg or load_companion_config()
        wd = self.get("sys_net_watchdog")
        if active_cfg.enabled and active_cfg.network_watchdog.enabled:
            if wd is None:
                self.start_net_watchdog(active_cfg)
            else:
                try:
                    wd.configure(active_cfg.network_watchdog.model_dump())
                    if not wd.is_running():
                        wd.start()
                except Exception as exc:
                    logger.debug(f"[PROACTIVE:SENSORS] Reconfigure notice for sys_net_watchdog: {exc}")
        elif wd is not None:
            try:
                wd.stop()
            except Exception:
                pass

        for key, starter in (
            ("dynamic_scheduler", self.start_dynamic_scheduler),
            ("system_guardian", self.start_system_guardian),
            ("metric_watcher", self.start_metric_watcher),
            ("afk_monitor", self.start_afk_monitor),
            ("hpm_updates_watcher", self.start_hpm_updates_watcher),
        ):
            self._sync_simple_sensor(key, starter, active_cfg)

        sg = self.get("system_guardian")
        if sg is not None and hasattr(sg, "configure"):
            try:
                sg.configure(active_cfg)
            except Exception as exc:
                logger.debug(f"[PROACTIVE:SENSORS] Reconfigure notice for system_guardian: {exc}")

        afk = self.get("afk_monitor")
        if afk is not None and hasattr(afk, "configure"):
            try:
                threshold_sec = float(max(1, int(active_cfg.context_guards.afk_threshold_minutes or 15)) * 60)
                wb_rule = (active_cfg.rules or {}).get("companion.afk.welcome_back")
                wb_params = dict(getattr(wb_rule, "params", None) or {})
                afk.configure(
                    afk_threshold_sec=threshold_sec,
                    max_items_in_summary=int(wb_params.get("max_items_in_summary", 5)),
                    include_info_events=bool(wb_params.get("include_info_events", True)),
                )
            except Exception as exc:
                logger.debug(f"[PROACTIVE:SENSORS] Reconfigure notice for afk_monitor: {exc}")

    def get_scheduler_status(self) -> Dict[str, Any]:
        sched = self.get("dynamic_scheduler")
        return {"running": bool(sched and getattr(sched, "is_running", lambda: False)())}

    def get_sensors_summary(self) -> Dict[str, bool]:
        """Return live running status for all registered proactive sensors."""
        keys = ("sys_net_watchdog", "dynamic_scheduler", "system_guardian", "metric_watcher", "afk_monitor", "hpm_updates_watcher")
        return {
            k: bool((s := self.get(k)) and getattr(s, "is_running", lambda: False)())
            for k in keys
        }

    def stop_all(self) -> None:
        """Gracefully stop all registered sensors."""
        with self._lock:
            sensors = list(self._sensors.values())
            self._sensors.clear()
        for sensor in sensors:
            try:
                if hasattr(sensor, "stop"):
                    sensor.stop()
            except Exception as exc:
                logger.debug(f"[PROACTIVE:SENSORS] Stop error: {exc}")

    def get_watchdog_status(self) -> Dict[str, Any]:
        wd = self.get("sys_net_watchdog")
        if wd and hasattr(wd, "get_status"):
            st = dict(wd.get_status())
            st.setdefault("available", True)
            st.setdefault("dependency_id", "sys_net")
            st.setdefault("dependency_min_version", "2.1.0")
            st.setdefault("dependency_reason", "")
            return st
        avail, reason = self._check_sys_net_dependency()
        return {
            "running": False,
            "available": avail,
            "dependency_id": "sys_net",
            "dependency_min_version": "2.1.0",
            "dependency_reason": reason,
        }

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

            from hecos.hpm.sys_net.watchdog import get_network_watchdog
            wd = get_network_watchdog()
            wd.configure(active_cfg.network_watchdog.model_dump())
            wd.start()
            self.register("sys_net_watchdog", wd)
            logger.info("[PROACTIVE:SENSORS] Sys Net Watchdog sentinel started.")
            return True
        except Exception as exc:
            logger.debug(f"[PROACTIVE:SENSORS] Sys Net Watchdog start skipped: {exc}")
            return False

    def start_dynamic_scheduler(self, cfg: Optional[CompanionConfig] = None) -> bool:
        """Start the dynamic temporal & inactivity trigger scheduler."""
        try:
            active_cfg = cfg or load_companion_config()
            if not active_cfg.enabled:
                return False
            with self._lock:
                existing = self._sensors.get("dynamic_scheduler")
                if existing and getattr(existing, "is_running", lambda: False)():
                    return True
            from hecos.core.proactive.triggers.scheduler_sensor import DynamicTriggerScheduler
            sched = DynamicTriggerScheduler()
            sched.start()
            self.register("dynamic_scheduler", sched)
            return True
        except Exception as exc:
            logger.debug(f"[PROACTIVE:SENSORS] Dynamic scheduler start skipped: {exc}")
            return False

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

        sched = self.get("dynamic_scheduler")
        if active_cfg.enabled:
            if sched is None:
                self.start_dynamic_scheduler(active_cfg)
            elif not getattr(sched, "is_running", lambda: False)():
                try:
                    sched.start()
                except Exception:
                    pass
        elif sched is not None:
            try:
                sched.stop()
            except Exception:
                pass

    def get_scheduler_status(self) -> Dict[str, Any]:
        sched = self.get("dynamic_scheduler")
        return {"running": bool(sched and getattr(sched, "is_running", lambda: False)())}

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
            return wd.get_status()
        return {"running": False, "available": False}

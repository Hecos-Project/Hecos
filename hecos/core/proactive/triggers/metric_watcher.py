"""
hecos/core/proactive/triggers/metric_watcher.py
Safe, whitelisted read-only condition watcher (`trigger_type="metric_watch"`).
Allows users to create brand-new system proactive events directly from the UI
with ZERO arbitrary shell execution and ZERO Python coding.

Supported probes:
  - ram_pct, cpu_pct, disk_free_gb, disk_free_pct
  - gpu_vram_pct, gpu_temp_c (via nvidia-smi if present)
  - process_state (running | stopped)
  - http_health (up | down)
  - dir_size_mb (bounded fast walk)
"""
from __future__ import annotations

import os
import shutil
import threading
import time
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from hecos.core.events import bus as event_bus
from hecos.core.logging import logger
from hecos.core.proactive.config.store import load_companion_config
from hecos.core.proactive.events.registry import get_merged_event_catalog
from hecos.core.proactive.policy import resolve_effective_companion_config
from hecos.core.proactive.triggers.hardware_probes import default_gpu_probe


def _probe_ram_pct() -> Dict[str, Any]:
    import psutil
    vm = psutil.virtual_memory()
    return {
        "current_value": round(float(vm.percent), 1),
        "used_gb": round(vm.used / (1024 ** 3), 1),
        "total_gb": round(vm.total / (1024 ** 3), 1),
        "unit": "%",
    }


def _probe_cpu_pct() -> Dict[str, Any]:
    import psutil
    val = round(float(psutil.cpu_percent(interval=0.1)), 1)
    return {"current_value": val, "unit": "%"}


def _probe_disk(target: str, as_pct: bool) -> Dict[str, Any]:
    raw = str(target or "").strip()
    if not raw:
        raw = "C:\\" if os.name == "nt" else "/"
    if os.name == "nt" and len(raw) == 2 and raw[1] == ":":
        path = raw + "\\"
    else:
        path = raw
    usage = shutil.disk_usage(path)
    total = max(1, usage.total)
    free_gb = round(usage.free / (1024 ** 3), 1)
    total_gb = round(total / (1024 ** 3), 1)
    free_pct = round((usage.free / total) * 100.0, 1)
    return {
        "target": raw,
        "current_value": free_pct if as_pct else free_gb,
        "free_gb": free_gb,
        "total_gb": total_gb,
        "free_pct": free_pct,
        "unit": "%" if as_pct else "GB",
    }


def _probe_gpu(want_temp: bool) -> Optional[Dict[str, Any]]:
    gpus = default_gpu_probe()
    if not gpus:
        return None
    top = max(gpus, key=lambda g: float(g.get("temp_c" if want_temp else "vram_percent") or 0.0))
    return {
        "target": str(top.get("component") or "GPU"),
        "current_value": float(top.get("temp_c") if want_temp else top.get("vram_percent") or 0.0),
        "used_mb": top.get("used_mb"),
        "total_mb": top.get("total_mb"),
        "unit": "°C" if want_temp else "%",
    }


def _probe_process(target: str) -> Dict[str, Any]:
    import psutil
    needle = str(target or "").strip().lower()
    count = 0
    if needle:
        for proc in psutil.process_iter(attrs=["name"]):
            try:
                name = str(proc.info.get("name") or "").lower()
                if needle in name:
                    count += 1
            except Exception:
                continue
    return {
        "target": target,
        "state": "running" if count > 0 else "stopped",
        "match_count": count,
        "current_value": count,
    }


def _probe_http(target: str) -> Dict[str, Any]:
    url = str(target or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        url = "http://" + url
    t0 = time.perf_counter()
    try:
        req = urllib.request.Request(url, method="GET", headers={"User-Agent": "Hecos-MetricWatcher/1.0"})
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            code = int(getattr(resp, "status", 200))
        latency = int((time.perf_counter() - t0) * 1000)
        is_up = 200 <= code < 400
        return {
            "target": url,
            "state": "up" if is_up else "down",
            "status_code": code,
            "latency_ms": latency,
            "current_value": latency,
            "unit": "ms",
        }
    except Exception:
        latency = int((time.perf_counter() - t0) * 1000)
        return {
            "target": url,
            "state": "down",
            "status_code": 0,
            "latency_ms": latency,
            "current_value": 0,
            "unit": "ms",
        }


def _probe_dir_size_mb(target: str, max_files: int = 25000) -> Dict[str, Any]:
    path = str(target or "").strip()
    if not path or not os.path.isdir(path):
        return {"target": path, "current_value": 0.0, "file_count": 0, "unit": "MB", "missing": True}
    total_bytes = 0
    files_seen = 0
    for root, _, files in os.walk(path):
        for fn in files:
            files_seen += 1
            if files_seen > max_files:
                break
            try:
                total_bytes += os.path.getsize(os.path.join(root, fn))
            except OSError:
                continue
        if files_seen > max_files:
            break
    return {
        "target": path,
        "current_value": round(total_bytes / (1024 ** 2), 1),
        "file_count": files_seen,
        "unit": "MB",
    }


def _evaluate_condition(metric: str, operator: str, threshold: float, sample: Dict[str, Any]) -> bool:
    op = str(operator or "gte").lower()
    if metric in ("process_state", "http_health"):
        return str(sample.get("state") or "").lower() == op
    val = float(sample.get("current_value") or 0.0)
    if op == "lte":
        return val <= threshold
    if op == "lt":
        return val < threshold
    if op == "gt":
        return val > threshold
    return val >= threshold


class MetricWatcherSensor:
    """Evaluates user-created `metric_watch` proactive events safely with edge hysteresis."""

    def __init__(
        self,
        *,
        poll_interval_sec: float = 20.0,
        emit_fn: Optional[Callable[..., Any]] = None,
        probe_fn: Optional[Callable[[str, str], Optional[Dict[str, Any]]]] = None,
    ) -> None:
        self._poll_sec = max(5.0, float(poll_interval_sec))
        self._emit_fn = emit_fn or event_bus.emit
        self._probe_fn = probe_fn or self._default_probe
        self._lock = threading.RLock()
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._last_poll_ts: Dict[str, float] = {}
        self._hit_streak: Dict[str, int] = {}
        self._alerted: Set[str] = set()

    @staticmethod
    def _default_probe(metric: str, target: str) -> Optional[Dict[str, Any]]:
        if metric == "ram_pct":
            return _probe_ram_pct()
        if metric == "cpu_pct":
            return _probe_cpu_pct()
        if metric == "disk_free_gb":
            return _probe_disk(target, as_pct=False)
        if metric == "disk_free_pct":
            return _probe_disk(target, as_pct=True)
        if metric == "gpu_vram_pct":
            return _probe_gpu(want_temp=False)
        if metric == "gpu_temp_c":
            return _probe_gpu(want_temp=True)
        if metric == "process_state":
            return _probe_process(target)
        if metric == "http_health":
            return _probe_http(target)
        if metric == "dir_size_mb":
            return _probe_dir_size_mb(target)
        return None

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
                name="ProactiveMetricWatcher",
            )
            self._thread.start()
            logger.info("[PROACTIVE:METRIC_WATCH] Custom metric watcher started.")
            return True

    def stop(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._running = False
            self._stop_evt.set()
        logger.info("[PROACTIVE:METRIC_WATCH] Custom metric watcher stopped.")

    def _loop(self) -> None:
        while not self._stop_evt.wait(self._poll_sec):
            try:
                self.poll_once()
            except Exception as exc:
                logger.debug(f"[PROACTIVE:METRIC_WATCH] Poll error: {exc}")

    def poll_once(self, *, cfg: Any = None, now_ts: Optional[float] = None) -> List[str]:
        ts = now_ts if now_ts is not None else time.monotonic()
        active_cfg = cfg
        if active_cfg is None:
            active_cfg, _ = resolve_effective_companion_config(load_companion_config())
        if not getattr(active_cfg, "enabled", False):
            return []

        catalog = get_merged_event_catalog(custom_events=getattr(active_cfg, "custom_events", None))
        rules = getattr(active_cfg, "rules", None) or {}
        emitted: List[str] = []

        for topic, meta in catalog.items():
            if meta.get("trigger_type") != "metric_watch":
                continue
            rule = rules.get(topic)
            if rule is not None and not getattr(rule, "enabled", True):
                continue

            tc = meta.get("trigger_config") or {}
            metric = str(tc.get("metric") or "").strip().lower()
            target = str(tc.get("target") or "").strip()
            operator = str(tc.get("operator") or "gte").strip().lower()
            threshold = float(tc.get("threshold") or 0.0)
            poll_every = max(10.0, float(tc.get("poll_interval_sec") or 30.0))
            need_hits = max(1, min(10, int(tc.get("consecutive_hits") or 1)))

            with self._lock:
                prev_poll = self._last_poll_ts.get(topic)
                if prev_poll is not None and (ts - prev_poll) < poll_every:
                    continue
                self._last_poll_ts[topic] = ts

            try:
                sample = self._probe_fn(metric, target)
            except Exception as exc:
                logger.debug(f"[PROACTIVE:METRIC_WATCH] Probe '{metric}' failed for '{topic}': {exc}")
                continue
            if not sample:
                continue

            matched = _evaluate_condition(metric, operator, threshold, sample)
            should_emit = False
            with self._lock:
                if matched:
                    streak = self._hit_streak.get(topic, 0) + 1
                    self._hit_streak[topic] = streak
                    if streak >= need_hits and topic not in self._alerted:
                        self._alerted.add(topic)
                        should_emit = True
                else:
                    self._hit_streak[topic] = 0
                    self._alerted.discard(topic)

            if should_emit:
                payload = dict(sample)
                payload.update({
                    "metric": metric,
                    "operator": operator,
                    "threshold": threshold,
                })
                if "target" not in payload and target:
                    payload["target"] = target
                sev = str((rule.severity if rule else None) or meta.get("severity") or "important")
                self._emit_fn(
                    topic,
                    payload,
                    source="PROACTIVE_METRIC_WATCH",
                    severity=sev,
                    offline_safe=True,
                )
                emitted.append(topic)

        return emitted

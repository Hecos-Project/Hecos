"""
hecos/core/proactive/live_activity.py
Thread-safe, in-memory Live Activity Tracker shared by Proactive Companion
and Hecos Flows. Zero disk I/O.

Tracks:
  - Currently firing / running items (with afterglow window so sub-second
    events like `audio.transcript.heard` or `vision.object.detected` remain
    visibly illuminated in both UIs for ~4.5 seconds).
  - Per-item stats: last_state, count, started_at, last_ts, cooldown_until,
    duration_ms, reason, summary.
  - Rolling feed (last 80 events) for the detachable Live Radar panel.

Broadcasts live SSE events (`companion_activity`) via WebUI StateManager.
"""
from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from typing import Any, Deque, Dict, List, Optional

_MAX_FEED = 80
_DEFAULT_AFTERGLOW_MS = 4500


def _now_ms() -> int:
    return int(time.time() * 1000)


class LiveActivityTracker:
    """Singleton in-memory telemetry tracker for Companion + Flows live LEDs."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._items: Dict[str, Dict[str, Any]] = {}
        self._feed: Deque[Dict[str, Any]] = deque(maxlen=_MAX_FEED)
        self._seq: int = 0

    def _emit_sse(self, entry: Dict[str, Any]) -> None:
        try:
            from hecos.modules.web_ui.server import get_state_manager
            sm = get_state_manager()
            if sm is not None:
                sm.add_event("companion_activity", entry)
        except Exception:
            pass

    def _make_key(self, kind: str, topic: str, flow_id: str) -> str:
        if kind == "flow" and flow_id:
            return f"flow:{flow_id}"
        if topic:
            return f"cmp:{topic}"
        return f"{kind}:{flow_id or topic or 'unknown'}"

    def record_start(
        self,
        *,
        kind: str,
        topic: str = "",
        flow_id: str = "",
        label: str = "",
        group: str = "",
        severity: str = "info",
        summary: str = "",
        run_id: str = "",
    ) -> str:
        """Mark a Companion rule or Flow as actively firing/running right now."""
        now = _now_ms()
        ev_id = f"act_{uuid.uuid4().hex[:8]}"
        key = self._make_key(kind, topic, flow_id)
        active_state = "running" if kind == "flow" else "firing"

        with self._lock:
            self._seq += 1
            prev = self._items.get(key) or {}
            count = int(prev.get("count", 0)) + 1
            item = {
                "key": key,
                "kind": kind,
                "topic": topic,
                "flow_id": flow_id,
                "label": label or prev.get("label") or flow_id or topic,
                "group": group or prev.get("group") or "",
                "severity": severity or prev.get("severity") or "info",
                "state": active_state,
                "last_state": active_state,
                "is_active": True,
                "count": count,
                "run_id": run_id,
                "started_at": now,
                "last_ts": now,
                "cooldown_until": int(prev.get("cooldown_until", 0) or 0),
                "duration_ms": 0,
                "reason": "",
                "summary": summary or "",
                "seq": self._seq,
            }
            self._items[key] = item
            feed_entry = {
                "id": ev_id,
                "seq": self._seq,
                "ts": now,
                "kind": kind,
                "topic": topic,
                "flow_id": flow_id,
                "label": item["label"],
                "group": item["group"],
                "severity": item["severity"],
                "state": active_state,
                "duration_ms": 0,
                "reason": "",
                "summary": summary or "",
                "count": count,
                "run_id": run_id,
            }
            self._feed.appendleft(feed_entry)

        self._emit_sse(feed_entry)
        return ev_id

    def record_end(
        self,
        *,
        kind: str,
        topic: str = "",
        flow_id: str = "",
        label: str = "",
        group: str = "",
        severity: str = "info",
        outcome: str = "delivered",
        reason: str = "",
        summary: str = "",
        duration_ms: Optional[int] = None,
        cooldown_sec: float = 0.0,
        run_id: str = "",
    ) -> None:
        """Finalize a firing/running item with its outcome and optional cooldown."""
        now = _now_ms()
        key = self._make_key(kind, topic, flow_id)
        ev_id = f"act_{uuid.uuid4().hex[:8]}"

        with self._lock:
            self._seq += 1
            prev = self._items.get(key) or {}
            started = int(prev.get("started_at") or now)
            dur = int(duration_ms if duration_ms is not None else max(0, now - started))
            cd_until = int(now + max(0.0, float(cooldown_sec or 0.0)) * 1000) if cooldown_sec and outcome == "delivered" else int(prev.get("cooldown_until", 0) or 0)
            if outcome == "suppressed" and reason == "cooldown":
                cd_until = max(cd_until, int(prev.get("cooldown_until", 0) or 0))
            count = int(prev.get("count", 0))
            if not prev:
                count = 1
            item = {
                "key": key,
                "kind": kind,
                "topic": topic,
                "flow_id": flow_id,
                "label": label or prev.get("label") or flow_id or topic,
                "group": group or prev.get("group") or "",
                "severity": severity or prev.get("severity") or "info",
                "state": outcome,
                "last_state": outcome,
                "is_active": False,
                "count": count,
                "run_id": run_id or prev.get("run_id") or "",
                "started_at": started,
                "last_ts": now,
                "cooldown_until": cd_until,
                "duration_ms": dur,
                "reason": reason or "",
                "summary": (summary or "")[:220],
                "seq": self._seq,
            }
            self._items[key] = item
            feed_entry = {
                "id": ev_id,
                "seq": self._seq,
                "ts": now,
                "kind": kind,
                "topic": topic,
                "flow_id": flow_id,
                "label": item["label"],
                "group": item["group"],
                "severity": item["severity"],
                "state": outcome,
                "duration_ms": dur,
                "reason": reason or "",
                "summary": (summary or "")[:220],
                "count": count,
                "run_id": item["run_id"],
                "cooldown_until": cd_until,
            }
            self._feed.appendleft(feed_entry)

        self._emit_sse(feed_entry)

    def clear_feed(self) -> None:
        with self._lock:
            self._feed.clear()

    def get_snapshot(self, afterglow_ms: int = _DEFAULT_AFTERGLOW_MS, limit: int = 60) -> Dict[str, Any]:
        """Return live items, currently illuminated/active entries, and recent feed."""
        now = _now_ms()
        with self._lock:
            items_out: Dict[str, Dict[str, Any]] = {}
            by_topic: Dict[str, Dict[str, Any]] = {}
            by_flow: Dict[str, Dict[str, Any]] = {}
            active_now: List[Dict[str, Any]] = []

            for k, raw in self._items.items():
                item = dict(raw)
                cd_rem = max(0, int((int(item.get("cooldown_until", 0) or 0) - now) / 1000))
                age_ms = max(0, now - int(item.get("last_ts", now) or now))
                in_glow = bool(item.get("is_active") or age_ms <= afterglow_ms)
                item["cooldown_remaining_sec"] = cd_rem
                item["in_afterglow"] = in_glow
                item["age_ms"] = age_ms
                items_out[k] = item
                if item.get("topic"):
                    prev_t = by_topic.get(item["topic"])
                    if not prev_t or int(item.get("last_ts", 0)) >= int(prev_t.get("last_ts", 0)):
                        by_topic[item["topic"]] = item
                if item.get("flow_id"):
                    prev_f = by_flow.get(item["flow_id"])
                    if not prev_f or int(item.get("last_ts", 0)) >= int(prev_f.get("last_ts", 0)):
                        by_flow[item["flow_id"]] = item
                if in_glow:
                    active_now.append(item)

            active_now.sort(key=lambda x: int(x.get("last_ts", 0)), reverse=True)
            recent = [dict(e) for e in list(self._feed)[:max(1, min(limit, _MAX_FEED))]]

            return {
                "ok": True,
                "server_ts": now,
                "afterglow_ms": afterglow_ms,
                "active_count": len(active_now),
                "active": active_now,
                "by_topic": by_topic,
                "by_flow": by_flow,
                "items": items_out,
                "recent": recent,
            }


_tracker_singleton: Optional[LiveActivityTracker] = None
_tracker_lock = threading.Lock()


def get_live_activity_tracker() -> LiveActivityTracker:
    global _tracker_singleton
    if _tracker_singleton is None:
        with _tracker_lock:
            if _tracker_singleton is None:
                _tracker_singleton = LiveActivityTracker()
    return _tracker_singleton

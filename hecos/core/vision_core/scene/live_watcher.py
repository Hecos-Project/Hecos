"""
hecos/core/vision_core/scene/live_watcher.py
2-Stage Continuous Live Vision Watcher ("Eyes Always Open"):
  Stage 1: Zero-VRAM CPU motion/change gate across 1..N watched cameras (RAM-only).
  Stage 2: Privacy-locked VLM semantic delta analysis with rolling short-term scene memory.
  Stage 3: Per-category anti-spam filtering -> Standardized Event Bus triggers
           (`vision.live.commentary`, `vision.live.interaction`, `vision.live.alert`)
           and fresh `[LIVE VISUAL SCENE]` context for Chat LLM turns.
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections import deque
from datetime import datetime
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

from hecos.core.events import bus as event_bus
from hecos.core.logging import logger
from hecos.core.vision_core.camera import EphemeralFrame, capture_ephemeral_frame, list_all_cameras
from hecos.core.vision_core.config.store import is_incognito
from hecos.core.vision_core.monitor import get_vision_monitor
from hecos.core.vision_core.scene.motion_detector import (
    _SENS_GRAY_SIZE,
    compute_frame_motion_score,
    compute_motion_regions,
)
from hecos.core.vision_core.scene.scene_analyzer import analyze_ephemeral_scene
from hecos.core.vision_core.scene.live_category_rules import (
    collect_effective_tags,
    resolve_effective_category_rules,
)
from hecos.core.vision_core.scene.live_watcher_tick import _LiveWatcherTickMixin

EVT_VISION_LIVE_COMMENTARY = "vision.live.commentary"
EVT_VISION_LIVE_INTERACTION = "vision.live.interaction"
EVT_VISION_LIVE_ALERT = "vision.live.alert"

VALID_CATEGORIES = {
    "eating",
    "drinking",
    "pet",
    "object_shown",
    "gesture",
    "appearance",
    "activity_change",
    "person_entered",
    "environment",
    "alert",
    "none",
}

PROFILE_PRESETS: Dict[str, Dict[str, float]] = {
    "quiet": {
        "poll_sec": 4.5,
        "motion_threshold": 0.045,
        "min_vlm_sec": 14.0,
        "min_comment_sec": 110.0,
    },
    "balanced": {
        "poll_sec": 2.8,
        "motion_threshold": 0.024,
        "min_vlm_sec": 7.0,
        "min_comment_sec": 35.0,
    },
    "live": {
        "poll_sec": 1.4,
        "motion_threshold": 0.012,
        "min_vlm_sec": 2.5,
        "min_comment_sec": 8.0,
    },
}

def parse_live_scene_json(raw_text: str) -> Dict[str, Any]:
    """Parse structured JSON returned by the VLM, tolerating markdown fences or prose."""
    clean = str(raw_text or "").strip()
    if not clean:
        return {}
    clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", clean, flags=re.IGNORECASE | re.MULTILINE).strip()
    m = re.search(r"\{[\s\S]*\}", clean)
    if m:
        try:
            parsed = json.loads(m.group(0))
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    # Fallback heuristic if a small local VLM returned plain prose instead of JSON
    return {
        "scene_summary": clean[:240],
        "notable_change": clean[:160],
        "category": "environment",
        "subject": "",
        "action": "",
        "should_comment": False,
        "urgency": "info",
        "suggested_reaction": "none",
    }


def _time_of_day_label() -> str:
    hr = datetime.now().hour
    if 5 <= hr < 12:
        return "morning"
    if 12 <= hr < 18:
        return "afternoon"
    if 18 <= hr < 22:
        return "evening"
    return "late night"


def _default_is_system_busy() -> bool:
    """Check WebUI StateManager so Live Vision does not interrupt TTS playback."""
    try:
        from hecos.modules.web_ui.server import get_state_manager

        sm = get_state_manager()
        if sm is None:
            return False
        if bool(getattr(sm, "system_speaking", False)):
            return True
        if bool(getattr(sm, "is_generating", False)):
            return True
        return False
    except Exception:
        return False


def _emit_live_sse(payload: Dict[str, Any]) -> None:
    try:
        from hecos.modules.web_ui.server import get_state_manager

        sm = get_state_manager()
        if sm is not None:
            sm.add_event("vision_live_updated", payload)
    except Exception:
        pass


class LiveVisionWatcher(_LiveWatcherTickMixin):
    """Background continuous multi-camera scene watcher with novelty & anti-spam gates."""

    def __init__(
        self,
        *,
        get_cfg_fn: Callable[[], Any],
        capture_fn: Optional[Callable[..., Optional[EphemeralFrame]]] = None,
        analyze_fn: Optional[Callable[..., Dict[str, Any]]] = None,
        get_viewer_fn: Optional[Callable[[], Dict[str, Any]]] = None,
        is_busy_fn: Optional[Callable[[], bool]] = None,
        emit_event_fn: Optional[Callable[..., Any]] = None,
        on_motion_frame_fn: Optional[Callable[[str, Any], Any]] = None,
        on_motion_hit_fn: Optional[Callable[[str], Any]] = None,
        episode_manager: Any = None,
    ) -> None:
        self._get_cfg = get_cfg_fn
        self._capture_fn = capture_fn or capture_ephemeral_frame
        self._analyze_fn = analyze_fn or analyze_ephemeral_scene
        self._get_viewer_fn = get_viewer_fn or (lambda: {})
        self._is_busy_fn = is_busy_fn or _default_is_system_busy
        self._emit_fn = emit_event_fn or event_bus.emit
        self._on_motion_frame_fn = on_motion_frame_fn
        self._on_motion_hit_fn = on_motion_hit_fn
        self._episode_manager = episode_manager

        self._lock = threading.RLock()
        self._stop_ev = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._cam_cursor: int = 0

        # Per-category short-term RAM state (wiped when stopped or in Incognito)
        self._prev_gray: Dict[str, Any] = {}
        self._last_relay_seq: Dict[str, int] = {}
        self._last_vlm_ts: Dict[str, float] = {}
        self._rolling_memory: Dict[str, Deque[Dict[str, Any]]] = {}
        self._spoken_memory: Dict[str, Deque[Dict[str, Any]]] = {}
        self._latest_scene: Dict[str, Dict[str, Any]] = {}

        # Anti-spam tracking (monotonic seconds)
        self._last_global_comment_ts: float = 0.0
        self._last_category_ts: Dict[str, float] = {}
        self._last_fingerprint_ts: Dict[str, float] = {}

        # Telemetry snapshot
        self._last_status_error: str = ""
        self._last_comment_at: str = ""
        self._last_comment_summary: str = ""
        self._total_vlm_calls: int = 0
        self._total_events_emitted: int = 0

    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def clear_memory(self) -> None:
        """Wipe all short-term RAM visual frames/observations/spoken lines (used on stop, reset, & Incognito)."""
        with self._lock:
            self._prev_gray.clear()
            self._last_relay_seq.clear()
            self._last_vlm_ts.clear()
            self._rolling_memory.clear()
            self._spoken_memory.clear()
            self._latest_scene.clear()
            self._last_status_error = ""

    def record_spoken_line(self, camera_id: str, text: str, *, category: str = "", ts: Optional[float] = None) -> None:
        """Record an actually emitted spoken/chat commentary line into conversational RAM memory."""
        clean = str(text or "").strip()
        if not clean:
            return
        with self._lock:
            dq = self._spoken_memory.setdefault(str(camera_id or "default"), deque(maxlen=12))
            dq.append({
                "ts": float(time.time() if ts is None else ts),
                "category": str(category or "").strip(),
                "text": clean[:360],
            })

    def rollback_suppressed_comment(self, camera_id: str, text: str) -> bool:
        """
        Remove an optimistically recorded `comment_text` when ProactiveEngine suppresses
        delivery (e.g. rule_cooldown / quiet_hours), so unsent lines never pollute spoken memory.
        """
        needle = str(text or "").strip()[:360]
        if not needle:
            return False
        cid = str(camera_id or "default")
        with self._lock:
            dq = self._spoken_memory.get(cid)
            if not dq:
                return False
            items = list(dq)
            for idx in range(len(items) - 1, -1, -1):
                if str(items[idx].get("text") or "").strip() == needle:
                    del items[idx]
                    self._spoken_memory[cid] = deque(items, maxlen=12)
                    return True
        return False

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_ev.clear()
            self._last_status_error = ""
            self._thread = threading.Thread(
                target=self._run_loop,
                name="VisionLiveWatcher",
                daemon=True,
            )
            self._thread.start()
            logger.info("[VISION:LIVE] Continuous Live Vision watcher started.")

    def stop(self) -> None:
        self._stop_ev.set()
        with self._lock:
            th = self._thread
            self._thread = None
        if th is not None and th.is_alive():
            th.join(timeout=2.5)
        self.clear_memory()
        logger.info("[VISION:LIVE] Continuous Live Vision watcher stopped (RAM memory wiped).")

    @staticmethod
    def resolve_tuning(live_cfg: Any) -> Dict[str, float]:
        """Resolve effective cadence & thresholds from reactivity_profile plus optional explicit overrides."""
        profile = str(getattr(live_cfg, "reactivity_profile", "balanced") or "balanced").lower()
        base = dict(PROFILE_PRESETS.get(profile, PROFILE_PRESETS["balanced"]))
        if float(getattr(live_cfg, "poll_interval_sec", 0.0) or 0.0) > 0.0:
            base["poll_sec"] = max(0.8, float(live_cfg.poll_interval_sec))
        if float(getattr(live_cfg, "motion_threshold", 0.0) or 0.0) > 0.0:
            base["motion_threshold"] = max(0.004, float(live_cfg.motion_threshold))
        if float(getattr(live_cfg, "min_vlm_interval_sec", 0.0) or 0.0) > 0.0:
            base["min_vlm_sec"] = max(1.5, float(live_cfg.min_vlm_interval_sec))
        if float(getattr(live_cfg, "min_comment_interval_sec", 0.0) or 0.0) > 0.0:
            base["min_comment_sec"] = max(5.0, float(live_cfg.min_comment_interval_sec))
        return base

    @staticmethod
    def resolve_watched_cameras(cfg: Any) -> List[Dict[str, str]]:
        """Return ordered list of {id, name} descriptors to monitor in round-robin."""
        hub = cfg.camera_hub
        live = cfg.live_vision
        available_cams = list_all_cameras(hub, probe_hardware=False)
        by_id = {c["id"]: c for c in available_cams}

        wanted = [str(cid).strip() for cid in (getattr(live, "watched_camera_ids", None) or []) if str(cid).strip()]
        if not wanted:
            active_id = str(getattr(hub, "active_camera_id", "") or "usb_0").strip()
            wanted = [active_id]

        resolved: List[Dict[str, str]] = []
        seen = set()
        for cid in wanted:
            if cid in seen:
                continue
            seen.add(cid)
            desc = by_id.get(cid)
            if desc is not None:
                # Skip explicitly disabled custom cameras (built-in browser relay may be waiting for frames)
                if not desc.get("builtin", True) and not desc.get("available", True):
                    continue
                resolved.append({"id": cid, "name": str(desc.get("name") or cid)})
            else:
                resolved.append({"id": cid, "name": cid})
        if not resolved:
            fallback_id = str(getattr(hub, "active_camera_id", "") or "usb_0").strip()
            resolved.append({"id": fallback_id, "name": by_id.get(fallback_id, {}).get("name", fallback_id)})
        return resolved


    def format_prompt_scene_block(self, max_age_sec: float = 65.0) -> str:
        """Return fresh `[LIVE VISUAL SCENE]` context block for Chat LLM when Live Vision is active."""
        cfg = self._get_cfg()
        if not (
            cfg.enabled
            and cfg.optical_privacy.shutter_open
            and cfg.live_vision.enabled
            and cfg.live_vision.inject_scene_in_chat
        ):
            return ""
        if cfg.optical_privacy.pause_in_incognito and is_incognito():
            return ""

        now_w = time.time()
        with self._lock:
            entries = list(self._latest_scene.values())

        fresh = [
            e for e in entries
            if e.get("scene_summary") and (now_w - float(e.get("ts") or 0.0)) <= max_age_sec
        ]
        if not fresh:
            return ""

        fresh.sort(key=lambda e: float(e.get("ts") or 0.0), reverse=True)
        lines = ["\n### LIVE VISUAL SCENE (ACTIVE CAMERAS) ###"]
        for item in fresh[:4]:
            age_s = max(0, int(now_w - float(item.get("ts") or now_w)))
            cam = item.get("camera_name") or item.get("camera_id") or "Camera"
            lines.append(f"  - [{cam}, {age_s}s ago]: {item['scene_summary']}")
        lines.append("  - Directive: You are currently watching live through these cameras. Use this visual awareness naturally if relevant without claiming to see details not listed.")
        return "\n".join(lines) + "\n"

    def get_status(self) -> Dict[str, Any]:
        cfg = self._get_cfg()
        live_cfg = cfg.live_vision
        watched = self.resolve_watched_cameras(cfg)
        allow_cloud = (
            bool(cfg.optical_privacy.cloud_vision_unlocked)
            and bool(cfg.optical_privacy.allow_cloud_vision_on_camera)
            and not is_incognito()
        )
        with self._lock:
            latest_list = [
                {
                    "camera_id": k,
                    "camera_name": v.get("camera_name", k),
                    "scene_summary": v.get("scene_summary", ""),
                    "category": v.get("category", "none"),
                    "ts": v.get("ts", 0.0),
                }
                for k, v in self._latest_scene.items()
            ]
            latest_list.sort(key=lambda x: float(x.get("ts") or 0.0), reverse=True)
            needs_browser = any(c["id"] == "browser" for c in watched)
            return {
                "enabled": bool(live_cfg.enabled),
                "running": self.is_running(),
                "active": bool(
                    cfg.enabled
                    and cfg.optical_privacy.shutter_open
                    and live_cfg.enabled
                    and not (cfg.optical_privacy.pause_in_incognito and is_incognito())
                ),
                "shutter_open": bool(cfg.optical_privacy.shutter_open),
                "incognito_active": bool(is_incognito()),
                "reactivity_profile": str(live_cfg.reactivity_profile or "balanced"),
                "commentary_mode": str(getattr(live_cfg, "commentary_mode", "selective") or "selective"),
                "single_pass_commentary": bool(getattr(live_cfg, "single_pass_commentary", False)),
                "vlm_num_ctx": int(getattr(live_cfg, "vlm_num_ctx", 0) or 0),
                "vlm_temperature": float(getattr(live_cfg, "vlm_temperature", 0.15) if getattr(live_cfg, "vlm_temperature", None) is not None else 0.15),
                "history_window": int(getattr(live_cfg, "history_window", 4) if getattr(live_cfg, "history_window", None) is not None else 4),
                "spoken_memory_window": int(getattr(live_cfg, "spoken_memory_window", 5) if getattr(live_cfg, "spoken_memory_window", None) is not None else 5),
                "spoken_memory_prompt_enabled": bool(getattr(live_cfg, "spoken_memory_prompt_enabled", True)),
                "vlm_repeat_penalty": float(getattr(live_cfg, "vlm_repeat_penalty", 1.0) if getattr(live_cfg, "vlm_repeat_penalty", None) is not None else 1.0),
                "recent_spoken_count": sum(len(dq) for dq in self._spoken_memory.values()),
                "enforce_category_cooldowns": bool(getattr(live_cfg, "enforce_category_cooldowns", True)),
                "custom_categories": list(getattr(live_cfg, "custom_categories", None) or []),
                "category_tags": collect_effective_tags(live_cfg),
                "category_rules": resolve_effective_category_rules(live_cfg),
                "use_persona_in_single_pass": bool(getattr(live_cfg, "use_persona_in_single_pass", True)),
                "mirror_vlm_frames": bool(getattr(live_cfg, "mirror_vlm_frames", False)),
                "ignore_stale_relay_frames": bool(getattr(live_cfg, "ignore_stale_relay_frames", True)),
                "observation_focus": list(getattr(live_cfg, "observation_focus", None) or []),
                "vlm_max_resolution_px": int(getattr(live_cfg, "vlm_max_resolution_px", 640) or 0),
                "watched_cameras": watched,
                "watched_camera_ids": list(live_cfg.watched_camera_ids or []),
                "inject_scene_in_chat": bool(live_cfg.inject_scene_in_chat),
                "pause_when_llm_busy": bool(live_cfg.pause_when_llm_busy),
                "cloud_vision_active": allow_cloud,
                "vlm_mode": "cloud_unlocked" if allow_cloud else "local_ollama",
                "needs_browser_relay": needs_browser,
                "prefer_browser_relay": bool(cfg.camera_hub.prefer_browser_relay),
                "latest_scenes": latest_list,
                "last_observation": latest_list[0]["scene_summary"] if latest_list else "",
                "last_comment_at": self._last_comment_at,
                "last_comment_summary": self._last_comment_summary,
                "last_error": self._last_status_error,
                "total_vlm_calls": self._total_vlm_calls,
                "total_events_emitted": self._total_events_emitted,
                "episode_status": self._episode_manager.get_status() if self._episode_manager is not None else {"watching": False, "state": "idle"},
            }

    def _run_loop(self) -> None:
        while not self._stop_ev.is_set():
            cfg = self._get_cfg()
            live_cfg = cfg.live_vision
            tuning = self.resolve_tuning(live_cfg)
            cams = self.resolve_watched_cameras(cfg)
            step_wait = (
                0.35
                if (self._episode_manager is not None and self._episode_manager.is_watching())
                else max(0.8, float(tuning["poll_sec"]) / max(1, len(cams)))
            )
            try:
                can_run = (
                    cfg.enabled
                    and cfg.optical_privacy.shutter_open
                    and (live_cfg.enabled or (self._episode_manager is not None and self._episode_manager.is_watching()))
                    and not (cfg.optical_privacy.pause_in_incognito and is_incognito())
                )
                if can_run:
                    self.process_single_camera_tick()
                elif cfg.optical_privacy.pause_in_incognito and is_incognito():
                    self.clear_memory()
            except Exception as exc:
                logger.debug(f"[VISION:LIVE] Background watcher tick error: {exc}")
            self._stop_ev.wait(step_wait)

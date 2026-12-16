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

EVT_VISION_LIVE_COMMENTARY = "vision.live.commentary"
EVT_VISION_LIVE_INTERACTION = "vision.live.interaction"
EVT_VISION_LIVE_ALERT = "vision.live.alert"

VALID_CATEGORIES = {
    "eating",
    "drinking",
    "pet",
    "object_shown",
    "gesture",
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


class LiveVisionWatcher:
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
    ) -> None:
        self._get_cfg = get_cfg_fn
        self._capture_fn = capture_fn or capture_ephemeral_frame
        self._analyze_fn = analyze_fn or analyze_ephemeral_scene
        self._get_viewer_fn = get_viewer_fn or (lambda: {})
        self._is_busy_fn = is_busy_fn or _default_is_system_busy
        self._emit_fn = emit_event_fn or event_bus.emit
        self._on_motion_frame_fn = on_motion_frame_fn
        self._on_motion_hit_fn = on_motion_hit_fn

        self._lock = threading.RLock()
        self._stop_ev = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._cam_cursor: int = 0

        # Per-camera short-term RAM state (wiped when stopped or in Incognito)
        self._prev_gray: Dict[str, Any] = {}
        self._last_vlm_ts: Dict[str, float] = {}
        self._rolling_memory: Dict[str, Deque[Dict[str, Any]]] = {}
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
        """Wipe all short-term RAM visual frames/observations (used on stop & Incognito)."""
        with self._lock:
            self._prev_gray.clear()
            self._last_vlm_ts.clear()
            self._rolling_memory.clear()
            self._latest_scene.clear()
            self._last_status_error = ""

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

    def _build_vlm_prompt(self, camera_id: str, camera_name: str, now_ts: float) -> str:
        with self._lock:
            history = list(self._rolling_memory.get(camera_id) or [])

        viewer = self._get_viewer_fn() or {}
        viewer_name = ""
        if viewer.get("present") and isinstance(viewer.get("primary_person"), dict):
            viewer_name = str(viewer["primary_person"].get("display_name") or "").strip()

        hist_lines: List[str] = []
        for item in history[-4:]:
            age = max(1, int(now_ts - float(item.get("ts") or now_ts)))
            hist_lines.append(
                f"- ({age}s ago) [{item.get('category', 'scene')}] {item.get('scene_summary', '')}"
            )
        hist_block = "\n".join(hist_lines) if hist_lines else "- (First observation since Live Vision started)"
        viewer_line = f"Recognized person at desk: {viewer_name}\n" if viewer_name else ""

        guard_line = ""
        try:
            from hecos.modules.web_ui.vision.config import get_vision_anti_hallucination_directive
            vcfg_obj = self._get_cfg() if callable(self._get_cfg) else None
            vcfg_dict = vcfg_obj.model_dump(mode="json") if hasattr(vcfg_obj, "model_dump") else (vcfg_obj if isinstance(vcfg_obj, dict) else None)
            guard = get_vision_anti_hallucination_directive(vcfg_dict)
            if guard:
                guard_line = f"\n{guard}\n"
        except Exception:
            guard_line = ""

        return (
            "You are Hecos's real-time optical perception module watching a live camera feed.\n"
            f"Camera: '{camera_name}' (id={camera_id}) | Time of day: {_time_of_day_label()}\n"
            f"{viewer_line}"
            f"Recent visual observations on this camera:\n{hist_block}\n\n"
            "Inspect the CURRENT frame carefully and compare it with recent observations.\n"
            "Pay special attention to: objects picked up or held toward the camera (e.g. mug, TV remote, phone, book, box), "
            "hand gestures (waving, thumbs up, peace sign, pointing, funny/rude gestures), pets entering or moving, "
            "someone entering/leaving the room, eating/drinking, or potential safety issues.\n"
            "Be truthful and strictly grounded in what is actually visible — NEVER invent unseen details.\n"
            "Set `should_comment` to true whenever there is something genuinely fresh, interesting, social, or actionable a real friend/companion in the room would naturally comment on now (e.g. holding up or using a new item like a mug/remote -> object_shown, waving/gesturing -> gesture, starting a meal/snack -> eating, pet appearing/doing something cute -> pet, new person arriving -> person_entered, clear new activity, or safety alert).\n"
            "Set `should_comment` to false if the scene is essentially a continuation of what was just observed.\n"
            f"{guard_line}\n"
            "Return ONLY one compact JSON object with these exact keys:\n"
            "{\n"
            '  "scene_summary": "concise factual description in <= 25 words",\n'
            '  "notable_change": "what changed compared to recent observations, or none",\n'
            '  "category": "eating|drinking|pet|object_shown|gesture|activity_change|person_entered|environment|alert|none",\n'
            '  "subject": "main subject e.g. user, cat, coffee mug, package, none",\n'
            '  "action": "short present action e.g. eating pasta, holding a book, sleeping on desk, waving",\n'
            '  "should_comment": true,\n'
            '  "urgency": "info|important|critical",\n'
            '  "suggested_reaction": "bon_appetit|react_pet|inspect_object|greet_wave|casual_comment|safety_alert|none"\n'
            "}"
        )

    def _evaluate_comment_gate(
        self,
        *,
        camera_id: str,
        parsed: Dict[str, Any],
        live_cfg: Any,
        tuning: Dict[str, float],
        now_mono: float,
    ) -> Tuple[bool, str, str, str]:
        """Return (should_emit, norm_category, norm_urgency, suppress_reason)."""
        cat = str(parsed.get("category") or "none").strip().lower()
        if cat not in VALID_CATEGORIES:
            cat = "environment"
        urgency = str(parsed.get("urgency") or "info").strip().lower()
        if urgency not in ("info", "important", "critical"):
            urgency = "info"
        if cat == "alert" and urgency == "info":
            urgency = "important"

        wants_comment = bool(parsed.get("should_comment", False))
        if not wants_comment or cat == "none":
            return False, cat, urgency, "not_notable"

        if urgency != "critical":
            min_global = float(tuning.get("min_comment_sec", 35.0))
            if self._last_global_comment_ts > 0 and (now_mono - self._last_global_comment_ts) < min_global:
                return False, cat, urgency, "global_cooldown"

            cooldowns = getattr(live_cfg, "category_cooldowns", None) or {}
            base_cd = float(cooldowns.get(cat, 180))
            profile = str(getattr(live_cfg, "reactivity_profile", "balanced") or "balanced").lower()
            if profile == "live":
                scale = float(getattr(live_cfg, "live_category_cooldown_scale", 0.25) or 0.25)
                scale = max(0.05, min(1.0, scale))
                cat_cd = max(4.0, base_cd * scale)
            else:
                cat_cd = base_cd
            last_cat_ts = self._last_category_ts.get(f"{camera_id}:{cat}", 0.0)
            if last_cat_ts > 0 and (now_mono - last_cat_ts) < cat_cd:
                return False, cat, urgency, f"category_cooldown:{cat}"

            subj = str(parsed.get("subject") or "").strip().lower()
            act = str(parsed.get("action") or "").strip().lower()
            fp = f"{camera_id}|{cat}|{subj}|{act}"
            last_fp = self._last_fingerprint_ts.get(fp, 0.0)
            if last_fp > 0 and (now_mono - last_fp) < min(max(cat_cd, 60.0), 300.0):
                return False, cat, urgency, "duplicate_subject_action"

        return True, cat, urgency, "ok"

    def process_single_camera_tick(
        self,
        camera_id: Optional[str] = None,
        camera_name: Optional[str] = None,
        *,
        force_vlm: bool = False,
        now_mono: Optional[float] = None,
        now_wall: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Execute one deterministic tick on one camera (CPU motion gate -> optional VLM delta -> Bus event)."""
        cfg = self._get_cfg()
        live_cfg = cfg.live_vision
        now_m = time.monotonic() if now_mono is None else float(now_mono)
        now_w = time.time() if now_wall is None else float(now_wall)

        if not cfg.enabled or not live_cfg.enabled:
            return {"ok": False, "skipped": True, "reason": "disabled"}
        if not cfg.optical_privacy.shutter_open:
            return {"ok": False, "skipped": True, "reason": "shutter_closed"}
        if cfg.optical_privacy.pause_in_incognito and is_incognito():
            self.clear_memory()
            get_vision_monitor().clear()
            return {"ok": False, "skipped": True, "reason": "incognito_paused"}
        if live_cfg.pause_when_llm_busy and self._is_busy_fn():
            get_vision_monitor().record_pause_reason("system_busy")
            return {"ok": False, "skipped": True, "reason": "system_busy"}

        cams = self.resolve_watched_cameras(cfg)
        if not camera_id:
            with self._lock:
                idx = self._cam_cursor % len(cams)
                self._cam_cursor += 1
            chosen = cams[idx]
            cam_id = chosen["id"]
            cam_label = camera_name or chosen["name"]
        else:
            cam_id = str(camera_id)
            cam_label = camera_name or next((c["name"] for c in cams if c["id"] == cam_id), cam_id)

        tuning = self.resolve_tuning(live_cfg)
        frame = self._capture_fn(
            cfg.camera_hub,
            camera_id=cam_id,
            jpeg_quality=cfg.jpeg_quality,
            allow_backoff=True,
        )
        if frame is None:
            with self._lock:
                self._last_status_error = f"Camera '{cam_label}' frame unavailable"
            return {"ok": False, "skipped": True, "reason": "frame_unavailable", "camera_id": cam_id}

        try:
            with self._lock:
                prev_gray = self._prev_gray.get(cam_id)
                last_vlm = self._last_vlm_ts.get(cam_id, 0.0)

            ignored_zones = list(getattr(getattr(cfg, "camera_hub", None), "ignored_zones", []) or [])
            motion_score, next_gray = compute_frame_motion_score(
                prev_gray,
                frame.bgr,
                ignored_zones=ignored_zones,
                camera_id=cam_id,
            )
            show_motion_regions = bool(getattr(getattr(cfg, "optical_hud", None), "show_motion_regions", False))
            motion_regions = (
                compute_motion_regions(prev_gray, next_gray, ignored_zones=ignored_zones, camera_id=cam_id)
                if show_motion_regions
                else []
            )
            is_first = prev_gray is None
            with self._lock:
                self._prev_gray[cam_id] = next_gray
                self._last_status_error = ""

            min_vlm_sec = float(tuning["min_vlm_sec"])
            heartbeat_sec = float(getattr(live_cfg, "heartbeat_vlm_sec", 45.0) or 0.0)
            elapsed_vlm = (now_m - last_vlm) if last_vlm > 0 else 999999.0

            motion_hit = is_first or (motion_score >= float(tuning["motion_threshold"]))
            heartbeat_hit = heartbeat_sec > 0 and (elapsed_vlm >= heartbeat_sec)

            if callable(self._on_motion_frame_fn):
                try:
                    self._on_motion_frame_fn(cam_id, frame.bgr)
                except Exception:
                    pass
            if motion_hit and not is_first and callable(self._on_motion_hit_fn):
                try:
                    self._on_motion_hit_fn(cam_id)
                except Exception:
                    pass

            if not force_vlm:
                if not motion_hit and not heartbeat_hit:
                    next_hb = max(0.0, heartbeat_sec - elapsed_vlm) if (heartbeat_sec > 0 and last_vlm > 0) else (heartbeat_sec if heartbeat_sec > 0 else None)
                    get_vision_monitor().record_motion_tick(
                        camera_id=cam_id,
                        camera_name=cam_label,
                        motion_score=motion_score,
                        threshold=float(tuning["motion_threshold"]),
                        hit=False,
                        reason="below_motion_threshold",
                        next_heartbeat_sec=next_hb,
                        motion_regions=motion_regions,
                    )
                    return {
                        "ok": True,
                        "camera_id": cam_id,
                        "motion_score": motion_score,
                        "vlm_called": False,
                        "reason": "below_motion_threshold",
                    }
                if last_vlm > 0 and elapsed_vlm < min_vlm_sec:
                    get_vision_monitor().record_motion_tick(
                        camera_id=cam_id,
                        camera_name=cam_label,
                        motion_score=motion_score,
                        threshold=float(tuning["motion_threshold"]),
                        hit=bool(motion_hit),
                        reason="min_vlm_interval",
                        next_heartbeat_sec=max(0.0, min_vlm_sec - elapsed_vlm),
                        motion_regions=motion_regions,
                    )
                    return {
                        "ok": True,
                        "camera_id": cam_id,
                        "motion_score": motion_score,
                        "vlm_called": False,
                        "reason": "min_vlm_interval",
                    }

            get_vision_monitor().record_motion_tick(
                camera_id=cam_id,
                camera_name=cam_label,
                motion_score=motion_score,
                threshold=float(tuning["motion_threshold"]),
                hit=True,
                reason="vlm_trigger",
                motion_regions=motion_regions,
            )
            trigger_kind = "manual" if force_vlm else ("motion" if motion_hit else "heartbeat")
            get_vision_monitor().record_vlm_start(
                camera_id=cam_id,
                camera_name=cam_label,
                motion_score=motion_score,
                trigger=trigger_kind,
            )

            prompt = self._build_vlm_prompt(cam_id, cam_label, now_w)
            with self._lock:
                self._last_vlm_ts[cam_id] = now_m
                self._total_vlm_calls += 1

            if self._analyze_fn is analyze_ephemeral_scene:
                vlm_res = self._analyze_fn(
                    frame,
                    cfg,
                    custom_prompt=prompt,
                    max_resolution_px=int(getattr(live_cfg, "vlm_max_resolution_px", 640) or 0),
                    jpeg_quality=int(getattr(live_cfg, "vlm_jpeg_quality", 82) or 82),
                    num_predict=int(getattr(live_cfg, "vlm_num_predict", 240) or 240),
                    timeout_sec=int(getattr(live_cfg, "vlm_timeout_sec", 25) or 25),
                ) or {}
            else:
                vlm_res = self._analyze_fn(frame, cfg, custom_prompt=prompt) or {}
        finally:
            frame.wipe()

        if not vlm_res.get("ok"):
            err = str(vlm_res.get("error") or "vlm_failed")
            logger.warning(f"[VISION:LIVE] cam={cam_id} VLM check failed: {err}")
            with self._lock:
                self._last_status_error = f"VLM: {err}"
            get_vision_monitor().record_vlm_result(
                ok=False,
                camera_id=cam_id,
                camera_name=cam_label,
                error=err,
            )
            return {"ok": False, "camera_id": cam_id, "vlm_called": True, "error": err}

        parsed = parse_live_scene_json(str(vlm_res.get("description") or ""))
        summary = str(parsed.get("scene_summary") or "").strip()
        notable_change = str(parsed.get("notable_change") or "").strip()
        subject = str(parsed.get("subject") or "").strip()
        action = str(parsed.get("action") or "").strip()
        reaction = str(parsed.get("suggested_reaction") or "none").strip().lower()

        with self._lock:
            should_emit, cat, urgency, gate_reason = self._evaluate_comment_gate(
                camera_id=cam_id,
                parsed=parsed,
                live_cfg=live_cfg,
                tuning=tuning,
                now_mono=now_m,
            )
            obs_entry = {
                "ts": now_w,
                "camera_id": cam_id,
                "camera_name": cam_label,
                "scene_summary": summary,
                "notable_change": notable_change,
                "category": cat,
                "subject": subject,
                "action": action,
                "urgency": urgency,
                "motion_score": motion_score,
                "mode_used": str(vlm_res.get("mode_used") or "local_ollama"),
            }
            if summary:
                dq = self._rolling_memory.setdefault(cam_id, deque(maxlen=5))
                dq.append(obs_entry)
                self._latest_scene[cam_id] = obs_entry

            if should_emit:
                self._last_global_comment_ts = now_m
                self._last_category_ts[f"{cam_id}:{cat}"] = now_m
                fp = f"{cam_id}|{cat}|{subject.lower()}|{action.lower()}"
                self._last_fingerprint_ts[fp] = now_m
                self._total_events_emitted += 1
                self._last_comment_at = datetime.now().astimezone().isoformat(timespec="seconds")
                self._last_comment_summary = summary

        logger.info(
            f"[VISION:LIVE] cam={cam_id} motion={motion_score:.4f} cat={cat} "
            f"comment={bool(parsed.get('should_comment', False))} gate={gate_reason} "
            f"subj={subject!r} act={action!r} summary={summary!r}"
        )

        event_type = ""
        if should_emit and bool(getattr(live_cfg, "emit_bus_events", True)):
            if urgency == "critical" or cat == "alert":
                event_type = EVT_VISION_LIVE_ALERT
            elif cat in ("object_shown", "gesture"):
                event_type = EVT_VISION_LIVE_INTERACTION
            else:
                event_type = EVT_VISION_LIVE_COMMENTARY

            viewer = self._get_viewer_fn() or {}
            viewer_name = ""
            if viewer.get("present") and isinstance(viewer.get("primary_person"), dict):
                viewer_name = str(viewer["primary_person"].get("display_name") or "").strip()

            profile = str(getattr(live_cfg, "reactivity_profile", "balanced") or "balanced").lower()
            bypass_cfg = getattr(live_cfg, "bypass_global_voice_cooldown", None)
            rapid_voice = bool(bypass_cfg) if bypass_cfg is not None else (profile == "live")

            payload = {
                "camera_id": cam_id,
                "camera_name": cam_label,
                "category": cat,
                "subject": subject,
                "action": action,
                "scene_summary": summary,
                "notable_change": notable_change,
                "suggested_reaction": reaction,
                "viewer_name": viewer_name,
                "urgency": urgency,
                "rapid_voice": rapid_voice,
                "observed_at": datetime.now().astimezone().strftime("%H:%M:%S"),
            }
            cloud_used = bool(vlm_res.get("cloud_allowed"))
            try:
                self._emit_fn(
                    event_type,
                    payload,
                    source="VISION_LIVE",
                    severity=urgency,
                    offline_safe=not cloud_used,
                )
            except Exception as exc:
                logger.debug(f"[VISION:LIVE] Event emit failed: {exc}")

        get_vision_monitor().record_vlm_result(
            ok=True,
            camera_id=cam_id,
            camera_name=cam_label,
            category=cat,
            subject=subject,
            action=action,
            summary=summary,
            notable_change=notable_change,
            gate_reason=gate_reason,
            emitted=bool(event_type),
            event_type=event_type,
            mode_used=str(vlm_res.get("mode_used") or "local_ollama"),
        )
        _emit_live_sse(self.get_status())
        return {
            "ok": True,
            "camera_id": cam_id,
            "motion_score": motion_score,
            "vlm_called": True,
            "category": cat,
            "urgency": urgency,
            "emitted": bool(event_type),
            "event_type": event_type,
            "gate_reason": gate_reason,
            "scene_summary": summary,
        }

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
            }

    def _run_loop(self) -> None:
        while not self._stop_ev.is_set():
            cfg = self._get_cfg()
            live_cfg = cfg.live_vision
            tuning = self.resolve_tuning(live_cfg)
            cams = self.resolve_watched_cameras(cfg)
            step_wait = max(0.8, float(tuning["poll_sec"]) / max(1, len(cams)))
            try:
                can_run = (
                    cfg.enabled
                    and cfg.optical_privacy.shutter_open
                    and live_cfg.enabled
                    and not (cfg.optical_privacy.pause_in_incognito and is_incognito())
                )
                if can_run:
                    self.process_single_camera_tick()
                elif cfg.optical_privacy.pause_in_incognito and is_incognito():
                    self.clear_memory()
            except Exception as exc:
                logger.debug(f"[VISION:LIVE] Background watcher tick error: {exc}")
            self._stop_ev.wait(step_wait)

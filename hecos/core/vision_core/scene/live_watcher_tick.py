"""
hecos/core/vision_core/scene/live_watcher_tick.py
Per-camera motion gate, VLM prompt builder, and commentary gating mixin for LiveVisionWatcher.
"""
from __future__ import annotations

import sys
import time
from collections import deque
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from hecos.core.vision_core.monitor import get_vision_monitor
from hecos.core.vision_core.scene.motion_detector import (
    compute_frame_motion_score,
    compute_motion_regions,
)
from hecos.core.vision_core.scene.scene_analyzer import analyze_ephemeral_scene


def _lw_mod():
    return sys.modules[__package__ + ".live_watcher"]


class _LiveWatcherTickMixin:
    """Mixin implementing LiveVisionWatcher frame tick analysis and prompt building."""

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
            f"Camera: '{camera_name}' (id={camera_id}) | Time of day: {_lw_mod()._time_of_day_label()}\n"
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
        if cat not in _lw_mod().VALID_CATEGORIES:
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
        now_w = _lw_mod().time.time() if now_wall is None else float(now_wall)

        if not cfg.enabled or not live_cfg.enabled:
            return {"ok": False, "skipped": True, "reason": "disabled"}
        if not cfg.optical_privacy.shutter_open:
            return {"ok": False, "skipped": True, "reason": "shutter_closed"}
        if cfg.optical_privacy.pause_in_incognito and _lw_mod().is_incognito():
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

        lw = _lw_mod()
        parsed = lw.parse_live_scene_json(str(vlm_res.get("description") or ""))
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
                event_type = lw.EVT_VISION_LIVE_ALERT
            elif cat in ("object_shown", "gesture"):
                event_type = lw.EVT_VISION_LIVE_INTERACTION
            else:
                event_type = lw.EVT_VISION_LIVE_COMMENTARY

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
        lw._emit_live_sse(self.get_status())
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

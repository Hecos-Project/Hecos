"""
hecos/core/vision_core/scene/live_watcher_tick.py
Per-camera motion gate, VLM prompt builder, and commentary gating mixin for LiveVisionWatcher.
"""
from __future__ import annotations

import difflib
import re
import sys
import time
from collections import deque
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from hecos.core.vision_core.config.store import is_incognito
from hecos.core.vision_core.monitor import get_vision_monitor
from hecos.core.vision_core.scene.motion_detector import (
    compute_frame_motion_score,
    compute_motion_regions,
)
from hecos.core.vision_core.scene.live_category_rules import (
    format_category_rules_prompt_block,
    get_allowed_category_slugs,
    get_effective_category_map,
)
from hecos.core.vision_core.scene.live_prompt_builder import (
    build_live_vlm_prompt,
)
from hecos.core.vision_core.scene.live_spoken_memory import format_spoken_memory_block
from hecos.core.vision_core.scene.live_runtime_guard import is_live_commentary_active
from hecos.core.vision_core.scene.scene_analyzer import analyze_ephemeral_scene


def _lw_mod():
    return sys.modules[__package__ + ".live_watcher"]


def _normalize_comment_tokens(text: str) -> List[str]:
    return re.findall(r"[a-z0-9à-öø-ÿ]{2,}", str(text or "").lower())


def _comments_too_similar(candidate: str, previous: str) -> bool:
    """Return True when two spoken commentary lines are near-duplicates lexically."""
    c_clean = re.sub(r"\s+", " ", str(candidate or "").strip().lower())
    p_clean = re.sub(r"\s+", " ", str(previous or "").strip().lower())
    if not c_clean or not p_clean:
        return False
    if c_clean == p_clean:
        return True
    if difflib.SequenceMatcher(None, c_clean, p_clean).ratio() >= 0.76:
        return True
    c_toks = set(_normalize_comment_tokens(c_clean))
    p_toks = set(_normalize_comment_tokens(p_clean))
    if len(c_toks) >= 4 and len(p_toks) >= 4:
        jaccard = len(c_toks & p_toks) / float(len(c_toks | p_toks))
        if jaccard >= 0.72:
            return True
    return False


class _LiveWatcherTickMixin:
    """Mixin implementing LiveVisionWatcher frame tick analysis and prompt building."""

    def _build_vlm_prompt(self, camera_id: str, camera_name: str, now_ts: float) -> str:
        with self._lock:
            history = list(self._rolling_memory.get(camera_id) or [])
            recent_spoken = list(self._spoken_memory.get(camera_id) or [])

        viewer = self._get_viewer_fn() or {}
        viewer_name = ""
        if viewer.get("present") and isinstance(viewer.get("primary_person"), dict):
            viewer_name = str(viewer["primary_person"].get("display_name") or "").strip()

        vcfg_obj = self._get_cfg() if callable(self._get_cfg) else None
        live_cfg = getattr(vcfg_obj, "live_vision", None)
        spoken_win = int(getattr(live_cfg, "spoken_memory_window", 5) if getattr(live_cfg, "spoken_memory_window", None) is not None else 5)
        spoken_block = format_spoken_memory_block(
            recent_spoken,
            now_ts=now_ts,
            window=spoken_win,
            prompt_enabled=bool(getattr(live_cfg, "spoken_memory_prompt_enabled", True)),
            custom_prompt=str(getattr(live_cfg, "spoken_memory_prompt", "") or ""),
        )
        ep_mgr = getattr(self, "_episode_manager", None)
        ep_block = ep_mgr.format_prompt_context_block() if (ep_mgr is not None and ep_mgr.is_watching()) else ""
        audio_block = ""
        try:
            from hecos.core.audio.perception import get_audio_perception
            audio_block = get_audio_perception().format_context_for_vision()
        except Exception:
            pass
        return build_live_vlm_prompt(
            camera_id=camera_id,
            camera_name=camera_name,
            time_of_day=_lw_mod()._time_of_day_label(),
            history=history,
            now_ts=now_ts,
            viewer_name=viewer_name,
            cfg_obj=vcfg_obj,
            commentary_mode=str(getattr(live_cfg, "commentary_mode", "selective") or "selective"),
            observation_focus=(
                [] if (live_cfg is not None and getattr(live_cfg, "category_rules", None))
                else list(getattr(live_cfg, "observation_focus", None) or [])
            ),
            custom_focus_prompt=str(getattr(live_cfg, "custom_focus_prompt", "") or ""),
            single_pass_commentary=bool(getattr(live_cfg, "single_pass_commentary", False)),
            history_window=int(getattr(live_cfg, "history_window", 4) if getattr(live_cfg, "history_window", None) is not None else 4),
            custom_categories=list(getattr(live_cfg, "custom_categories", None) or []),
            use_persona_in_single_pass=bool(getattr(live_cfg, "use_persona_in_single_pass", True)),
            allowed_categories=get_allowed_category_slugs(live_cfg) if live_cfg is not None else None,
            category_rules_block=format_category_rules_prompt_block(live_cfg) if live_cfg is not None else "",
            spoken_memory_block=spoken_block,
            commentary_rule_prompt=str(getattr(live_cfg, "commentary_rule_prompt", "") or ""),
            episode_context_block=ep_block,
            audio_context_block=audio_block,
        )

    def _evaluate_comment_gate(
        self,
        *,
        camera_id: str,
        parsed: Dict[str, Any],
        live_cfg: Any,
        tuning: Dict[str, float],
        now_mono: float,
        now_wall: Optional[float] = None,
    ) -> Tuple[bool, str, str, str]:
        """Return (should_emit, norm_category, norm_urgency, suppress_reason)."""
        cat_map = get_effective_category_map(live_cfg)
        cat = str(parsed.get("category") or "none").strip().lower()
        if cat != "none" and cat not in cat_map:
            cat = "environment"
        urgency = str(parsed.get("urgency") or "info").strip().lower()
        if urgency not in ("info", "important", "critical"):
            urgency = "info"
        if cat == "alert" and urgency == "info":
            urgency = "important"

        wants_comment = bool(parsed.get("should_comment", False))
        comment_mode = str(getattr(live_cfg, "commentary_mode", "selective") or "selective").strip().lower()
        if comment_mode == "silent_context" and urgency != "critical" and cat != "alert":
            return False, cat, urgency, "silent_context_mode"
        if not wants_comment:
            return False, cat, urgency, "not_notable"
        # Fix: if the VLM explicitly asked to comment (`should_comment=true`) but forgot a category, promote instead of dropping.
        if cat == "none":
            cat = "environment"

        cat_rule = cat_map.get(cat) or {}
        if urgency != "critical" and cat_rule and not bool(cat_rule.get("enabled", True)):
            return False, cat, urgency, f"category_disabled:{cat}"

        ep_watching = bool(getattr(self, "_episode_manager", None) and self._episode_manager.is_watching())
        bypass_global = bool(cat_rule.get("bypass_global_cooldown", False))
        if urgency != "critical":
            min_global = float(tuning.get("min_comment_sec", 35.0))
            if not bypass_global and self._last_global_comment_ts > 0 and (now_mono - self._last_global_comment_ts) < min_global:
                return False, cat, urgency, "global_cooldown"

            if bool(getattr(live_cfg, "enforce_category_cooldowns", True)):
                cooldowns = getattr(live_cfg, "category_cooldowns", None) or {}
                base_cd = float(cat_rule.get("cooldown_sec", cooldowns.get(cat, 180)))
                profile = str(getattr(live_cfg, "reactivity_profile", "balanced") or "balanced").lower()
                if ep_watching:
                    cat_cd = min(base_cd, 6.0) if base_cd > 0 else 0.0
                elif profile == "live":
                    scale = float(getattr(live_cfg, "live_category_cooldown_scale", 0.25) or 0.25)
                    scale = max(0.05, min(1.0, scale))
                    cat_cd = max(4.0, base_cd * scale) if base_cd > 0 else 0.0
                else:
                    cat_cd = base_cd
                last_cat_ts = self._last_category_ts.get(f"{camera_id}:{cat}", 0.0)
                if cat_cd > 0 and last_cat_ts > 0 and (now_mono - last_cat_ts) < cat_cd:
                    return False, cat, urgency, f"category_cooldown:{cat}"
            else:
                cat_cd = 0.0

            dup_floor = int(getattr(live_cfg, "duplicate_window_sec", 60) if getattr(live_cfg, "duplicate_window_sec", None) is not None else 60)
            if ep_watching and dup_floor > 0:
                dup_floor = min(dup_floor, 15)
            if dup_floor > 0:
                subj = str(parsed.get("subject") or "").strip().lower()
                act = str(parsed.get("action") or "").strip().lower()
                fp = f"{camera_id}|{cat}|{subj}|{act}"
                last_fp = self._last_fingerprint_ts.get(fp, 0.0)
                if last_fp > 0 and (now_mono - last_fp) < min(max(cat_cd, float(dup_floor)), 300.0):
                    return False, cat, urgency, "duplicate_subject_action"

                # Lexical near-duplicate guard for single-pass comment_text (prevents 1-word repeats)
                cand_text = str(parsed.get("comment_text") or "").strip()
                if cand_text:
                    recent_sp = list(self._spoken_memory.get(camera_id) or [])[-5:]
                    now_w_cmp = float(now_wall) if now_wall is not None else _lw_mod().time.time()
                    lex_win = max(float(dup_floor), 90.0)
                    for prev_item in recent_sp:
                        prev_ts = float(prev_item.get("ts") or 0.0)
                        if prev_ts > 0 and (now_w_cmp - prev_ts) > lex_win:
                            continue
                        if _comments_too_similar(cand_text, str(prev_item.get("text") or "")):
                            return False, cat, urgency, "similar_recent_comment"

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

        ep_mgr = getattr(self, "_episode_manager", None)
        is_watching = bool(ep_mgr is not None and ep_mgr.is_watching())
        if not cfg.enabled or (not live_cfg.enabled and not is_watching):
            return {"ok": False, "skipped": True, "reason": "disabled"}
        if not cfg.optical_privacy.shutter_open:
            return {"ok": False, "skipped": True, "reason": "shutter_closed"}
        if cfg.optical_privacy.pause_in_incognito and _lw_mod().is_incognito():
            self.clear_memory()
            get_vision_monitor().clear()
            return {"ok": False, "skipped": True, "reason": "incognito_paused"}
        if live_cfg.pause_when_llm_busy and not is_watching and self._is_busy_fn():
            get_vision_monitor().record_pause_reason("system_busy")
            return {"ok": False, "skipped": True, "reason": "system_busy"}
        if is_watching:
            # In Watch Mode, NEVER skip frame inspection while only TTS audio is playing (GPU is free!);
            # only yield if an active Chat LLM inference is currently using the GPU.
            try:
                from hecos.modules.web_ui.server import get_state_manager
                sm = get_state_manager()
                if sm is not None and bool(getattr(sm, "is_generating", False)):
                    get_vision_monitor().record_pause_reason("llm_generating")
                    return {"ok": False, "skipped": True, "reason": "llm_generating"}
            except Exception:
                pass
        if bool(getattr(live_cfg, "pause_when_commentary_active", True)) and not is_watching and is_live_commentary_active():
            get_vision_monitor().record_pause_reason("commentary_busy")
            return {"ok": False, "skipped": True, "reason": "commentary_busy"}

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

        tuning = dict(self.resolve_tuning(live_cfg))
        if is_watching:
            ep_cfg = getattr(cfg, "episodes", None)
            watch_min = float(getattr(ep_cfg, "watch_min_vlm_sec", 0.8) or 0.8)
            tuning["min_vlm_sec"] = min(float(tuning["min_vlm_sec"]), watch_min)
            tuning["min_comment_sec"] = min(float(tuning["min_comment_sec"]), 3.5)
            tuning["motion_threshold"] = 0.0  # Frame-by-frame continuous scan (never drop subtle changes!)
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
            # Skip frozen/stale BrowserFrameRelay frames so Live Vision never re-inspects an unchanged cached photo
            if (
                not force_vlm
                and bool(getattr(live_cfg, "ignore_stale_relay_frames", True))
                and getattr(frame, "source_kind", "") == "browser_relay"
                and getattr(frame, "seq", None) is not None
            ):
                cur_seq = int(frame.seq)
                with self._lock:
                    prev_seq = self._last_relay_seq.get(cam_id)
                    if prev_seq is not None and cur_seq == prev_seq:
                        return {
                            "ok": True,
                            "skipped": True,
                            "camera_id": cam_id,
                            "vlm_called": False,
                            "reason": "stale_relay_frame",
                        }
                    self._last_relay_seq[cam_id] = cur_seq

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

            motion_hit = is_first or is_watching or (motion_score >= float(tuning["motion_threshold"]))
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

            # Apply user's ignored_zones mask onto frame BEFORE full-res VLM inspection
            if ignored_zones and getattr(frame, "bgr", None) is not None:
                try:
                    from hecos.core.vision_core.contour_mask import apply_ignored_zones_mask
                    import cv2
                    masked_bgr, _ = apply_ignored_zones_mask(
                        frame.bgr,
                        ignored_zones,
                        camera_id=cam_id,
                        kind="object",
                    )
                    if masked_bgr is not frame.bgr:
                        ok_e, buf_e = cv2.imencode(".jpg", masked_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), int(getattr(live_cfg, "vlm_jpeg_quality", 90) or 90)])
                        if ok_e:
                            frame.bgr = masked_bgr
                            frame.jpeg_bytes = buf_e.tobytes()
                except Exception:
                    pass

            ep_frame_jpeg: Optional[bytes] = None
            if is_watching and not is_incognito():
                try:
                    raw_jb = getattr(frame, "jpeg_bytes", None)
                    if raw_jb:
                        ep_frame_jpeg = bytes(raw_jb)
                    elif getattr(frame, "bgr", None) is not None:
                        import cv2
                        ok_ep, buf_ep = cv2.imencode(".jpg", frame.bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
                        if ok_ep:
                            ep_frame_jpeg = buf_ep.tobytes()
                except Exception:
                    ep_frame_jpeg = None

            if self._analyze_fn is analyze_ephemeral_scene:
                vlm_ctx = int(getattr(live_cfg, "vlm_num_ctx", 0) or 0)
                vlm_temp = getattr(live_cfg, "vlm_temperature", 0.15)
                vlm_rp = getattr(live_cfg, "vlm_repeat_penalty", 1.0)
                vlm_flip = bool(getattr(live_cfg, "mirror_vlm_frames", False))
                vlm_res = self._analyze_fn(
                    frame,
                    cfg,
                    custom_prompt=prompt,
                    max_resolution_px=int(getattr(live_cfg, "vlm_max_resolution_px", 640) or 0),
                    jpeg_quality=int(getattr(live_cfg, "vlm_jpeg_quality", 82) or 82),
                    num_predict=int(getattr(live_cfg, "vlm_num_predict", 240) or 240),
                    timeout_sec=int(getattr(live_cfg, "vlm_timeout_sec", 25) or 25),
                    num_ctx=vlm_ctx if vlm_ctx > 0 else None,
                    temperature=float(vlm_temp) if vlm_temp is not None else None,
                    repeat_penalty=float(vlm_rp) if vlm_rp is not None else None,
                    flip_horizontal=vlm_flip,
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
                now_wall=now_w,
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
                spoken_txt = str(parsed.get("comment_text") or "").strip()
                if spoken_txt:
                    dq_sp = self._spoken_memory.setdefault(cam_id, deque(maxlen=12))
                    dq_sp.append({
                        "ts": now_w,
                        "category": cat,
                        "text": spoken_txt[:360],
                    })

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

            emit_sev_cfg = str(getattr(live_cfg, "emit_severity", "auto") or "auto").strip().lower()
            if emit_sev_cfg in ("info", "important", "critical"):
                emit_severity = emit_sev_cfg
            elif event_type == lw.EVT_VISION_LIVE_ALERT:
                emit_severity = "critical"
            elif event_type == lw.EVT_VISION_LIVE_INTERACTION and urgency == "info":
                emit_severity = "important"
            else:
                emit_severity = urgency

            precomposed = ""
            if bool(getattr(live_cfg, "single_pass_commentary", False)):
                precomposed = str(parsed.get("comment_text") or "").strip()

            cat_rule_emit = get_effective_category_map(live_cfg).get(cat) or {}
            cat_priority = int(cat_rule_emit.get("priority", 5))
            cat_label = str(cat_rule_emit.get("label") or cat)
            if cat_rule_emit.get("bypass_global_cooldown"):
                rapid_voice = True

            payload = {
                "camera_id": cam_id,
                "camera_name": cam_label,
                "category": cat,
                "category_label": cat_label,
                "category_priority": cat_priority,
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
            if precomposed:
                payload["precomposed_text"] = precomposed
            cloud_used = bool(vlm_res.get("cloud_allowed"))
            try:
                self._emit_fn(
                    event_type,
                    payload,
                    source="VISION_LIVE",
                    severity=emit_severity,
                    offline_safe=not cloud_used,
                )
            except Exception as exc:
                logger.debug(f"[VISION:LIVE] Event emit failed: {exc}")

        # Record EVERY full-res Live Vision observation into active Episode timeline (or auto-escalate on alert)
        if ep_mgr is not None:
            if is_watching:
                ep_mgr.record_live_observation(
                    camera_id=cam_id,
                    category=cat,
                    subject=subject,
                    action=action,
                    summary=summary,
                    notable_change=notable_change,
                    urgency=urgency,
                    comment_text=str(parsed.get("comment_text") or ""),
                    motion_score=motion_score,
                    frame_jpeg=ep_frame_jpeg,
                )
            elif should_emit and ep_mgr.should_auto_escalate(category=cat, urgency=urgency):
                ep_mgr.start_episode(
                    trigger="auto_alert",
                    topic=notable_change or summary[:80],
                    camera_id=cam_id,
                    temp_live_enabled=False,
                    risk_level="high" if (urgency == "critical" or cat == "alert") else "low",
                )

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

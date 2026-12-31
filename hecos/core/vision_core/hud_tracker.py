"""
hecos/core/vision_core/hud_tracker.py
Background multi-target Optical HUD tracking loop (YOLOv8n local ONNX objects + CPU motion regions).
"""
from __future__ import annotations

import time as _time
from typing import Any

from hecos.core.events import bus as _event_bus
from hecos.core.logging import logger
from hecos.core.vision_core.config.store import is_incognito
from hecos.core.vision_core.identity import is_object_model_ready
from hecos.core.vision_core.monitor import get_vision_monitor

_OBJ_EMIT_COOLDOWN_SEC = 20.0
_POSE_EMIT_COOLDOWN_SEC = 10.0
_last_obj_emit: dict[tuple[str, str], float] = {}
_last_pose_emit: dict[tuple[str, str], float] = {}
_last_motion_emit: dict[str, float] = {}


def _emit_pose_events(camera_id: str, poses: list[dict]) -> None:
    """Emit throttled `vision.pose.detected` events onto Event Bus & log notable postures."""
    if not poses:
        return
    now = _time.monotonic()
    best = max(poses, key=lambda p: float(p.get("score") or 0.0))
    posture = str(best.get("posture") or "upright")
    score = round(float(best.get("score") or 0.0), 2)
    key = (str(camera_id or "default"), posture)
    prev_ts = _last_pose_emit.get(key)
    if prev_ts is not None and (now - prev_ts) < _POSE_EMIT_COOLDOWN_SEC:
        return
    _last_pose_emit[key] = now
    try:
        from hecos.core.onnx_registry.telemetry import emit_presenter, log_onnx
        _event_bus.emit(
            "vision.pose.detected",
            {
                "camera_id": str(camera_id or "default"),
                "posture": posture,
                "score": score,
                "count": len(poses),
                "summary": f"{len(poses)}x person ({posture}, {int(round(score * 100))}%)",
            },
            source="VISION_POSE",
            severity="warning" if posture == "lying_or_fall" else "info",
            offline_safe=True,
        )
        log_onnx("info", f"[yolov8n_pose] Pose on {camera_id}: {len(poses)}x person, posture={posture} ({score:.2f})")
        if posture != "upright":
            emit_presenter(
                "vision_pose_detected",
                f"Pose alert ({camera_id}): {posture} ({int(round(score * 100))}%)",
                persist=False,
            )
    except Exception:
        pass


def _emit_motion_event(camera_id: str, motion_score: float, regions: list[dict], *, threshold: float, cooldown_sec: float) -> None:
    """Emit throttled `vision.motion.detected` event for classic CPU motion (zero hardcoded thresholds)."""
    if not regions or motion_score < threshold:
        return
    cam_key = str(camera_id or "default")
    now = _time.monotonic()
    prev_ts = _last_motion_emit.get(cam_key)
    if prev_ts is not None and (now - prev_ts) < max(0.5, float(cooldown_sec)):
        return
    _last_motion_emit[cam_key] = now
    max_area = max((float(r.get("area_pct") or 0.0) for r in regions if isinstance(r, dict)), default=0.0)
    try:
        _event_bus.emit(
            "vision.motion.detected",
            {
                "camera_id": cam_key,
                "motion_score": round(float(motion_score), 4),
                "threshold": round(float(threshold), 4),
                "region_count": len(regions),
                "max_area_pct": round(max_area, 1),
                "summary": f"Motion {motion_score:.3f} >= {threshold:.3f} ({len(regions)} area(s), max {max_area:.0f}%)",
            },
            source="VISION_MOTION",
            severity="info",
            offline_safe=True,
        )
    except Exception:
        pass


def _emit_detected_objects(camera_id: str, objs: list[dict]) -> None:
    """Emit throttled `vision.object.detected` events per (camera_id, label) onto Event Bus."""
    if not objs:
        return
    now = _time.monotonic()
    best_by_label: dict[str, dict] = {}
    counts: dict[str, int] = {}
    for o in objs:
        if not isinstance(o, dict):
            continue
        lbl = str(o.get("label") or "").strip().lower()
        if not lbl:
            continue
        counts[lbl] = counts.get(lbl, 0) + 1
        conf = float(o.get("confidence") or o.get("score") or 0.0)
        prev = best_by_label.get(lbl)
        if prev is None or conf > prev["confidence"]:
            best_by_label[lbl] = {"label": lbl, "confidence": round(conf, 2)}

    for lbl, info in best_by_label.items():
        key = (str(camera_id or "default"), lbl)
        prev_ts = _last_obj_emit.get(key)
        if prev_ts is not None and (now - prev_ts) < _OBJ_EMIT_COOLDOWN_SEC:
            continue
        _last_obj_emit[key] = now
        try:
            _event_bus.emit(
                "vision.object.detected",
                {
                    "camera_id": str(camera_id or "default"),
                    "label": lbl,
                    "confidence": info["confidence"],
                    "count": counts.get(lbl, 1),
                    "summary": f"{counts.get(lbl, 1)}x {lbl} ({int(round(info['confidence'] * 100))}%)",
                },
                source="VISION_YOLO",
                severity="info",
                offline_safe=True,
            )
        except Exception:
            pass


def run_hud_tracker_loop(service: Any) -> None:
    """Continuously scan for object & motion reticles while Optical HUD overlays are active."""
    from hecos.config.schemas.vision_schema import match_ignored_zone
    from hecos.core.vision_core.contour_mask import apply_ignored_zones_mask
    from hecos.core.vision_core.tripwire import get_tripwire_evaluator
    from hecos.core.vision_core.scene.motion_detector import (
        compute_frame_motion_score,
        compute_motion_regions,
    )
    from hecos.core.vision_core.scene.object_detector import get_object_detector
    from hecos.core.vision_core.scene.occlusion_detector import get_occlusion_detector

    last_obj_scan_ts = 0.0
    last_motion_frame_sig: tuple[str, int, float] | None = None
    last_motion_cam_id: str | None = None
    while not service._hud_stop_ev.is_set():
        interval = 1.2
        try:
            cfg = service.get_config()
            hud = getattr(cfg, "optical_hud", None)
            tripwires = list(getattr(getattr(cfg, "camera_hub", None), "tripwires", []) or [])
            has_tw_obj = any(bool(getattr(tw, "enabled", True) and getattr(tw, "watch_objects", True)) for tw in tripwires)
            has_tw_motion = any(bool(getattr(tw, "enabled", True) and getattr(tw, "watch_motion", True)) for tw in tripwires)
            hud_active = bool(hud and hud.enabled)
            occ_enabled = bool(getattr(hud, "occlusion_detection_enabled", True))
            motion_ev_enabled = bool(getattr(hud, "motion_event_enabled", True))
            motion_ev_threshold = float(getattr(hud, "motion_event_threshold", 0.020) or 0.020)
            motion_ev_cooldown = float(getattr(hud, "motion_event_cooldown_sec", 10.0) or 10.0)
            tw_poll_sec = max(0.10, float(getattr(hud, "tripwire_poll_interval_sec", 0.30) or 0.30))
            motion_pixel_diff = int(getattr(hud, "motion_pixel_diff", 32) or 32)
            motion_min_area_pct = float(getattr(hud, "motion_min_area_pct", 2.0) or 2.0)
            tw_confirm_frames = max(1, int(getattr(hud, "tripwire_confirm_frames", 2) or 2))
            if not cfg.enabled or not cfg.optical_privacy.shutter_open or (not hud_active and not has_tw_obj and not has_tw_motion and not occ_enabled and not motion_ev_enabled):
                break
            if cfg.optical_privacy.pause_in_incognito and is_incognito():
                service._hud_prev_gray = None
                get_occlusion_detector().reset()
                service._hud_stop_ev.wait(1.5)
                continue
            yolo_ready = is_object_model_ready("yolov8n")
            do_obj_cfg = bool(yolo_ready and ((hud_active and hud.show_object_reticles) or has_tw_obj))
            try:
                from hecos.core.vision_core.scene.pose_detector import is_pose_model_present
                do_pose_cfg = bool(is_pose_model_present() and hud_active and getattr(hud, "show_pose_skeleton", False))
            except Exception:
                do_pose_cfg = False
            do_motion = bool(has_tw_motion or motion_ev_enabled or (hud_active and hud.show_motion_regions and not service._live_watcher.is_running()))
            if not do_obj_cfg and not do_pose_cfg and not do_motion and not occ_enabled:
                break
            obj_interval = max(0.25, float(getattr(hud, "object_det_interval_sec", 1.2) or 1.2))
            interval = min(obj_interval, tw_poll_sec) if (has_tw_motion or occ_enabled) else obj_interval
            now_mono = _time.monotonic()
            run_obj_now = bool(do_obj_cfg and (now_mono - last_obj_scan_ts) >= (obj_interval - 0.04))
            run_pose_now = bool(do_pose_cfg and (now_mono - last_obj_scan_ts) >= (obj_interval - 0.04))
            frame = service.capture_frame(explicit_user_action=False)
            if frame is not None:
                try:
                    ignored = list(getattr(getattr(cfg, "camera_hub", None), "ignored_zones", []) or [])
                    if run_pose_now:
                        if not run_obj_now:
                            last_obj_scan_ts = now_mono
                        try:
                            from hecos.core.vision_core.scene.pose_detector import detect_poses
                            p_res = detect_poses(frame.bgr, conf_threshold=0.35)
                            if p_res.get("ok"):
                                fh, fw = frame.bgr.shape[:2]
                                get_vision_monitor().record_pose_detections(
                                    camera_id=frame.source_id,
                                    poses=p_res.get("poses") or [],
                                    frame_w=fw,
                                    frame_h=fh,
                                )
                                _emit_pose_events(frame.source_id, p_res.get("poses") or [])
                        except Exception as p_exc:
                            logger.debug(f"[VISION:POSE] tick error: {p_exc}")
                    if run_obj_now:
                        last_obj_scan_ts = now_mono
                        detect_bgr, applied_mask_ids = apply_ignored_zones_mask(
                            frame.bgr,
                            ignored,
                            camera_id=frame.source_id,
                            kind="object",
                        )
                        objs = get_object_detector().detect(
                            detect_bgr,
                            conf_threshold=float(getattr(hud, "object_det_confidence", 0.42) or 0.42),
                            allowed_classes=list(getattr(hud, "object_det_classes", []) or []),
                        )
                        if not bool(getattr(hud, "show_person_body", True)):
                            objs = [o for o in objs if str(o.get("label") or "").strip().lower() != "person"]
                        blocked_ids = []
                        if ignored:
                            kept_objs = []
                            for o in objs:
                                z_hit = match_ignored_zone(o.get("norm_bbox"), ignored, camera_id=frame.source_id, kind="object")
                                if z_hit is not None:
                                    zid = z_hit.get("id") if isinstance(z_hit, dict) else getattr(z_hit, "id", "")
                                    if zid:
                                        blocked_ids.append(str(zid))
                                else:
                                    kept_objs.append(o)
                            objs = kept_objs
                        get_vision_monitor().record_mask_activity(
                            applied_zone_ids=applied_mask_ids,
                            blocked_zone_ids=blocked_ids,
                        )
                        get_vision_monitor().record_object_detections(
                            camera_id=frame.source_id,
                            objects=objs,
                        )
                        _emit_detected_objects(frame.source_id, objs)
                        if has_tw_obj and objs:
                            tw_targets = [
                                {
                                    "key": f"obj_{str(o.get('label') or 'obj').lower()}_{idx}",
                                    "label": str(o.get("label") or "object").upper(),
                                    "norm_bbox": o.get("norm_bbox"),
                                }
                                for idx, o in enumerate(objs)
                                if isinstance(o, dict) and o.get("norm_bbox")
                            ]
                            get_tripwire_evaluator().evaluate_targets(
                                tripwires,
                                tw_targets,
                                camera_id=frame.source_id,
                                kind="object",
                                source="VISION_TRIPWIRE",
                            )
                    if do_motion:
                        f_cam = str(frame.source_id or "")
                        f_seq = int(getattr(frame, "seq", 0) or 0)
                        f_cat = float(getattr(frame, "captured_at", 0.0) or 0.0)
                        # Skip duplicate frames (e.g. cached browser relay polled faster than FPS)
                        # so identical frames never compute 0.0 motion and wipe confirm_frames streaks!
                        is_dup_frame = bool(
                            f_seq > 0
                            and last_motion_frame_sig is not None
                            and last_motion_frame_sig[0] == f_cam
                            and last_motion_frame_sig[1] == f_seq
                        )
                        if not is_dup_frame:
                            if last_motion_cam_id is not None and last_motion_cam_id != f_cam:
                                service._hud_prev_gray = None
                            last_motion_cam_id = f_cam
                            if f_seq > 0:
                                last_motion_frame_sig = (f_cam, f_seq, f_cat)
                            had_prev = service._hud_prev_gray is not None
                            m_score, next_gray = compute_frame_motion_score(
                                service._hud_prev_gray,
                                frame.bgr,
                                ignored_zones=ignored,
                                camera_id=frame.source_id,
                            )
                            regions = compute_motion_regions(
                                service._hud_prev_gray,
                                next_gray,
                                min_area_ratio=max(0.002, motion_min_area_pct / 100.0),
                                pixel_diff_threshold=motion_pixel_diff,
                                ignored_zones=ignored,
                                camera_id=frame.source_id,
                            ) if had_prev else []
                            service._hud_prev_gray = next_gray
                            get_vision_monitor().record_motion_tick(
                                camera_id=frame.source_id,
                                camera_name=frame.source_id,
                                motion_score=m_score if had_prev else 0.0,
                                threshold=motion_ev_threshold,
                                hit=bool(had_prev and regions and m_score >= motion_ev_threshold),
                                reason="hud_motion_scan",
                                motion_regions=regions,
                            )
                            if had_prev and regions:
                                if motion_ev_enabled:
                                    _emit_motion_event(
                                        frame.source_id,
                                        m_score,
                                        regions,
                                        threshold=motion_ev_threshold,
                                        cooldown_sec=motion_ev_cooldown,
                                    )
                                if has_tw_motion:
                                    if m_score >= motion_ev_threshold:
                                        motion_targets = [
                                            {
                                                "key": f"motion_{idx}",
                                                "label": f"MOTION ({float(r.get('area_pct') or 0.0):.0f}%)",
                                                "area_pct": float(r.get("area_pct") or 0.0),
                                                "norm_bbox": r.get("norm_bbox"),
                                            }
                                            for idx, r in enumerate(regions)
                                            if isinstance(r, dict) and r.get("norm_bbox")
                                        ]
                                        get_tripwire_evaluator().evaluate_targets(
                                            tripwires,
                                            motion_targets,
                                            camera_id=frame.source_id,
                                            kind="motion",
                                            source="VISION_TRIPWIRE",
                                            confirm_frames=tw_confirm_frames,
                                            motion_score=m_score,
                                        )
                                    else:
                                        get_tripwire_evaluator().reset_motion_streaks(
                                            camera_id=frame.source_id,
                                            tripwires=tripwires,
                                        )
                            elif has_tw_motion:
                                get_tripwire_evaluator().reset_motion_streaks(
                                    camera_id=frame.source_id,
                                    tripwires=tripwires,
                                )
                    if occ_enabled:
                        occ = get_occlusion_detector().evaluate(
                            frame.source_id,
                            frame.bgr,
                            max_mean_luma=float(getattr(hud, "occlusion_max_mean_luma", 28.0)),
                            max_std_luma=float(getattr(hud, "occlusion_max_std_luma", 12.0)),
                            min_hold_sec=float(getattr(hud, "occlusion_min_hold_sec", 1.5)),
                            cooldown_sec=float(getattr(hud, "occlusion_cooldown_sec", 30.0)),
                        )
                        if occ:
                            try:
                                _event_bus.emit(
                                    "vision.camera.occluded",
                                    occ,
                                    source="VISION_TAMPER",
                                    severity="warning",
                                    offline_safe=True,
                                )
                            except Exception:
                                pass
                finally:
                    frame.wipe()
        except Exception as exc:
            logger.debug(f"[VISION:HUD] Tracker tick error: {exc}")
        service._hud_stop_ev.wait(interval)

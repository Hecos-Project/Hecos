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
_last_obj_emit: dict[tuple[str, str], float] = {}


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

    while not service._hud_stop_ev.is_set():
        interval = 1.2
        try:
            cfg = service.get_config()
            hud = getattr(cfg, "optical_hud", None)
            tripwires = list(getattr(getattr(cfg, "camera_hub", None), "tripwires", []) or [])
            has_tw_obj = any(bool(getattr(tw, "enabled", True) and getattr(tw, "watch_objects", True)) for tw in tripwires)
            hud_active = bool(hud and hud.enabled)
            if not cfg.enabled or not cfg.optical_privacy.shutter_open or (not hud_active and not has_tw_obj):
                break
            if cfg.optical_privacy.pause_in_incognito and is_incognito():
                service._hud_prev_gray = None
                service._hud_stop_ev.wait(1.5)
                continue
            yolo_ready = is_object_model_ready("yolov8n")
            do_obj = bool(yolo_ready and ((hud_active and hud.show_object_reticles) or has_tw_obj))
            do_motion = bool(hud_active and hud.show_motion_regions and not service._live_watcher.is_running())
            if not do_obj and not do_motion:
                break
            interval = max(0.25, float(getattr(hud, "object_det_interval_sec", 1.2) or 1.2))
            frame = service.capture_frame(explicit_user_action=False)
            if frame is not None:
                try:
                    ignored = list(getattr(getattr(cfg, "camera_hub", None), "ignored_zones", []) or [])
                    if do_obj:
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
                        m_score, next_gray = compute_frame_motion_score(
                            service._hud_prev_gray,
                            frame.bgr,
                            ignored_zones=ignored,
                            camera_id=frame.source_id,
                        )
                        regions = compute_motion_regions(
                            service._hud_prev_gray,
                            next_gray,
                            ignored_zones=ignored,
                            camera_id=frame.source_id,
                        )
                        service._hud_prev_gray = next_gray
                        get_vision_monitor().record_motion_tick(
                            camera_id=frame.source_id,
                            camera_name=frame.source_id,
                            motion_score=m_score,
                            threshold=0.024,
                            hit=False,
                            reason="hud_motion_scan",
                            motion_regions=regions,
                        )
                finally:
                    frame.wipe()
        except Exception as exc:
            logger.debug(f"[VISION:HUD] Tracker tick error: {exc}")
        service._hud_stop_ev.wait(interval)

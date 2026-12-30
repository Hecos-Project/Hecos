"""
hecos/core/vision_core/tripwire.py
Server-side virtual Laser Tripwire evaluator & status helper.
Monitors YOLO object and YuNet face detections in the background (even when
all browser tabs are closed), fires `vision.tripwire.crossed` on the Hecos
Event Bus, and records live breach telemetry for HUD visual flashes.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from hecos.config.schemas.vision_schema import camera_ids_compatible
from hecos.core.logging import logger
from hecos.core.vision_core.config.store import is_incognito
from hecos.core.vision_core.monitor import get_vision_monitor


def _tw_get(tw: Any, key: str, default: Any = None) -> Any:
    return tw.get(key, default) if isinstance(tw, dict) else getattr(tw, key, default)


def sanitize_point(pt: Any) -> Optional[List[float]]:
    if not isinstance(pt, (list, tuple)) or len(pt) < 2:
        return None
    try:
        x = max(0.0, min(1.0, float(pt[0])))
        y = max(0.0, min(1.0, float(pt[1])))
        return [round(x, 4), round(y, 4)]
    except Exception:
        return None


def build_tripwire_status(cfg: Any, *, yolo_ready: bool = False, faces_ready: bool = False) -> Dict[str, Any]:
    """Compute honest runtime status for server-side Laser Tripwires."""
    tripwires = list(getattr(getattr(cfg, "camera_hub", None), "tripwires", None) or [])
    enabled_tws = [tw for tw in tripwires if bool(_tw_get(tw, "enabled", True))]
    vision_enabled = bool(getattr(cfg, "enabled", False))
    opt_priv = getattr(cfg, "optical_privacy", None)
    shutter_open = bool(getattr(opt_priv, "shutter_open", False)) if opt_priv else False
    pause_incog = bool(getattr(opt_priv, "pause_in_incognito", True)) if opt_priv else True
    incog_paused = bool(pause_incog and is_incognito())
    face_cfg = getattr(cfg, "face_identity", None)

    want_obj = any(bool(_tw_get(tw, "watch_objects", True)) for tw in enabled_tws)
    want_face = any(bool(_tw_get(tw, "watch_faces", True)) for tw in enabled_tws)
    want_motion = any(bool(_tw_get(tw, "watch_motion", True)) for tw in enabled_tws)

    motion_active = bool(
        vision_enabled and shutter_open and not incog_paused and want_motion
    )
    yolo_active = bool(
        vision_enabled and shutter_open and not incog_paused and want_obj and yolo_ready
    )
    faces_active = bool(
        vision_enabled
        and shutter_open
        and not incog_paused
        and want_face
        and face_cfg
        and getattr(face_cfg, "enabled", False)
        and getattr(face_cfg, "presence_tracking_enabled", False)
        and faces_ready
    )
    server_active = bool(enabled_tws and (motion_active or yolo_active or faces_active))

    if not enabled_tws:
        reason = "disarmed"
    elif not vision_enabled:
        reason = "vision_disabled"
    elif not shutter_open:
        reason = "shutter_closed"
    elif incog_paused:
        reason = "incognito"
    elif not server_active:
        reason = "no_detector"
    else:
        reason = "active_24_7"

    return {
        "armed": bool(enabled_tws),
        "count": len(enabled_tws),
        "server_active": server_active,
        "shutter_open": shutter_open,
        "vision_enabled": vision_enabled,
        "incognito_paused": incog_paused,
        "motion_active": motion_active,
        "yolo_active": yolo_active,
        "faces_active": faces_active,
        "reason": reason,
    }


def _segments_intersect(
    ax: float, ay: float, bx: float, by: float,
    cx: float, cy: float, dx: float, dy: float,
) -> Tuple[bool, int]:
    """Return (True, direction_sign) if movement segment A->B crosses tripwire C->D."""
    def _cross(px: float, py: float, qx: float, qy: float, rx: float, ry: float) -> float:
        return (qx - px) * (ry - py) - (qy - py) * (rx - px)

    d1 = _cross(cx, cy, dx, dy, ax, ay)
    d2 = _cross(cx, cy, dx, dy, bx, by)
    if (d1 >= 0.0) == (d2 >= 0.0):
        return False, 0

    d3 = _cross(ax, ay, bx, by, cx, cy)
    d4 = _cross(ax, ay, bx, by, dx, dy)
    if (d3 > 0.0 and d4 > 0.0) or (d3 < 0.0 and d4 < 0.0):
        return False, 0

    return True, (1 if d2 >= 0.0 else -1)


def _segment_intersects_rect(
    x1: float, y1: float, x2: float, y2: float,
    rx: float, ry: float, rw: float, rh: float,
) -> bool:
    """Return True if segment (x1,y1)->(x2,y2) overlaps normalized rect [rx, ry, rw, rh]."""
    x_min, x_max = rx, rx + max(0.0, rw)
    y_min, y_max = ry, ry + max(0.0, rh)
    if (x_min <= x1 <= x_max and y_min <= y1 <= y_max) or (x_min <= x2 <= x_max and y_min <= y2 <= y_max):
        return True
    edges = (
        (x_min, y_min, x_max, y_min),
        (x_max, y_min, x_max, y_max),
        (x_max, y_max, x_min, y_max),
        (x_min, y_max, x_min, y_min),
    )
    for ex1, ey1, ex2, ey2 in edges:
        hit, _ = _segments_intersect(x1, y1, x2, y2, ex1, ey1, ex2, ey2)
        if hit:
            return True
    return False


class TripwireEvaluator:
    """Thread-safe RAM-only crossing detector for persisted virtual tripwires."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._prev_pos: Dict[Tuple[str, str], Tuple[float, float]] = {}
        self._last_fire_ts: Dict[str, float] = {}

    def reset(self, tripwire_id: Optional[str] = None) -> None:
        with self._lock:
            if not tripwire_id:
                self._prev_pos.clear()
                self._last_fire_ts.clear()
                return
            tid = str(tripwire_id)
            for k in [k for k in self._prev_pos if k[0] == tid]:
                self._prev_pos.pop(k, None)
            self._last_fire_ts.pop(tid, None)

    def evaluate_targets(
        self,
        tripwires: Any,
        targets: List[Dict[str, Any]],
        *,
        camera_id: str = "",
        kind: str = "object",
        source: str = "VISION_TRIPWIRE",
        emit_event: bool = True,
        now_ts: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """Evaluate target bboxes against enabled tripwires; returns list of breach dicts."""
        if not tripwires or not targets:
            return []

        now = time.monotonic() if now_ts is None else float(now_ts)
        watch_flag = "watch_faces" if kind == "face" else ("watch_motion" if kind == "motion" else "watch_objects")
        breaches: List[Dict[str, Any]] = []

        with self._lock:
            for tw in tripwires:
                if not bool(_tw_get(tw, "enabled", True)):
                    continue
                if not bool(_tw_get(tw, watch_flag, True)):
                    continue
                tw_cam = str(_tw_get(tw, "camera_id", "") or "").strip()
                if not camera_ids_compatible(tw_cam, camera_id):
                    continue
                p1 = sanitize_point(_tw_get(tw, "p1"))
                p2 = sanitize_point(_tw_get(tw, "p2"))
                if not p1 or not p2:
                    continue
                tw_id = str(_tw_get(tw, "id", "") or "tw")
                tw_label = str(_tw_get(tw, "label", "") or "Tripwire")
                cooldown = max(0.5, float(_tw_get(tw, "cooldown_sec", 3.5) or 3.5))
                x1, y1 = p1
                x2, y2 = p2

                for tgt in targets:
                    nb = tgt.get("norm_bbox")
                    if not nb or len(nb) < 4:
                        continue
                    rx, ry, rw, rh = float(nb[0]), float(nb[1]), float(nb[2]), float(nb[3])
                    cx = rx + rw * 0.5
                    cy = ry + rh * 0.5

                    if kind == "motion":
                        if not _segment_intersects_rect(x1, y1, x2, y2, rx, ry, rw, rh):
                            continue
                        direction = "motion"
                    else:
                        t_key = (tw_id, str(tgt.get("key") or f"{kind}_{tgt.get('label', 'obj')}"))
                        prev = self._prev_pos.get(t_key)
                        self._prev_pos[t_key] = (cx, cy)
                        if prev is None:
                            continue
                        crossed, side = _segments_intersect(prev[0], prev[1], cx, cy, x1, y1, x2, y2)
                        if not crossed:
                            continue
                        direction = "crossed (+)" if side > 0 else "crossed (-)"

                    last_ts = self._last_fire_ts.get(tw_id)
                    if last_ts is not None and (now - last_ts) < cooldown:
                        continue
                    self._last_fire_ts[tw_id] = now

                    t_label = str(tgt.get("label") or "Target")
                    breach = {
                        "tripwire_id": tw_id,
                        "tripwire_label": tw_label,
                        "camera_id": str(camera_id or tw_cam or "default"),
                        "target": t_label,
                        "kind": kind,
                        "direction": direction,
                    }
                    breaches.append(breach)

        if emit_event:
            for b in breaches:
                try:
                    get_vision_monitor().record_tripwire_breach(
                        tripwire_id=b["tripwire_id"],
                        target=b["target"],
                        direction=b["direction"],
                        camera_id=b["camera_id"],
                        tripwire_label=b["tripwire_label"],
                    )
                except Exception as exc:
                    logger.debug(f"[VISION:TRIPWIRE] monitor notify error: {exc}")
                try:
                    from hecos.core.events import emit
                    emit(
                        "vision.tripwire.crossed",
                        {
                            "tripwire_id": b["tripwire_id"],
                            "tripwire_label": b["tripwire_label"],
                            "camera_id": b["camera_id"],
                            "target": b["target"],
                            "kind": b["kind"],
                            "direction": b["direction"],
                        },
                        source=source,
                        severity="warning",
                        offline_safe=True,
                    )
                except Exception as exc:
                    logger.debug(f"[VISION:TRIPWIRE] event emit error: {exc}")

        return breaches


_EVALUATOR_SINGLETON = TripwireEvaluator()


def get_tripwire_evaluator() -> TripwireEvaluator:
    return _EVALUATOR_SINGLETON

"""
hecos/core/vision_core/monitor/telemetry_bus.py
Thread-safe RAM-only telemetry ring buffer & SSE broadcaster for the
Optical Telemetry HUD (face reticles, CPU motion gate, VLM capture sync,
and structured real-time visual event stream).
"""
from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from datetime import datetime
from typing import Any, Deque, Dict, List, Optional


class VisionMonitorHub:
    """In-memory telemetry state and bounded event ticker for live optical monitoring."""

    def __init__(self, max_events: int = 200) -> None:
        self._lock = threading.RLock()
        self._seq: int = 0
        self._cmd_seq: int = 0
        self._events: Deque[Dict[str, Any]] = deque(maxlen=max(10, int(max_events)))
        self._commands: Deque[Dict[str, Any]] = deque(maxlen=100)
        self._cmd_acks: Dict[str, Dict[str, Any]] = {}
        self._widget_states: Dict[str, Dict[str, Any]] = {}
        self._cond = threading.Condition(self._lock)
        self._reset_locked()

    def _reset_locked(self) -> None:
        self._pipeline_phase: str = "standby"
        self._pause_reason: str = ""
        self._active_camera_id: str = ""
        self._active_camera_name: str = ""
        self._frame_size: List[int] = [0, 0]
        self._faces: List[Dict[str, Any]] = []
        self._phantom_faces: List[Dict[str, Any]] = []
        self._face_status: str = "absent"
        self._face_updated_ts: float = 0.0
        self._motion_regions: List[Dict[str, Any]] = []
        self._objects: List[Dict[str, Any]] = []
        self._objects_updated_ts: float = 0.0
        self._poses: List[Dict[str, Any]] = []
        self._poses_updated_ts: float = 0.0
        self._mask_active_zone_ids: List[str] = []
        self._mask_blocked_by_zone: Dict[str, int] = {}
        self._mask_updated_ts: float = 0.0
        self._tripwire_last_breach: Dict[str, Any] = {}
        self._motion: Dict[str, Any] = {
            "score": 0.0,
            "threshold": 0.024,
            "hit": False,
            "reason": "",
            "next_heartbeat_sec": None,
            "camera_id": "",
            "camera_name": "",
            "updated_ts": 0.0,
        }
        self._vlm: Dict[str, Any] = {
            "status": "idle",
            "camera_id": "",
            "camera_name": "",
            "category": "",
            "subject": "",
            "action": "",
            "summary": "",
            "notable_change": "",
            "gate_reason": "",
            "mode_used": "local_ollama",
            "event_type": "",
            "last_capture_ts": 0.0,
            "last_detect_ts": 0.0,
        }

    def clear(self) -> None:
        """Wipe all in-memory face/scene telemetry (used on Incognito or Vision shutdown)."""
        with self._lock:
            self._events.clear()
            self._reset_locked()
            self._seq += 1
            self._cond.notify_all()

    def _append_event_locked(
        self,
        *,
        kind: str,
        severity: str,
        title: str,
        detail: str = "",
        camera_id: str = "",
        meta: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        self._seq += 1
        now_w = time.time()
        entry: Dict[str, Any] = {
            "seq": self._seq,
            "ts": round(now_w, 3),
            "time_str": datetime.now().astimezone().strftime("%H:%M:%S"),
            "kind": str(kind or "SYSTEM").upper(),
            "severity": str(severity or "info").lower(),
            "title": str(title or "")[:96],
            "detail": str(detail or "")[:180],
            "camera_id": str(camera_id or ""),
        }
        if meta:
            entry["meta"] = dict(meta)
        self._events.append(entry)
        self._cond.notify_all()
        return entry

    def push_system_notice(
        self,
        *,
        phase: Optional[str] = None,
        kind: str = "SYSTEM",
        severity: str = "info",
        title: str,
        detail: str = "",
        camera_id: str = "",
    ) -> None:
        with self._lock:
            if phase:
                self._pipeline_phase = str(phase)
            self._append_event_locked(
                kind=kind,
                severity=severity,
                title=title,
                detail=detail,
                camera_id=camera_id,
            )

    def record_tripwire_breach(
        self,
        *,
        tripwire_id: str = "",
        tripwire_label: str = "Tripwire",
        target: str = "Target",
        direction: str = "crossed",
        camera_id: str = "",
    ) -> None:
        """Record a Laser Tripwire breach so all connected HUDs flash immediately."""
        with self._lock:
            now_w = round(time.time(), 3)
            self._tripwire_last_breach = {
                "ts": now_w,
                "tripwire_id": str(tripwire_id or ""),
                "tripwire_label": str(tripwire_label or "Tripwire"),
                "target": str(target or "Target"),
                "direction": str(direction or "crossed"),
                "camera_id": str(camera_id or ""),
            }
            cam_txt = f" ({camera_id})" if camera_id else ""
            self._append_event_locked(
                kind="TRIPWIRE",
                severity="warning",
                title=f"Laser Tripwire crossed{cam_txt}",
                detail=f"{target} {direction} [{tripwire_label}]",
                camera_id=camera_id,
            )

    def record_face_scan(
        self,
        *,
        frame_width: int,
        frame_height: int,
        faces: List[Dict[str, Any]],
        status: str,
        camera_id: str = "",
        inconclusive: bool = False,
        static_ghost: bool = False,
        filtered_phantoms: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        fw = max(1, int(frame_width or 1))
        fh = max(1, int(frame_height or 1))
        norm_faces: List[Dict[str, Any]] = []
        for idx, item in enumerate(faces or []):
            bx, by, bw, bh = [float(v) for v in (item.get("bbox") or [0, 0, 0, 0])[:4]]
            matched = bool(item.get("matched"))
            face_status = "recognized" if matched else ("ghost" if (static_ghost and idx == 0) else ("inconclusive" if (inconclusive and idx == 0) else "unknown"))
            norm_faces.append({
                "bbox": [int(bx), int(by), int(bw), int(bh)],
                "norm_bbox": [
                    round(max(0.0, min(1.0, bx / fw)), 4),
                    round(max(0.0, min(1.0, by / fh)), 4),
                    round(max(0.0, min(1.0, bw / fw)), 4),
                    round(max(0.0, min(1.0, bh / fh)), 4),
                ],
                "label": str(item.get("display_name") or "Unknown"),
                "person_key": item.get("person_key"),
                "matched": matched,
                "continuity_match": bool(item.get("continuity_match")),
                "confidence": round(float(item.get("confidence") or 0.0), 3),
                "det_score": round(float(item.get("det_score") or 0.0), 3),
                "status": face_status,
            })

        norm_phantoms: List[Dict[str, Any]] = []
        for ph in (filtered_phantoms or []):
            bx, by, bw, bh = [float(v) for v in (ph.get("bbox") or [0, 0, 0, 0])[:4]]
            if bw <= 0 or bh <= 0:
                continue
            norm_phantoms.append({
                "bbox": [int(bx), int(by), int(bw), int(bh)],
                "norm_bbox": [
                    round(max(0.0, min(1.0, bx / fw)), 4),
                    round(max(0.0, min(1.0, by / fh)), 4),
                    round(max(0.0, min(1.0, bw / fw)), 4),
                    round(max(0.0, min(1.0, bh / fh)), 4),
                ],
                "det_score": round(float(ph.get("det_score") or 0.0), 3),
                "reason": str(ph.get("reason") or "phantom"),
                "label": "PHANTOM",
            })

        with self._lock:
            prev_status = self._face_status
            prev_key = (self._faces[0].get("person_key") if self._faces else None)
            new_key = (norm_faces[0].get("person_key") if norm_faces else None)

            self._frame_size = [int(frame_width or 0), int(frame_height or 0)]
            self._faces = norm_faces
            self._phantom_faces = norm_phantoms
            self._face_status = str(status or "absent")
            self._face_updated_ts = time.time()

            # Log concise ticker messages only when identity state meaningfully changes or filters engage
            if static_ghost:
                self._append_event_locked(
                    kind="FACE_FILTER",
                    severity="info",
                    title="Static background phantom filtered",
                    detail=f"box={norm_faces[0]['bbox']} score={norm_faces[0]['det_score']:.2f}" if norm_faces else "",
                    camera_id=camera_id,
                )
            elif norm_faces and (self._face_status != prev_status or new_key != prev_key):
                primary = norm_faces[0]
                if primary["matched"]:
                    tag = "FACE_LOCK"
                    sev = "ok"
                    title = f"Identity locked: {primary['label']}"
                    detail = f"sim={primary['confidence']:.2f} det={primary['det_score']:.2f}" + (" (continuity)" if primary["continuity_match"] else "")
                elif inconclusive:
                    tag = "FACE_HOLD"
                    sev = "warn"
                    title = "Low-confidence face (holding)"
                    detail = f"det={primary['det_score']:.2f} sim={primary['confidence']:.2f}"
                else:
                    tag = "FACE_UNK"
                    sev = "alert"
                    title = "Unrecognized subject in frame"
                    detail = f"det={primary['det_score']:.2f} best_sim={primary['confidence']:.2f}"
                self._append_event_locked(
                    kind=tag,
                    severity=sev,
                    title=title,
                    detail=detail,
                    camera_id=camera_id,
                )
            elif not norm_faces and prev_status != "absent":
                self._append_event_locked(
                    kind="FACE_CLEAR",
                    severity="info",
                    title="No face in frame",
                    detail="",
                    camera_id=camera_id,
                )
            else:
                self._seq += 1
                self._cond.notify_all()

    def record_pause_reason(self, reason: str = "") -> None:
        """Record why Continuous Live Vision paused a poll tick (e.g. 'system_busy')."""
        with self._lock:
            norm = str(reason or "").strip()
            changed = norm != self._pause_reason
            self._pause_reason = norm
            if norm and self._vlm.get("status") != "inspecting":
                self._pipeline_phase = "standby"
            if changed:
                self._seq += 1
                self._cond.notify_all()

    def record_motion_tick(
        self,
        *,
        camera_id: str,
        camera_name: str,
        motion_score: float,
        threshold: float,
        hit: bool,
        reason: str = "",
        next_heartbeat_sec: Optional[float] = None,
        motion_regions: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        with self._lock:
            prev_hit = bool(self._motion.get("hit"))
            self._active_camera_id = camera_id
            self._active_camera_name = camera_name
            self._pause_reason = "" if hit else str(reason or "")
            if motion_regions is not None:
                self._motion_regions = list(motion_regions)
            self._motion = {
                "score": round(float(motion_score or 0.0), 5),
                "threshold": round(float(threshold or 0.0), 5),
                "hit": bool(hit),
                "reason": str(reason or ""),
                "next_heartbeat_sec": round(max(0.0, float(next_heartbeat_sec)), 1) if next_heartbeat_sec is not None else None,
                "camera_id": camera_id,
                "camera_name": camera_name,
                "updated_ts": round(time.time(), 3),
            }
            if reason == "min_vlm_interval":
                self._pipeline_phase = "cooldown"
            elif not hit and self._vlm.get("status") != "inspecting":
                self._pipeline_phase = "standby"

            if hit and not prev_hit:
                self._pipeline_phase = "motion_gate"
                self._append_event_locked(
                    kind="MOTION",
                    severity="info",
                    title=f"Motion spike ({motion_score:.3f} >= {threshold:.3f})",
                    detail=camera_name or camera_id,
                    camera_id=camera_id,
                )
            else:
                self._seq += 1
                self._cond.notify_all()

    def record_object_detections(
        self,
        *,
        camera_id: str,
        objects: List[Dict[str, Any]],
    ) -> None:
        """Record latest multi-object YOLO tracking boxes for HUD canvas rendering."""
        norm_objs: List[Dict[str, Any]] = []
        for item in (objects or [])[:20]:
            nb = item.get("norm_bbox")
            if not nb or len(nb) < 4:
                continue
            norm_objs.append({
                "label": str(item.get("label") or "object"),
                "confidence": round(float(item.get("confidence") or 0.0), 3),
                "norm_bbox": [round(float(v), 4) for v in nb[:4]],
                "bbox": list(item.get("bbox") or []),
                "camera_id": str(camera_id or ""),
            })
        with self._lock:
            self._objects = norm_objs
            self._objects_updated_ts = time.time()
            self._seq += 1
            self._cond.notify_all()

    def record_pose_detections(
        self,
        *,
        camera_id: str,
        poses: List[Dict[str, Any]],
        frame_w: int = 1,
        frame_h: int = 1,
    ) -> None:
        """Record latest YOLOv8n-Pose 17-keypoint skeletons for HUD overlay & telemetry."""
        fw = float(max(1, frame_w))
        fh = float(max(1, frame_h))
        norm_poses: List[Dict[str, Any]] = []
        for p in (poses or [])[:8]:
            bb = p.get("bbox") or []
            if len(bb) < 4:
                continue
            x1, y1, x2, y2 = bb[:4]
            norm_kps = [
                {
                    "name": kp.get("name", ""),
                    "nx": round(float(kp.get("x", 0)) / fw, 4),
                    "ny": round(float(kp.get("y", 0)) / fh, 4),
                    "conf": round(float(kp.get("conf", 0.0)), 3),
                }
                for kp in (p.get("keypoints") or [])
            ]
            norm_poses.append({
                "camera_id": str(camera_id or ""),
                "score": round(float(p.get("score") or 0.0), 3),
                "posture": str(p.get("posture") or "upright"),
                "norm_bbox": [round(x1 / fw, 4), round(y1 / fh, 4), round((x2 - x1) / fw, 4), round((y2 - y1) / fh, 4)],
                "keypoints": norm_kps,
            })
        with self._lock:
            self._poses = norm_poses
            self._poses_updated_ts = time.time()
            self._seq += 1
            self._cond.notify_all()

    def record_vlm_start(
        self,
        *,
        camera_id: str,
        camera_name: str,
        motion_score: float,
        trigger: str = "motion",
    ) -> None:
        with self._lock:
            now_w = round(time.time(), 3)
            self._pipeline_phase = "vlm_inspecting"
            self._pause_reason = ""
            self._active_camera_id = camera_id
            self._active_camera_name = camera_name
            self._vlm.update({
                "status": "inspecting",
                "camera_id": camera_id,
                "camera_name": camera_name,
                "last_capture_ts": now_w,
            })
            self._append_event_locked(
                kind="VLM_SCAN",
                severity="warn",
                title="Frame captured · Analyzing scene...",
                detail=f"{trigger} (motion={motion_score:.3f}) on {camera_name or camera_id}",
                camera_id=camera_id,
            )

    def record_vlm_result(
        self,
        *,
        ok: bool,
        camera_id: str,
        camera_name: str,
        category: str = "",
        subject: str = "",
        action: str = "",
        summary: str = "",
        notable_change: str = "",
        gate_reason: str = "",
        emitted: bool = False,
        event_type: str = "",
        mode_used: str = "local_ollama",
        error: str = "",
    ) -> None:
        with self._lock:
            now_w = round(time.time(), 3)
            if not ok:
                self._pipeline_phase = "standby"
                self._vlm.update({
                    "status": "error",
                    "gate_reason": error or "vlm_failed",
                })
                self._append_event_locked(
                    kind="VLM_ERR",
                    severity="alert",
                    title="VLM inspection error",
                    detail=error or "vlm_failed",
                    camera_id=camera_id,
                )
                return

            self._vlm.update({
                "status": "detected" if emitted else "observed",
                "camera_id": camera_id,
                "camera_name": camera_name,
                "category": str(category or "none"),
                "subject": str(subject or ""),
                "action": str(action or ""),
                "summary": str(summary or ""),
                "notable_change": str(notable_change or ""),
                "gate_reason": str(gate_reason or "ok"),
                "mode_used": str(mode_used or "local_ollama"),
                "event_type": str(event_type or ""),
                "last_detect_ts": now_w,
            })

            if emitted:
                self._pipeline_phase = "detected"
                cat_lbl = str(category or "scene").upper()
                subj_act = " · ".join(p for p in [subject, action] if p).strip()
                self._append_event_locked(
                    kind="VLM_LOCK",
                    severity="ok",
                    title=f"DETECTED [{cat_lbl}]",
                    detail=subj_act or notable_change or summary,
                    camera_id=camera_id,
                    meta={"event_type": event_type, "category": category},
                )
            else:
                self._pipeline_phase = "cooldown" if "cooldown" in str(gate_reason) else "standby"
                raw_cat = str(category or "").strip()
                cat_lbl = "SCENE" if raw_cat.lower() in ("", "none", "null") else raw_cat.upper()
                self._append_event_locked(
                    kind="VLM_OBS",
                    severity="info",
                    title=f"Observed [{cat_lbl}] ({gate_reason or 'quiet'})",
                    detail=action or notable_change or summary,
                    camera_id=camera_id,
                )

    def record_mask_activity(
        self,
        applied_zone_ids: Optional[List[str]] = None,
        blocked_zone_ids: Optional[List[str]] = None,
    ) -> None:
        """Track which ignored zones are actively masking the live vision feed and count suppressed hits."""
        with self._lock:
            now_w = time.time()
            if applied_zone_ids is not None:
                self._mask_active_zone_ids = list(dict.fromkeys(str(z) for z in applied_zone_ids if z))
                self._mask_updated_ts = now_w
            if blocked_zone_ids:
                for zid in blocked_zone_ids:
                    if not zid:
                        continue
                    key = str(zid)
                    self._mask_blocked_by_zone[key] = int(self._mask_blocked_by_zone.get(key, 0)) + 1
                self._mask_updated_ts = now_w

    def get_cmd_seq(self) -> int:
        with self._lock:
            return self._cmd_seq

    def enqueue_widget_command(
        self,
        action: str,
        params: Optional[Dict[str, Any]] = None,
        target: str = "",
        timeout_sec: float = 1.6,
    ) -> Dict[str, Any]:
        """Dispatch a real-time command to live Webcam Feed Pro widget(s) and await fast ACK."""
        cmd_id = f"wfc_{uuid.uuid4().hex[:10]}"
        ev = threading.Event()
        with self._lock:
            self._cmd_seq += 1
            self._seq += 1
            cmd_obj = {
                "cmd_id": cmd_id,
                "cmd_seq": self._cmd_seq,
                "action": str(action or "").strip(),
                "params": dict(params or {}),
                "target": str(target or "").strip(),
                "ts": round(time.time(), 3),
            }
            self._commands.append(cmd_obj)
            self._cmd_acks[cmd_id] = {
                "event": ev,
                "results": [],
                "ts": time.time(),
            }
            # Trim old ack entries (> 120s)
            cutoff = time.time() - 120.0
            for k in [k for k, v in self._cmd_acks.items() if float(v.get("ts") or 0.0) < cutoff]:
                self._cmd_acks.pop(k, None)
            self._cond.notify_all()

        if timeout_sec > 0:
            ev.wait(timeout=max(0.05, float(timeout_sec)))

        with self._lock:
            ack_entry = self._cmd_acks.get(cmd_id) or {}
            results = list(ack_entry.get("results") or [])
            states = {k: dict(v) for k, v in self._widget_states.items()}

        if results:
            first_ok = any(bool(r.get("ok", True)) for r in results)
            return {
                "ok": first_ok,
                "dispatched": True,
                "acked": True,
                "cmd_id": cmd_id,
                "results": results,
                "widget_states": states,
            }
        return {
            "ok": True,
            "dispatched": True,
            "acked": False,
            "cmd_id": cmd_id,
            "results": [],
            "widget_states": states,
        }

    def record_widget_command_ack(
        self,
        cmd_id: str,
        *,
        ok: bool = True,
        message: str = "",
        data: Optional[Dict[str, Any]] = None,
        state: Optional[Dict[str, Any]] = None,
        widget_instance: str = "",
    ) -> bool:
        with self._lock:
            if widget_instance and isinstance(state, dict):
                self._widget_states[str(widget_instance)] = {
                    **dict(state),
                    "widget_instance": str(widget_instance),
                    "updated_ts": time.time(),
                }
            entry = self._cmd_acks.get(str(cmd_id or ""))
            if entry is None:
                return False
            entry.setdefault("results", []).append({
                "ok": bool(ok),
                "message": str(message or ""),
                "data": dict(data or {}),
                "widget_instance": str(widget_instance or ""),
            })
            ev = entry.get("event")
            if isinstance(ev, threading.Event):
                ev.set()
            return True

    def update_widget_state(self, widget_instance: str, state: Dict[str, Any]) -> None:
        if not widget_instance or not isinstance(state, dict):
            return
        with self._lock:
            self._widget_states[str(widget_instance)] = {
                **dict(state),
                "widget_instance": str(widget_instance),
                "updated_ts": time.time(),
            }

    def get_widget_states(self) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            now_w = time.time()
            # Prune inactive instances unseen for > 180s
            fresh = {}
            for k, v in self._widget_states.items():
                if (now_w - float(v.get("updated_ts") or 0.0)) <= 180.0:
                    fresh[k] = dict(v)
            return fresh

    def wait_for_update(self, last_seq: int, timeout_sec: float = 15.0) -> int:
        with self._cond:
            if self._seq <= last_seq:
                self._cond.wait(timeout=max(0.2, float(timeout_sec)))
            return self._seq

    def get_snapshot(
        self,
        *,
        since_seq: int = 0,
        since_cmd_seq: Optional[int] = None,
        max_events: int = 120,
        hud_cfg: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            now_w = time.time()
            # Expire stale overlays so HUD never freezes old boxes after tracking stops
            face_fresh = (now_w - self._face_updated_ts) <= 12.0
            active_faces = list(self._faces) if face_fresh else []
            active_phantoms = list(self._phantom_faces) if face_fresh else []
            motion_fresh = (now_w - float(self._motion.get("updated_ts") or 0.0)) <= 6.0
            active_motion_regions = list(self._motion_regions) if motion_fresh else []
            obj_fresh = (now_w - self._objects_updated_ts) <= 6.0
            active_objects = list(self._objects) if obj_fresh else []
            pose_fresh = (now_w - self._poses_updated_ts) <= 6.0
            active_poses = list(self._poses) if pose_fresh else []
            mask_fresh = (now_w - self._mask_updated_ts) <= 10.0
            mask_active_ids = list(self._mask_active_zone_ids) if mask_fresh else []
            mask_blocked = dict(self._mask_blocked_by_zone)
            ev_list = [e for e in self._events if int(e.get("seq", 0)) > int(since_seq)]
            if max_events > 0 and len(ev_list) > max_events:
                ev_list = ev_list[-max_events:]
            cmd_list = []
            if since_cmd_seq is not None:
                cmd_list = [c for c in self._commands if int(c.get("cmd_seq", 0)) > int(since_cmd_seq)]
            return {
                "ok": True,
                "seq": self._seq,
                "cmd_seq": self._cmd_seq,
                "commands": cmd_list,
                "pipeline_phase": self._pipeline_phase,
                "pause_reason": self._pause_reason,
                "active_camera_id": self._active_camera_id,
                "active_camera_name": self._active_camera_name,
                "frame_size": list(self._frame_size),
                "face_status": self._face_status if active_faces else "absent",
                "faces": active_faces,
                "phantom_faces": active_phantoms,
                "motion_regions": active_motion_regions,
                "objects": active_objects,
                "poses": active_poses,
                "mask_stats": {
                    "active_zone_ids": mask_active_ids,
                    "blocked_by_zone": mask_blocked,
                    "total_blocked": sum(mask_blocked.values()),
                },
                "tripwire_breach": dict(self._tripwire_last_breach),
                "motion": dict(self._motion),
                "vlm": dict(self._vlm),
                "events": ev_list,
                "hud_config": dict(hud_cfg) if hud_cfg is not None else {},
            }


_MONITOR_SINGLETON = VisionMonitorHub()


def get_vision_monitor() -> VisionMonitorHub:
    return _MONITOR_SINGLETON

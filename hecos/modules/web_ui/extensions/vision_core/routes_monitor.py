"""
hecos/modules/web_ui/extensions/vision_core/routes_monitor.py
REST & SSE endpoints for Optical Telemetry HUD Monitor and False-Positive Ignored Zones.
"""
from __future__ import annotations

import json
import uuid
from flask import Response, jsonify, request, stream_with_context
from flask_login import login_required

from hecos.core.logging import logger
from hecos.core.vision_core.monitor import get_vision_monitor


def _serialize_ignored_zones(cfg_obj) -> list:
    return [z.model_dump(mode="json") for z in (getattr(cfg_obj.camera_hub, "ignored_zones", None) or [])]


def _serialize_tripwires(cfg_obj) -> list:
    return [tw.model_dump(mode="json") for tw in (getattr(cfg_obj.camera_hub, "tripwires", None) or [])]


def _tripwire_status_dict(cfg_obj) -> dict:
    from hecos.core.vision_core.identity import is_object_model_ready, models_ready
    from hecos.core.vision_core.tripwire import build_tripwire_status
    return build_tripwire_status(
        cfg_obj,
        yolo_ready=bool(is_object_model_ready("yolov8n")),
        faces_ready=bool(models_ready()),
    )


def init_vision_monitor_routes(app) -> None:
    import hecos.modules.web_ui.extensions.vision_core.main as _vc_main

    @app.route("/api/ext/vision_core/monitor/snapshot", methods=["GET"])
    @login_required
    def api_vision_core_monitor_snapshot():
        try:
            svc = _vc_main.get_vision_core()
            cfg = svc.get_config()
            since_seq = int(request.args.get("since_seq", 0) or 0)
            raw_cmd_seq = request.args.get("since_cmd_seq")
            since_cmd_seq = int(raw_cmd_seq) if raw_cmd_seq not in (None, "") else None
            hud_cfg = cfg.optical_hud.model_dump(mode="json")
            snap = get_vision_monitor().get_snapshot(
                since_seq=since_seq,
                since_cmd_seq=since_cmd_seq,
                max_events=max(80, int(hud_cfg.get("max_log_lines", 80) or 80)),
                hud_cfg=hud_cfg,
            )
            snap["vision_enabled"] = bool(cfg.enabled)
            snap["shutter_open"] = bool(cfg.optical_privacy.shutter_open)
            snap["live_enabled"] = bool(cfg.live_vision.enabled)
            snap["reactivity_profile"] = str(getattr(cfg.live_vision, "reactivity_profile", "balanced") or "balanced")
            snap["ignored_zones"] = _serialize_ignored_zones(cfg)
            snap["tripwires"] = _serialize_tripwires(cfg)
            snap["tripwire_status"] = _tripwire_status_dict(cfg)
            return jsonify(snap)
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/monitor/clear", methods=["POST"])
    @login_required
    def api_vision_core_monitor_clear():
        try:
            get_vision_monitor().clear()
            return jsonify({"ok": True})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/monitor/stream", methods=["GET"])
    @login_required
    def api_vision_core_monitor_stream():
        svc = _vc_main.get_vision_core()
        mon = get_vision_monitor()
        try:
            start_seq = int(request.args.get("since_seq", 0) or 0)
        except Exception:
            start_seq = 0

        def _gen():
            last_sent = max(0, start_seq - 1)
            last_cmd_seq = mon.get_cmd_seq()
            cfg = svc.get_config()
            hud_cfg = cfg.optical_hud.model_dump(mode="json")
            init_snap = mon.get_snapshot(
                since_seq=0,
                since_cmd_seq=last_cmd_seq,
                max_events=max(80, int(hud_cfg.get("max_log_lines", 80) or 80)),
                hud_cfg=hud_cfg,
            )
            init_snap["vision_enabled"] = bool(cfg.enabled)
            init_snap["shutter_open"] = bool(cfg.optical_privacy.shutter_open)
            init_snap["live_enabled"] = bool(cfg.live_vision.enabled)
            init_snap["reactivity_profile"] = str(getattr(cfg.live_vision, "reactivity_profile", "balanced") or "balanced")
            init_snap["ignored_zones"] = _serialize_ignored_zones(cfg)
            init_snap["tripwires"] = _serialize_tripwires(cfg)
            init_snap["tripwire_status"] = _tripwire_status_dict(cfg)
            last_sent = int(init_snap.get("seq", 0))
            last_cmd_seq = int(init_snap.get("cmd_seq", last_cmd_seq))
            yield f"data: {json.dumps(init_snap)}\n\n"

            while True:
                cur_seq = mon.wait_for_update(last_sent, timeout_sec=10.0)
                if cur_seq > last_sent:
                    cfg_now = svc.get_config()
                    hud_now = cfg_now.optical_hud.model_dump(mode="json")
                    delta = mon.get_snapshot(
                        since_seq=last_sent,
                        since_cmd_seq=last_cmd_seq,
                        max_events=max(80, int(hud_now.get("max_log_lines", 80) or 80)),
                        hud_cfg=hud_now,
                    )
                    delta["vision_enabled"] = bool(cfg_now.enabled)
                    delta["shutter_open"] = bool(cfg_now.optical_privacy.shutter_open)
                    delta["live_enabled"] = bool(cfg_now.live_vision.enabled)
                    delta["reactivity_profile"] = str(getattr(cfg_now.live_vision, "reactivity_profile", "balanced") or "balanced")
                    delta["ignored_zones"] = _serialize_ignored_zones(cfg_now)
                    delta["tripwires"] = _serialize_tripwires(cfg_now)
                    delta["tripwire_status"] = _tripwire_status_dict(cfg_now)
                    last_sent = int(delta.get("seq", cur_seq))
                    last_cmd_seq = int(delta.get("cmd_seq", last_cmd_seq))
                    yield f"data: {json.dumps(delta)}\n\n"
                else:
                    yield ": keepalive\n\n"

        return Response(
            stream_with_context(_gen()),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    def _sanitize_polygon(raw_poly) -> list:
        if not isinstance(raw_poly, (list, tuple)) or len(raw_poly) < 3:
            return []
        pts = []
        for pt in raw_poly[:48]:
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                px = max(0.0, min(1.0, float(pt[0])))
                py = max(0.0, min(1.0, float(pt[1])))
                pts.append([round(px, 4), round(py, 4)])
        return pts if len(pts) >= 3 else []

    def _bbox_from_polygon(poly: list) -> list:
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        x1, x2 = min(xs), max(xs)
        y1, y2 = min(ys), max(ys)
        return [
            round(x1, 4),
            round(y1, 4),
            round(max(0.02, min(1.0 - x1, x2 - x1)), 4),
            round(max(0.02, min(1.0 - y1, y2 - y1)), 4),
        ]

    @app.route("/api/ext/vision_core/ignored-zones/add", methods=["POST"])
    @login_required
    def api_vision_core_ignored_zone_add():
        try:
            body = request.get_json(silent=True) or {}
            poly = _sanitize_polygon(body.get("polygon"))
            raw_bbox = body.get("norm_bbox")
            if poly and (not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4):
                raw_bbox = _bbox_from_polygon(poly)
            if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4:
                return jsonify({"ok": False, "error": "norm_bbox [x, y, w, h] or polygon is required."}), 400
            nx, ny, nw, nh = [float(v) for v in raw_bbox]
            nx = max(0.0, min(0.98, nx))
            ny = max(0.0, min(0.98, ny))
            nw = max(0.02, min(1.0 - nx, nw))
            nh = max(0.02, min(1.0 - ny, nh))

            label = str(body.get("label") or "False Positive Zone").strip()[:120] or "False Positive Zone"
            camera_id = str(body.get("camera_id") or "").strip()[:64]
            zone_id = str(body.get("id") or f"iz_{uuid.uuid4().hex[:8]}").strip()[:64]
            new_zone = {
                "id": zone_id,
                "camera_id": camera_id,
                "label": label,
                "norm_bbox": [round(nx, 4), round(ny, 4), round(nw, 4), round(nh, 4)],
                "polygon": poly,
                "privacy_blur": bool(body.get("privacy_blur", False)),
                "ignore_faces": bool(body.get("ignore_faces", True)),
                "ignore_objects": bool(body.get("ignore_objects", True)),
                "ignore_motion": bool(body.get("ignore_motion", True)),
            }

            svc = _vc_main.get_vision_core()
            cfg = svc.get_config(force_reload=True)
            zones = [z for z in _serialize_ignored_zones(cfg) if z.get("id") != zone_id]
            zones.append(new_zone)

            ok = _vc_main.update_vision_core_sections({"camera_hub": {"ignored_zones": zones}})
            if not ok:
                return jsonify({"ok": False, "error": "Failed to persist ignored zone in vision.yaml"}), 500
            svc.sync_from_config()
            updated_cfg = svc.get_config(force_reload=True)
            serialized = _serialize_ignored_zones(updated_cfg)
            get_vision_monitor().push_system_notice(
                kind="MASK",
                severity="info",
                title=f"Masked zone added: {label}",
                detail=f"{'contour ' + str(len(poly)) + 'pts · ' if poly else ''}bbox=[{new_zone['norm_bbox'][0]:.2f},{new_zone['norm_bbox'][1]:.2f},{new_zone['norm_bbox'][2]:.2f},{new_zone['norm_bbox'][3]:.2f}]",
                camera_id=camera_id,
            )
            return jsonify({"ok": True, "zone": new_zone, "ignored_zones": serialized})
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] ignored-zone add error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/ignored-zones/<zone_id>", methods=["PUT", "PATCH"])
    @login_required
    def api_vision_core_ignored_zone_update(zone_id):
        """Update position, size, polygon vertices, label, or privacy_blur of an existing masked zone."""
        try:
            body = request.get_json(silent=True) or {}
            svc = _vc_main.get_vision_core()
            cfg = svc.get_config(force_reload=True)
            zones = _serialize_ignored_zones(cfg)
            target = next((z for z in zones if str(z.get("id") or "") == str(zone_id)), None)
            if not target:
                return jsonify({"ok": False, "error": "Ignored zone not found", "ignored_zones": zones}), 404

            if "polygon" in body:
                poly = _sanitize_polygon(body.get("polygon"))
                target["polygon"] = poly
                if poly and "norm_bbox" not in body:
                    target["norm_bbox"] = _bbox_from_polygon(poly)
            if "norm_bbox" in body and isinstance(body["norm_bbox"], (list, tuple)) and len(body["norm_bbox"]) == 4:
                nx, ny, nw, nh = [float(v) for v in body["norm_bbox"]]
                nx = max(0.0, min(0.98, nx))
                ny = max(0.0, min(0.98, ny))
                nw = max(0.02, min(1.0 - nx, nw))
                nh = max(0.02, min(1.0 - ny, nh))
                target["norm_bbox"] = [round(nx, 4), round(ny, 4), round(nw, 4), round(nh, 4)]
            if "label" in body and str(body["label"] or "").strip():
                target["label"] = str(body["label"]).strip()[:120]
            if "privacy_blur" in body:
                target["privacy_blur"] = bool(body["privacy_blur"])
            for fk in ("ignore_faces", "ignore_objects", "ignore_motion"):
                if fk in body:
                    target[fk] = bool(body[fk])

            ok = _vc_main.update_vision_core_sections({"camera_hub": {"ignored_zones": zones}})
            if not ok:
                return jsonify({"ok": False, "error": "Failed to persist updated zone"}), 500
            svc.sync_from_config()
            updated_cfg = svc.get_config(force_reload=True)
            serialized = _serialize_ignored_zones(updated_cfg)
            return jsonify({"ok": True, "zone": target, "ignored_zones": serialized})
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] ignored-zone update error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/ignored-zones/auto-detect", methods=["POST"])
    @login_required
    def api_vision_core_ignored_zone_auto_detect():
        """Smart OpenCV contour detector delegated to hecos.core.vision_core.contour_mask."""
        try:
            from hecos.core.vision_core.contour_mask import auto_detect_object_contour

            body = request.get_json(silent=True) or {}
            res = auto_detect_object_contour(
                image_b64=str(body.get("image_b64") or ""),
                nx=float(body.get("nx", 0.5)),
                ny=float(body.get("ny", 0.5)),
            )
            if not res.get("ok"):
                return jsonify(res), 400
            return jsonify(res)
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] auto-detect contour error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/tripwire/trigger", methods=["POST"])
    @login_required
    def api_vision_core_tripwire_trigger():
        """Emit a real Hecos event + HUD alert when a tracked target crosses a virtual Laser Tripwire."""
        try:
            body = request.get_json(silent=True) or {}
            target_label = str(body.get("target") or "Target").strip()[:80]
            cam_code = str(body.get("cam_code") or "CAM-01").strip()[:32]
            direction = str(body.get("direction") or "crossed").strip()[:24]
            cam_id = str(body.get("camera_id") or "")
            get_vision_monitor().record_tripwire_breach(
                tripwire_id=str(body.get("tripwire_id") or ""),
                tripwire_label=cam_code,
                target=target_label,
                direction=direction,
                camera_id=cam_id,
            )
            try:
                from hecos.core.events import emit
                emit(
                    "vision.tripwire.crossed",
                    {
                        "camera_code": cam_code,
                        "camera_id": cam_id,
                        "target": target_label,
                        "direction": direction,
                    },
                    source="VISION_TRIPWIRE",
                    severity="warning",
                )
            except Exception:
                pass
            return jsonify({"ok": True})
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] tripwire trigger error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/tripwires/set", methods=["POST"])
    @login_required
    def api_vision_core_tripwire_set():
        """Persist a server-side Laser Tripwire segment in vision.yaml so it runs 24/7."""
        try:
            from hecos.core.vision_core.tripwire import get_tripwire_evaluator, sanitize_point
            body = request.get_json(silent=True) or {}
            p1 = sanitize_point(body.get("p1"))
            p2 = sanitize_point(body.get("p2"))
            if not p1 or not p2:
                return jsonify({"ok": False, "error": "p1 and p2 normalized points [x, y] are required."}), 400
            camera_id = str(body.get("camera_id") or "").strip()[:64]
            label = str(body.get("label") or "Tripwire").strip()[:80] or "Tripwire"
            tw_id = str(body.get("id") or f"tw_{camera_id or 'main'}").strip()[:64]
            new_tw = {
                "id": tw_id,
                "camera_id": camera_id,
                "label": label,
                "p1": p1,
                "p2": p2,
                "enabled": bool(body.get("enabled", True)),
                "cooldown_sec": max(0.5, min(60.0, float(body.get("cooldown_sec", 3.5) or 3.5))),
                "watch_faces": bool(body.get("watch_faces", True)),
                "watch_objects": bool(body.get("watch_objects", True)),
                "watch_motion": bool(body.get("watch_motion", True)),
            }

            svc = _vc_main.get_vision_core()
            cfg = svc.get_config(force_reload=True)
            # Replace existing tripwire with same id OR same camera_id (1 active line per camera slot)
            tws = [
                tw for tw in _serialize_tripwires(cfg)
                if tw.get("id") != tw_id and str(tw.get("camera_id") or "").strip() != camera_id
            ]
            tws.append(new_tw)
            ok = _vc_main.update_vision_core_sections({"camera_hub": {"tripwires": tws}})
            if not ok:
                return jsonify({"ok": False, "error": "Failed to persist tripwire in vision.yaml"}), 500
            get_tripwire_evaluator().reset(tw_id)
            svc.sync_from_config()
            updated_cfg = svc.get_config(force_reload=True)
            status = _tripwire_status_dict(updated_cfg)
            get_vision_monitor().push_system_notice(
                kind="TRIPWIRE",
                severity="info",
                title=f"Laser Tripwire armed: {label}",
                detail=f"status={status.get('reason')} · p1={p1} -> p2={p2}",
                camera_id=camera_id,
            )
            return jsonify({
                "ok": True,
                "tripwire": new_tw,
                "tripwires": _serialize_tripwires(updated_cfg),
                "tripwire_status": status,
            })
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] tripwire set error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/tripwires/<tripwire_id>", methods=["DELETE"])
    @login_required
    def api_vision_core_tripwire_delete(tripwire_id):
        try:
            from hecos.core.vision_core.tripwire import get_tripwire_evaluator
            svc = _vc_main.get_vision_core()
            cfg = svc.get_config(force_reload=True)
            tws = _serialize_tripwires(cfg)
            removed = [tw for tw in tws if str(tw.get("id") or "") == str(tripwire_id)]
            remaining = [tw for tw in tws if str(tw.get("id") or "") != str(tripwire_id)]
            if not removed:
                return jsonify({"ok": False, "error": "Tripwire not found", "tripwires": tws}), 404
            ok = _vc_main.update_vision_core_sections({"camera_hub": {"tripwires": remaining}})
            if not ok:
                return jsonify({"ok": False, "error": "Failed to remove tripwire from vision.yaml"}), 500
            get_tripwire_evaluator().reset(tripwire_id)
            svc.sync_from_config()
            updated_cfg = svc.get_config(force_reload=True)
            status = _tripwire_status_dict(updated_cfg)
            get_vision_monitor().push_system_notice(
                kind="TRIPWIRE",
                severity="info",
                title=f"Laser Tripwire removed: {removed[0].get('label', tripwire_id)}",
                detail=f"Remaining tripwires: {len(remaining)}",
            )
            return jsonify({
                "ok": True,
                "deleted": tripwire_id,
                "tripwires": _serialize_tripwires(updated_cfg),
                "tripwire_status": status,
            })
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] tripwire delete error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/tripwires/clear", methods=["POST"])
    @login_required
    def api_vision_core_tripwire_clear():
        try:
            from hecos.core.vision_core.tripwire import get_tripwire_evaluator
            body = request.get_json(silent=True) or {}
            cam_filter = body.get("camera_id")
            svc = _vc_main.get_vision_core()
            cfg = svc.get_config(force_reload=True)
            if cam_filter is not None and str(cam_filter).strip():
                cam_id = str(cam_filter).strip()
                remaining = [tw for tw in _serialize_tripwires(cfg) if str(tw.get("camera_id") or "").strip() != cam_id]
            else:
                remaining = []
            ok = _vc_main.update_vision_core_sections({"camera_hub": {"tripwires": remaining}})
            if not ok:
                return jsonify({"ok": False, "error": "Failed to clear tripwires in vision.yaml"}), 500
            get_tripwire_evaluator().reset()
            svc.sync_from_config()
            updated_cfg = svc.get_config(force_reload=True)
            return jsonify({
                "ok": True,
                "tripwires": _serialize_tripwires(updated_cfg),
                "tripwire_status": _tripwire_status_dict(updated_cfg),
            })
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] tripwire clear error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/ignored-zones/<zone_id>", methods=["DELETE"])
    @login_required
    def api_vision_core_ignored_zone_delete(zone_id):
        try:
            svc = _vc_main.get_vision_core()
            cfg = svc.get_config(force_reload=True)
            zones = _serialize_ignored_zones(cfg)
            removed = [z for z in zones if str(z.get("id") or "") == str(zone_id)]
            remaining = [z for z in zones if str(z.get("id") or "") != str(zone_id)]
            if not removed:
                return jsonify({"ok": False, "error": "Ignored zone not found", "ignored_zones": zones}), 404
            ok = _vc_main.update_vision_core_sections({"camera_hub": {"ignored_zones": remaining}})
            if not ok:
                return jsonify({"ok": False, "error": "Failed to update vision.yaml"}), 500
            svc.sync_from_config()
            updated_cfg = svc.get_config(force_reload=True)
            serialized = _serialize_ignored_zones(updated_cfg)
            get_vision_monitor().push_system_notice(
                kind="MASK",
                severity="info",
                title=f"Masked zone removed: {removed[0].get('label', zone_id)}",
                detail=f"Remaining zones: {len(serialized)}",
            )
            return jsonify({"ok": True, "deleted": zone_id, "ignored_zones": serialized})
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] ignored-zone delete error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/ignored-zones/clear", methods=["POST"])
    @login_required
    def api_vision_core_ignored_zone_clear():
        try:
            svc = _vc_main.get_vision_core()
            ok = _vc_main.update_vision_core_sections({"camera_hub": {"ignored_zones": []}})
            if not ok:
                return jsonify({"ok": False, "error": "Failed to clear ignored zones in vision.yaml"}), 500
            svc.sync_from_config()
            get_vision_monitor().push_system_notice(
                kind="MASK",
                severity="info",
                title="All masked zones cleared",
                detail="All webcam false-positive masks removed",
            )
            return jsonify({"ok": True, "ignored_zones": []})
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] ignored-zone clear error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/widget-command", methods=["POST"])
    @login_required
    def api_vision_core_widget_command():
        try:
            body = request.get_json(silent=True) or {}
            action = str(body.get("action") or "").strip()
            if not action:
                return jsonify({"ok": False, "error": "action is required"}), 400
            params = body.get("params") if isinstance(body.get("params"), dict) else {}
            target = str(body.get("target") or "").strip()
            timeout_sec = float(body.get("timeout_sec", 1.6) or 1.6)
            res = get_vision_monitor().enqueue_widget_command(
                action=action,
                params=params,
                target=target,
                timeout_sec=min(5.0, max(0.0, timeout_sec)),
            )
            return jsonify(res)
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/widget-command/ack", methods=["POST"])
    @login_required
    def api_vision_core_widget_command_ack():
        try:
            body = request.get_json(silent=True) or {}
            cmd_id = str(body.get("cmd_id") or "").strip()
            recorded = get_vision_monitor().record_widget_command_ack(
                cmd_id,
                ok=bool(body.get("ok", True)),
                message=str(body.get("message") or ""),
                data=body.get("data") if isinstance(body.get("data"), dict) else None,
                state=body.get("state") if isinstance(body.get("state"), dict) else None,
                widget_instance=str(body.get("widget_instance") or ""),
            )
            return jsonify({"ok": True, "matched": recorded})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/widget-state", methods=["GET", "POST"])
    @login_required
    def api_vision_core_widget_state():
        mon = get_vision_monitor()
        if request.method == "POST":
            body = request.get_json(silent=True) or {}
            inst = str(body.get("widget_instance") or body.get("instance") or "").strip()
            state = body.get("state") if isinstance(body.get("state"), dict) else {}
            if inst and state:
                mon.update_widget_state(inst, state)
            return jsonify({"ok": True})
        return jsonify({"ok": True, "widget_states": mon.get_widget_states()})

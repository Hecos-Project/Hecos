"""
hecos/modules/web_ui/extensions/vision_core/routes_tripwires.py
REST endpoints for server-side virtual Laser Tripwires (trigger, set, delete, clear).
"""
from __future__ import annotations

from flask import jsonify, request
from flask_login import login_required

from hecos.core.logging import logger
from hecos.core.vision_core.monitor import get_vision_monitor


def serialize_tripwires(cfg_obj) -> list:
    return [tw.model_dump(mode="json") for tw in (getattr(cfg_obj.camera_hub, "tripwires", None) or [])]


def tripwire_status_dict(cfg_obj) -> dict:
    from hecos.core.vision_core.identity import is_object_model_ready, models_ready
    from hecos.core.vision_core.tripwire import build_tripwire_cooldown_status, build_tripwire_status
    st = build_tripwire_status(
        cfg_obj,
        yolo_ready=bool(is_object_model_ready("yolov8n")),
        faces_ready=bool(models_ready()),
    )
    tripwires = list(getattr(getattr(cfg_obj, "camera_hub", None), "tripwires", None) or [])
    st.update(build_tripwire_cooldown_status(tripwires))
    return st


def init_vision_tripwire_routes(app) -> None:
    import hecos.modules.web_ui.extensions.vision_core.main as _vc_main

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
            tws = [
                tw for tw in serialize_tripwires(cfg)
                if tw.get("id") != tw_id and str(tw.get("camera_id") or "").strip() != camera_id
            ]
            tws.append(new_tw)
            ok = _vc_main.update_vision_core_sections({"camera_hub": {"tripwires": tws}})
            if not ok:
                return jsonify({"ok": False, "error": "Failed to persist tripwire in vision.yaml"}), 500
            get_tripwire_evaluator().reset(tw_id)
            svc.sync_from_config()
            updated_cfg = svc.get_config(force_reload=True)
            status = tripwire_status_dict(updated_cfg)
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
                "tripwires": serialize_tripwires(updated_cfg),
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
            tws = serialize_tripwires(cfg)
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
            status = tripwire_status_dict(updated_cfg)
            get_vision_monitor().push_system_notice(
                kind="TRIPWIRE",
                severity="info",
                title=f"Laser Tripwire removed: {removed[0].get('label', tripwire_id)}",
                detail=f"Remaining tripwires: {len(remaining)}",
            )
            return jsonify({
                "ok": True,
                "deleted": tripwire_id,
                "tripwires": serialize_tripwires(updated_cfg),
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
                remaining = [tw for tw in serialize_tripwires(cfg) if str(tw.get("camera_id") or "").strip() != cam_id]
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
                "tripwires": serialize_tripwires(updated_cfg),
                "tripwire_status": tripwire_status_dict(updated_cfg),
            })
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] tripwire clear error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

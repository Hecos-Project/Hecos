"""
hecos/modules/web_ui/extensions/vision_core/routes_zones.py
REST endpoints for False-Positive Ignored / Masked Zones (rectangles, polygons, auto-contour).
"""
from __future__ import annotations

import uuid
from flask import jsonify, request
from flask_login import login_required

from hecos.core.logging import logger
from hecos.core.vision_core.monitor import get_vision_monitor


def serialize_ignored_zones(cfg_obj) -> list:
    return [z.model_dump(mode="json") for z in (getattr(cfg_obj.camera_hub, "ignored_zones", None) or [])]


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


def init_vision_zone_routes(app) -> None:
    import hecos.modules.web_ui.extensions.vision_core.main as _vc_main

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
            zones = [z for z in serialize_ignored_zones(cfg) if z.get("id") != zone_id]
            zones.append(new_zone)

            ok = _vc_main.update_vision_core_sections({"camera_hub": {"ignored_zones": zones}})
            if not ok:
                return jsonify({"ok": False, "error": "Failed to persist ignored zone in vision.yaml"}), 500
            svc.sync_from_config()
            updated_cfg = svc.get_config(force_reload=True)
            serialized = serialize_ignored_zones(updated_cfg)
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
            zones = serialize_ignored_zones(cfg)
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
            serialized = serialize_ignored_zones(updated_cfg)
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

    @app.route("/api/ext/vision_core/ignored-zones/<zone_id>", methods=["DELETE"])
    @login_required
    def api_vision_core_ignored_zone_delete(zone_id):
        try:
            svc = _vc_main.get_vision_core()
            cfg = svc.get_config(force_reload=True)
            zones = serialize_ignored_zones(cfg)
            removed = [z for z in zones if str(z.get("id") or "") == str(zone_id)]
            remaining = [z for z in zones if str(z.get("id") or "") != str(zone_id)]
            if not removed:
                return jsonify({"ok": False, "error": "Ignored zone not found", "ignored_zones": zones}), 404
            ok = _vc_main.update_vision_core_sections({"camera_hub": {"ignored_zones": remaining}})
            if not ok:
                return jsonify({"ok": False, "error": "Failed to update vision.yaml"}), 500
            svc.sync_from_config()
            updated_cfg = svc.get_config(force_reload=True)
            serialized = serialize_ignored_zones(updated_cfg)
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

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


def init_vision_monitor_routes(app) -> None:
    import hecos.modules.web_ui.extensions.vision_core.main as _vc_main

    @app.route("/api/ext/vision_core/monitor/snapshot", methods=["GET"])
    @login_required
    def api_vision_core_monitor_snapshot():
        try:
            svc = _vc_main.get_vision_core()
            cfg = svc.get_config()
            since_seq = int(request.args.get("since_seq", 0) or 0)
            hud_cfg = cfg.optical_hud.model_dump(mode="json")
            snap = get_vision_monitor().get_snapshot(
                since_seq=since_seq,
                max_events=int(hud_cfg.get("max_log_lines", 16) or 16),
                hud_cfg=hud_cfg,
            )
            snap["vision_enabled"] = bool(cfg.enabled)
            snap["shutter_open"] = bool(cfg.optical_privacy.shutter_open)
            snap["live_enabled"] = bool(cfg.live_vision.enabled)
            snap["reactivity_profile"] = str(getattr(cfg.live_vision, "reactivity_profile", "balanced") or "balanced")
            snap["ignored_zones"] = _serialize_ignored_zones(cfg)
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
            cfg = svc.get_config()
            hud_cfg = cfg.optical_hud.model_dump(mode="json")
            init_snap = mon.get_snapshot(
                since_seq=0,
                max_events=int(hud_cfg.get("max_log_lines", 16) or 16),
                hud_cfg=hud_cfg,
            )
            init_snap["vision_enabled"] = bool(cfg.enabled)
            init_snap["shutter_open"] = bool(cfg.optical_privacy.shutter_open)
            init_snap["live_enabled"] = bool(cfg.live_vision.enabled)
            init_snap["reactivity_profile"] = str(getattr(cfg.live_vision, "reactivity_profile", "balanced") or "balanced")
            init_snap["ignored_zones"] = _serialize_ignored_zones(cfg)
            last_sent = int(init_snap.get("seq", 0))
            yield f"data: {json.dumps(init_snap)}\n\n"

            while True:
                cur_seq = mon.wait_for_update(last_sent, timeout_sec=10.0)
                if cur_seq > last_sent:
                    cfg_now = svc.get_config()
                    hud_now = cfg_now.optical_hud.model_dump(mode="json")
                    delta = mon.get_snapshot(
                        since_seq=last_sent,
                        max_events=int(hud_now.get("max_log_lines", 16) or 16),
                        hud_cfg=hud_now,
                    )
                    delta["vision_enabled"] = bool(cfg_now.enabled)
                    delta["shutter_open"] = bool(cfg_now.optical_privacy.shutter_open)
                    delta["live_enabled"] = bool(cfg_now.live_vision.enabled)
                    delta["reactivity_profile"] = str(getattr(cfg_now.live_vision, "reactivity_profile", "balanced") or "balanced")
                    delta["ignored_zones"] = _serialize_ignored_zones(cfg_now)
                    last_sent = int(delta.get("seq", cur_seq))
                    yield f"data: {json.dumps(delta)}\n\n"
                else:
                    yield ": keepalive\n\n"

        return Response(
            stream_with_context(_gen()),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.route("/api/ext/vision_core/ignored-zones/add", methods=["POST"])
    @login_required
    def api_vision_core_ignored_zone_add():
        try:
            body = request.get_json(silent=True) or {}
            raw_bbox = body.get("norm_bbox")
            if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4:
                return jsonify({"ok": False, "error": "norm_bbox [x, y, w, h] is required."}), 400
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
                detail=f"bbox=[{new_zone['norm_bbox'][0]:.2f},{new_zone['norm_bbox'][1]:.2f},{new_zone['norm_bbox'][2]:.2f},{new_zone['norm_bbox'][3]:.2f}]",
                camera_id=camera_id,
            )
            return jsonify({"ok": True, "zone": new_zone, "ignored_zones": serialized})
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] ignored-zone add error: {exc}")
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

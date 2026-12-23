"""
hecos/modules/web_ui/extensions/vision_core/routes_episodes.py
Thin REST endpoints for Episode / Watch Mode (runs natively inside LiveVisionWatcher):
  - GET  /api/ext/vision_core/episodes/status
  - POST /api/ext/vision_core/episodes/toggle
  - POST /api/ext/vision_core/episodes/start
  - POST /api/ext/vision_core/episodes/stop
"""
from __future__ import annotations

from flask import jsonify, request, send_file
from flask_login import login_required

from hecos.core.logging import logger
from hecos.core.vision_core.config.store import is_incognito
from hecos.core.vision_core.scene.episode_frames import get_episode_frame_path


def _start_watch_on_service(svc, *, topic: str = "", camera_id: str = "") -> dict:
    cfg = svc.get_config(force_reload=True)
    ep_cfg = getattr(cfg, "episodes", None)
    if ep_cfg is not None and not bool(getattr(ep_cfg, "enabled", True)):
        return {"ok": False, "error": "Episode / Watch Mode is disabled in Vision Core settings."}
    if cfg.optical_privacy.pause_in_incognito and is_incognito():
        return {"ok": False, "error": "Cannot start Watch Mode while Incognito is active."}

    eff_cam = str(camera_id or cfg.camera_hub.active_camera_id or "usb_0").strip()
    was_live = bool(cfg.live_vision.enabled and cfg.optical_privacy.shutter_open)
    if not was_live:
        res_live = svc.set_live_vision_enabled(True, open_shutter=True)
        if not res_live.get("ok"):
            return res_live
    else:
        svc.sync_from_config()

    st = svc.episodes.start_episode(
        trigger="manual",
        topic=topic,
        camera_id=eff_cam,
        temp_live_enabled=not was_live,
    )
    return {"ok": True, "action": "started", "temp_live_enabled": not was_live, **st}


def _stop_watch_on_service(svc, *, reason: str = "manual_stop") -> dict:
    res = svc.episodes.stop_episode(reason=reason)
    if res.get("ok") and res.get("delivery_mode") == "chat_message":
        # Push a lightweight live chat refresh event if a Chat tab is currently open
        try:
            from hecos.modules.web_ui.server import get_state_manager
            sm = get_state_manager()
            if sm is not None:
                sm.add_event("vision_episode_completed", {
                    "episode_id": res["episode"]["id"],
                    "delivery_mode": res["delivery_mode"],
                    "summary": res["episode"]["summary"],
                    "formatted_message": res.get("formatted_message", ""),
                })
        except Exception:
            pass
    return res


def init_vision_episode_routes(app) -> None:
    import hecos.modules.web_ui.extensions.vision_core.main as _vc_main

    @app.route("/api/ext/vision_core/episodes/status", methods=["GET"])
    @login_required
    def api_vision_core_episodes_status():
        try:
            svc = _vc_main.get_vision_core()
            cfg = svc.get_config()
            ep_cfg = getattr(cfg, "episodes", None)
            return jsonify({
                "ok": True,
                **svc.episodes.get_status(),
                "config": ep_cfg.model_dump(mode="json") if ep_cfg else {},
            })
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] episodes/status error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/episodes/start", methods=["POST"])
    @login_required
    def api_vision_core_episodes_start():
        try:
            body = request.get_json(silent=True) or {}
            svc = _vc_main.get_vision_core()
            out = _start_watch_on_service(
                svc,
                topic=str(body.get("topic") or "").strip(),
                camera_id=str(body.get("camera_id") or "").strip(),
            )
            return jsonify(out), (200 if out.get("ok") else 409)
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] episodes/start error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/episodes/stop", methods=["POST"])
    @login_required
    def api_vision_core_episodes_stop():
        try:
            body = request.get_json(silent=True) or {}
            svc = _vc_main.get_vision_core()
            out = _stop_watch_on_service(svc, reason=str(body.get("reason") or "manual_stop"))
            return jsonify(out), (200 if out.get("ok") else 409)
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] episodes/stop error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/episodes/toggle", methods=["POST"])
    @login_required
    def api_vision_core_episodes_toggle():
        try:
            body = request.get_json(silent=True) or {}
            svc = _vc_main.get_vision_core()
            if svc.episodes.is_watching():
                out = _stop_watch_on_service(svc, reason="manual_toggle_stop")
                out["action"] = "stopped"
                return jsonify(out), (200 if out.get("ok") else 409)
            out = _start_watch_on_service(
                svc,
                topic=str(body.get("topic") or "").strip(),
                camera_id=str(body.get("camera_id") or "").strip(),
            )
            return jsonify(out), (200 if out.get("ok") else 409)
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] episodes/toggle error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/episodes/<episode_id>/frames/<filename>", methods=["GET"])
    @login_required
    def api_vision_core_episode_frame(episode_id: str, filename: str):
        fpath = get_episode_frame_path(episode_id, filename)
        if not fpath:
            return jsonify({"ok": False, "error": "Frame not found"}), 404
        return send_file(fpath, mimetype="image/jpeg", max_age=86400)

"""
hecos/modules/web_ui/extensions/vision_core/main.py
Self-contained WebUI extension exposing shared Vision Core REST APIs, static JS/CSS
mounted inside Multimodal Perception (#tab-vision), Browser Frame Relay, Face Vault CRUD,
1-click ONNX model download, and opt-in Face Login authentication.
"""
from __future__ import annotations

import base64
import json
import os
import threading
from flask import Response, jsonify, request, send_from_directory, stream_with_context
from flask_login import current_user, login_required, login_user

from hecos.core.logging import logger
from hecos.core.vision_core import (
    download_face_models,
    get_browser_relay,
    get_models_status,
    get_vision_core,
    list_all_cameras,
    start_vision_core,
    update_vision_core_sections,
)
from hecos.core.vision_core.monitor import get_vision_monitor


def _list_auth_users() -> list:
    """Return lightweight list of AuthManager users so Face Vault profiles can link to accounts."""
    try:
        from hecos.core.auth.auth_manager import auth_mgr
        users = auth_mgr.list_users() if hasattr(auth_mgr, "list_users") else []
        out = []
        for u in users or []:
            if isinstance(u, dict):
                out.append({
                    "username": u.get("username", ""),
                    "display_name": u.get("display_name") or u.get("username", ""),
                    "role": u.get("role", "guest"),
                })
        if out:
            return out
        # Fallback query directly on users.db if list_users() signature differs
        with auth_mgr._get_connection() as conn:
            rows = conn.execute("SELECT username, display_name, role FROM users ORDER BY username ASC").fetchall()
            return [{"username": r[0], "display_name": r[1] or r[0], "role": r[2]} for r in rows]
    except Exception as exc:
        logger.debug(f"[Ext:VisionCore] Could not enumerate auth users: {exc}")
        return [{"username": "admin", "display_name": "Admin", "role": "admin"}]


def init_routes(app):
    """Auto-discovered by WebUI ExtensionLoader (eager_load=true)."""
    ext_dir = os.path.dirname(os.path.abspath(__file__))
    static_dir = os.path.join(ext_dir, "static")

    try:
        start_vision_core()
    except Exception as exc:
        logger.error(f"[Ext:VisionCore] Failed initializing VisionCoreService: {exc}")

    @app.route("/ext/vision_core/static/<path:filename>")
    def vision_core_static(filename):
        return send_from_directory(static_dir, filename)

    @app.route("/api/ext/vision_core/config", methods=["GET"])
    @login_required
    def api_vision_core_get_config():
        try:
            svc = get_vision_core()
            cfg = svc.get_config(force_reload=True)
            probe = request.args.get("probe", "0").lower() in ("1", "true", "yes")
            return jsonify({
                "ok": True,
                "config": cfg.model_dump(mode="json"),
                "status": svc.get_status(probe_cameras=probe),
                "profiles": svc.vault.list_profiles(),
                "users": _list_auth_users(),
            })
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] GET config error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/config", methods=["POST"])
    @login_required
    def api_vision_core_save_config():
        try:
            payload = request.get_json(force=True) or {}
            if not isinstance(payload, dict):
                return jsonify({"ok": False, "error": "Invalid JSON payload"}), 400
            saved = update_vision_core_sections(payload)
            svc = get_vision_core()
            svc.sync_from_config()
            return jsonify({
                "ok": True,
                "config": saved.model_dump(mode="json"),
                "status": svc.get_status(probe_cameras=False),
            })
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] POST config error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/vision_core/toggle", methods=["POST"])
    @login_required
    def api_vision_core_toggle():
        try:
            body = request.get_json(force=True) or {}
            enabled = bool(body.get("enabled", True))
            saved = update_vision_core_sections({"enabled": enabled})
            svc = get_vision_core()
            if enabled:
                svc.sync_from_config()
                logger.info("[Ext:VisionCore] Visual Perception ENABLED via Core System toggle.")
            else:
                svc.stop()
                logger.info("[Ext:VisionCore] Visual Perception DISABLED via Core System toggle — stopped.")
            return jsonify({
                "ok": True,
                "enabled": bool(saved.enabled),
                "status": svc.get_status(probe_cameras=False),
            })
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] POST toggle error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/vision_core/cameras", methods=["GET"])
    @login_required
    def api_vision_core_cameras():
        try:
            svc = get_vision_core()
            probe = request.args.get("probe", "1").lower() in ("1", "true", "yes")
            force = request.args.get("force", "0").lower() in ("1", "true", "yes")
            cams = list_all_cameras(svc.get_config().camera_hub, probe_hardware=probe, force_refresh=force)
            return jsonify({"ok": True, "cameras": cams, "browser_relay": get_browser_relay().get_status()})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/test-capture", methods=["POST"])
    @login_required
    def api_vision_core_test_capture():
        try:
            body = request.get_json(silent=True) or {}
            cam_id = body.get("camera_id")
            save_disk = bool(body.get("save_to_snapshots", False))
            svc = get_vision_core()
            frame = svc.capture_frame(
                camera_id=cam_id,
                image_b64=body.get("image_b64"),
                explicit_user_action=True,
            )
            if frame is None:
                return jsonify({"ok": False, "error": "Camera frame unavailable. Check device connection or permissions."}), 400
            try:
                saved_path = ""
                if save_disk:
                    import time as _time
                    from hecos.core.constants import MEDIA_DIR
                    snap_dir = os.path.join(MEDIA_DIR, "snapshots")
                    os.makedirs(snap_dir, exist_ok=True)
                    fname = f"hecos_snap_{int(_time.time())}.jpg"
                    saved_path = os.path.join(snap_dir, fname)
                    with open(saved_path, "wb") as fh:
                        fh.write(frame.jpeg_bytes)
                    logger.info(f"[Ext:VisionCore] Explicit user snapshot saved -> {saved_path}")
                b64 = base64.b64encode(frame.jpeg_bytes).decode("utf-8")
                return jsonify({
                    "ok": True,
                    "data_url": f"data:image/jpeg;base64,{b64}",
                    "width": frame.width,
                    "height": frame.height,
                    "source_id": frame.source_id,
                    "source_kind": frame.source_kind,
                    "ram_only": not save_disk,
                    "saved_path": saved_path,
                })
            finally:
                frame.wipe()
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/frame-relay", methods=["POST"])
    @login_required
    def api_vision_core_frame_relay():
        try:
            svc = get_vision_core()
            if not svc.get_config().enabled:
                return jsonify({"ok": False, "disabled": True, "error": "Visual Perception is disabled."}), 200
            body = request.get_json(force=True) or {}
            img = body.get("image_b64") or body.get("data_url") or ""
            label = body.get("source_label") or "Browser Webcam"
            ok = get_browser_relay().push_base64(img, source_label=label)
            return jsonify({"ok": ok, "browser_relay": get_browser_relay().get_status()})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/vision_core/browser-claim", methods=["POST"])
    @login_required
    def api_vision_core_browser_claim():
        try:
            body = request.get_json(silent=True) or {}
            claiming = body.get("claiming", True)
            relay = get_browser_relay()
            if claiming:
                relay.claim_camera(ttl_sec=float(body.get("ttl_sec") or 8.0))
            else:
                relay.release_claim()
            return jsonify({"ok": True, "claimed": relay.is_claimed()})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/vision_core/live/status", methods=["GET"])
    @login_required
    def api_vision_core_live_status():
        try:
            svc = get_vision_core()
            return jsonify({"ok": True, "live_vision": svc.live_watcher.get_status()})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/live/toggle", methods=["POST"])
    @login_required
    def api_vision_core_live_toggle():
        try:
            body = request.get_json(silent=True) or {}
            enabled = body.get("enabled", None)
            if enabled is not None:
                enabled = bool(enabled)
            profile = body.get("reactivity_profile")
            watched = body.get("watched_camera_ids")
            svc = get_vision_core()
            res = svc.set_live_vision_enabled(
                enabled=enabled,
                open_shutter=bool(body.get("open_shutter", True)),
                reactivity_profile=profile,
                watched_camera_ids=watched if isinstance(watched, list) else None,
            )
            return jsonify(res), (200 if res.get("ok") else 409)
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] live/toggle error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/live/profile", methods=["POST"])
    @login_required
    def api_vision_core_live_profile():
        try:
            body = request.get_json(force=True) or {}
            patch: dict = {"live_vision": {}}
            if body.get("reactivity_profile") in ("quiet", "balanced", "live"):
                patch["live_vision"]["reactivity_profile"] = body["reactivity_profile"]
            if isinstance(body.get("watched_camera_ids"), list):
                patch["live_vision"]["watched_camera_ids"] = [
                    str(x).strip() for x in body["watched_camera_ids"] if str(x).strip()
                ]
            if not patch["live_vision"]:
                return jsonify({"ok": False, "error": "No valid live_vision updates provided."}), 400
            update_vision_core_sections(patch)
            svc = get_vision_core()
            svc.sync_from_config()
            return jsonify({"ok": True, "live_vision": svc.live_watcher.get_status()})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    # ── Instant Optical Read (Preemptive Snap + Voice Readout) ───────────────

    @app.route("/api/ext/vision_core/instant-read", methods=["POST"])
    @login_required
    def api_vision_core_instant_read():
        """Stop active voice/LLM generation, snap 1 RAM-only frame, and read aloud what is shown."""
        try:
            from hecos.core.vision_core.instant_read import InstantOpticalReadService
            body = request.get_json(silent=True) or {}
            res = InstantOpticalReadService().execute(
                image_b64=body.get("image_b64") or body.get("data_url"),
                camera_id=body.get("camera_id"),
                focus_mode=body.get("focus_mode"),
                interrupt_active=body.get("interrupt_active"),
            )
            status_code = 200 if res.get("ok") else 400
            return jsonify(res), status_code
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] instant-read error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    # ── Optical Telemetry HUD & Real-Time Monitor Feed ────────────────────────

    @app.route("/api/ext/vision_core/monitor/snapshot", methods=["GET"])
    @login_required
    def api_vision_core_monitor_snapshot():
        try:
            svc = get_vision_core()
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
        svc = get_vision_core()
        mon = get_vision_monitor()
        try:
            start_seq = int(request.args.get("since_seq", 0) or 0)
        except Exception:
            start_seq = 0

        def _gen():
            last_sent = max(0, start_seq - 1)
            # Send immediate initial state snapshot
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
                    last_sent = int(delta.get("seq", cur_seq))
                    yield f"data: {json.dumps(delta)}\n\n"
                else:
                    yield ": keepalive\n\n"

        return Response(
            stream_with_context(_gen()),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.route("/api/ext/vision_core/models/status", methods=["GET"])
    @login_required
    def api_vision_core_models_status():
        return jsonify({"ok": True, "models": get_models_status()})

    @app.route("/api/ext/vision_core/models/download", methods=["POST"])
    @login_required
    def api_vision_core_models_download():
        try:
            st = get_models_status()
            if st.get("ready"):
                return jsonify({"ok": True, "already_ready": True, "models": st})
            if st.get("download", {}).get("downloading"):
                return jsonify({"ok": True, "started": False, "models": st})

            def _bg():
                res = download_face_models()
                if res.get("ok"):
                    try:
                        get_vision_core().sync_from_config()
                    except Exception:
                        pass

            threading.Thread(target=_bg, name="VisionModelsDownloader", daemon=True).start()
            return jsonify({"ok": True, "started": True, "models": get_models_status()})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/identities", methods=["GET"])
    @login_required
    def api_vision_core_list_identities():
        svc = get_vision_core()
        return jsonify({"ok": True, "profiles": svc.vault.list_profiles()})

    @app.route("/api/ext/vision_core/identities/profile", methods=["POST"])
    @login_required
    def api_vision_core_upsert_profile():
        try:
            body = request.get_json(force=True) or {}
            svc = get_vision_core()
            profile = svc.vault.upsert_profile(
                person_key=body.get("person_key") or body.get("display_name") or "",
                display_name=body.get("display_name") or body.get("person_key") or "Person",
                linked_username=body.get("linked_username") or "",
                relation=body.get("relation") or "guest",
                can_face_login=bool(body.get("can_face_login", False)),
                notes=body.get("notes") or "",
            )
            return jsonify({"ok": True, "profile": profile, "profiles": svc.vault.list_profiles()})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/vision_core/identities/enroll", methods=["POST"])
    @login_required
    def api_vision_core_enroll():
        try:
            body = request.get_json(force=True) or {}
            svc = get_vision_core()
            res = svc.enroll_face_sample(
                person_key=body.get("person_key") or body.get("display_name") or "",
                display_name=body.get("display_name") or body.get("person_key") or "Person",
                linked_username=body.get("linked_username") or "",
                relation=body.get("relation") or "guest",
                can_face_login=bool(body.get("can_face_login", False)),
                notes=body.get("notes") or "",
                sample_label=body.get("sample_label") or "angle",
                camera_id=body.get("camera_id"),
                image_b64=body.get("image_b64"),
                save_thumbnail=bool(body.get("save_thumbnail", True)),
            )
            res["profiles"] = svc.vault.list_profiles()
            return jsonify(res), (200 if res.get("ok") else 400)
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] Enroll error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/identities/<person_key>", methods=["DELETE"])
    @login_required
    def api_vision_core_delete_identity(person_key):
        svc = get_vision_core()
        deleted = svc.vault.delete_profile(person_key)
        return jsonify({"ok": True, "deleted": deleted, "profiles": svc.vault.list_profiles()})

    @app.route("/api/ext/vision_core/identities/samples/<int:sample_id>/thumb", methods=["GET"])
    @login_required
    def api_vision_core_sample_thumb(sample_id):
        svc = get_vision_core()
        raw = svc.vault.get_sample_thumb(sample_id)
        if not raw:
            return jsonify({"ok": False, "error": "Thumbnail not found"}), 404
        return Response(raw, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.route("/api/ext/vision_core/identities/<person_key>/samples/<int:sample_id>", methods=["DELETE"])
    @login_required
    def api_vision_core_delete_sample(person_key, sample_id):
        svc = get_vision_core()
        deleted = svc.vault.delete_sample(person_key, sample_id)
        return jsonify({"ok": True, "deleted": deleted, "profiles": svc.vault.list_profiles()})

    @app.route("/api/ext/vision_core/identities/<person_key>/clear-thumbs", methods=["POST"])
    @login_required
    def api_vision_core_clear_thumbs(person_key):
        svc = get_vision_core()
        cleared = svc.vault.clear_thumbnails(person_key)
        return jsonify({"ok": True, "cleared": cleared, "profiles": svc.vault.list_profiles()})

    @app.route("/api/ext/vision_core/identify", methods=["POST"])
    @login_required
    def api_vision_core_identify_now():
        try:
            body = request.get_json(silent=True) or {}
            svc = get_vision_core()
            logged_user = getattr(current_user, "username", "") if getattr(current_user, "is_authenticated", False) else ""
            res = svc.identify_now(
                camera_id=body.get("camera_id"),
                image_b64=body.get("image_b64"),
                logged_in_username=logged_user,
                explicit_user_action=True,
                update_tracker=True,
                emit_events=True,
            )
            return jsonify(res), (200 if res.get("ok") else 400)
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    # ── Pre-Auth Opt-In Face Login Endpoints (strictly gated) ─────────────────

    @app.route("/api/ext/vision_core/face-login/status", methods=["GET"])
    def api_vision_core_face_login_status():
        try:
            svc = get_vision_core()
            cfg = svc.get_config(force_reload=True)
            st = svc.get_status(probe_cameras=False)
            return jsonify({
                "ok": True,
                "available": bool(st.get("face_login_ready")),
                "require_liveness": bool(cfg.face_identity.face_login_require_liveness),
            })
        except Exception:
            return jsonify({"ok": True, "available": False, "require_liveness": True})

    @app.route("/api/ext/vision_core/face-login/authenticate", methods=["POST"])
    def api_vision_core_face_login_auth():
        try:
            body = request.get_json(silent=True) or {}
            frames = body.get("frames")
            if isinstance(frames, str):
                frames = [frames]
            remember = bool(body.get("remember", True))

            svc = get_vision_core()
            res = svc.verify_face_login(
                image_b64_frames=frames if isinstance(frames, list) and frames else None,
                camera_id=body.get("camera_id"),
            )
            if not res.get("ok"):
                return jsonify(res), 401

            from hecos.core.auth.auth_manager import auth_mgr
            user = auth_mgr.get_user_by_username(res["username"])
            if not user:
                return jsonify({"ok": False, "error": "Linked Hecos account not found."}), 401

            login_user(user, remember=remember)
            logger.info(f"[Ext:VisionCore] Biometric Face Login succeeded for '{user.username}'.")
            return jsonify({
                "ok": True,
                "username": user.username,
                "display_name": res.get("display_name") or user.username,
                "confidence": res.get("confidence", 0.0),
                "redirect": "/chat",
            })
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] Face Login error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

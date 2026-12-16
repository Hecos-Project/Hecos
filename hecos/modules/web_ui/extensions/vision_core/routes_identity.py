"""
hecos/modules/web_ui/extensions/vision_core/routes_identity.py
REST endpoints for Face Identity Vault CRUD, Enrollment, Snap Recognition, and Face Login.
"""
from __future__ import annotations

from flask import Response, jsonify, request
from flask_login import current_user, login_required, login_user

from hecos.core.logging import logger


def init_vision_identity_routes(app) -> None:
    import hecos.modules.web_ui.extensions.vision_core.main as _vc_main

    @app.route("/api/ext/vision_core/identities", methods=["GET"])
    @login_required
    def api_vision_core_list_identities():
        svc = _vc_main.get_vision_core()
        return jsonify({"ok": True, "profiles": svc.vault.list_profiles()})

    @app.route("/api/ext/vision_core/identities/profile", methods=["POST"])
    @login_required
    def api_vision_core_upsert_profile():
        try:
            body = request.get_json(force=True) or {}
            svc = _vc_main.get_vision_core()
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
            svc = _vc_main.get_vision_core()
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
        svc = _vc_main.get_vision_core()
        deleted = svc.vault.delete_profile(person_key)
        return jsonify({"ok": True, "deleted": deleted, "profiles": svc.vault.list_profiles()})

    @app.route("/api/ext/vision_core/identities/samples/<int:sample_id>/thumb", methods=["GET"])
    @login_required
    def api_vision_core_sample_thumb(sample_id):
        svc = _vc_main.get_vision_core()
        raw = svc.vault.get_sample_thumb(sample_id)
        if not raw:
            return jsonify({"ok": False, "error": "Thumbnail not found"}), 404
        return Response(raw, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.route("/api/ext/vision_core/identities/<person_key>/samples/<int:sample_id>", methods=["DELETE"])
    @login_required
    def api_vision_core_delete_sample(person_key, sample_id):
        svc = _vc_main.get_vision_core()
        deleted = svc.vault.delete_sample(person_key, sample_id)
        return jsonify({"ok": True, "deleted": deleted, "profiles": svc.vault.list_profiles()})

    @app.route("/api/ext/vision_core/identities/<person_key>/clear-thumbs", methods=["POST"])
    @login_required
    def api_vision_core_clear_thumbs(person_key):
        svc = _vc_main.get_vision_core()
        cleared = svc.vault.clear_thumbnails(person_key)
        return jsonify({"ok": True, "cleared": cleared, "profiles": svc.vault.list_profiles()})

    @app.route("/api/ext/vision_core/identify", methods=["POST"])
    @login_required
    def api_vision_core_identify_now():
        try:
            body = request.get_json(silent=True) or {}
            svc = _vc_main.get_vision_core()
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
            svc = _vc_main.get_vision_core()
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

            svc = _vc_main.get_vision_core()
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

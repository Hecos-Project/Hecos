"""
hecos/modules/web_ui/extensions/companion/routes_sounds.py
REST endpoints for the Proactive Companion `sound_cue` output channel:
dynamic asset listing, config persistence, live preview playback, and safe upload.
"""
from __future__ import annotations

from flask import jsonify, request, send_file
from flask_login import login_required

from hecos.core.logging import logger
from hecos.core.proactive import (
    CompanionConfig,
    load_companion_config,
    save_companion_config,
)
from hecos.core.proactive.sound_cues import (
    list_available_sounds,
    play_preview_sound_sync,
    resolve_sound_for_event,
    resolve_sound_path,
    save_uploaded_sound,
    stop_preview_sound,
)


def init_sound_routes(app) -> None:
    @app.route("/api/ext/companion/sounds", methods=["GET"])
    @login_required
    def api_companion_sounds_list():
        try:
            cfg = load_companion_config()
            return jsonify({
                "ok": True,
                "sounds": list_available_sounds(),
                "config": cfg.sound_cues.model_dump(mode="json"),
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET sounds error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/sounds/config", methods=["POST"])
    @login_required
    def api_companion_sounds_config():
        try:
            body = request.get_json(silent=True) or {}
            curr = load_companion_config()
            raw = curr.model_dump(mode="json")
            merged = dict(raw.get("sound_cues") or {})
            for k in ("enabled", "volume", "max_duration_sec", "default_sound", "respect_quiet_hours", "severity_sounds", "category_sounds"):
                if k in body:
                    merged[k] = body[k]
            raw["sound_cues"] = merged
            validated = CompanionConfig.model_validate(raw)
            if not save_companion_config(validated):
                return jsonify({"ok": False, "error": "Failed saving sound_cues config"}), 500
            return jsonify({"ok": True, "config": validated.sound_cues.model_dump(mode="json")})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST sounds/config error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/sounds/file/<path:filename>", methods=["GET"])
    @login_required
    def api_companion_sounds_file(filename: str):
        try:
            abs_path = resolve_sound_path(filename)
            if not abs_path:
                return jsonify({"ok": False, "error": f"Sound file not found: {filename}"}), 404
            return send_file(abs_path, conditional=True)
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET sounds/file error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/sounds/test", methods=["POST"])
    @login_required
    def api_companion_sounds_test():
        try:
            body = request.get_json(silent=True) or {}
            cfg = load_companion_config()
            raw_sound = str(body.get("sound_file") or "").strip()
            vol = float(body.get("volume") if body.get("volume") is not None else cfg.sound_cues.volume)
            if not raw_sound:
                raw_sound = resolve_sound_for_event(
                    category=str(body.get("category") or ""),
                    severity=str(body.get("severity") or "info"),
                    sound_cfg=cfg.sound_cues,
                ) or ""
            if not raw_sound or raw_sound.lower() in {"none", "mute", "muted", "off", "silent"}:
                return jsonify({"ok": False, "error": "No sound selected or sound is muted."}), 400
            if not resolve_sound_path(raw_sound):
                return jsonify({"ok": False, "error": f"Sound file not found: {raw_sound}"}), 404
            ok = play_preview_sound_sync(raw_sound, volume=vol)
            if not ok:
                return jsonify({"ok": False, "error": f"Could not play '{raw_sound}' on server audio device (check volume / logs)."}), 500
            return jsonify({"ok": True, "played": raw_sound})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST sounds/test error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/sounds/stop", methods=["POST"])
    @login_required
    def api_companion_sounds_stop():
        try:
            stopped = stop_preview_sound()
            return jsonify({"ok": True, "stopped": stopped})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST sounds/stop error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/sounds/upload", methods=["POST"])
    @login_required
    def api_companion_sounds_upload():
        try:
            f = request.files.get("file")
            if not f or not f.filename:
                return jsonify({"ok": False, "error": "Missing audio file."}), 400
            res = save_uploaded_sound(f.filename, f.read())
            if not res.get("ok"):
                return jsonify(res), 400
            res["sounds"] = list_available_sounds()
            return jsonify(res)
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST sounds/upload error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

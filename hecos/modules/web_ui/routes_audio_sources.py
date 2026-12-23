"""
hecos/modules/web_ui/routes_audio_sources.py
Thin Flask routes for Multi-Device Audio Input & Satellite Router:
  - GET    /api/audio/sources
  - POST   /api/audio/sources/active-local
  - POST   /api/audio/sources/device
  - DELETE /api/audio/sources/device/<source_id>
  - POST   /api/audio/sources/ingest
"""
from __future__ import annotations

from flask import jsonify, request


def register_audio_sources_routes(app, cfg_mgr, root_dir, logger, get_sm=None):
    """Register dynamic microphone selection, manual satellites, and unified ingest routes."""

    @app.route("/api/audio/sources", methods=["GET"])
    def api_audio_sources_list():
        try:
            from hecos.core.audio.sources import get_sources_registry
            return jsonify(get_sources_registry().get_status())
        except Exception as exc:
            logger.error(f"[WebUI] GET /api/audio/sources error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/sources/active-local", methods=["POST"])
    def api_audio_sources_set_active_local():
        try:
            from hecos.core.audio.sources import get_sources_registry
            data = request.get_json(silent=True) or {}
            device_id = str(data.get("device_id") or "default").strip()
            return jsonify(get_sources_registry().set_active_local_device(device_id))
        except Exception as exc:
            logger.error(f"[WebUI] POST /api/audio/sources/active-local error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/sources/device", methods=["POST"])
    def api_audio_sources_upsert_device():
        try:
            from hecos.core.audio.sources import get_sources_registry
            data = request.get_json(silent=True) or {}
            res = get_sources_registry().upsert_device(data)
            return jsonify(res), (200 if res.get("ok") else 400)
        except Exception as exc:
            logger.error(f"[WebUI] POST /api/audio/sources/device error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/sources/device/<source_id>", methods=["DELETE"])
    def api_audio_sources_delete_device(source_id: str):
        try:
            from hecos.core.audio.sources import get_sources_registry
            return jsonify(get_sources_registry().delete_device(source_id))
        except Exception as exc:
            logger.error(f"[WebUI] DELETE /api/audio/sources/device error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/sources/ingest", methods=["POST"])
    def api_audio_sources_ingest():
        """
        Unified ingest for Phone/Browser Web Satellites, Smartwatch shortcuts, ESP32, etc.
        Accepts:
          - multipart/form-data with `audio_file` (+ optional `source_id`, `source_label`, `language`, `token`)
          - application/json with `{text, source_id, source_label, source_kind, language, token}`
        """
        try:
            from hecos.core.audio.sources import ingest_source_capture

            auth_header = str(request.headers.get("Authorization") or "").strip()
            bearer = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""

            if request.content_type and "multipart/form-data" in request.content_type.lower():
                f = request.files.get("audio_file")
                wav_bytes = f.read() if f else None
                fname = (f.filename if f else "") or "satellite.wav"
                ext = "." + fname.rsplit(".", 1)[-1].lower() if "." in fname else ".wav"
                if ext not in (".wav", ".webm", ".ogg", ".mp3", ".m4a"):
                    ext = ".wav"
                res = ingest_source_capture(
                    source_id=str(request.form.get("source_id") or "web_satellite"),
                    source_label=str(request.form.get("source_label") or ""),
                    source_kind=str(request.form.get("source_kind") or "web_satellite"),
                    transcript=str(request.form.get("text") or ""),
                    wav_bytes=wav_bytes,
                    wav_suffix=ext,
                    language=str(request.form.get("language") or ""),
                    token=str(request.form.get("token") or bearer),
                    is_ptt=str(request.form.get("is_ptt") or "").lower() in ("1", "true", "yes"),
                )
            else:
                data = request.get_json(silent=True) or {}
                res = ingest_source_capture(
                    source_id=str(data.get("source_id") or "webhook_device"),
                    source_label=str(data.get("source_label") or ""),
                    source_kind=str(data.get("source_kind") or "webhook"),
                    transcript=str(data.get("text") or ""),
                    language=str(data.get("language") or ""),
                    token=str(data.get("token") or bearer),
                    is_ptt=bool(data.get("is_ptt", False)),
                )

            status_code = int(res.pop("status_code", 200 if res.get("ok") else 400))
            return jsonify(res), status_code
        except Exception as exc:
            logger.error(f"[WebUI] POST /api/audio/sources/ingest error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

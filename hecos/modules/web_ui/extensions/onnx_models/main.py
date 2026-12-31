"""
hecos/modules/web_ui/extensions/onnx_models/main.py
Web UI extension serving API routes and assets for the unified Local ONNX Models registry.
"""
from __future__ import annotations

import os
from flask import jsonify, request, send_from_directory
from flask_login import login_required

from hecos.core.logging import logger
from hecos.core.onnx_registry import (
    check_all_updates,
    download_model,
    get_registry_payload,
    remove_model,
    set_all_runtime,
    set_model_runtime,
)

_EXT_DIR = os.path.dirname(os.path.abspath(__file__))
_STATIC_DIR = os.path.join(_EXT_DIR, "static")
_TPL_PATH = os.path.join(_EXT_DIR, "templates", "config_onnx_models.html")


def init_routes(app, root_dir: str = None) -> None:
    if getattr(app, "_onnx_models_ext_registered", False):
        return
    setattr(app, "_onnx_models_ext_registered", True)

    try:
        from hecos.modules.web_ui import routes_config_ui
        routes_config_ui._PANEL_MAP["onnx_models"] = f"HPM_RAW:{_TPL_PATH}"
    except Exception as exc:
        logger.warning(f"[Ext:ONNXModels] Could not bind _PANEL_MAP['onnx_models']: {exc}")

    @app.route("/api/ext/onnx_models/list", methods=["GET"])
    @login_required
    def api_onnx_models_list():
        try:
            return jsonify(get_registry_payload())
        except Exception as exc:
            logger.error(f"[Ext:ONNXModels] list error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/onnx_models/check-updates", methods=["POST"])
    @login_required
    def api_onnx_models_check_updates():
        try:
            res = check_all_updates(timeout_sec=7.0)
            payload = get_registry_payload()
            payload["checked_at"] = res.get("checked_at")
            payload["offline_count"] = res.get("offline_count", 0)
            return jsonify(payload)
        except Exception as exc:
            logger.error(f"[Ext:ONNXModels] check-updates error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/onnx_models/download", methods=["POST"])
    @login_required
    def api_onnx_models_download():
        try:
            body = request.get_json(silent=True) or {}
            model_id = str(body.get("model_id") or "").strip()
            if not model_id:
                return jsonify({"ok": False, "error": "Missing model_id"}), 400
            res = download_model(model_id)
            code = 200 if res.get("ok") else 500
            return jsonify(res), code
        except KeyError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 404
        except Exception as exc:
            logger.error(f"[Ext:ONNXModels] download error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/onnx_models/remove", methods=["POST"])
    @login_required
    def api_onnx_models_remove():
        try:
            body = request.get_json(silent=True) or {}
            model_id = str(body.get("model_id") or "").strip()
            if not model_id:
                return jsonify({"ok": False, "error": "Missing model_id"}), 400
            return jsonify(remove_model(model_id))
        except KeyError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 404
        except Exception as exc:
            logger.error(f"[Ext:ONNXModels] remove error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/onnx_models/toggle", methods=["POST"])
    @login_required
    def api_onnx_models_toggle():
        try:
            body = request.get_json(silent=True) or {}
            model_id = str(body.get("model_id") or "").strip()
            if not model_id:
                return jsonify({"ok": False, "error": "Missing model_id"}), 400
            res = set_model_runtime(model_id, bool(body.get("enabled", False)))
            if not res.get("ok"):
                return jsonify(res), 400
            payload = get_registry_payload()
            payload["toggled"] = res
            return jsonify(payload)
        except Exception as exc:
            logger.error(f"[Ext:ONNXModels] toggle error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/onnx_models/toggle-all", methods=["POST"])
    @login_required
    def api_onnx_models_toggle_all():
        try:
            body = request.get_json(silent=True) or {}
            res = set_all_runtime(bool(body.get("enabled", False)))
            payload = get_registry_payload()
            payload["bulk"] = res
            return jsonify(payload)
        except Exception as exc:
            logger.error(f"[Ext:ONNXModels] toggle-all error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/ext/onnx_models/static/<path:filename>", methods=["GET"])
    def ext_onnx_models_static(filename: str):
        return send_from_directory(_STATIC_DIR, filename)

    logger.info("[Ext:ONNXModels] Routes registered.")

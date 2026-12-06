"""
hecos/modules/web_ui/extensions/awareness/main.py
Self-contained WebUI extension mounting Central Hub panel, REST APIs,
and static assets for Hecos Ecosystem & Multi-Repository Self-Awareness.
"""

from __future__ import annotations

import os
from flask import jsonify, request, send_from_directory
from flask_login import login_required

from hecos.core.logging import logger
from hecos.core.agent.module_awareness import (
    AwarenessConfig,
    get_awareness_ui_defaults,
    get_configured_repositories,
    get_ecosystem_snapshot,
    invalidate_awareness_cache,
    load_awareness_config,
    save_awareness_config,
)


def init_routes(app, root_dir: str = None):
    """Auto-discovered entry point invoked at server startup by extension_loader."""
    ext_dir = os.path.dirname(os.path.abspath(__file__))
    static_dir = os.path.join(ext_dir, "static")
    locales_dir = os.path.join(ext_dir, "locales")
    tpl_path = os.path.join(ext_dir, "templates", "config_awareness.html")

    # Register extension locales into global translator
    if os.path.isdir(locales_dir):
        try:
            from hecos.core.i18n.translator import register_package_locales
            register_package_locales(locales_dir)
        except Exception as exc:
            logger.debug(f"[Ext:Awareness] Could not register locales: {exc}")

    # Dynamically register Central Hub fragment without placing files in web_ui/templates/modules/
    try:
        from hecos.modules.web_ui import routes_config_ui
        routes_config_ui._PANEL_MAP["awareness"] = f"HPM_RAW:{tpl_path}"
    except Exception as exc:
        logger.warning(f"[Ext:Awareness] Could not bind _PANEL_MAP['awareness']: {exc}")

    @app.route("/ext/awareness/static/<path:filename>")
    def awareness_ext_static(filename):
        return send_from_directory(static_dir, filename)

    @app.route("/api/ext/awareness/config", methods=["GET"])
    @login_required
    def api_get_awareness_config():
        try:
            if os.path.isdir(locales_dir):
                try:
                    from hecos.core.i18n.translator import register_package_locales
                    register_package_locales(locales_dir)
                except Exception:
                    pass
            cfg = load_awareness_config()
            repos = get_configured_repositories()
            return jsonify({
                "ok": True,
                "config": cfg.model_dump(),
                "defaults": get_awareness_ui_defaults(),
                "repositories": repos,
            })
        except Exception as exc:
            logger.error(f"[Ext:Awareness] GET config error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/awareness/config", methods=["POST"])
    @login_required
    def api_save_awareness_config():
        try:
            data = request.get_json(silent=True) or {}
            curr = load_awareness_config().model_dump()
            for k in curr.keys():
                if k in data and data[k] is not None:
                    curr[k] = data[k]

            validated = AwarenessConfig.model_validate(curr)
            if not save_awareness_config(validated):
                return jsonify({"ok": False, "error": "Failed saving awareness.yaml"}), 500
            invalidate_awareness_cache()
            return jsonify({
                "ok": True,
                "config": validated.model_dump(),
                "defaults": get_awareness_ui_defaults(),
            })
        except Exception as exc:
            logger.error(f"[Ext:Awareness] POST config error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/awareness/overview", methods=["GET"])
    @login_required
    def api_awareness_overview():
        try:
            allow_net = request.args.get("network", "1") == "1"
            snap = get_ecosystem_snapshot(force_refresh=False, allow_network=allow_net)
            return jsonify({
                "ok": True,
                "counts": snap.get("counts", {}),
                "repositories": snap.get("repositories", []),
                "packages": snap.get("packages", []),
                "core_builtins_count": len(snap.get("core_builtins") or []),
            })
        except Exception as exc:
            logger.error(f"[Ext:Awareness] GET overview error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/awareness/sync", methods=["POST"])
    @login_required
    def api_awareness_sync():
        try:
            snap = get_ecosystem_snapshot(force_refresh=True, allow_network=True)
            return jsonify({
                "ok": True,
                "counts": snap.get("counts", {}),
                "repositories": snap.get("repositories", []),
            })
        except Exception as exc:
            logger.error(f"[Ext:Awareness] POST sync error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    logger.info("[Ext:Awareness] Ecosystem Self-Awareness routes and Central Hub panel mounted.")

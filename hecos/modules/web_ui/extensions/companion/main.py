"""
hecos/modules/web_ui/extensions/companion/main.py
Self-contained WebUI extension bootstrapper: mounts Central Hub panel,
core config/status routes, modular sub-routers (runtime, presets, events),
static assets, and ProactiveEngine auto-startup.
"""
from __future__ import annotations

import os
from flask import jsonify, request, send_from_directory
from flask_login import login_required

from hecos.core.logging import logger
from hecos.core.proactive import (
    CompanionConfig,
    get_category_catalog,
    get_companion_ui_defaults,
    get_merged_event_catalog,
    get_proactive_engine,
    list_companion_presets,
    load_companion_config,
    load_installed_event_packs,
    reset_companion_config,
    save_companion_config,
    start_proactive,
)


def _list_available_global_presets() -> list:
    """Return lightweight list of Global Presets for the Dedicated Preset dropdown."""
    try:
        from hecos.core.global_presets.manager import list_souls
        souls = list_souls() or []
        out = []
        for s in souls:
            meta = getattr(s, "meta", None)
            pid = getattr(meta, "id", "") if meta else ""
            pname = getattr(meta, "name", "") if meta else pid
            btype = getattr(getattr(s, "model", None), "backend_type", "") or ""
            mname = getattr(getattr(s, "model", None), "model_name", "") or ""
            if pid:
                out.append({
                    "id": pid,
                    "name": pname or pid,
                    "backend_type": btype,
                    "model_name": mname,
                })
        out.sort(key=lambda item: item["name"].lower())
        return out
    except Exception as exc:
        logger.debug(f"[Ext:Companion] Could not list Global Presets: {exc}")
        return []


def init_routes(app, root_dir: str = None):
    """Auto-discovered entry point invoked at WebUI server startup by extension_loader."""
    ext_dir = os.path.dirname(os.path.abspath(__file__))
    static_dir = os.path.join(ext_dir, "static")
    locales_dir = os.path.join(ext_dir, "locales")
    tpl_path = os.path.join(ext_dir, "templates", "config_companion.html")

    if os.path.isdir(locales_dir):
        try:
            from hecos.core.i18n.translator import register_package_locales
            register_package_locales(locales_dir)
        except Exception as exc:
            logger.debug(f"[Ext:Companion] Could not register locales: {exc}")

    try:
        from hecos.modules.web_ui import routes_config_ui
        routes_config_ui._PANEL_MAP["companion"] = f"HPM_RAW:{tpl_path}"
    except Exception as exc:
        logger.warning(f"[Ext:Companion] Could not bind _PANEL_MAP['companion']: {exc}")

    try:
        from hecos.core.proactive import apply_preset_to_config, get_companion_preset
        cfg_boot = load_companion_config()
        active_pid = str(getattr(cfg_boot, "active_companion_preset", "") or "").strip()
        default_pid = str(getattr(cfg_boot, "default_companion_preset", "hecos_default") or "hecos_default").strip()
        if not active_pid or get_companion_preset(active_pid) is None:
            fallback_pack = get_companion_preset(default_pid) or get_companion_preset("hecos_default")
            if fallback_pack is not None:
                cfg_boot = apply_preset_to_config(cfg_boot, fallback_pack, preserve_privacy_and_hw=True)
                save_companion_config(cfg_boot)
                logger.info(f"[Ext:Companion] Applied default fallback Companion Preset '{fallback_pack.id}' on startup.")
        start_proactive(start_sensors=bool(cfg_boot.enabled))
    except Exception as exc:
        logger.error(f"[Ext:Companion] Failed initializing ProactiveEngine on startup: {exc}")

    @app.route("/ext/companion/static/<path:filename>")
    def companion_ext_static(filename):
        return send_from_directory(static_dir, filename)

    @app.route("/api/ext/companion/status", methods=["GET"])
    @login_required
    def api_companion_status():
        try:
            eng = get_proactive_engine()
            return jsonify({"ok": True, "status": eng.get_status()})
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET status error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/config", methods=["GET"])
    @login_required
    def api_get_companion_config():
        try:
            if os.path.isdir(locales_dir):
                try:
                    from hecos.core.i18n.translator import register_package_locales
                    register_package_locales(locales_dir)
                except Exception:
                    pass
            cfg = load_companion_config()
            eng = get_proactive_engine()
            from hecos.modules.web_ui.extensions.companion.routes_presets import _enrich_preset_summaries
            from hecos.modules.web_ui.extensions.companion.flows_summary import compute_flows_summary
            from hecos.core.proactive.presets.diff import compare_config_to_preset
            packs = list_companion_presets()
            active_pack = next((p for p in packs if p.id == cfg.active_companion_preset), None)
            _, _, loaded_epacks = load_installed_event_packs()
            return jsonify({
                "ok": True,
                "config": cfg.model_dump(mode="json"),
                "defaults": get_companion_ui_defaults(),
                "catalog": get_merged_event_catalog(cfg.custom_events),
                "categories": get_category_catalog(),
                "installed_event_packs": loaded_epacks,
                "flows_summary": compute_flows_summary(cfg, loaded_epacks),
                "presets": _list_available_global_presets(),
                "companion_presets": _enrich_preset_summaries(packs, cfg),
                "active_preset_diff": compare_config_to_preset(cfg, active_pack),
                "default_companion_preset": getattr(cfg, "default_companion_preset", "hecos_default") or "hecos_default",
                "status": eng.get_status(),
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET config error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/config", methods=["POST"])
    @login_required
    def api_save_companion_config():
        try:
            data = request.get_json(silent=True) or {}
            # Module Manager (Built-in Modules -> plugins.COMPANION.enabled) is the sole authority for `enabled`
            data.pop("enabled", None)
            curr = load_companion_config().model_dump(mode="json")

            for key, val in data.items():
                if val is None:
                    continue
                if isinstance(val, dict) and isinstance(curr.get(key), dict):
                    if key == "rules":
                        for r_topic, r_val in val.items():
                            if isinstance(r_val, dict):
                                base_rule = curr["rules"].get(r_topic, {})
                                curr["rules"][r_topic] = {**base_rule, **r_val}
                    else:
                        curr[key] = {**curr[key], **val}
                else:
                    curr[key] = val

            validated = CompanionConfig.model_validate(curr)
            if not save_companion_config(validated):
                return jsonify({"ok": False, "error": "Failed saving companion.yaml"}), 500

            eng = get_proactive_engine()
            if "journal_retention" in data:
                eng.journal.apply_retention(validated.journal_retention)
            eng.sync_sensors_with_config(validated)
            eng._broadcast_status(validated)

            from hecos.modules.web_ui.extensions.companion.routes_presets import _enrich_preset_summaries
            from hecos.modules.web_ui.extensions.companion.flows_summary import compute_flows_summary
            from hecos.core.proactive.presets.diff import compare_config_to_preset
            packs = list_companion_presets()
            active_pack = next((p for p in packs if p.id == validated.active_companion_preset), None)
            _, _, loaded_epacks = load_installed_event_packs()
            return jsonify({
                "ok": True,
                "config": validated.model_dump(mode="json"),
                "catalog": get_merged_event_catalog(validated.custom_events),
                "categories": get_category_catalog(),
                "installed_event_packs": loaded_epacks,
                "flows_summary": compute_flows_summary(validated, loaded_epacks),
                "companion_presets": _enrich_preset_summaries(packs, validated),
                "active_preset_diff": compare_config_to_preset(validated, active_pack),
                "default_companion_preset": getattr(validated, "default_companion_preset", "hecos_default") or "hecos_default",
                "status": eng.get_status(),
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST config error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/reset", methods=["POST"])
    @login_required
    def api_reset_companion_config():
        try:
            cfg = reset_companion_config()
            eng = get_proactive_engine()
            eng.sync_sensors_with_config(cfg)
            eng._broadcast_status(cfg)
            return jsonify({"ok": True, "config": cfg.model_dump(mode="json"), "status": eng.get_status()})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST reset error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/toggle", methods=["POST"])
    @login_required
    def api_companion_toggle():
        try:
            data = request.get_json(silent=True) or {}
            eng = get_proactive_engine()
            if "enabled" in data:
                cfg = eng.set_master_enabled(bool(data["enabled"]))
            elif "session_paused" in data:
                cfg = eng.set_session_paused(bool(data["session_paused"]))
            else:
                curr = load_companion_config()
                cfg = eng.set_master_enabled(not curr.enabled)
            return jsonify({
                "ok": True,
                "enabled": cfg.enabled,
                "session_paused": cfg.session_paused,
                "status": eng.get_status(),
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST toggle error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    # Mount modular runtime, presets, dynamic events, and loopback OS tray routes
    from hecos.modules.web_ui.extensions.companion.routes_runtime import init_runtime_routes
    from hecos.modules.web_ui.extensions.companion.routes_presets import init_preset_routes
    from hecos.modules.web_ui.extensions.companion.routes_events import init_event_routes
    from hecos.modules.web_ui.extensions.companion.routes_tray import init_tray_routes
    from hecos.modules.web_ui.extensions.companion.routes_sounds import init_sound_routes
    init_runtime_routes(app)
    init_preset_routes(app)
    init_event_routes(app)
    init_tray_routes(app)
    init_sound_routes(app)

    logger.info("[Ext:Companion] Proactive Companion routes and Central Hub panel mounted.")

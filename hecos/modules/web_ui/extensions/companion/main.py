"""
hecos/modules/web_ui/extensions/companion/main.py
Self-contained WebUI extension mounting the Central Hub panel, REST APIs,
audio clip delivery, static assets, and ProactiveEngine auto-startup.
Zero loose files added to web_ui/templates/modules/ or web_ui/static/.
"""
from __future__ import annotations

import io
import os
import re
from flask import jsonify, request, send_file, send_from_directory
from flask_login import login_required

from hecos.core.constants import AUDIO_DIR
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

_SAFE_CLIP_RE = re.compile(r"^cmp_[a-f0-9]{6,24}$")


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

    # Register extension locales into global translator
    if os.path.isdir(locales_dir):
        try:
            from hecos.core.i18n.translator import register_package_locales
            register_package_locales(locales_dir)
        except Exception as exc:
            logger.debug(f"[Ext:Companion] Could not register locales: {exc}")

    # Dynamically register Central Hub panel without placing templates in web_ui/templates/modules/
    try:
        from hecos.modules.web_ui import routes_config_ui
        routes_config_ui._PANEL_MAP["companion"] = f"HPM_RAW:{tpl_path}"
    except Exception as exc:
        logger.warning(f"[Ext:Companion] Could not bind _PANEL_MAP['companion']: {exc}")

    # Start the isolated ProactiveEngine (respects companion.yaml Master Switch & watchdog toggle)
    try:
        cfg_boot = load_companion_config()
        start_proactive(start_sensors=bool(cfg_boot.enabled and cfg_boot.network_watchdog.enabled))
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
            _, _, loaded_epacks = load_installed_event_packs()
            return jsonify({
                "ok": True,
                "config": cfg.model_dump(mode="json"),
                "defaults": get_companion_ui_defaults(),
                "catalog": get_merged_event_catalog(cfg.custom_events),
                "categories": get_category_catalog(),
                "installed_event_packs": loaded_epacks,
                "presets": _list_available_global_presets(),
                "companion_presets": _enrich_preset_summaries(list_companion_presets(), cfg),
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

            # Merge nested dicts cleanly so partial saves never wipe sibling keys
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
            _, _, loaded_epacks = load_installed_event_packs()
            return jsonify({
                "ok": True,
                "config": validated.model_dump(mode="json"),
                "catalog": get_merged_event_catalog(validated.custom_events),
                "categories": get_category_catalog(),
                "installed_event_packs": loaded_epacks,
                "companion_presets": _enrich_preset_summaries(list_companion_presets(), validated),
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

    @app.route("/api/ext/companion/journal", methods=["GET"])
    @login_required
    def api_companion_journal():
        try:
            limit = int(request.args.get("limit", "2000"))
            cfg = load_companion_config()
            eng = get_proactive_engine()
            entries = eng.journal.get_recent(limit=limit, retention=cfg.journal_retention)
            return jsonify({
                "ok": True,
                "retention": cfg.journal_retention,
                "entries": entries,
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET journal error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/journal/retention", methods=["POST"])
    @login_required
    def api_companion_journal_retention():
        """Update journal retention policy and immediately prune older records if narrowed."""
        try:
            data = request.get_json(silent=True) or {}
            retention = str(data.get("retention") or "").strip().lower()
            curr = load_companion_config()
            validated = CompanionConfig.model_validate({
                **curr.model_dump(mode="json"),
                "journal_retention": retention,
            })
            if not save_companion_config(validated):
                return jsonify({"ok": False, "error": "Failed saving journal retention"}), 500

            eng = get_proactive_engine()
            purged = eng.journal.apply_retention(validated.journal_retention)
            entries = eng.journal.get_recent(limit=2000, retention=validated.journal_retention)
            return jsonify({
                "ok": True,
                "retention": validated.journal_retention,
                "purged": purged,
                "entries": entries,
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST journal/retention error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/journal/clear", methods=["POST"])
    @login_required
    def api_companion_journal_clear():
        try:
            eng = get_proactive_engine()
            eng.journal.clear()
            return jsonify({"ok": True})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST journal/clear error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/test", methods=["POST"])
    @login_required
    def api_companion_test():
        try:
            data = request.get_json(silent=True) or {}
            event_type = str(data.get("event_type") or "net.connectivity.restored").strip()
            payload = data.get("payload") if isinstance(data.get("payload"), dict) else None
            dry_run = bool(data.get("dry_run", False))
            ignore_rule_disabled = bool(data.get("ignore_rule_disabled", True))
            simulate_offline = data.get("simulate_offline")
            if simulate_offline is not None:
                simulate_offline = bool(simulate_offline)

            logger.info(
                f"[PROACTIVE:API] POST /api/ext/companion/test event='{event_type}' "
                f"offline={simulate_offline} ignore_rule_disabled={ignore_rule_disabled}"
            )
            eng = get_proactive_engine()
            result = eng.trigger_test_event(
                event_type=event_type,
                payload=payload,
                dry_run=dry_run,
                simulate_offline=simulate_offline,
                ignore_rule_disabled=ignore_rule_disabled,
            )
            result["status"] = eng.get_status()
            return jsonify(result)
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST test error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/startup-checkin", methods=["POST"])
    @login_required
    def api_companion_startup_checkin():
        try:
            eng = get_proactive_engine()
            result = eng.trigger_startup_checkin(from_browser=True)
            return jsonify(result)
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST startup-checkin error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/lan/devices", methods=["GET"])
    @login_required
    def api_companion_lan_devices():
        try:
            eng = get_proactive_engine()
            wd = eng.get_sensor("sys_net_watchdog")
            devices = wd.get_known_devices() if (wd and hasattr(wd, "get_known_devices")) else []
            cfg = load_companion_config()
            return jsonify({
                "ok": True,
                "devices": devices,
                "trusted_macs": cfg.network_watchdog.trusted_macs,
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET lan/devices error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/lan/trust", methods=["POST"])
    @login_required
    def api_companion_lan_trust():
        try:
            data = request.get_json(silent=True) or {}
            mac = str(data.get("mac") or "").strip().lower().replace("-", ":")
            if not mac:
                return jsonify({"ok": False, "error": "Missing MAC address"}), 400
            cfg = load_companion_config()
            if mac not in [m.lower() for m in cfg.network_watchdog.trusted_macs]:
                cfg.network_watchdog.trusted_macs.append(mac)
                save_companion_config(cfg)
            eng = get_proactive_engine()
            eng.sync_sensors_with_config(cfg)
            return jsonify({"ok": True, "trusted_macs": cfg.network_watchdog.trusted_macs})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST lan/trust error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/audio/<clip_id>", methods=["GET"])
    @login_required
    def api_companion_audio(clip_id):
        try:
            if not _SAFE_CLIP_RE.match(str(clip_id or "")):
                return jsonify({"ok": False, "error": "Invalid audio clip ID"}), 400

            # 1. Check Incognito RAM blob store first
            eng = get_proactive_engine()
            ram_bytes = eng.outbox.get_ram_audio(clip_id)
            if ram_bytes is not None:
                logger.debug(f"[PROACTIVE:API] Serving Incognito RAM WAV '{clip_id}' ({len(ram_bytes)} bytes)")
                return send_file(io.BytesIO(ram_bytes), mimetype="audio/wav", as_attachment=False)

            # 2. Check hermetic AUDIO_DIR/companion/<clip_id>.wav
            clip_path = os.path.join(AUDIO_DIR, "companion", f"{clip_id}.wav")
            if os.path.isfile(clip_path):
                logger.debug(f"[PROACTIVE:API] Serving WAV '{clip_id}' ({os.path.getsize(clip_path)} bytes)")
                return send_file(clip_path, mimetype="audio/wav", as_attachment=False)

            return jsonify({"ok": False, "error": "Audio clip not found"}), 404
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET audio error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    # Mount modular Companion Presets & Dynamic Custom Events CRUD routes
    from hecos.modules.web_ui.extensions.companion.routes_presets import init_preset_routes
    init_preset_routes(app)

    logger.info("[Ext:Companion] Proactive Companion routes and Central Hub panel mounted.")

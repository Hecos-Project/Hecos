"""
hecos/modules/web_ui/extensions/companion/routes_events.py
Flask REST endpoints for Dynamic Proactive Events CRUD, built-in event reset,
and installed HPM Event Pack inspection.
"""
from __future__ import annotations

from flask import jsonify, request
from flask_login import login_required

from hecos.core.logging import logger
from hecos.core.proactive import (
    ProactiveEventDefinition,
    RuleConfig,
    get_proactive_engine,
    load_companion_config,
    load_installed_event_packs,
    save_companion_config,
)
from hecos.core.proactive.events.builtin_catalog import BUILTIN_EVENT_CATALOG
from hecos.modules.web_ui.extensions.companion.routes_presets import _full_state_response


def init_event_routes(app) -> None:
    """Mount Dynamic Proactive Events & Event Packs endpoints on the Flask app."""

    @app.route("/api/ext/companion/event-packs", methods=["GET"])
    @login_required
    def api_companion_list_event_packs():
        try:
            _, _, loaded_epacks = load_installed_event_packs()
            return jsonify({"ok": True, "event_packs": loaded_epacks})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/events", methods=["POST"])
    @login_required
    def api_companion_upsert_custom_event():
        """Create or update a dynamic custom proactive event in the active configuration."""
        try:
            data = request.get_json(silent=True) or {}
            ev_raw = data.get("event") if isinstance(data.get("event"), dict) else data
            ev_def = ProactiveEventDefinition.model_validate(ev_raw)
            ev_def.is_builtin = ev_def.id in BUILTIN_EVENT_CATALOG

            if ev_def.context_action == "targeted_web_search":
                q_str = str((ev_def.action_params or {}).get("query") or "").strip()
                if not q_str:
                    return jsonify({
                        "ok": False,
                        "error": "Targeted Web Search requires a non-empty search query.",
                    }), 400

            if ev_def.is_builtin and not ev_def.templates:
                builtin_meta = BUILTIN_EVENT_CATALOG.get(ev_def.id) or {}
                if isinstance(builtin_meta.get("templates"), dict):
                    ev_def.templates = dict(builtin_meta["templates"])

            cfg = load_companion_config()
            cfg.custom_events[ev_def.id] = ev_def

            rule_patch = data.get("rule") if isinstance(data.get("rule"), dict) else None
            if rule_patch:
                existing_r = cfg.rules.get(ev_def.id)
                base_dict = existing_r.model_dump() if existing_r else {
                    "enabled": ev_def.default_enabled,
                    "severity": ev_def.severity,
                    "cooldown_sec": ev_def.default_cooldown_sec,
                    "channels": list(ev_def.default_channels or ["voice_tts", "webui_chat"]),
                }
                clean_patch = {k: v for k, v in rule_patch.items() if v is not None}
                cfg.rules[ev_def.id] = RuleConfig.model_validate({**base_dict, **clean_patch})
            elif ev_def.id not in cfg.rules:
                cfg.rules[ev_def.id] = RuleConfig(
                    enabled=ev_def.default_enabled,
                    severity=ev_def.severity,
                    cooldown_sec=ev_def.default_cooldown_sec,
                    channels=list(ev_def.default_channels or ["voice_tts", "webui_chat"]),
                    fallback_template="",
                )
            else:
                cfg.rules[ev_def.id].severity = ev_def.severity

            save_companion_config(cfg)
            eng = get_proactive_engine()
            eng.sync_sensors_with_config(cfg)
            logger.info(
                f"[PROACTIVE:API] Saved dynamic event '{ev_def.id}' "
                f"(trigger={ev_def.trigger_type}, action={ev_def.context_action})."
            )
            return _full_state_response(cfg, {"saved_event": ev_def.to_catalog_entry()})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST custom event error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/events/<path:topic>/reset", methods=["POST"])
    @login_required
    def api_companion_reset_builtin_event(topic):
        """Revert a customized built-in event back to its factory catalog definition."""
        try:
            key = str(topic or "").strip()
            if key not in BUILTIN_EVENT_CATALOG:
                return jsonify({"ok": False, "error": f"Event '{key}' is not a built-in catalog event."}), 400

            from hecos.core.proactive.config.schema import build_default_rules
            cfg = load_companion_config()
            cfg.custom_events.pop(key, None)
            default_rules = build_default_rules()
            if key in default_rules:
                curr_r = cfg.rules.get(key)
                def_r = default_rules[key]
                if curr_r is not None:
                    curr_r.severity = def_r.severity
                    curr_r.cooldown_sec = def_r.cooldown_sec
                    curr_r.fallback_template = ""
                else:
                    cfg.rules[key] = def_r

            save_companion_config(cfg)
            eng = get_proactive_engine()
            eng.sync_sensors_with_config(cfg)
            logger.info(f"[PROACTIVE:API] Reset built-in event override '{key}' to factory defaults.")
            return _full_state_response(cfg, {"reset_event": key})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST reset built-in event error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/events/<path:topic>", methods=["DELETE"])
    @login_required
    def api_companion_delete_custom_event(topic):
        """Delete a user-created custom event (built-in catalog events cannot be deleted)."""
        try:
            key = str(topic or "").strip()
            if key in BUILTIN_EVENT_CATALOG:
                return jsonify({"ok": False, "error": "Built-in events cannot be deleted; disable the rule instead."}), 400

            cfg = load_companion_config()
            removed = False
            if key in cfg.custom_events:
                del cfg.custom_events[key]
                removed = True
            if key in cfg.rules:
                del cfg.rules[key]
                removed = True
            if not removed:
                return jsonify({"ok": False, "error": f"Custom event '{key}' not found"}), 404

            save_companion_config(cfg)
            eng = get_proactive_engine()
            eng.sync_sensors_with_config(cfg)
            logger.info(f"[PROACTIVE:API] Deleted dynamic custom event '{key}'.")
            return _full_state_response(cfg, {"deleted_event": key})
        except Exception as exc:
            logger.error(f"[Ext:Companion] DELETE custom event error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

"""
hecos/modules/web_ui/extensions/companion/routes_events.py
Flask REST endpoints for Dynamic Proactive Events CRUD, built-in event reset,
and installed HPM Event Pack inspection.
"""
from __future__ import annotations

from flask import Response, jsonify, request
from flask_login import login_required

from hecos.core.logging import logger
from hecos.core.proactive import (
    ProactiveEventDefinition,
    RuleConfig,
    get_merged_event_catalog,
    get_proactive_engine,
    load_companion_config,
    load_installed_event_packs,
    save_companion_config,
)
from hecos.core.proactive.events.builtin_catalog import BUILTIN_EVENT_CATALOG
from hecos.core.proactive.events.sources_registry import list_event_sources
from hecos.core.proactive.actions.targets_registry import list_execution_targets
from hecos.core.proactive.flows_bridge import (
    export_events_bundle_yaml,
    flow_dict_to_event_and_rule,
    get_event_pipeline_tree,
    save_event_pipeline_tree,
    sync_event_to_flows,
)
from hecos.modules.web_ui.extensions.companion.routes_presets import _full_state_response


def init_event_routes(app) -> None:
    """Mount Dynamic Proactive Events & Event Packs endpoints on the Flask app."""

    @app.route("/api/ext/companion/execution-targets", methods=["GET"])
    @login_required
    def api_companion_execution_targets():
        try:
            from hecos.core.llm.brain import load_config
            payload = list_execution_targets(config=load_config())
            return jsonify({"ok": True, **payload})
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET execution-targets error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/event-sources", methods=["GET"])
    @login_required
    def api_companion_event_sources():
        try:
            cfg = load_companion_config()
            lang = str(request.args.get("lang") or cfg.language or "en").strip().lower()[:2]
            if lang == "au":
                lang = "en"
            payload = list_event_sources(custom_events=cfg.custom_events, lang=lang)
            return jsonify({"ok": True, **payload})
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET event-sources error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/flow-packs", methods=["GET"])
    @app.route("/api/ext/companion/event-packs", methods=["GET"])
    @login_required
    def api_companion_list_event_packs():
        try:
            _, _, loaded_packs = load_installed_event_packs()
            return jsonify({"ok": True, "flow_packs": loaded_packs, "event_packs": loaded_packs})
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
                nullable_keys = {"precision_mode", "style_mode", "suppress_if_empty"}
                clean_patch = {
                    k: (None if (k in nullable_keys and v == "") else v)
                    for k, v in rule_patch.items()
                    if (v is not None) or (k in nullable_keys)
                }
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
            if (ev_def.trigger_config or {}).get("linked_flow_id") or bool(data.get("sync_to_flows")):
                try:
                    sync_event_to_flows(ev_def.to_catalog_entry(), cfg.rules[ev_def.id].model_dump())
                except Exception as sync_exc:
                    logger.debug(f"[PROACTIVE:API] Flow sync skipped for '{ev_def.id}': {sync_exc}")
            logger.info(
                f"[PROACTIVE:API] Saved dynamic event '{ev_def.id}' "
                f"(trigger={ev_def.trigger_type}, exec={ev_def.execution_action}/{ev_def.execution_mode})."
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

    @app.route("/api/ext/companion/events/export", methods=["GET"])
    @login_required
    def api_companion_export_events_yaml():
        """Export a single event (`?topic=...`) or custom/all events as Flows-compatible YAML."""
        try:
            cfg = load_companion_config()
            catalog = get_merged_event_catalog(custom_events=cfg.custom_events)
            topic = str(request.args.get("topic") or "").strip()
            scope = str(request.args.get("scope") or "custom").strip().lower()

            items = []
            if topic:
                meta = catalog.get(topic)
                if not meta:
                    return jsonify({"ok": False, "error": f"Event '{topic}' not found"}), 404
                rule = cfg.rules.get(topic)
                items.append((meta, rule.model_dump() if rule else {}))
                filename = f"{topic.replace('.', '_')}.yaml"
            else:
                for k, meta in sorted(catalog.items()):
                    if scope != "all" and meta.get("is_builtin") and not meta.get("is_overridden_builtin"):
                        continue
                    rule = cfg.rules.get(k)
                    items.append((meta, rule.model_dump() if rule else {}))
                if not items:
                    for k, meta in sorted(catalog.items()):
                        rule = cfg.rules.get(k)
                        items.append((meta, rule.model_dump() if rule else {}))
                filename = f"hecos_proactive_events_{scope}.yaml"

            yaml_text = export_events_bundle_yaml(items)
            return Response(
                yaml_text,
                status=200,
                mimetype="text/yaml; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET export events YAML error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/events/import", methods=["POST"])
    @login_required
    def api_companion_import_events_yaml():
        """Import one or more events from Flows-compatible YAML, bundle YAML, or legacy JSON."""
        try:
            import yaml as _yaml

            raw_text = ""
            if request.is_json:
                body = request.get_json(silent=True) or {}
                raw_text = str(body.get("yaml") or body.get("content") or "")
                parsed = _yaml.safe_load(raw_text) if raw_text.strip() else body
            else:
                raw_text = request.get_data(as_text=True) or ""
                parsed = _yaml.safe_load(raw_text)

            if not isinstance(parsed, dict):
                return jsonify({"ok": False, "error": "Invalid YAML/JSON structure (expected mapping)."}), 400

            to_import = []
            if parsed.get("_type") in ("hecos_flow_bundle", "hecos_proactive_bundle") and isinstance(parsed.get("flows"), list):
                for fl in parsed["flows"]:
                    if isinstance(fl, dict):
                        ev_d, r_d, _ = flow_dict_to_event_and_rule(fl)
                        to_import.append((ev_d, r_d))
            elif parsed.get("_type") == "hecos_flow" or ("pipeline" in parsed and "id" in parsed):
                ev_d, r_d, _ = flow_dict_to_event_and_rule(parsed)
                to_import.append((ev_d, r_d))
            elif isinstance(parsed.get("event"), dict):
                to_import.append((parsed["event"], parsed.get("rule") if isinstance(parsed.get("rule"), dict) else {}))
            elif parsed.get("id"):
                to_import.append((parsed, {}))
            else:
                return jsonify({"ok": False, "error": "Unsupported event/flow file format."}), 400

            cfg = load_companion_config()
            imported_ids = []
            for ev_raw, r_raw in to_import:
                ev_def = ProactiveEventDefinition.model_validate(ev_raw)
                ev_def.is_builtin = ev_def.id in BUILTIN_EVENT_CATALOG
                cfg.custom_events[ev_def.id] = ev_def
                existing_r = cfg.rules.get(ev_def.id)
                base_r = existing_r.model_dump() if existing_r else {
                    "enabled": ev_def.default_enabled,
                    "severity": ev_def.severity,
                    "cooldown_sec": ev_def.default_cooldown_sec,
                    "channels": list(ev_def.default_channels or ["voice_tts", "webui_chat"]),
                }
                clean_r = {k: v for k, v in (r_raw or {}).items() if v is not None}
                cfg.rules[ev_def.id] = RuleConfig.model_validate({**base_r, **clean_r})
                imported_ids.append(ev_def.id)

            save_companion_config(cfg)
            get_proactive_engine().sync_sensors_with_config(cfg)
            logger.info(f"[PROACTIVE:API] Imported {len(imported_ids)} event(s) from YAML/JSON: {imported_ids}")
            return _full_state_response(cfg, {"imported_events": imported_ids})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST import events YAML error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/events/<path:topic>/open-in-flows", methods=["POST"])
    @login_required
    def api_companion_open_event_in_flows(topic):
        """Sync any built-in or custom event to a Hecos Flow YAML and return `/flows?open=<id>`."""
        try:
            key = str(topic or "").strip()
            cfg = load_companion_config()
            catalog = get_merged_event_catalog(custom_events=cfg.custom_events)
            meta = catalog.get(key)
            if not meta:
                return jsonify({"ok": False, "error": f"Event '{key}' not found"}), 404
            rule = cfg.rules.get(key)
            flow_id = sync_event_to_flows(meta, rule.model_dump() if rule else {})
            if not flow_id:
                return jsonify({"ok": False, "error": "Hecos Flows is not installed or unavailable."}), 400

            # Persist linked_flow_id so subsequent edits stay synchronized
            ev_def = ProactiveEventDefinition.model_validate(meta)
            ev_def.is_builtin = ev_def.id in BUILTIN_EVENT_CATALOG
            ev_def.trigger_config = {**dict(ev_def.trigger_config or {}), "linked_flow_id": flow_id}
            cfg.custom_events[ev_def.id] = ev_def
            save_companion_config(cfg)
            return jsonify({"ok": True, "flow_id": flow_id, "url": f"/flows?open={flow_id}"})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST open-in-flows error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/events/<path:topic>/pipeline", methods=["GET"])
    @login_required
    def api_companion_get_event_pipeline(topic):
        """Return the event's Flows YAML pipeline parsed as a lossless nested block tree."""
        try:
            key = str(topic or "").strip()
            cfg = load_companion_config()
            catalog = get_merged_event_catalog(custom_events=cfg.custom_events)
            meta = catalog.get(key)
            if not meta:
                return jsonify({"ok": False, "error": f"Event '{key}' not found"}), 404
            rule = cfg.rules.get(key)
            res = get_event_pipeline_tree(key, ev_meta=meta, rule=rule.model_dump() if rule else {})
            return jsonify({"ok": True, "topic": key, **res})
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET pipeline error for '{topic}': {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/events/<path:topic>/pipeline", methods=["POST"])
    @login_required
    def api_companion_save_event_pipeline(topic):
        """Serialize a nested block tree back into the linked Flows YAML pipeline and reload."""
        try:
            key = str(topic or "").strip()
            body = request.get_json(silent=True) or {}
            tree = body.get("tree")
            if not isinstance(tree, list):
                return jsonify({"ok": False, "error": "Expected 'tree' list in request body."}), 400

            cfg = load_companion_config()
            catalog = get_merged_event_catalog(custom_events=cfg.custom_events)
            meta = catalog.get(key) or (body.get("event") if isinstance(body.get("event"), dict) else None)
            if not meta:
                return jsonify({"ok": False, "error": f"Event '{key}' not found"}), 404
            if isinstance(body.get("event"), dict):
                meta = {**meta, **body["event"], "id": key}
            rule = cfg.rules.get(key)
            r_dict = rule.model_dump() if rule else {}
            if isinstance(body.get("rule"), dict):
                r_dict = {**r_dict, **body["rule"]}

            saved = save_event_pipeline_tree(key, tree, ev_meta=meta, rule=r_dict)
            cfg_after = load_companion_config(force_reload=True)
            return _full_state_response(cfg_after, {"topic": key, **saved})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST pipeline error for '{topic}': {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

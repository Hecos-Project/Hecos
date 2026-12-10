"""
hecos/modules/web_ui/extensions/companion/routes_presets.py
Isolated Flask REST endpoints for Companion Presets CRUD, Privacy-Sanitized
Import/Export Packs, Useful Contacts updates, and Dynamic Custom Events CRUD.
"""
from __future__ import annotations

from flask import jsonify, request
from flask_login import login_required

from hecos.core.logging import logger
from hecos.core.proactive import (
    CompanionConfig,
    ProactiveEventDefinition,
    RuleConfig,
    apply_preset_to_config,
    build_pack_from_config,
    delete_companion_preset,
    export_companion_pack,
    get_category_catalog,
    get_companion_preset,
    get_merged_event_catalog,
    get_proactive_engine,
    import_companion_pack,
    inspect_preset_dependencies,
    install_missing_preset_dependencies,
    list_companion_presets,
    load_companion_config,
    load_installed_event_packs,
    save_companion_config,
    save_companion_preset,
)
from hecos.core.proactive.events.builtin_catalog import BUILTIN_EVENT_CATALOG
from hecos.core.proactive.presets.schema import sanitize_preset_id


def _full_state_response(cfg: CompanionConfig, extra: dict | None = None):
    eng = get_proactive_engine()
    _, _, loaded_epacks = load_installed_event_packs()
    payload = {
        "ok": True,
        "config": cfg.model_dump(mode="json"),
        "catalog": get_merged_event_catalog(cfg.custom_events),
        "categories": get_category_catalog(),
        "installed_event_packs": loaded_epacks,
        "companion_presets": [p.to_summary() for p in list_companion_presets()],
        "status": eng.get_status(),
    }
    if extra:
        payload.update(extra)
    return jsonify(payload)


def init_preset_routes(app) -> None:
    """Mount Companion Presets & Dynamic Custom Events endpoints on the Flask app."""

    @app.route("/api/ext/companion/presets", methods=["GET"])
    @login_required
    def api_companion_list_presets():
        try:
            cfg = load_companion_config()
            packs = list_companion_presets()
            return jsonify({
                "ok": True,
                "active_companion_preset": cfg.active_companion_preset,
                "presets": [p.to_summary() for p in packs],
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET presets error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/presets/apply", methods=["POST"])
    @login_required
    def api_companion_apply_preset():
        try:
            data = request.get_json(silent=True) or {}
            preset_id = str(data.get("preset_id") or "").strip()
            force = bool(data.get("force", False))
            auto_seed_emergency = bool(data.get("auto_seed_emergency", False))
            if not preset_id:
                return jsonify({"ok": False, "error": "Missing preset_id"}), 400
            pack = get_companion_preset(preset_id)
            if pack is None:
                return jsonify({"ok": False, "error": f"Companion preset '{preset_id}' not found"}), 404

            curr = load_companion_config()
            dep_report = inspect_preset_dependencies(pack, lang=curr.language)
            if not dep_report["satisfied"] and not force:
                return jsonify({
                    "ok": False,
                    "requires_dependencies": True,
                    "error": f"Preset '{pack.name}' requires missing HPM packages or event topics.",
                    "dependency_report": dep_report,
                    "target_preset": pack.to_summary(),
                })

            seeded_emergency = None
            if auto_seed_emergency and dep_report.get("emergency_suggestion"):
                try:
                    from hecos.hpm.contacts import emergency_packs
                    rec_code = dep_report["emergency_suggestion"]["recommended_code"]
                    if rec_code:
                        seeded_emergency = emergency_packs.seed_emergency_pack(rec_code, replace_existing=True)
                        dep_report["emergency_suggestion"]["needs_prompt"] = False
                        dep_report["emergency_suggestion"]["already_active"] = True
                except Exception as em_exc:
                    logger.debug(f"[PROACTIVE:API] Optional emergency auto-seed skipped: {em_exc}")

            updated = apply_preset_to_config(curr, pack, preserve_privacy_and_hw=True)
            if not save_companion_config(updated):
                return jsonify({"ok": False, "error": "Failed saving companion.yaml"}), 500

            eng = get_proactive_engine()
            eng.sync_sensors_with_config(updated)
            eng._broadcast_status(updated)
            logger.info(f"[PROACTIVE:API] Applied Companion Preset '{pack.id}' ({pack.name}).")
            return _full_state_response(updated, {
                "applied_preset": pack.to_summary(),
                "dependency_report": dep_report,
                "seeded_emergency": seeded_emergency,
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST presets/apply error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/presets/install-deps", methods=["POST"])
    @login_required
    def api_companion_install_preset_deps():
        """Install missing HPM Event Packs / Plugins for a Companion Preset, then apply it."""
        try:
            data = request.get_json(silent=True) or {}
            preset_id = str(data.get("preset_id") or "").strip()
            apply_after = bool(data.get("apply_after", True))
            allow_unsigned = bool(data.get("allow_unsigned", False))
            if not preset_id:
                return jsonify({"ok": False, "error": "Missing preset_id"}), 400
            pack = get_companion_preset(preset_id)
            if pack is None:
                return jsonify({"ok": False, "error": f"Companion preset '{preset_id}' not found"}), 404

            res = install_missing_preset_dependencies(pack, allow_unsigned=allow_unsigned)
            try:
                from hecos.modules.web_ui.routes_packages_list import invalidate_packages_cache
                invalidate_packages_cache()
            except Exception:
                pass

            if not res["ok"]:
                return jsonify({
                    "ok": False,
                    "error": "; ".join(f"{f['id']}: {f['error']}" for f in res["failed"]),
                    **res,
                }), 400

            cfg = load_companion_config(force_reload=True)
            if apply_after:
                cfg = apply_preset_to_config(cfg, pack, preserve_privacy_and_hw=True)
                save_companion_config(cfg)
                eng = get_proactive_engine()
                eng.sync_sensors_with_config(cfg)
                eng._broadcast_status(cfg)

            return _full_state_response(cfg, {
                "installed": res["installed"],
                "dependency_report": res["dependency_report"],
                "applied_preset": pack.to_summary() if apply_after else None,
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST presets/install-deps error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/event-packs", methods=["GET"])
    @login_required
    def api_companion_list_event_packs():
        try:
            _, _, loaded_epacks = load_installed_event_packs()
            return jsonify({"ok": True, "event_packs": loaded_epacks})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/presets/save", methods=["POST"])
    @login_required
    def api_companion_save_preset():
        try:
            data = request.get_json(silent=True) or {}
            cfg = load_companion_config()
            name = str(data.get("name") or "").strip()
            raw_id = str(data.get("id") or "").strip()
            if not raw_id and not name:
                raw_id = cfg.active_companion_preset or "custom_companion"
            preset_id = sanitize_preset_id(raw_id or name)
            existing = get_companion_preset(preset_id)

            final_name = name or (existing.name if existing else preset_id.replace("_", " ").title())
            description = str(
                data.get("description") if "description" in data else (existing.description if existing else "")
            ).strip()
            icon = str(data.get("icon") or (existing.icon if existing else "fa-heart-pulse")).strip()
            author = str(data.get("author") or (existing.author if existing else "User")).strip()
            tags = data.get("tags") if isinstance(data.get("tags"), list) else (existing.tags if existing else [])

            pack = build_pack_from_config(
                cfg,
                preset_id=preset_id,
                name=final_name,
                description=description,
                icon=icon,
                author=author,
                tags=tags,
                required_event_packs=(existing.required_event_packs if existing else None),
                required_plugins=(existing.required_plugins if existing else None),
                recommended_emergency_pack=(existing.recommended_emergency_pack if existing else None),
            )
            saved = save_companion_preset(pack)

            cfg.active_companion_preset = saved.id
            save_companion_config(cfg)
            return _full_state_response(cfg, {"saved_preset": saved.to_summary()})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST presets/save error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/presets/<preset_id>", methods=["DELETE"])
    @login_required
    def api_companion_delete_preset(preset_id):
        try:
            ok, outcome = delete_companion_preset(preset_id)
            if not ok:
                return jsonify({"ok": False, "error": "Preset not found"}), 404

            cfg = load_companion_config()
            safe_id = sanitize_preset_id(preset_id)
            if outcome == "reset_builtin" and cfg.active_companion_preset == safe_id:
                reloaded = get_companion_preset(safe_id)
                if reloaded:
                    cfg = apply_preset_to_config(cfg, reloaded, preserve_privacy_and_hw=True)
                    save_companion_config(cfg)
            elif outcome == "deleted" and cfg.active_companion_preset == safe_id:
                default_pack = get_companion_preset("hecos_default")
                if default_pack:
                    cfg = apply_preset_to_config(cfg, default_pack, preserve_privacy_and_hw=True)
                    save_companion_config(cfg)

            return _full_state_response(cfg, {"outcome": outcome})
        except Exception as exc:
            logger.error(f"[Ext:Companion] DELETE presets error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/presets/<preset_id>/export", methods=["GET"])
    @login_required
    def api_companion_export_preset(preset_id):
        try:
            strip_phones = request.args.get("strip_phones", "1").strip().lower() not in ("0", "false", "no")
            cfg = load_companion_config()
            if preset_id in ("__current__", "current"):
                active_meta = get_companion_preset(cfg.active_companion_preset)
                pack = build_pack_from_config(
                    cfg,
                    preset_id=cfg.active_companion_preset or "custom_companion",
                    name=(active_meta.name if active_meta else "Custom Companion Pack"),
                    description=(active_meta.description if active_meta else ""),
                    icon=(active_meta.icon if active_meta else "fa-heart-pulse"),
                    author=(active_meta.author if active_meta else "User"),
                    tags=(active_meta.tags if active_meta else []),
                )
            else:
                pack = get_companion_preset(preset_id)
                if pack is None:
                    return jsonify({"ok": False, "error": f"Preset '{preset_id}' not found"}), 404

            exported = export_companion_pack(pack, strip_personal_phones=strip_phones)
            return jsonify({
                "ok": True,
                "filename": f"{pack.id}.hecos-companion.json",
                "strip_personal_phones": strip_phones,
                "pack": exported,
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET presets/export error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/presets/import", methods=["POST"])
    @login_required
    def api_companion_import_preset():
        try:
            data = request.get_json(silent=True) or {}
            raw_pack = data.get("pack") if isinstance(data.get("pack"), dict) else data
            overwrite = bool(data.get("overwrite", False))
            apply_now = bool(data.get("apply_now", True))

            imported = import_companion_pack(raw_pack, overwrite=overwrite)
            cfg = load_companion_config()
            dep_report = inspect_preset_dependencies(imported, lang=cfg.language)
            if apply_now and dep_report["satisfied"]:
                cfg = apply_preset_to_config(cfg, imported, preserve_privacy_and_hw=True)
                save_companion_config(cfg)
                eng = get_proactive_engine()
                eng.sync_sensors_with_config(cfg)
                eng._broadcast_status(cfg)

            logger.info(f"[PROACTIVE:API] Imported Companion Pack '{imported.id}' (apply_now={apply_now}, deps_ok={dep_report['satisfied']}).")
            return _full_state_response(cfg, {
                "imported_preset": imported.to_summary(),
                "dependency_report": dep_report,
                "requires_dependencies": apply_now and not dep_report["satisfied"],
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST presets/import error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/events", methods=["POST"])
    @login_required
    def api_companion_upsert_custom_event():
        """Create or update a dynamic custom proactive event in the active configuration."""
        try:
            data = request.get_json(silent=True) or {}
            ev_raw = data.get("event") if isinstance(data.get("event"), dict) else data
            ev_def = ProactiveEventDefinition.model_validate(ev_raw)
            ev_def.is_builtin = ev_def.id in BUILTIN_EVENT_CATALOG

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
                cfg.rules[ev_def.id] = RuleConfig.model_validate({**base_dict, **rule_patch})
            elif ev_def.id not in cfg.rules:
                cfg.rules[ev_def.id] = RuleConfig(
                    enabled=ev_def.default_enabled,
                    severity=ev_def.severity,
                    cooldown_sec=ev_def.default_cooldown_sec,
                    channels=list(ev_def.default_channels or ["voice_tts", "webui_chat"]),
                    fallback_template="",
                )
            else:
                # Sync updated severity cleanly
                cfg.rules[ev_def.id].severity = ev_def.severity

            save_companion_config(cfg)
            eng = get_proactive_engine()
            eng.sync_sensors_with_config(cfg)
            logger.info(f"[PROACTIVE:API] Saved dynamic event '{ev_def.id}' (trigger={ev_def.trigger_type}, action={ev_def.context_action}).")
            return _full_state_response(cfg, {"saved_event": ev_def.to_catalog_entry()})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST custom event error: {exc}")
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

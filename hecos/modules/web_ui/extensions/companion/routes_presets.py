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
    create_custom_companion_preset,
    delete_companion_preset,
    duplicate_companion_preset,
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
    rename_companion_preset,
    save_companion_config,
    save_companion_preset,
)
from hecos.core.proactive.events.builtin_catalog import BUILTIN_EVENT_CATALOG
from hecos.core.proactive.presets.schema import sanitize_preset_id


def _enrich_preset_summaries(packs, cfg: CompanionConfig):
    def_id = getattr(cfg, "default_companion_preset", "hecos_default") or "hecos_default"
    out = []
    for p in packs:
        s = p.to_summary()
        s["is_default"] = (p.id == def_id)
        out.append(s)
    return out


def _full_state_response(cfg: CompanionConfig, extra: dict | None = None):
    eng = get_proactive_engine()
    _, _, loaded_epacks = load_installed_event_packs()
    packs = list_companion_presets()
    payload = {
        "ok": True,
        "config": cfg.model_dump(mode="json"),
        "catalog": get_merged_event_catalog(cfg.custom_events),
        "categories": get_category_catalog(),
        "installed_event_packs": loaded_epacks,
        "companion_presets": _enrich_preset_summaries(packs, cfg),
        "default_companion_preset": getattr(cfg, "default_companion_preset", "hecos_default") or "hecos_default",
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
                "default_companion_preset": getattr(cfg, "default_companion_preset", "hecos_default") or "hecos_default",
                "presets": _enrich_preset_summaries(packs, cfg),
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

    @app.route("/api/ext/companion/presets/new", methods=["POST"])
    @login_required
    def api_companion_new_preset():
        """Create a brand-new editable custom Companion Preset from current Hub config."""
        try:
            data = request.get_json(silent=True) or {}
            cfg = load_companion_config()
            name = str(data.get("name") or "").strip()
            description = str(data.get("description") or "").strip()
            raw_id = str(data.get("id") or "").strip()
            overwrite = bool(data.get("overwrite", False))

            saved = create_custom_companion_preset(
                cfg,
                name=name,
                description=description,
                preset_id=raw_id,
                overwrite=overwrite,
            )
            cfg.active_companion_preset = saved.id
            save_companion_config(cfg)
            return _full_state_response(cfg, {"saved_preset": saved.to_summary()})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST presets/new error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/presets/save", methods=["POST"])
    @login_required
    def api_companion_save_preset():
        try:
            data = request.get_json(silent=True) or {}
            cfg = load_companion_config()
            name = str(data.get("name") or "").strip()
            raw_id = str(data.get("id") or "").strip()
            strict_update = bool(data.get("strict_update", False))
            if not raw_id and not name:
                raw_id = cfg.active_companion_preset or "custom_companion"
            preset_id = sanitize_preset_id(raw_id or name)
            existing = get_companion_preset(preset_id)

            if strict_update and existing is not None and existing.is_builtin:
                return jsonify({
                    "ok": False,
                    "requires_copy": True,
                    "error": f"Built-in preset '{existing.name}' cannot be overwritten. Use Duplicate or New to save a custom editable copy.",
                }), 400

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

    @app.route("/api/ext/companion/presets/rename", methods=["POST"])
    @login_required
    def api_companion_rename_preset():
        try:
            data = request.get_json(silent=True) or {}
            old_id = str(data.get("old_id") or data.get("preset_id") or "").strip()
            new_name = str(data.get("new_name") or data.get("name") or "").strip()
            new_desc = data.get("description") if "description" in data else None
            if not old_id or not new_name:
                return jsonify({"ok": False, "error": "Missing old_id or new_name"}), 400

            norm_old = sanitize_preset_id(old_id)
            renamed = rename_companion_preset(norm_old, new_name, new_description=new_desc)

            cfg = load_companion_config()
            changed = False
            if cfg.active_companion_preset == norm_old:
                cfg.active_companion_preset = renamed.id
                changed = True
            if getattr(cfg, "default_companion_preset", "") == norm_old:
                cfg.default_companion_preset = renamed.id
                changed = True
            if changed:
                save_companion_config(cfg)

            return _full_state_response(cfg, {"renamed_preset": renamed.to_summary()})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST presets/rename error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/presets/duplicate", methods=["POST"])
    @login_required
    def api_companion_duplicate_preset():
        try:
            data = request.get_json(silent=True) or {}
            source_id = str(data.get("source_id") or data.get("preset_id") or "").strip()
            new_name = str(data.get("new_name") or data.get("name") or "").strip() or None
            if not source_id:
                return jsonify({"ok": False, "error": "Missing source_id"}), 400

            dup = duplicate_companion_preset(source_id, new_name=new_name)
            cfg = load_companion_config()
            cfg = apply_preset_to_config(cfg, dup, preserve_privacy_and_hw=True)
            save_companion_config(cfg)
            eng = get_proactive_engine()
            eng.sync_sensors_with_config(cfg)
            eng._broadcast_status(cfg)

            return _full_state_response(cfg, {"duplicated_preset": dup.to_summary()})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST presets/duplicate error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/presets/<preset_id>/reset", methods=["POST"])
    @login_required
    def api_companion_reset_preset(preset_id):
        """Reload saved preset settings (and reset built-ins back to factory defaults if factory=True)."""
        try:
            data = request.get_json(silent=True) or {}
            restore_factory = bool(data.get("factory", True))
            safe_id = sanitize_preset_id(preset_id)
            pack = get_companion_preset(safe_id)
            if pack is None:
                return jsonify({"ok": False, "error": f"Preset '{safe_id}' not found"}), 404

            outcome = "reloaded"
            if pack.is_builtin and restore_factory:
                _, outcome = delete_companion_preset(safe_id)
                pack = get_companion_preset(safe_id) or pack

            cfg = load_companion_config()
            cfg = apply_preset_to_config(cfg, pack, preserve_privacy_and_hw=True)
            save_companion_config(cfg)
            eng = get_proactive_engine()
            eng.sync_sensors_with_config(cfg)
            eng._broadcast_status(cfg)

            return _full_state_response(cfg, {"reset_preset": pack.to_summary(), "outcome": outcome})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST presets/reset error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/presets/<preset_id>/default", methods=["POST"])
    @login_required
    def api_companion_toggle_default_preset(preset_id):
        """Mark or unmark a Companion Preset as the startup default."""
        try:
            safe_id = sanitize_preset_id(preset_id)
            pack = get_companion_preset(safe_id)
            if pack is None:
                return jsonify({"ok": False, "error": f"Preset '{safe_id}' not found"}), 404

            cfg = load_companion_config()
            curr_def = getattr(cfg, "default_companion_preset", "hecos_default") or "hecos_default"
            if curr_def == safe_id and safe_id != "hecos_default":
                cfg.default_companion_preset = "hecos_default"
                is_def = False
            else:
                cfg.default_companion_preset = safe_id
                is_def = True
            save_companion_config(cfg)
            return _full_state_response(cfg, {
                "default_companion_preset": cfg.default_companion_preset,
                "is_default": is_def,
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST presets/default error: {exc}")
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
            if outcome == "deleted":
                if getattr(cfg, "default_companion_preset", "") == safe_id:
                    cfg.default_companion_preset = "hecos_default"
                if cfg.active_companion_preset == safe_id:
                    fallback_id = getattr(cfg, "default_companion_preset", "hecos_default") or "hecos_default"
                    default_pack = get_companion_preset(fallback_id) or get_companion_preset("hecos_default")
                    if default_pack:
                        cfg = apply_preset_to_config(cfg, default_pack, preserve_privacy_and_hw=True)
                save_companion_config(cfg)
            elif outcome == "reset_builtin" and cfg.active_companion_preset == safe_id:
                reloaded = get_companion_preset(safe_id)
                if reloaded:
                    cfg = apply_preset_to_config(cfg, reloaded, preserve_privacy_and_hw=True)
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

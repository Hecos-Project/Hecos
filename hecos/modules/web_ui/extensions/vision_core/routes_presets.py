"""
hecos/modules/web_ui/extensions/vision_core/routes_presets.py
REST endpoints for Visual Perception Presets CRUD (List, Apply, New, Save/Update,
Rename, Duplicate, Reset, Set Default, Delete).
"""
from __future__ import annotations

from flask import jsonify, request
from flask_login import login_required

from hecos.core.logging import logger
from hecos.core.vision_core import (
    get_vision_core,
    save_vision_core_config,
    update_vision_core_sections,
)
from hecos.core.vision_core.presets import (
    apply_vision_preset_to_config,
    build_vision_pack_from_config,
    create_custom_vision_preset,
    delete_vision_preset,
    duplicate_vision_preset,
    export_vision_pack,
    get_vision_preset,
    import_vision_pack,
    list_vision_presets,
    rename_vision_preset,
    reset_vision_preset_factory,
    update_custom_vision_preset,
)


def enrich_vision_preset_summaries(packs, cfg) -> list[dict]:
    def_id = getattr(cfg, "default_vision_preset", "balanced_companion") or "balanced_companion"
    out = []
    for p in packs:
        s = p.to_summary()
        s["is_default"] = (p.id == def_id)
        out.append(s)
    return out


def _full_vision_state(svc, extra: dict | None = None):
    cfg = svc.get_config(force_reload=True)
    packs = list_vision_presets()
    payload = {
        "ok": True,
        "config": cfg.model_dump(mode="json"),
        "status": svc.get_status(probe_cameras=False),
        "vision_presets": enrich_vision_preset_summaries(packs, cfg),
        "active_vision_preset": getattr(cfg, "active_vision_preset", "balanced_companion") or "balanced_companion",
        "default_vision_preset": getattr(cfg, "default_vision_preset", "balanced_companion") or "balanced_companion",
    }
    if extra:
        payload.update(extra)
    return jsonify(payload)


def init_vision_preset_routes(app) -> None:
    """Mount Visual Perception Presets CRUD endpoints on the Flask app."""

    @app.route("/api/ext/vision_core/presets", methods=["GET"])
    @login_required
    def api_vision_list_presets():
        try:
            svc = get_vision_core()
            cfg = svc.get_config(force_reload=True)
            packs = list_vision_presets()
            return jsonify({
                "ok": True,
                "active_vision_preset": getattr(cfg, "active_vision_preset", "balanced_companion") or "balanced_companion",
                "default_vision_preset": getattr(cfg, "default_vision_preset", "balanced_companion") or "balanced_companion",
                "presets": enrich_vision_preset_summaries(packs, cfg),
            })
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] GET presets error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/presets/apply", methods=["POST"])
    @login_required
    def api_vision_apply_preset():
        try:
            data = request.get_json(silent=True) or {}
            preset_id = str(data.get("preset_id") or "").strip()
            if not preset_id:
                return jsonify({"ok": False, "error": "Missing preset_id"}), 400
            pack = get_vision_preset(preset_id)
            if pack is None:
                return jsonify({"ok": False, "error": f"Vision preset '{preset_id}' not found"}), 404
            svc = get_vision_core()
            curr = svc.get_config(force_reload=True)
            updated = apply_vision_preset_to_config(curr, pack, preserve_privacy_and_hw=True)
            save_vision_core_config(updated)
            svc.sync_from_config()
            logger.info(f"[VISION:PRESETS] Applied Vision Preset '{pack.id}' ({pack.name}).")
            return _full_vision_state(svc, {"applied_preset": pack.to_summary()})
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] POST presets/apply error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/vision_core/presets/new", methods=["POST"])
    @login_required
    def api_vision_new_preset():
        try:
            data = request.get_json(silent=True) or {}
            name = str(data.get("name") or "").strip()
            description = str(data.get("description") or "").strip()
            if not name:
                return jsonify({"ok": False, "error": "Preset name is required."}), 400
            svc = get_vision_core()
            curr = svc.get_config(force_reload=True)
            pack = create_custom_vision_preset(curr, name=name, description=description)
            updated = update_vision_core_sections({"active_vision_preset": pack.id})
            svc.sync_from_config()
            return _full_vision_state(svc, {"saved_preset": pack.to_summary(), "config": updated.model_dump(mode="json")})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/vision_core/presets/save", methods=["POST"])
    @login_required
    def api_vision_save_preset():
        try:
            data = request.get_json(silent=True) or {}
            pid = str(data.get("id") or "").strip()
            if not pid:
                return jsonify({"ok": False, "error": "Missing preset id"}), 400
            svc = get_vision_core()
            curr = svc.get_config(force_reload=True)
            pack = update_custom_vision_preset(
                curr,
                preset_id=pid,
                name=data.get("name"),
                description=data.get("description"),
            )
            update_vision_core_sections({"active_vision_preset": pack.id})
            svc.sync_from_config()
            return _full_vision_state(svc, {"saved_preset": pack.to_summary()})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/vision_core/presets/rename", methods=["POST"])
    @login_required
    def api_vision_rename_preset():
        try:
            data = request.get_json(silent=True) or {}
            old_id = str(data.get("old_id") or "").strip()
            new_name = str(data.get("new_name") or "").strip()
            if not old_id or not new_name:
                return jsonify({"ok": False, "error": "old_id and new_name are required"}), 400
            pack = rename_vision_preset(old_id, new_name)
            svc = get_vision_core()
            return _full_vision_state(svc, {"renamed_preset": pack.to_summary()})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/vision_core/presets/duplicate", methods=["POST"])
    @login_required
    def api_vision_duplicate_preset():
        try:
            data = request.get_json(silent=True) or {}
            src_id = str(data.get("source_id") or "").strip()
            new_name = str(data.get("new_name") or "").strip()
            if not src_id:
                return jsonify({"ok": False, "error": "source_id is required"}), 400
            clone = duplicate_vision_preset(src_id, new_name=new_name)
            svc = get_vision_core()
            curr = svc.get_config(force_reload=True)
            updated = apply_vision_preset_to_config(curr, clone, preserve_privacy_and_hw=True)
            save_vision_core_config(updated)
            svc.sync_from_config()
            return _full_vision_state(svc, {"duplicated_preset": clone.to_summary()})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/vision_core/presets/<preset_id>/reset", methods=["POST"])
    @login_required
    def api_vision_reset_preset(preset_id: str):
        try:
            pack = reset_vision_preset_factory(preset_id)
            svc = get_vision_core()
            curr = svc.get_config(force_reload=True)
            updated = apply_vision_preset_to_config(curr, pack, preserve_privacy_and_hw=True)
            save_vision_core_config(updated)
            svc.sync_from_config()
            return _full_vision_state(svc, {"applied_preset": pack.to_summary()})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/vision_core/presets/<preset_id>/default", methods=["POST"])
    @login_required
    def api_vision_default_preset(preset_id: str):
        try:
            pack = get_vision_preset(preset_id)
            if pack is None:
                return jsonify({"ok": False, "error": f"Preset '{preset_id}' not found"}), 404
            update_vision_core_sections({"default_vision_preset": pack.id})
            svc = get_vision_core()
            return _full_vision_state(svc)
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/vision_core/presets/<preset_id>", methods=["DELETE"])
    @login_required
    def api_vision_delete_preset(preset_id: str):
        try:
            deleted = delete_vision_preset(preset_id)
            if not deleted:
                return jsonify({"ok": False, "error": "Preset not found"}), 404
            svc = get_vision_core()
            curr = svc.get_config(force_reload=True)
            if curr.active_vision_preset == preset_id:
                fb_id = curr.default_vision_preset or "balanced_companion"
                fb_pack = get_vision_preset(fb_id) or get_vision_preset("balanced_companion")
                if fb_pack:
                    curr = apply_vision_preset_to_config(curr, fb_pack, preserve_privacy_and_hw=True)
                    save_vision_core_config(curr)
                    svc.sync_from_config()
            return _full_vision_state(svc)
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/vision_core/presets/<preset_id>/export", methods=["GET"])
    @login_required
    def api_vision_export_preset(preset_id: str):
        try:
            svc = get_vision_core()
            cfg = svc.get_config(force_reload=True)
            if preset_id == "__current__":
                active_id = getattr(cfg, "active_vision_preset", "balanced_companion") or "custom_vision"
                active_meta = get_vision_preset(active_id)
                pack = build_vision_pack_from_config(
                    cfg,
                    preset_id=active_id,
                    name=(active_meta.name if active_meta else active_id),
                    description=(active_meta.description if active_meta else "Exported Visual Perception preset"),
                )
            else:
                pack = get_vision_preset(preset_id)
                if pack is None:
                    return jsonify({"ok": False, "error": f"Preset '{preset_id}' not found"}), 404
            exported = export_vision_pack(pack)
            return jsonify({
                "ok": True,
                "filename": f"{pack.id}.hecos-vision.json",
                "pack": exported,
            })
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] GET presets/export error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/vision_core/presets/import", methods=["POST"])
    @login_required
    def api_vision_import_preset():
        try:
            data = request.get_json(silent=True) or {}
            raw_pack = data.get("pack") if isinstance(data.get("pack"), dict) else data
            overwrite = bool(data.get("overwrite", False))
            apply_now = bool(data.get("apply_now", True))
            imported = import_vision_pack(raw_pack, overwrite=overwrite)
            svc = get_vision_core()
            if apply_now:
                curr = svc.get_config(force_reload=True)
                updated = apply_vision_preset_to_config(curr, imported, preserve_privacy_and_hw=True)
                save_vision_core_config(updated)
                svc.sync_from_config()
            logger.info(f"[VISION:PRESETS] Imported Vision Pack '{imported.id}' (apply_now={apply_now}).")
            return _full_vision_state(svc, {"imported_preset": imported.to_summary()})
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] POST presets/import error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

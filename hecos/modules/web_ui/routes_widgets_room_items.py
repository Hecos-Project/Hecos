"""
routes_widgets_room_items.py
─────────────────────────────────────────────────────────────────────────────
Per-widget Control Room routes: iframe rendering, visibility toggle, span,
height, display rename, and page widget layout ordering.
"""
from flask import jsonify, make_response, render_template, request
from flask_login import login_required

from .routes_widgets_api import invalidate_widgets_cache
from .widgets_room_helpers import (
    _base_widget_id,
    _dedup_ids,
    _extract_widget_prefs,
    _find_base_manifest,
    _load_or_init_pages,
    _persist_pages,
    _resolve_slot_identity,
    _resolve_widget_display_name,
    _resolve_widget_icon,
    _resolve_widget_manifest,
    _sanitize_name,
)


def register_widget_room_item_routes(app, config_manager, _log, _get_config, _save_config) -> None:
    """Register per-widget Control Room endpoints onto the WebUI Flask app."""

    @app.route("/api/widgets/room/<ext_id>/frame", methods=["GET"])
    @login_required
    def api_render_room_widget_frame(ext_id):
        from hecos.core.system.extension_loader import get_all_widgets
        from hecos.core.i18n.translator import t, get_translator

        cfg = _get_config()
        widgets = get_all_widgets(config=cfg)
        active_map = {w["extension_id"]: w for w in widgets if w.get("extension_id")}
        manifest = _resolve_widget_manifest(ext_id, active_map, cfg=cfg)
        if not manifest:
            return "Widget not found", 404

        base_ext_id = str(manifest.get("base_extension_id") or _base_widget_id(ext_id))
        prefs = _extract_widget_prefs(cfg, ext_id)
        widget_theme = prefs.get("theme", "default")
        if hasattr(widget_theme, "value"):
            widget_theme = widget_theme.value

        is_multi = bool(manifest.get("multi_instance"))
        slot_ident = _resolve_slot_identity(ext_id, manifest, cfg=cfg) if is_multi else {}
        disp_name = (
            _resolve_widget_display_name(manifest.get("display_name"), base_ext_id)
            if is_multi
            else str(prefs.get("display_name") or _resolve_widget_display_name(manifest.get("display_name"), base_ext_id))
        )

        html = render_template(
            "modules/control_room_widget_frame.html",
            ext_id=ext_id,
            base_ext_id=base_ext_id,
            in_control_room=True,
            preselect_camera=str(manifest.get("preselect_camera") or ""),
            widget_display_name=disp_name,
            widget_icon=_resolve_widget_icon(manifest.get("icon"), base_ext_id),
            widget_cam_name=slot_ident.get("display_name", ""),
            widget_cam_number=slot_ident.get("cam_number", 0),
            widget_cam_code=slot_ident.get("cam_code", ""),
            ext_manifest=manifest,
            widget_theme=widget_theme,
            zconfig=cfg,
            translations=get_translator().get_translations(),
            t=t,
        )
        resp = make_response(html)
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return resp

    @app.route("/api/widgets/<ext_id>/room_visible", methods=["POST"])
    @login_required
    def api_set_widget_room_visible(ext_id):
        from hecos.core.system.extension_loader import get_all_widgets
        data = request.get_json(silent=True) or {}
        if "visible" not in data:
            return jsonify({"ok": False, "error": "'visible' field required"}), 400

        visible = bool(data["visible"])
        page_id = (data.get("page_id") or "").strip()

        cfg = _get_config()
        all_widgets = get_all_widgets(config=cfg)
        pages = _load_or_init_pages(cfg, all_widgets, config_manager, _save_config, auto_persist=False)

        if page_id:
            target = next((p for p in pages if p["id"] == page_id), None)
            if target is not None:
                if visible:
                    if ext_id not in target["widgets"]:
                        target["widgets"].append(ext_id)
                else:
                    target["widgets"] = [w for w in target["widgets"] if w != ext_id]
        else:
            if visible:
                already_present = any(ext_id in p["widgets"] for p in pages)
                if not already_present and pages:
                    pages[0]["widgets"].append(ext_id)
            else:
                for p in pages:
                    p["widgets"] = [w for w in p["widgets"] if w != ext_id]

        _log.info(f"WIDGETS: Unified room visibility [{ext_id}] -> {visible} (page={page_id or 'all'})")
        if _persist_pages(pages, config_manager, _save_config, affected_widget_ids=[ext_id]):
            still_in_room = any(ext_id in p["widgets"] for p in pages)
            return jsonify({"ok": True, "ext_id": ext_id, "room_visible": still_in_room})
        return jsonify({"ok": False, "error": "Failed to update config"}), 500

    @app.route("/api/widgets/<ext_id>/room_span", methods=["POST"])
    @login_required
    def api_set_widget_room_span(ext_id):
        data = request.get_json(silent=True) or {}
        span = data.get("span", 1)
        if span not in (1, 2):
            return jsonify({"ok": False, "error": "span must be 1 or 2"}), 400
        _log.info(f"WIDGETS: Unified room span [{ext_id}] -> {span}")
        if config_manager.set(span, "widgets", "per_widget", ext_id, "room_span"):
            _save_config()
            invalidate_widgets_cache()
            return jsonify({"ok": True, "ext_id": ext_id, "room_span": span})
        return jsonify({"ok": False, "error": "Failed to update config"}), 500

    @app.route("/api/widgets/<ext_id>/room_height", methods=["POST"])
    @login_required
    def api_set_widget_room_height(ext_id):
        data = request.get_json(silent=True) or {}
        height = data.get("height")
        _log.info(f"WIDGETS: Unified room height [{ext_id}] -> {height}")
        if config_manager.set(height, "widgets", "per_widget", ext_id, "room_height"):
            _save_config()
            invalidate_widgets_cache()
            return jsonify({"ok": True, "ext_id": ext_id, "room_height": height})
        return jsonify({"ok": False, "error": "Failed to update config"}), 500

    @app.route("/api/widgets/<ext_id>/room_name", methods=["POST"])
    @login_required
    def api_set_widget_room_name(ext_id):
        data = request.get_json(silent=True) or {}
        raw_name = _sanitize_name(data.get("display_name") or data.get("name") or "")
        base_id = _base_widget_id(ext_id)

        config_manager.set(raw_name or "", "widgets", "per_widget", ext_id, "display_name")
        raw_num = data.get("cam_number")
        if isinstance(raw_num, int) and raw_num > 0:
            config_manager.set(raw_num, "widgets", "per_widget", ext_id, "cam_number")

        _save_config()
        invalidate_widgets_cache()

        from hecos.core.system.extension_loader import get_all_widgets
        updated_cfg = _get_config()
        all_widgets = get_all_widgets(config=updated_cfg)
        active_map = {w["extension_id"]: w for w in all_widgets if w.get("extension_id")}
        _, base_manifest = _find_base_manifest(base_id, active_map)
        if base_manifest and base_manifest.get("multi_instance"):
            ident = _resolve_slot_identity(ext_id, base_manifest, cfg=updated_cfg)
            return jsonify({
                "ok": True,
                "ext_id": ext_id,
                "display_name": ident["display_name"],
                "cam_number": ident["cam_number"],
                "cam_code": ident["cam_code"],
            })

        return jsonify({
            "ok": True,
            "ext_id": ext_id,
            "display_name": raw_name or _resolve_widget_display_name((base_manifest or {}).get("display_name"), base_id),
        })

    @app.route("/api/widgets/room/layout", methods=["PATCH"])
    @login_required
    def api_set_room_layout():
        from hecos.core.system.extension_loader import get_all_widgets
        data = request.get_json(silent=True) or {}
        layout = data.get("layout")
        page_id = (data.get("page_id") or "").strip()
        if not isinstance(layout, list):
            return jsonify({"ok": False, "error": "'layout' must be an array of ext_ids"}), 400

        clean_layout = _dedup_ids(layout)
        cfg = _get_config()
        all_widgets = get_all_widgets(config=cfg)
        pages = _load_or_init_pages(cfg, all_widgets, config_manager, _save_config, auto_persist=False)

        target = next((p for p in pages if p["id"] == page_id), None) if page_id else (pages[0] if pages else None)
        if target is not None:
            active_ids = {
                w["extension_id"]
                for w in all_widgets
                if w.get("extension_id") and w.get("enabled", True) and w.get("plugin_active", True)
            }
            inactive_tail = [wid for wid in target["widgets"] if _base_widget_id(wid) not in active_ids and wid not in clean_layout]
            target["widgets"] = clean_layout + inactive_tail
            _log.info(f"WIDGETS: Saving unified layout for page [{target['id']}] -> {clean_layout}")
            if _persist_pages(pages, config_manager, _save_config):
                return jsonify({"ok": True, "page_id": target["id"], "layout": clean_layout})
            return jsonify({"ok": False, "error": "Failed to update layout"}), 500

        if config_manager.set(clean_layout, "widgets", "room_layout"):
            _save_config()
            return jsonify({"ok": True})
        return jsonify({"ok": False, "error": "Failed to update layout"}), 500

"""
routes_widgets_room.py
─────────────────────────────────────────────────────────────────────────────
Hecos WebUI — Control Room Logic Routes
Handles the unified multi-page dashboard configuration (pages, widget
assignment, visibility, spanning, height, and layout order) shared between
Module A (Chat Control Room) and Module B (Standalone /home Control Room).
─────────────────────────────────────────────────────────────────────────────
"""
import re
import unicodedata
import uuid
from flask import jsonify, request, make_response, render_template
from flask_login import login_required

from .routes_widgets_api import invalidate_widgets_cache

from .widgets_room_helpers import (
    _DEFAULT_PAGE_ICON,
    _DEFAULT_PAGE_ID,
    _DEFAULT_PAGE_NAME,
    _as_dict,
    _base_widget_id,
    _collect_slots_by_widget,
    _dedup_ids,
    _enrich_room_widget,
    _extract_slot_number,
    _extract_widget_prefs,
    _find_base_manifest,
    _load_or_init_pages,
    _make_page_id,
    _persist_pages,
    _resolve_slot_identity,
    _resolve_widget_display_name,
    _resolve_widget_icon,
    _resolve_widget_manifest,
    _sanitize_icon,
    _sanitize_name,
    _serialize_pages,
)


def init_widget_room_routes(app, config_manager, _log, _get_config, _save_config):

    @app.route("/api/widgets/room", methods=["GET"])
    @login_required
    def api_render_room_widgets():
        """
        Returns the unified pages list, resolved active_page_id, ordered widget
        metadata for the active page, and the catalog of all installed widgets.
        Shared identically by Module A (Chat) and Module B (Standalone /home).
        """
        from hecos.core.system.extension_loader import get_all_widgets
        ctx = request.args.get("context", "sidebar")
        requested_page_id = (request.args.get("page_id") or "").strip()

        cfg = _get_config()
        all_widgets = get_all_widgets(config=cfg)
        active_map = {
            w["extension_id"]: w
            for w in all_widgets
            if w.get("extension_id") and w.get("enabled", True) and w.get("plugin_active", True)
        }

        pages = _load_or_init_pages(cfg, all_widgets, config_manager, _save_config, auto_persist=True)

        # Resolve active page
        active_page = next((p for p in pages if p["id"] == requested_page_id), None)
        if active_page is None:
            active_page = pages[0]

        slots_by_widget = _collect_slots_by_widget(active_map)
        room_widgets = []
        for ext_id in active_page["widgets"]:
            w = _resolve_widget_manifest(ext_id, active_map, slots_by_widget, cfg=cfg)
            if w:
                room_widgets.append(_enrich_room_widget(w, cfg))

        # Build reverse map: widget -> list of page IDs containing it
        widget_pages_map = {}
        for p in pages:
            for wid in p["widgets"]:
                widget_pages_map.setdefault(wid, []).append(p["id"])

        available_widgets = []
        seen_avail = set()
        for ext_id, w in active_map.items():
            seen_avail.add(ext_id)
            prefs = _extract_widget_prefs(cfg, ext_id)
            custom_disp = str(prefs.get("display_name") or "").strip()
            disp = _resolve_widget_display_name(w.get("display_name"), ext_id) if w.get("multi_instance") else (custom_disp or _resolve_widget_display_name(w.get("display_name"), ext_id))
            item_meta = {
                "extension_id": ext_id,
                "display_name": disp,
                "description": _resolve_widget_display_name(w.get("description"), "") if w.get("description") else "",
                "version": w.get("version") or "1.0",
                "icon": _resolve_widget_icon(w.get("icon"), ext_id),
                "visible": bool(w.get("visible", False)),
                "room_visible": bool(ext_id in widget_pages_map),
                "pages": widget_pages_map.get(ext_id, []),
                "multi_instance": bool(w.get("multi_instance", False)),
                "allow_rename": bool(w.get("allow_rename", False)),
                "slot_prefix": str(w.get("slot_prefix") or "slot"),
                "slot_code_prefix": str(w.get("slot_code_prefix") or "SLOT"),
                "slot_label": str(w.get("slot_label") or disp),
            }
            if w.get("multi_instance"):
                ident = _resolve_slot_identity(ext_id, w, cfg=cfg, slots_by_id=slots_by_widget.get(ext_id))
                item_meta["display_name"] = ident["widget_title"]
                item_meta["cam_display_name"] = ident["display_name"]
                item_meta["cam_number"] = ident["cam_number"]
                item_meta["cam_code"] = ident["cam_code"]
            available_widgets.append(item_meta)

        # Include dynamic slots and existing multi-instance tiles cleanly via manifest capabilities
        for base_id, base_manifest in active_map.items():
            if not base_manifest.get("multi_instance"):
                continue
            dyn_slots = slots_by_widget.get(base_id) or {}
            for sid in dyn_slots:
                v_id = f"{base_id}__{sid}"
                if v_id not in seen_avail:
                    seen_avail.add(v_id)
                    vm = _resolve_widget_manifest(v_id, active_map, dyn_slots, cfg=cfg)
                    if vm:
                        available_widgets.append({
                            "extension_id": v_id,
                            "display_name": f"{vm['display_name']} — {vm.get('cam_code', '')} ({vm.get('cam_display_name', '')})",
                            "cam_number": vm.get("cam_number"),
                            "cam_code": vm.get("cam_code"),
                            "description": vm["description"],
                            "version": vm.get("version") or "1.0",
                            "icon": _resolve_widget_icon(vm.get("icon"), base_id),
                            "visible": False,
                            "room_visible": bool(v_id in widget_pages_map),
                            "pages": widget_pages_map.get(v_id, []),
                            "multi_instance": True,
                            "allow_rename": bool(base_manifest.get("allow_rename", True)),
                        })
            for wid in list(widget_pages_map.keys()):
                if wid not in seen_avail and _find_base_manifest(_base_widget_id(wid), {base_id: base_manifest})[0]:
                    vm = _resolve_widget_manifest(wid, active_map, dyn_slots, cfg=cfg)
                    if vm:
                        seen_avail.add(wid)
                        available_widgets.append({
                            "extension_id": wid,
                            "display_name": f"{vm['display_name']} — {vm.get('cam_code', '')} ({vm.get('cam_display_name', '')})",
                            "cam_number": vm.get("cam_number"),
                            "cam_code": vm.get("cam_code"),
                            "description": vm["description"],
                            "version": vm.get("version") or "1.0",
                            "icon": _resolve_widget_icon(vm.get("icon"), base_id),
                            "visible": False,
                            "room_visible": True,
                            "pages": widget_pages_map.get(wid, []),
                            "multi_instance": True,
                            "allow_rename": bool(base_manifest.get("allow_rename", True)),
                        })

        _log.debug(
            f"[ROOM] [{ctx}] page={active_page['id']} returning "
            f"{len(room_widgets)} widgets across {len(pages)} pages"
        )

        resp = jsonify({
            "ok": True,
            "pages": _serialize_pages(pages, active_map, slots_by_widget),
            "active_page_id": active_page["id"],
            "widgets": room_widgets,
            "available_widgets": available_widgets,
        })
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return resp


    @app.route("/api/widgets/room/pages", methods=["GET"])
    @login_required
    def api_get_room_pages():
        from hecos.core.system.extension_loader import get_all_widgets
        cfg = _get_config()
        all_widgets = get_all_widgets(config=cfg)
        active_map = {
            w["extension_id"]: w
            for w in all_widgets
            if w.get("extension_id") and w.get("enabled", True) and w.get("plugin_active", True)
        }
        pages = _load_or_init_pages(cfg, all_widgets, config_manager, _save_config, auto_persist=True)
        resp = jsonify({"ok": True, "pages": _serialize_pages(pages, active_map)})
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return resp


    @app.route("/api/widgets/room/pages", methods=["POST"])
    @login_required
    def api_create_room_page():
        from hecos.core.system.extension_loader import get_all_widgets
        data = request.get_json(silent=True) or {}
        name = _sanitize_name(data.get("name", ""))
        if not name:
            return jsonify({"ok": False, "error": "Page name is required"}), 400

        icon = _sanitize_icon(data.get("icon"))
        initial_widgets = _dedup_ids(data.get("widgets") or [])

        cfg = _get_config()
        all_widgets = get_all_widgets(config=cfg)
        active_map = {
            w["extension_id"]: w
            for w in all_widgets
            if w.get("extension_id") and w.get("enabled", True) and w.get("plugin_active", True)
        }
        pages = _load_or_init_pages(cfg, all_widgets, config_manager, _save_config, auto_persist=False)

        existing_ids = {p["id"] for p in pages}
        new_page = {
            "id": _make_page_id(name, existing_ids),
            "name": name,
            "icon": icon,
            "widgets": initial_widgets,
        }
        pages.append(new_page)
        _log.info(f"WIDGETS: Creating Control Room page [{new_page['id']}] '{name}' ({icon})")

        if _persist_pages(pages, config_manager, _save_config, affected_widget_ids=initial_widgets):
            return jsonify({
                "ok": True,
                "page": new_page,
                "pages": _serialize_pages(pages, active_map),
            })
        return jsonify({"ok": False, "error": "Failed to save new page"}), 500


    @app.route("/api/widgets/room/pages/reorder", methods=["PATCH"])
    @login_required
    def api_reorder_room_pages():
        from hecos.core.system.extension_loader import get_all_widgets
        data = request.get_json(silent=True) or {}
        order = data.get("order")
        if not isinstance(order, list):
            return jsonify({"ok": False, "error": "'order' must be an array of page IDs"}), 400

        cfg = _get_config()
        all_widgets = get_all_widgets(config=cfg)
        active_map = {
            w["extension_id"]: w
            for w in all_widgets
            if w.get("extension_id") and w.get("enabled", True) and w.get("plugin_active", True)
        }
        pages = _load_or_init_pages(cfg, all_widgets, config_manager, _save_config, auto_persist=False)

        page_map = {p["id"]: p for p in pages}
        reordered = []
        seen = set()
        for pid in order:
            if isinstance(pid, str) and pid in page_map and pid not in seen:
                reordered.append(page_map[pid])
                seen.add(pid)
        for p in pages:
            if p["id"] not in seen:
                reordered.append(p)

        _log.info(f"WIDGETS: Reordering Control Room pages -> {[p['id'] for p in reordered]}")
        if _persist_pages(reordered, config_manager, _save_config):
            return jsonify({"ok": True, "pages": _serialize_pages(reordered, active_map)})
        return jsonify({"ok": False, "error": "Failed to reorder pages"}), 500


    @app.route("/api/widgets/room/pages/<page_id>", methods=["PATCH"])
    @login_required
    def api_update_room_page(page_id):
        from hecos.core.system.extension_loader import get_all_widgets
        data = request.get_json(silent=True) or {}

        cfg = _get_config()
        all_widgets = get_all_widgets(config=cfg)
        active_map = {
            w["extension_id"]: w
            for w in all_widgets
            if w.get("extension_id") and w.get("enabled", True) and w.get("plugin_active", True)
        }
        pages = _load_or_init_pages(cfg, all_widgets, config_manager, _save_config, auto_persist=False)

        target = next((p for p in pages if p["id"] == page_id), None)
        if target is None:
            return jsonify({"ok": False, "error": "Page not found"}), 404

        affected = set()

        if "name" in data:
            new_name = _sanitize_name(data["name"])
            if not new_name:
                return jsonify({"ok": False, "error": "Page name cannot be empty"}), 400
            target["name"] = new_name

        if "icon" in data:
            target["icon"] = _sanitize_icon(data["icon"])

        if "widgets" in data:
            if not isinstance(data["widgets"], list):
                return jsonify({"ok": False, "error": "'widgets' must be a list"}), 400
            old_set = set(target["widgets"])
            new_list = _dedup_ids(data["widgets"])
            affected.update(old_set.symmetric_difference(new_list))
            target["widgets"] = new_list

        if "add_widget" in data and isinstance(data["add_widget"], str):
            wid = data["add_widget"].strip()
            if wid:
                if wid not in target["widgets"]:
                    target["widgets"].append(wid)
                affected.add(wid)

        if "remove_widget" in data and isinstance(data["remove_widget"], str):
            wid = data["remove_widget"].strip()
            if wid:
                target["widgets"] = [w for w in target["widgets"] if w != wid]
                affected.add(wid)

        _log.info(f"WIDGETS: Updated Control Room page [{page_id}] -> name='{target['name']}', widgets={len(target['widgets'])}")
        if _persist_pages(pages, config_manager, _save_config, affected_widget_ids=affected):
            return jsonify({
                "ok": True,
                "page": target,
                "pages": _serialize_pages(pages, active_map),
            })
        return jsonify({"ok": False, "error": "Failed to update page"}), 500


    @app.route("/api/widgets/room/pages/<page_id>/move_widget", methods=["POST"])
    @login_required
    def api_move_widget_between_pages(page_id):
        from hecos.core.system.extension_loader import get_all_widgets
        data = request.get_json(silent=True) or {}
        ext_id = (data.get("ext_id") or "").strip()
        target_page_id = (data.get("target_page_id") or "").strip()
        copy_mode = bool(data.get("copy", False))

        if not ext_id or not target_page_id:
            return jsonify({"ok": False, "error": "'ext_id' and 'target_page_id' are required"}), 400

        cfg = _get_config()
        all_widgets = get_all_widgets(config=cfg)
        active_map = {
            w["extension_id"]: w
            for w in all_widgets
            if w.get("extension_id") and w.get("enabled", True) and w.get("plugin_active", True)
        }
        pages = _load_or_init_pages(cfg, all_widgets, config_manager, _save_config, auto_persist=False)

        src = next((p for p in pages if p["id"] == page_id), None)
        dst = next((p for p in pages if p["id"] == target_page_id), None)
        if src is None or dst is None:
            return jsonify({"ok": False, "error": "Source or target page not found"}), 404

        if not copy_mode and src["id"] != dst["id"]:
            src["widgets"] = [w for w in src["widgets"] if w != ext_id]
        if ext_id not in dst["widgets"]:
            dst["widgets"].append(ext_id)

        action = "Copied" if copy_mode else "Moved"
        _log.info(f"WIDGETS: {action} [{ext_id}] from page [{page_id}] -> [{target_page_id}]")

        if _persist_pages(pages, config_manager, _save_config, affected_widget_ids=[ext_id]):
            return jsonify({"ok": True, "pages": _serialize_pages(pages, active_map)})
        return jsonify({"ok": False, "error": "Failed to move widget"}), 500


    @app.route("/api/widgets/room/pages/<page_id>", methods=["DELETE"])
    @login_required
    def api_delete_room_page(page_id):
        from hecos.core.system.extension_loader import get_all_widgets
        cfg = _get_config()
        all_widgets = get_all_widgets(config=cfg)
        active_map = {
            w["extension_id"]: w
            for w in all_widgets
            if w.get("extension_id") and w.get("enabled", True) and w.get("plugin_active", True)
        }
        pages = _load_or_init_pages(cfg, all_widgets, config_manager, _save_config, auto_persist=False)

        if len(pages) <= 1:
            return jsonify({"ok": False, "error": "Cannot delete the last remaining page"}), 400

        target = next((p for p in pages if p["id"] == page_id), None)
        if target is None:
            return jsonify({"ok": False, "error": "Page not found"}), 404

        move_to_id = (request.args.get("move_widgets_to") or "").strip()
        if not move_to_id:
            body = request.get_json(silent=True) or {}
            move_to_id = (body.get("move_widgets_to") or "").strip()

        removed_widgets = list(target["widgets"])
        remaining = [p for p in pages if p["id"] != page_id]

        if move_to_id:
            dst = next((p for p in remaining if p["id"] == move_to_id), None)
            if dst is not None:
                for wid in removed_widgets:
                    if wid not in dst["widgets"]:
                        dst["widgets"].append(wid)

        _log.info(f"WIDGETS: Deleted Control Room page [{page_id}] ('{target['name']}')")
        if _persist_pages(remaining, config_manager, _save_config, affected_widget_ids=removed_widgets):
            return jsonify({
                "ok": True,
                "pages": _serialize_pages(remaining, active_map),
                "fallback_page_id": remaining[0]["id"],
            })
        return jsonify({"ok": False, "error": "Failed to delete page"}), 500


    from .routes_widgets_room_items import register_widget_room_item_routes
    register_widget_room_item_routes(app, config_manager, _log, _get_config, _save_config)

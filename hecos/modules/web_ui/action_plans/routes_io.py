"""
hecos/modules/web_ui/action_plans/routes_io.py
Folder open, multi-format Export/Import, and Native OS Dialog endpoints
extracted from action_plans/routes.py.
"""
from __future__ import annotations

import os
from flask import Response, jsonify, request

from hecos.core.action_plans import (
    get_action_plan_manager,
    resolve_media_plans_dir,
    sync_all_plans_to_media_dir,
)


def default_plans_initialdir(requested: str = "") -> str:
    clean = str(requested or "").strip()
    if clean and os.path.isdir(clean):
        return clean
    try:
        plans_dir = resolve_media_plans_dir()
        if plans_dir and os.path.isdir(plans_dir):
            return plans_dir
    except Exception:
        pass
    try:
        from hecos.core.constants import MEDIA_DIR
        ws_dir = os.path.join(MEDIA_DIR, "workspace")
        if os.path.isdir(ws_dir):
            return ws_dir
        if os.path.isdir(MEDIA_DIR):
            return MEDIA_DIR
    except Exception:
        pass
    docs = os.path.join(os.path.expanduser("~"), "Documents")
    return docs if os.path.isdir(docs) else os.path.expanduser("~")


def register_action_plan_io_routes(app, logger) -> None:
    """Register Action Plan folder, export, import, and native OS file dialog routes."""

    @app.route("/api/action-plans/open-folder", methods=["GET", "POST"])
    def api_open_action_plans_folder():
        try:
            if not os.environ.get("PYTEST_CURRENT_TEST"):
                sync_all_plans_to_media_dir()
            folder = resolve_media_plans_dir()
            from hecos.core.system.os_adapter import OSAdapter
            details = OSAdapter.open_path_detailed(folder)
            if details.get("ok"):
                return jsonify({"ok": True, "path": folder, "details": details})
            return jsonify({"ok": False, "path": folder, "error": details.get("error") or "Failed to open folder"}), 500
        except Exception as exc:
            logger.error(f"[ActionPlans] open-folder error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/action-plans/<plan_id>/export", methods=["GET"])
    def api_export_action_plan(plan_id: str):
        fmt = (request.args.get("format") or "md").strip().lower()
        inline = (request.args.get("inline") or "").strip().lower() in ("1", "true", "yes")
        res = get_action_plan_manager().export_plan(plan_id, fmt=fmt)
        if not res.get("ok"):
            return jsonify(res), 404
        resp = Response(res["content"], status=200, mimetype=res["mime"])
        if not inline:
            resp.headers["Content-Disposition"] = f'attachment; filename="{res["filename"]}"'
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/api/action-plans/<plan_id>/export-native", methods=["POST"])
    def api_export_action_plan_native(plan_id: str):
        from hecos.core.action_plans.io_codec import format_from_filename, normalize_export_format
        from hecos.modules.web_ui.routes_explorer import pick_native_os_path

        body = request.get_json(silent=True) or {}
        req_fmt = normalize_export_format(body.get("format") or "md")
        mgr = get_action_plan_manager()
        prep = mgr.export_plan(plan_id, fmt=req_fmt)
        if not prep.get("ok"):
            return jsonify(prep), 404

        init_dir = default_plans_initialdir(body.get("initialdir", ""))
        default_ext = ".hecos-plan.json" if req_fmt == "json" else f".{req_fmt}"
        try:
            chosen_path = pick_native_os_path(
                mode="save",
                title=str(body.get("title") or "Hecos — Export Action Plan"),
                initialdir=init_dir,
                initialfile=prep["filename"],
                defaultextension=default_ext,
                filetypes=[
                    ["Markdown Blueprint", "*.md"],
                    ["Interactive HTML Report", "*.html"],
                    ["Structured YAML Plan", "*.yaml *.yml"],
                    ["Hecos Action Plan JSON", "*.hecos-plan.json *.json"],
                    ["All Files", "*.*"],
                ],
            )
        except Exception as exc:
            logger.error(f"[ActionPlans] Native export dialog failed: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

        if not chosen_path:
            return jsonify({"ok": True, "cancelled": True}), 200

        eff_fmt = format_from_filename(chosen_path, default=req_fmt)
        final_res = mgr.export_plan(plan_id, fmt=eff_fmt)
        if not final_res.get("ok"):
            return jsonify(final_res), 400

        try:
            abs_path = os.path.abspath(chosen_path)
            parent = os.path.dirname(abs_path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(abs_path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(final_res["content"])
            logger.info(f"[ActionPlans] Exported plan {plan_id} ({eff_fmt}) -> {abs_path}")
            return jsonify({
                "ok": True,
                "cancelled": False,
                "path": abs_path,
                "directory": parent,
                "filename": os.path.basename(abs_path),
                "format": eff_fmt,
            }), 200
        except Exception as exc:
            logger.error(f"[ActionPlans] Native export write failed for {chosen_path}: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/action-plans/import", methods=["POST"])
    def api_import_action_plan():
        mgr = get_action_plan_manager()
        if request.files and "file" in request.files:
            up = request.files["file"]
            raw_bytes = up.read()
            try:
                content = raw_bytes.decode("utf-8-sig")
            except UnicodeDecodeError:
                content = raw_bytes.decode("latin-1", errors="replace")
            filename = str(up.filename or "imported_plan.md")
            source_id = str(request.form.get("source_id") or "").strip()
            reset_progress = str(request.form.get("reset_progress") or "").lower() in ("1", "true", "yes")
        else:
            body = request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return jsonify({"ok": False, "error": "Invalid JSON object"}), 400
            content = body.get("content")
            filename = str(body.get("filename") or "").strip()
            source_id = str(body.get("source_id") or "").strip()
            reset_progress = bool(body.get("reset_progress", False))

        res = mgr.import_plan(content=content, filename=filename, source_id=source_id, reset_progress=reset_progress)
        return jsonify(res), (200 if res.get("ok") else 400)

    @app.route("/api/action-plans/import-native", methods=["POST"])
    def api_import_action_plan_native():
        from hecos.modules.web_ui.routes_explorer import pick_native_os_path

        body = request.get_json(silent=True) or {}
        source_id = str(body.get("source_id") or "").strip()
        reset_progress = bool(body.get("reset_progress", False))
        init_dir = default_plans_initialdir(body.get("initialdir", ""))

        try:
            chosen_path = pick_native_os_path(
                mode="open",
                title=str(body.get("title") or "Hecos — Import Action Plan"),
                initialdir=init_dir,
                filetypes=[
                    ["Hecos Action Plans", "*.md *.html *.htm *.yaml *.yml *.hecos-plan.json *.json"],
                    ["Markdown Blueprint", "*.md"],
                    ["Interactive HTML Report", "*.html *.htm"],
                    ["Structured YAML Plan", "*.yaml *.yml"],
                    ["Hecos Action Plan JSON", "*.hecos-plan.json *.json"],
                    ["All Files", "*.*"],
                ],
            )
        except Exception as exc:
            logger.error(f"[ActionPlans] Native import dialog failed: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

        if not chosen_path:
            return jsonify({"ok": True, "cancelled": True}), 200

        res = get_action_plan_manager().import_plan(
            file_path=chosen_path,
            source_id=source_id,
            reset_progress=reset_progress,
        )
        if not res.get("ok"):
            return jsonify(res), 400

        abs_path = os.path.abspath(chosen_path)
        logger.info(f"[ActionPlans] Imported plan {res['plan']['plan_id']} <- {abs_path}")
        return jsonify({
            "ok": True,
            "cancelled": False,
            "path": abs_path,
            "directory": os.path.dirname(abs_path),
            "filename": os.path.basename(abs_path),
            "plan": res["plan"],
        }), 200

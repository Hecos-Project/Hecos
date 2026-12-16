"""
routes_chat_doc_fallback.py
────────────────────────────────────────────────────────────────────────────
Fallback Document Maker routes so the Visual Editor works even when HPM
plugin route registration has not fired yet.
"""
import json
import logging
import os

from flask import jsonify, request

_chat_log = logging.getLogger("HecosChatRoutes")


def _regenerate_doc_pdf(html: str, pdf_path: str):
    """Run DocsTools pagination + HTML->PDF conversion cleanly."""
    from hecos.hpm.document_maker.main import DocsTools
    dt = DocsTools()
    processed = dt._resolve_image_paths(html)
    processed = dt._inject_pagination_css(processed)
    return dt._generate_pdf_from_html(processed, pdf_path)


def register_doc_fallback_routes(app) -> None:
    """Register Document Maker preview/config/template fallback routes."""

    @app.route("/hecos/api/plugins/document_maker/preview", methods=["GET"])
    def doc_preview_get_fallback():
        path = request.args.get("path")
        if not path or not os.path.exists(path):
            return jsonify({"ok": False, "error": "File not found"}), 404
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return jsonify({"ok": True, "html": f.read()})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/hecos/api/plugins/document_maker/preview", methods=["POST"])
    def doc_preview_post_fallback():
        try:
            data = request.get_json(force=True)
            path = data.get("path")
            html = data.get("html")
            if not path or not html:
                return jsonify({"ok": False, "error": "Missing path or html"}), 400
            with open(path, "w", encoding="utf-8") as f:
                f.write(html)
            if path.endswith(".html"):
                try:
                    if not _regenerate_doc_pdf(html, path[:-5] + ".pdf"):
                        return jsonify({"ok": False, "error": "PDF regeneration failed"}), 500
                except Exception as e:
                    return jsonify({"ok": False, "error": str(e)}), 500
            return jsonify({"ok": True})
        except Exception as e:
            _chat_log.error(f"[ChatMedia] doc_preview POST error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/hecos/api/plugins/document_maker/generate_pdf_from_html", methods=["POST"])
    def doc_generate_pdf_from_editor_fallback():
        try:
            data = request.get_json(force=True)
            filepath = data.get("filepath")
            html = data.get("html")
            if not filepath or not html:
                return jsonify({"ok": False, "error": "Missing filepath or html"}), 400
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(html)
            pdf_path = filepath.rsplit(".", 1)[0] + ".pdf"
            try:
                result = _regenerate_doc_pdf(html, pdf_path)
                if result and os.path.exists(result):
                    pdf_url = f"/api/local_file?path={os.path.normpath(result).replace(os.sep, '/')}"
                    return jsonify({"ok": True, "pdf_url": pdf_url})
                return jsonify({"ok": False, "error": "PDF generation failed"}), 500
            except Exception as e:
                return jsonify({"ok": False, "error": str(e)}), 500
        except Exception as e:
            _chat_log.error(f"[ChatMedia] doc_generate_pdf_from_editor error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/hecos/api/plugins/document_maker/config", methods=["GET"])
    def doc_config_get():
        try:
            hecos_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            cfg_path = os.path.join(hecos_root, "hecos", "hpm", "document_maker", "docs_config.json")
            if not os.path.exists(cfg_path):
                cfg_path = os.path.join(hecos_root, "hpm", "document_maker", "docs_config.json")
            data = {}
            if os.path.exists(cfg_path):
                with open(cfg_path, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
            return jsonify(data)
        except Exception as e:
            _chat_log.error(f"[ChatMedia] doc_config GET error: {e}")
            return jsonify({}), 500

    @app.route("/hecos/api/plugins/document_maker/config", methods=["POST"])
    def doc_config_post():
        try:
            payload = request.get_json(force=True) or {}
            hecos_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            paths = [
                os.path.join(hecos_root, "hecos", "hpm", "document_maker", "docs_config.json"),
                os.path.join(hecos_root, "hpm", "document_maker", "docs_config.json"),
                os.path.join("C:\\Hecos-Packages\\sources\\plugins\\document_maker_src", "docs_config.json"),
            ]
            saved = False
            for p in paths:
                try:
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                    with open(p, "w", encoding="utf-8") as f:
                        json.dump(payload, f, indent=4, ensure_ascii=False)
                    saved = True
                except Exception:
                    pass
            return (jsonify({"ok": True}) if saved else (jsonify({"ok": False, "error": "Could not write config"}), 500))
        except Exception as e:
            _chat_log.error(f"[ChatMedia] doc_config POST error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/hecos/api/plugins/document_maker/templates", methods=["GET"])
    def doc_templates_get():
        try:
            hecos_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            tpl_file = os.path.join(hecos_root, "hecos", "data", "templates.json")
            if not os.path.exists(tpl_file):
                tpl_file = os.path.join(hecos_root, "data", "templates.json")
            templates = []
            if os.path.exists(tpl_file):
                with open(tpl_file, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                items = raw.values() if isinstance(raw, dict) else raw
                for t in items:
                    if t.get("channel") in ("document", "doc") or "doc" in t.get("id", "") or "rivista" in t.get("name", "").lower():
                        templates.append({
                            "id": t.get("id"),
                            "name": t.get("name"),
                            "channel": t.get("channel", "document"),
                            "description": t.get("description", ""),
                            "variables": t.get("variables", []),
                            "body_html": t.get("body_html", ""),
                            "body_text": t.get("body_text", ""),
                        })
            return jsonify({"ok": True, "templates": templates, "count": len(templates)})
        except Exception as e:
            _chat_log.error(f"[ChatMedia] doc_templates GET error: {e}")
            return jsonify({"ok": False, "templates": [], "error": str(e)}), 500

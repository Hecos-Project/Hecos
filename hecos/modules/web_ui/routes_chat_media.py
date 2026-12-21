"""
routes_chat_media.py
────────────────────────────────────────────────────────────────────────────
Hecos WebUI — Static Asset, Upload & AI Image Serving Routes
Delegates local file/HTML serving to routes_chat_media_local.py and
Document Maker fallbacks to routes_chat_doc_fallback.py.
"""
import base64
import logging
import os
from urllib.parse import quote

from flask import jsonify, request, send_from_directory

from hecos.core.constants import IMAGES_DIR, MEDIA_DIR, SNAPSHOTS_DIR
from hecos.modules.web_ui.routes_chat_doc_fallback import register_doc_fallback_routes
from hecos.modules.web_ui.routes_chat_media_local import (
    _resolve_local_media_candidate,
    register_local_media_routes,
    rewrite_html_local_media_refs,
)

_chat_log = logging.getLogger("HecosChatRoutes")

_IMAGE_MIME_MAP = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def _extract_uploaded_file(f, docs_dir: str, context_parts: list, image_parts: list, saved_files: list) -> None:
    """Save and parse one multipart uploaded file into context/image/saved_files lists."""
    name = f.filename or "unknown"
    ext = os.path.splitext(name)[1].lower()
    raw_data = f.read()

    def _save_doc() -> None:
        save_path = os.path.join(docs_dir, name)
        with open(save_path, "wb") as out:
            out.write(raw_data)
        norm_path = save_path.replace("\\", "/")
        saved_files.append({"name": name, "path": norm_path, "url": f"/api/local_file?path={quote(norm_path)}"})

    try:
        if ext in (".txt", ".md", ".csv", ".html"):
            text = raw_data.decode("utf-8", errors="replace")
            context_parts.append(f"--- {name} ---\n{text}")
            _save_doc()
        elif ext == ".pdf":
            try:
                from io import BytesIO
                import pypdf
                reader = pypdf.PdfReader(BytesIO(raw_data))
                text = "\n".join(p.extract_text() or "" for p in reader.pages)
                context_parts.append(f"--- {name} (PDF) ---\n{text}")
            except ImportError:
                context_parts.append(f"--- {name} ---\n[pypdf non installato, impossibile leggere il PDF]")
            _save_doc()
        elif ext == ".docx":
            try:
                from io import BytesIO
                import docx
                doc = docx.Document(BytesIO(raw_data))
                text = "\n".join(p.text for p in doc.paragraphs)
                context_parts.append(f"--- {name} (DOCX) ---\n{text}")
            except ImportError:
                context_parts.append(f"--- {name} ---\n[python-docx non installato, impossibile leggere il DOCX]")
            _save_doc()
        elif ext in _IMAGE_MIME_MAP:
            b64 = base64.b64encode(raw_data).decode("utf-8")
            image_parts.append({"name": name, "mime_type": _IMAGE_MIME_MAP[ext], "data_b64": b64})
            save_path = os.path.join(IMAGES_DIR, name)
            with open(save_path, "wb") as out:
                out.write(raw_data)
            norm_path = save_path.replace("\\", "/")
            saved_files.append({"name": name, "path": norm_path, "url": f"/api/images/{name}"})
        else:
            context_parts.append(f"--- {name} ---\n[Tipo file non supportato: {ext}]")
            _save_doc()
    except Exception as e:
        context_parts.append(f"--- {name} ---\n[Errore durante la lettura: {e}]")


def init_chat_media_routes(app, logger):
    """Register static/media/upload routes plus local file and doc fallback routers."""

    @app.route("/media/screenshots/<path:filename>")
    def serve_snapshots(filename):
        return send_from_directory(SNAPSHOTS_DIR, filename)

    @app.route("/snapshots/<path:filename>")
    def serve_snapshots_legacy(filename):
        return send_from_directory(SNAPSHOTS_DIR, filename)

    @app.route("/static/js/<path:filename>")
    def serve_static_js(filename):
        return send_from_directory(os.path.join(os.path.dirname(__file__), "static", "js"), filename)

    @app.route("/static/css/<path:filename>")
    def serve_static_css(filename):
        return send_from_directory(os.path.join(os.path.dirname(__file__), "static", "css"), filename)

    @app.route("/static/sounds/<path:filename>")
    def serve_static_sounds(filename):
        sounds_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "assets", "sounds"))
        return send_from_directory(sounds_dir, filename)

    @app.route("/api/upload", methods=["POST"])
    def api_upload():
        files = request.files.getlist("files")
        if not files:
            return jsonify({"ok": False, "error": "No files received"}), 400

        context_parts, image_parts, saved_files = [], [], []
        docs_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "media", "documents")
        os.makedirs(docs_dir, exist_ok=True)
        os.makedirs(IMAGES_DIR, exist_ok=True)

        for f in files:
            _extract_uploaded_file(f, docs_dir, context_parts, image_parts, saved_files)

        return jsonify({
            "ok": True,
            "context": "\n\n".join(context_parts),
            "images": image_parts,
            "saved_files": saved_files,
            "file_count": len(files),
        })

    @app.route("/api/images", methods=["GET"])
    def list_ai_images():
        os.makedirs(IMAGES_DIR, exist_ok=True)
        try:
            images = [
                {"name": f, "url": f"/api/images/{f}"}
                for f in os.listdir(IMAGES_DIR)
                if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".avi", ".mov"))
            ]
            images.sort(key=lambda x: os.path.getmtime(os.path.join(IMAGES_DIR, x["name"])), reverse=True)
            return jsonify(images)
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/images/<filename>")
    def serve_ai_image(filename):
        os.makedirs(IMAGES_DIR, exist_ok=True)
        if os.path.exists(os.path.join(IMAGES_DIR, filename)):
            return send_from_directory(IMAGES_DIR, filename)
        return jsonify({"error": "Image not found"}), 404

    @app.route("/api/open_media_folder", methods=["GET", "POST"])
    def api_open_media_folder():
        target = request.args.get("target") or (request.get_json(silent=True) or {}).get("target")
        folder = IMAGES_DIR if target == "images" else (os.path.join(MEDIA_DIR, "action_plans") if target in ("action_plans", "plans") else MEDIA_DIR)
        os.makedirs(folder, exist_ok=True)
        try:
            from hecos.core.system.os_adapter import OSAdapter
            details = OSAdapter.open_path_detailed(folder)
            if details.get("ok"):
                return jsonify({"ok": True, "path": folder, "details": details})
            return jsonify({"ok": False, "error": details.get("error") or "Native file manager failed to launch", "details": details}), 500
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    register_local_media_routes(app)
    register_doc_fallback_routes(app)

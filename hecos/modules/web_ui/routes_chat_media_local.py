"""
routes_chat_media_local.py
────────────────────────────────────────────────────────────────────────────
Hecos WebUI — Local File & HTML Serving + Rewrite Helpers
Provides:
  - _resolve_local_media_candidate()
  - rewrite_html_local_media_refs()
  - register_local_media_routes(app): /api/serve_html, /api/local_file, /api/open_in_vlc
"""
import logging
import mimetypes
import os
import re
import subprocess
from urllib.parse import quote, unquote

from flask import Response, jsonify, request, send_file

from hecos.core.constants import IMAGES_DIR, MEDIA_DIR

_chat_log = logging.getLogger("HecosChatRoutes")

_MEDIA_SKIP_SCHEMES = (
    "http://", "https://", "//", "data:", "blob:", "mailto:", "tel:", "javascript:", "#", "/api/"
)

_EXPLICIT_MIMES = {
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
}


def _resolve_local_media_candidate(raw: str, base_dir: str = "", *, allow_base_relative: bool = True) -> str | None:
    """Resolve an explicit file:// / drive path or local media reference to an existing file on disk."""
    val = unquote((raw or "").strip())
    if not val:
        return None
    clean_no_q = val.split("#", 1)[0].split("?", 1)[0].strip()
    if not clean_no_q:
        return None

    if clean_no_q.lower().startswith("file:///"):
        p = clean_no_q[8:].replace("/", os.sep)
        if os.path.isfile(p):
            return os.path.abspath(p)
    elif clean_no_q.lower().startswith("file://"):
        p = clean_no_q[7:].replace("/", os.sep)
        if os.path.isfile(p):
            return os.path.abspath(p)
    elif len(clean_no_q) > 2 and clean_no_q[1] == ":" and clean_no_q[0].isalpha():
        p = clean_no_q.replace("/", os.sep)
        if os.path.isfile(p):
            return os.path.abspath(p)

    rel_clean = clean_no_q.lstrip("/\\").replace("/", os.sep)
    if allow_base_relative and base_dir and os.path.isdir(base_dir):
        candidate = os.path.normpath(os.path.join(base_dir, rel_clean))
        try:
            if os.path.commonpath([os.path.abspath(base_dir), candidate]) == os.path.abspath(base_dir) and os.path.isfile(candidate):
                return os.path.abspath(candidate)
        except ValueError:
            pass

    low_slashes = clean_no_q.replace("\\", "/").lower()
    if not (allow_base_relative and base_dir and os.path.isfile(os.path.join(base_dir, rel_clean))):
        bname = os.path.basename(rel_clean)
        for root_cand in (MEDIA_DIR, IMAGES_DIR):
            if not root_cand or not os.path.isdir(root_cand):
                continue
            cand_direct = os.path.normpath(os.path.join(root_cand, rel_clean))
            try:
                if os.path.commonpath([os.path.abspath(root_cand), cand_direct]) == os.path.abspath(root_cand) and os.path.isfile(cand_direct):
                    return os.path.abspath(cand_direct)
            except ValueError:
                pass
            if bname and ("images/" in low_slashes or not allow_base_relative):
                cand_base = os.path.join(root_cand, bname)
                if os.path.isfile(cand_base):
                    return os.path.abspath(cand_base)
    return None


def rewrite_html_local_media_refs(html: str, base_dir: str = "", *, rewrite_relative: bool = True) -> str:
    """Rewrite file://, drive paths, and local media refs in HTML/CSS attrs to /api/local_file?path=..."""
    if not html:
        return html

    def _rewrite_attr(m):
        prefix, value, suffix = m.group(1), m.group(2), m.group(3)
        val_low = value.strip().lower()
        if not val_low:
            return m.group(0)
        is_abs_or_file = (
            val_low.startswith("file://")
            or (len(value.strip()) > 2 and value.strip()[1] == ":" and value.strip()[0].isalpha())
        )
        if not is_abs_or_file and val_low.startswith(_MEDIA_SKIP_SCHEMES):
            return m.group(0)

        resolved = _resolve_local_media_candidate(
            value,
            base_dir=base_dir,
            allow_base_relative=rewrite_relative,
        )
        if resolved:
            return prefix + f"/api/local_file?path={quote(resolved)}" + suffix
        return m.group(0)

    out = re.sub(r'((?:src|href|poster|data-src)=["\'])([^"\']+)(["\'])', _rewrite_attr, html, flags=re.IGNORECASE)
    out = re.sub(r'(url\(["\']?)([^"\')\s]+)(["\']?\))', _rewrite_attr, out, flags=re.IGNORECASE)
    return out


def _unwrap_nested_path_arg(raw: str) -> str:
    path = raw or ""
    while "?path=" in path:
        path = unquote(path.split("?path=", 1)[1])
    return path


def _resolve_fallback_local_path(path: str) -> str | None:
    docs_dir = os.path.join(MEDIA_DIR, "documents")
    workspace_dir = os.path.join(MEDIA_DIR, "workspace")
    plans_dir = os.path.join(MEDIA_DIR, "action_plans")
    basename = os.path.basename(path)

    for folder in (docs_dir, workspace_dir, plans_dir):
        cand = os.path.join(folder, basename)
        if os.path.exists(cand):
            return cand

    for folder in (docs_dir, IMAGES_DIR):
        if not os.path.exists(folder):
            continue
        for fname in os.listdir(folder):
            if path.lower().endswith(fname.lower()):
                cand = os.path.join(folder, fname)
                if os.path.exists(cand):
                    return cand
    return None


def _serve_range_response(path: str, file_size: int, mime_type: str, range_header: str):
    byte1, byte2 = 0, None
    range_str = range_header.strip().replace("bytes=", "")
    parts = range_str.split("-")
    if parts[0].strip():
        byte1 = int(parts[0].strip())
    if len(parts) > 1 and parts[1].strip():
        byte2 = int(parts[1].strip())
    if byte2 is None or byte2 >= file_size:
        byte2 = file_size - 1

    length = byte2 - byte1 + 1
    with open(path, "rb") as f:
        f.seek(byte1)
        data = f.read(length)

    rv = Response(data, status=206, mimetype=mime_type, direct_passthrough=True)
    rv.headers["Content-Range"] = f"bytes {byte1}-{byte2}/{file_size}"
    rv.headers["Accept-Ranges"] = "bytes"
    rv.headers["Content-Length"] = str(length)
    rv.headers["Content-Type"] = mime_type
    rv.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    rv.headers["Pragma"] = "no-cache"
    rv.headers["Expires"] = "0"
    return rv


def register_local_media_routes(app) -> None:
    """Register local HTML/file serving and native player launch routes."""

    @app.route("/api/serve_html", methods=["GET"])
    def api_serve_html():
        path = _unwrap_nested_path_arg(request.args.get("path", ""))
        if not path or not os.path.exists(path):
            return jsonify({"error": "File not found"}), 404

        if os.path.splitext(path)[1].lower() not in (".html", ".htm"):
            return jsonify({"error": "Not an HTML file"}), 400

        try:
            abs_html_path = os.path.abspath(path)
            if request.args.get("static") not in ("1", "true"):
                try:
                    from hecos.modules.web_ui.routes_workspace_runner import (
                        find_matching_running_app,
                        proxy_workspace_run_request,
                    )
                    matched = find_matching_running_app(abs_html_path)
                    if matched and matched.get("run_id"):
                        return proxy_workspace_run_request(matched["run_id"], "")
                except Exception:
                    pass

            base_dir = os.path.dirname(abs_html_path)
            with open(abs_html_path, "r", encoding="utf-8", errors="replace") as f:
                html = f.read()

            html = rewrite_html_local_media_refs(html, base_dir=base_dir, rewrite_relative=True)
            return Response(html, status=200, mimetype="text/html; charset=utf-8")
        except Exception as e:
            _chat_log.error(f"[ChatMedia] Failed to serve HTML {path}: {e}")
            return jsonify({"error": "Failed to serve HTML"}), 500

    @app.route("/api/local_file", methods=["GET"])
    def api_local_file():
        path = _unwrap_nested_path_arg(request.args.get("path", "")).replace("\\", "/")
        if not path or not os.path.exists(path):
            resolved = _resolve_fallback_local_path(path)
            if not resolved:
                return jsonify({"error": "File not found"}), 404
            path = resolved

        try:
            file_size = os.path.getsize(path)
            ext_low = os.path.splitext(path)[1].lower()
            mime_type = _EXPLICIT_MIMES.get(ext_low) or mimetypes.guess_type(path)[0] or "application/octet-stream"

            range_header = request.headers.get("Range")
            if range_header:
                return _serve_range_response(path, file_size, mime_type, range_header)

            resp = send_file(path, mimetype=mime_type)
            resp.headers["Accept-Ranges"] = "bytes"
            resp.headers["Content-Length"] = str(file_size)
            resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            resp.headers["Pragma"] = "no-cache"
            resp.headers["Expires"] = "0"
            return resp
        except Exception as e:
            _chat_log.error(f"[ChatMedia] Failed to serve local file {path}: {e}")
            return jsonify({"error": "Failed to serve file"}), 500

    @app.route("/api/open_in_vlc", methods=["POST"])
    def api_open_in_vlc():
        data = request.get_json(force=True) or {}
        path = data.get("path", "")
        if not path or not os.path.exists(path):
            return jsonify({"ok": False, "error": "File not found"}), 404

        vlc_candidates = [
            r"C:\Program Files\VideoLAN\VLC\vlc.exe",
            r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\VideoLAN\VLC\vlc.exe"),
        ]
        vlc_exe = next((c for c in vlc_candidates if os.path.isfile(c)), None)

        if not vlc_exe:
            try:
                os.startfile(path)
                return jsonify({"ok": True, "message": "VLC non trovato. Aperto con il player di sistema."})
            except Exception as e:
                return jsonify({"ok": False, "error": f"VLC not found and fallback failed: {e}"}), 500

        try:
            subprocess.Popen([vlc_exe, path])
            return jsonify({"ok": True})
        except Exception as e:
            _chat_log.error(f"[ChatMedia] Failed to launch VLC: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

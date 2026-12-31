"""
hecos/modules/web_ui/routes_config_ui.py
Frontend rendering and UI shell routes for the configuration hub.
"""
import os
import time
from flask import render_template, jsonify
from hecos.core.logging import logger
from hecos.modules.web_ui.routes_config_api import _build_options_dict


# ── PANEL MAP: tab_id → template fragment ──────────────────────────────────
_PANEL_MAP = {
    'backend':         'modules/config_backend.html',
    'keymanager':      'modules/key_manager.html',
    'agent':           'modules/config_agent.html',
    'ia':              'modules/config_persona.html',
    'vision':          'modules/config_vision.html',
    'filters':         'modules/config_filters.html',
    'memory':          'modules/config_memory.html',
    'voice':           'modules/config_voice.html',
    'system':          'modules/config_system.html',
    'media_player':    'modules/config_media_player.html',
    'executor':        'modules/config_utils.html',
    'hdcs':            'modules/config_hdcs.html',
    'action-plans':    'modules/config_action_plans.html',
    'web_server':      'modules/config_web_server.html',
    'users':           'modules/config_users.html',
    'payload':         'modules/config_payload.html',
    'plugins':         'modules/config_plugins.html',
    'contacts':        'modules/config_contacts.html',
    'logs':            'modules/config_logs.html',
    'privacy':         'modules/config_privacy.html',
    'hpm-settings':    'modules/config_hpm_settings.html',
    'widgets':         'modules/config_widgets.html',
    'help':            'modules/config_help.html',
    'packages':        'modules/config_packages.html',
    'shortcuts':       'modules/config_shortcuts.html',
    'presenter':       'modules/config_presenter.html',
    'chat_ui':         'modules/config_chat_ui.html',
}

_PANELS_NEEDING_OPTIONS = {'backend', 'voice', 'ia', 'igen', 'media'}

_HPM_PANEL_CACHE: dict = {}
_CONFIG_UI_CACHE: dict = {}

def clear_hpm_panel_cache():
    """Clears the HPM panel cache (called after a package install/uninstall)."""
    _HPM_PANEL_CACHE.clear()

def clear_config_ui_cache():
    """Clears the rendered /hecos/config/ui shell cache (called after config save/reload)."""
    _CONFIG_UI_CACHE.clear()

def _discover_hpm_panel(panel_id: str) -> str | None:
    """Auto-discovers a config panel HTML template for HPM-installed packages."""
    if panel_id in _HPM_PANEL_CACHE:
        return _HPM_PANEL_CACHE[panel_id]

    base_dir   = os.path.dirname(__file__)
    tpl_dir    = os.path.join(base_dir, "templates")
    candidate  = os.path.join(tpl_dir, "modules", f"config_{panel_id}.html")
    if os.path.isfile(candidate):
        result = f"modules/config_{panel_id}.html"
        _HPM_PANEL_CACHE[panel_id] = result
        return result

    try:
        hecos_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        data_dir = os.path.join(hecos_root, "data")
        from hecos.core.package_manager.registry import PackageRegistry
        reg = PackageRegistry(data_dir)
        import json as _json
        for pkg in reg.list_all():
            if pkg.get("status") == "disabled":
                continue
            manifest = pkg.get("manifest_snapshot") or {}
            if isinstance(manifest, str):
                try: manifest = _json.loads(manifest)
                except: manifest = {}
            cp = manifest.get("config_panel")
            if cp:
                tab_id = cp.get("tab_id") or pkg["id"].replace("_", "-")
                if tab_id == panel_id:
                    tf = cp.get("template_file")
                    if tf:
                        basename = os.path.basename(tf)
                        candidate_verbatim = os.path.join(tpl_dir, "modules", basename)
                        if os.path.isfile(candidate_verbatim):
                            # Guard against generic filename collisions (e.g. config_panel.html
                            # shared by image_gen -> tab-igen and pc_automation -> tab-automation).
                            skip_verbatim = False
                            try:
                                import re as _re
                                with open(candidate_verbatim, "r", encoding="utf-8", errors="ignore") as _f:
                                    _head = _f.read(1024)
                                _m = _re.search(r'id=["\']tab-([^"\']+)["\']', _head)
                                if _m and _m.group(1) != panel_id:
                                    skip_verbatim = True
                            except Exception:
                                pass
                            if not skip_verbatim:
                                result = f"modules/{basename}"
                                _HPM_PANEL_CACHE[panel_id] = result
                                return result

                        install_path = pkg.get("install_path")
                        if install_path:
                            plugin_dir = manifest.get("plugin_dir") or pkg["id"]
                            tf_stripped = tf
                            prefix = plugin_dir.rstrip("/\\") + "/"
                            if tf_stripped.startswith(prefix):
                                tf_stripped = tf_stripped[len(prefix):]
                            abs_template = os.path.join(install_path, tf_stripped)
                            if os.path.isfile(abs_template):
                                result = f"HPM_RAW:{abs_template}"
                                _HPM_PANEL_CACHE[panel_id] = result
                                return result
    except Exception:
        pass

    _HPM_PANEL_CACHE[panel_id] = None
    return None


def register_config_ui_routes(app, cfg_mgr, get_sm=None):
    """Register frontend rendering endpoints for configuration."""

    @app.route("/hecos/config/ui")
    def config_ui():
        """Shell route — serves the lightweight Central Hub skeleton."""
        try:
            from hecos.core.i18n.translator import get_translator
            from flask_login import current_user as cu

            lang     = cfg_mgr.config.get("language", "en")
            user_id  = getattr(cu, "id", "anon") if cu.is_authenticated else "anon"
            cache_key = f"{lang}:{user_id}"
            now_ts   = time.monotonic()

            cached = _CONFIG_UI_CACHE.get(cache_key)
            if cached and (now_ts - cached[0]) < 10.0:
                return cached[1]

            translations  = get_translator().get_translations()
            zconfig_data  = cfg_mgr.config
            from flask import make_response
            from hecos.core.system.version import _get_version
            ver_tag = app.jinja_env.globals.get("version") or _get_version()
            rendered = render_template(
                "index.html",
                zconfig=zconfig_data,
                zoptions={},
                translations=translations,
                version=ver_tag,
                core_version=_get_version(),
            )
            _CONFIG_UI_CACHE[cache_key] = (now_ts, rendered)
            if len(_CONFIG_UI_CACHE) > 10:
                oldest_key = min(_CONFIG_UI_CACHE, key=lambda k: _CONFIG_UI_CACHE[k][0])
                _CONFIG_UI_CACHE.pop(oldest_key, None)
            resp = make_response(rendered)
            resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            resp.headers["Pragma"] = "no-cache"
            return resp
        except Exception as e:
            return f"<h1>Errore: index.html non trovato</h1><p>{str(e)}</p>", 500


    @app.route("/hecos/config/fragment/<panel_id>")
    def config_fragment(panel_id):
        """Lazy-load endpoint: returns a single config panel as an HTML fragment."""
        template_name = _PANEL_MAP.get(panel_id)

        if not template_name:
            template_name = _discover_hpm_panel(panel_id)

        if not template_name:
            return f"<p style='color:red'>Panel '{panel_id}' not found.</p>", 404

        try:
            from hecos.core.i18n.translator import get_translator
            from flask_login import current_user
            translations  = get_translator().get_translations()
            zoptions_data = {}
            if panel_id in _PANELS_NEEDING_OPTIONS:
                zoptions_data = _build_options_dict(cfg_mgr, fast=True)
            zconfig_data = cfg_mgr.config
            
            if template_name.startswith("HPM_RAW:"):
                file_path = template_name.split("HPM_RAW:")[1]
                from flask import render_template_string
                import re as _re

                tpl_root = os.path.abspath(os.path.dirname(file_path))

                def _expand_local_includes(raw_html: str, depth: int = 0) -> str:
                    if depth > 4 or "{% include" not in raw_html:
                        return raw_html
                    def _repl(match):
                        rel_name = match.group(1).strip()
                        cand = os.path.abspath(os.path.join(tpl_root, rel_name))
                        if os.path.commonpath([tpl_root, cand]) != tpl_root or not os.path.isfile(cand):
                            return match.group(0)
                        with open(cand, "r", encoding="utf-8") as _inc_f:
                            return _expand_local_includes(_inc_f.read(), depth + 1)
                    return _re.sub(r"\{%\s*include\s+['\"]([^'\"]+)['\"]\s*%\}", _repl, raw_html)

                with open(file_path, "r", encoding="utf-8") as f:
                    content = _expand_local_includes(f.read())
                return render_template_string(
                    content,
                    zconfig=zconfig_data,
                    zoptions=zoptions_data,
                    translations=translations,
                    current_user=current_user,
                )

            return render_template(
                template_name,
                zconfig=zconfig_data,
                zoptions=zoptions_data,
                translations=translations,
                current_user=current_user,
            )
        except Exception as e:
            import traceback as _tb
            logger.error(f"[WebUI] Fragment '{panel_id}' error: {e}\n{_tb.format_exc()}")
            return f"<p style='color:red'>Error loading panel <strong>{panel_id}</strong>: {e}</p>", 500


    @app.route("/api/hub/panels", methods=["GET"])
    def hub_panels():
        """Dynamic Central Hub: returns HPM-installed config panels."""
        try:
            from hecos.core.package_manager.registry import PackageRegistry
            import json as _json

            hecos_root = os.path.dirname(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            )
            data_dir = os.path.join(hecos_root, "data")
            reg      = PackageRegistry(data_dir)
            packages = reg.list_all()

            _CAT_ALIASES = {
                "INTELLIGENCE": "INTELLIGENCE",
                "INTELLIGENZA": "INTELLIGENCE",
                "MULTIMEDIA":   "MULTIMEDIA",
                "CONNECTIVITY": "CONNECTIVITY",
                "CONNETTIVITÀ": "CONNECTIVITY",
                "CONNETTIVITA": "CONNECTIVITY",
                "RESOURCES":    "RESOURCES",
                "RISORSE":      "RESOURCES",
                "DOCUMENTS":    "RESOURCES",
                "AUTOMATION":   "AUTOMATION",
                "AUTOMAZIONE":  "AUTOMATION",
                "SYSTEM":       "SYSTEM",
                "SISTEMA":      "SYSTEM",
            }
            _CANONICAL_PKG_CAT = {
                "voice_forge":        "MULTIMEDIA",
                "image_gen":          "MULTIMEDIA",
                "media_player":       "MULTIMEDIA",
                "playbooks":          "MULTIMEDIA",
                "themes_pack":        "MULTIMEDIA",
                "webcam":             "MULTIMEDIA",
                "net_search":         "CONNECTIVITY",
                "browser_automation": "CONNECTIVITY",
                "sys_net":            "CONNECTIVITY",
                "mcp_bridge":         "CONNECTIVITY",
                "mail":               "CONNECTIVITY",
                "messenger":          "CONNECTIVITY",
                "contacts":           "CONNECTIVITY",
                "remote_triggers":    "CONNECTIVITY",
                "remote_access_pro":  "CONNECTIVITY",
                "weather_pro":        "CONNECTIVITY",
                "map":                "CONNECTIVITY",
    "maps":               "CONNECTIVITY",
                "drive":              "RESOURCES",
                "document_reader":    "RESOURCES",
                "document_maker":     "RESOURCES",
                "templates":          "RESOURCES",
                "calendar":           "RESOURCES",
                "reminder":           "RESOURCES",
                "lists":              "RESOURCES",
                "flows":              "AUTOMATION",
                "pc_automation":      "AUTOMATION",
                "coder":              "AUTOMATION",
                "builder_studio":     "AUTOMATION",
                "global_backup":      "SYSTEM",
                "notifications":      "SYSTEM",
            }

            def _resolve_hub_cat(pid: str, raw_cat: str, pkg_type: str) -> str:
                pid_clean = (pid or "").strip().lower()
                if pid_clean in _CANONICAL_PKG_CAT:
                    return _CANONICAL_PKG_CAT[pid_clean]
                up = (raw_cat or "").strip().upper()
                if up in _CAT_ALIASES:
                    return _CAT_ALIASES[up]
                pt = (pkg_type or "").strip().lower()
                if pt == "library":
                    return "RESOURCES"
                if pt in ("theme", "playbook"):
                    return "MULTIMEDIA"
                if pt == "persona":
                    return "INTELLIGENCE"
                if pt == "skill_pack":
                    return "AUTOMATION"
                return "SYSTEM"

            panels = []
            for pkg in packages:
                if pkg.get("status") == "disabled":
                    continue

                manifest = pkg.get("manifest_snapshot") or {}
                if isinstance(manifest, str):
                    try: manifest = _json.loads(manifest)
                    except: manifest = {}

                cp = manifest.get("config_panel")
                if not cp:
                    continue

                plugin_id = pkg["id"]
                tab_id = cp.get("tab_id") or plugin_id.replace("_", "-")
                plugin_dir_prefix = (manifest.get("plugin_dir") or plugin_id).rstrip("/\\") + "/"
                css_file_raw = cp.get("css_file")

                def _strip_prefix(raw):
                    if raw and raw.startswith(plugin_dir_prefix):
                        return raw[len(plugin_dir_prefix):]
                    return raw

                def _to_url(raw_path):
                    return f"hpm_plugin/{plugin_id}/{_strip_prefix(raw_path)}" if raw_path else None

                # Multi-file JS support: prefer js_files list, fallback to single js_file
                js_files_raw = cp.get("js_files") or []
                if not js_files_raw and cp.get("js_file"):
                    js_files_raw = [cp["js_file"]]
                js_urls = [_to_url(p) for p in js_files_raw if p]

                # Legacy single js_file for backward-compat with older consumers
                js_url_legacy = js_urls[0] if js_urls else None
                css_url = _to_url(css_file_raw)
                pkg_type = pkg.get("type") or manifest.get("type", "plugin")

                panels.append({
                    "id":          tab_id,
                    "name":        pkg.get("name") or manifest.get("name", pkg["id"]),
                    "icon":        cp.get("tab_icon", ""),
                    "category":    _resolve_hub_cat(plugin_id, cp.get("category", ""), pkg_type),
                    "plugin_tag":  manifest.get("tag", pkg["id"].upper()),
                    "version":     pkg.get("version", ""),
                    "type":        pkg_type,
                    "description": pkg.get("description") or manifest.get("description", ""),
                    "js_file":     js_url_legacy,   # legacy — kept for compat
                    "js_files":    js_urls,          # NEW: full ordered list
                    "css_file":    css_url,
                })

            return jsonify(panels)
        except Exception as e:
            logger.warning(f"[WebUI] /api/hub/panels error: {e}")
            return jsonify([])


    @app.route("/hpm_plugin/<plugin_id>/<path:filename>")
    def hpm_plugin_static(plugin_id, filename):
        """Serve static assets (JS, CSS, images) from installed HPM plugins."""
        import re
        from flask import send_from_directory, abort
        if not re.match(r'^[a-z0-9_\-]+$', plugin_id):
            abort(404)
        hecos_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        candidate_bases = [
            os.path.join(hecos_root, "modules", plugin_id),
            os.path.join(hecos_root, "hpm", plugin_id),
            os.path.join(hecos_root, "hpm", "libraries", plugin_id),
            os.path.join(hecos_root, "hpm", "plugins", plugin_id),
            os.path.join(hecos_root, "plugins", plugin_id),
            os.path.join(hecos_root, "modules", "web_ui", "extensions", plugin_id),
            os.path.join(hecos_root, "personas", plugin_id),
        ]
        alt_filenames = [filename]
        if filename == "preview.png":
            alt_filenames.append("preview_1.png")

        plugin_base = None
        safe_path = None
        for cand in candidate_bases:
            if not os.path.isdir(cand):
                continue
            cand_abs = os.path.abspath(cand)
            for fn in alt_filenames:
                target = os.path.abspath(os.path.join(cand_abs, fn))
                if target.startswith(cand_abs) and os.path.isfile(target):
                    plugin_base = cand_abs
                    safe_path = target
                    break
            if safe_path:
                break

        if not plugin_base or not safe_path:
            if filename == "preview.png":
                logger.debug(f"[WebUI] hpm_plugin_static: optional preview not found for {plugin_id}/{filename}")
            else:
                logger.warning(f"[WebUI] hpm_plugin_static: file not found for {plugin_id}/{filename}")
            abort(404)

        try:
            return send_from_directory(os.path.dirname(safe_path), os.path.basename(safe_path))
        except Exception as e:
            logger.warning(f"[WebUI] hpm_plugin_static error for {plugin_id}/{filename}: {e}")
            abort(404)

    @app.route("/api/hecos/config/search_settings", methods=["GET", "POST"])
    def api_ui_search_settings():
        """Persist Control Center Search Settings server-side (survives restarts & origins)."""
        import json as _json
        import re as _re
        from flask import request
        from flask_login import current_user
        from hecos.core.constants import CONFIG_DATA_DIR

        if not current_user.is_authenticated:
            return jsonify({"ok": False, "error": "unauthorized"}), 401

        path = os.path.join(CONFIG_DATA_DIR, "ui_search_settings.json")
        defaults = {
            "case_sensitive": False,
            "highlight_results": True,
            "highlight_color": "#66fcf1",
            "auto_navigate": False,
            "search_in_values": False,
            "debounce_ms": 280,
            "preload_panels": False,
        }

        if request.method == "GET":
            exists = os.path.isfile(path)
            data = dict(defaults)
            if exists:
                try:
                    with open(path, "r", encoding="utf-8") as fh:
                        raw = _json.load(fh)
                    if isinstance(raw, dict):
                        data.update({k: raw[k] for k in defaults if k in raw})
                except Exception as exc:
                    logger.warning(f"[WebUI] Failed reading ui_search_settings.json: {exc}")
            return jsonify({"ok": True, "exists": exists, "settings": data})

        try:
            payload = request.get_json(silent=True) or {}
            clean = dict(defaults)
            if os.path.isfile(path):
                try:
                    with open(path, "r", encoding="utf-8") as fh:
                        existing = _json.load(fh)
                    if isinstance(existing, dict):
                        clean.update({k: existing[k] for k in defaults if k in existing})
                except Exception:
                    pass
            for bk in ("case_sensitive", "highlight_results", "auto_navigate", "search_in_values", "preload_panels"):
                if bk in payload:
                    clean[bk] = bool(payload[bk])
            if "highlight_color" in payload:
                col = str(payload["highlight_color"] or "").strip()
                if _re.match(r"^#[0-9a-fA-F]{3,8}$", col):
                    clean["highlight_color"] = col
            if "debounce_ms" in payload:
                try:
                    clean["debounce_ms"] = max(50, min(2000, int(payload["debounce_ms"])))
                except Exception:
                    pass
            os.makedirs(CONFIG_DATA_DIR, exist_ok=True)
            tmp_path = path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as fh:
                _json.dump(clean, fh, indent=2, ensure_ascii=False)
            os.replace(tmp_path, path)
            return jsonify({"ok": True, "settings": clean})
        except Exception as exc:
            logger.error(f"[WebUI] Failed saving ui_search_settings.json: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

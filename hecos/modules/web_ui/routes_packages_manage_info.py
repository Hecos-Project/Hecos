"""
routes_packages_manage.py
─────────────────────────────────────────────────────────────────────────────
Get, update status, and delete packages.
"""
from __future__ import annotations
import os
from flask import Response, jsonify, request
from flask_login import login_required

from hecos.modules.web_ui.routes_packages_helpers import (
    _get_hpm_components,
    _refresh_jinja_loader,
    _hpm_event_broadcast
)


def _read_toml_safe(path: str) -> dict:
    if not path or not os.path.isfile(path):
        return {}
    try:
        try:
            import tomllib
        except ImportError:
            import tomli as tomllib  # type: ignore
        with open(path, "rb") as f:
            data = tomllib.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _resolve_package_and_path(_hecos_src: str, pkg_id: str):
    """
    Resolve an installed package or built-in core module by ID or config_panel tab_id.
    Returns (pkg_dict | None, install_path: str, manifest_dict: dict).
    """
    registry, _, _ = _get_hpm_components(_hecos_src)
    norm_id = str(pkg_id or "").strip().lower()
    pkg = registry.get(pkg_id) or registry.get(norm_id)

    if not pkg:
        # Match by config_panel.tab_id or hyphen/underscore variants
        alt_id = norm_id.replace("-", "_")
        for cand in registry.list_all():
            cid = str(cand.get("id") or "").lower()
            if cid == alt_id:
                pkg = cand
                break
            snap = registry.get_manifest(cand.get("id", "")) or {}
            cp = snap.get("config_panel") or {}
            if isinstance(cp, dict) and str(cp.get("tab_id") or "").lower() in (norm_id, alt_id):
                pkg = cand
                break

    manifest: dict = {}
    install_path = ""
    if pkg:
        manifest = registry.get_manifest(pkg["id"]) or {}
        install_path = str(pkg.get("install_path") or "")

    # Fallback filesystem scan for built-in core modules or extensions
    if not install_path or not os.path.exists(install_path):
        alt_id = norm_id.replace("-", "_")
        for rel in (
            os.path.join("hpm", norm_id),
            os.path.join("hpm", alt_id),
            os.path.join("modules", norm_id),
            os.path.join("modules", alt_id),
            os.path.join("modules", "web_ui", "extensions", norm_id),
            os.path.join("modules", "web_ui", "extensions", alt_id),
        ):
            cand_path = os.path.join(_hecos_src, rel)
            if os.path.isdir(cand_path):
                install_path = cand_path
                break

    # Overlay live disk hpkg_manifest.toml so newly synced [guide] / readme fields show up immediately
    if install_path:
        disk_mf = _read_toml_safe(os.path.join(install_path, "hpkg_manifest.toml"))
        if disk_mf:
            merged = dict(manifest)
            for k in ("guide", "capabilities", "readme", "version", "name", "description"):
                if k in disk_mf and disk_mf[k]:
                    merged[k] = disk_mf[k]
            manifest = merged

    return pkg, install_path, manifest


def _resolve_safe_subfile(install_path: str, rel_file: str) -> str:
    if not install_path or not rel_file:
        return ""
    base = os.path.abspath(install_path)
    target = os.path.abspath(os.path.join(base, rel_file.replace("\\", "/").lstrip("/")))
    try:
        if os.path.commonpath([base, target]) != base:
            return ""
    except ValueError:
        return ""
    return target if os.path.isfile(target) else ""


def register_manage_info_routes(app, _hecos_src: str, cfg_mgr, log):
    @app.route("/api/packages/<pkg_id>", methods=["GET"])
    @login_required
    def api_get_package(pkg_id):
        """Return full details of a specific installed package."""
        try:
            registry, _, _ = _get_hpm_components(_hecos_src)
            pkg = registry.get(pkg_id)
            if not pkg:
                return jsonify({"ok": False, "error": f"Package '{pkg_id}' not found"}), 404
            return jsonify({"ok": True, "package": pkg})
        except Exception as e:
            log.error(f"[HPM] GET /api/packages/{pkg_id} error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/packages/<pkg_id>/manifest", methods=["GET"])
    @login_required
    def api_get_package_manifest(pkg_id):
        """Return the full hpkg_manifest snapshot for a package."""
        try:
            registry, _, _ = _get_hpm_components(_hecos_src)
            manifest = registry.get_manifest(pkg_id)
            if manifest is None:
                return jsonify({"ok": False, "error": f"Package '{pkg_id}' not found"}), 404
            return jsonify({"ok": True, "manifest": manifest})
        except Exception as e:
            log.error(f"[HPM] GET /api/packages/{pkg_id}/manifest error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/packages/<pkg_id>/capabilities", methods=["GET"])
    @login_required
    def api_get_package_capabilities(pkg_id):
        """Return the capability card structure for a package."""
        try:
            from hecos.core.system.capability_inspector import build_card
            from dataclasses import asdict
            
            # Check if auto-introspect is enabled in config
            cfg = cfg_mgr.config if cfg_mgr else {}
            introspect = (
                cfg.get("hpm", {}).get("auto_introspect", False)
                if isinstance(cfg, dict) else False
            )
            
            card = build_card(pkg_id, introspect=introspect)
            if card is None:
                return jsonify({"ok": False, "error": f"Capabilities for '{pkg_id}' not found"}), 404
                
            return jsonify({"ok": True, "card": asdict(card)})
        except Exception as e:
            log.error(f"[HPM] GET /api/packages/{pkg_id}/capabilities error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/packages/<pkg_id>/readme", methods=["GET"])
    @login_required
    def api_get_package_readme(pkg_id):
        """Retrieve the official README.md, [guide] metadata, and optional specialist HTML guide URL."""
        try:
            pkg, install_path, manifest = _resolve_package_and_path(_hecos_src, pkg_id)
            if not install_path or not os.path.exists(install_path):
                # Fallback to official built-in Core System module guide
                from hecos.core.system.builtin_core_guides import get_builtin_core_entry
                core_entry = get_builtin_core_entry(pkg_id)
                if core_entry:
                    g = core_entry.get("guide") or {}
                    return jsonify({
                        "ok": True,
                        "package_id": core_entry["id"],
                        "name": core_entry["name"],
                        "version": "built-in",
                        "content": core_entry.get("readme", ""),
                        "readme_path": "",
                        "has_html_guide": False,
                        "html_guide_url": "",
                        "guide": {
                            "guide_html": "",
                            "shortcuts": [str(x) for x in (g.get("shortcuts") or []) if str(x).strip()],
                            "voice_examples": [str(x) for x in (g.get("voice_examples") or []) if str(x).strip()],
                            "tips": [str(x) for x in (g.get("tips") or []) if str(x).strip()],
                        },
                    })
                return jsonify({"ok": False, "error": f"Documentation path not found for '{pkg_id}'"}), 404

            resolved_id = (pkg.get("id") if pkg else None) or manifest.get("id") or pkg_id
            readme_file = manifest.get("readme", "README.md")
            readme_path = _resolve_safe_subfile(install_path, readme_file)
            if not readme_path:
                for fallback in ("README.md", "docs.md", "README.txt", "readme.md"):
                    cand = _resolve_safe_subfile(install_path, fallback)
                    if cand:
                        readme_path = cand
                        break

            guide_raw = manifest.get("guide") if isinstance(manifest.get("guide"), dict) else {}
            guide_html_rel = str(guide_raw.get("guide_html") or "").strip()
            guide_html_abs = _resolve_safe_subfile(install_path, guide_html_rel) if guide_html_rel else ""
            if not guide_html_abs:
                # Auto-detect standard specialist guide path if present
                for auto_html in ("docs/guide.html", "guide.html"):
                    cand = _resolve_safe_subfile(install_path, auto_html)
                    if cand:
                        guide_html_abs = cand
                        break

            content = ""
            if readme_path:
                with open(readme_path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()

            guide_payload = {
                "guide_html": guide_html_rel if guide_html_abs else "",
                "shortcuts": [str(x) for x in (guide_raw.get("shortcuts") or []) if str(x).strip()],
                "voice_examples": [str(x) for x in (guide_raw.get("voice_examples") or []) if str(x).strip()],
                "tips": [str(x) for x in (guide_raw.get("tips") or []) if str(x).strip()],
            }

            if not content and not guide_html_abs and not any(guide_payload[k] for k in ("shortcuts", "voice_examples", "tips")):
                from hecos.core.system.builtin_core_guides import get_builtin_core_entry
                core_entry = get_builtin_core_entry(pkg_id)
                if core_entry:
                    g = core_entry.get("guide") or {}
                    return jsonify({
                        "ok": True,
                        "package_id": core_entry["id"],
                        "name": core_entry["name"],
                        "version": "built-in",
                        "content": core_entry.get("readme", ""),
                        "readme_path": "",
                        "has_html_guide": False,
                        "html_guide_url": "",
                        "guide": {
                            "guide_html": "",
                            "shortcuts": [str(x) for x in (g.get("shortcuts") or []) if str(x).strip()],
                            "voice_examples": [str(x) for x in (g.get("voice_examples") or []) if str(x).strip()],
                            "tips": [str(x) for x in (g.get("tips") or []) if str(x).strip()],
                        },
                    })
                return jsonify({"ok": False, "error": "No documentation file found for this package."}), 404

            return jsonify({
                "ok": True,
                "package_id": resolved_id,
                "name": manifest.get("name") or (pkg.get("name") if pkg else pkg_id),
                "version": manifest.get("version") or (pkg.get("version") if pkg else ""),
                "content": content,
                "readme_path": readme_path.replace("\\", "/") if readme_path else "",
                "has_html_guide": bool(guide_html_abs),
                "html_guide_url": f"/api/packages/{resolved_id}/guide-html" if guide_html_abs else "",
                "guide": guide_payload,
            })
        except Exception as e:
            log.error(f"[HPM] GET /api/packages/{pkg_id}/readme error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/packages/<pkg_id>/guide-html", methods=["GET"])
    @login_required
    def api_get_package_guide_html(pkg_id):
        """Serve the optional specialist HTML guide bundled with a complex package."""
        try:
            _, install_path, manifest = _resolve_package_and_path(_hecos_src, pkg_id)
            if not install_path:
                return Response("Guide not found.", status=404, mimetype="text/plain")
            guide_raw = manifest.get("guide") if isinstance(manifest.get("guide"), dict) else {}
            guide_html_rel = str(guide_raw.get("guide_html") or "").strip()
            guide_html_abs = _resolve_safe_subfile(install_path, guide_html_rel) if guide_html_rel else ""
            if not guide_html_abs:
                for auto_html in ("docs/guide.html", "guide.html"):
                    cand = _resolve_safe_subfile(install_path, auto_html)
                    if cand:
                        guide_html_abs = cand
                        break
            if not guide_html_abs:
                return Response("Specialist HTML guide not available.", status=404, mimetype="text/plain")
            with open(guide_html_abs, "r", encoding="utf-8", errors="replace") as f:
                html_str = f.read()
            return Response(html_str, status=200, mimetype="text/html")
        except Exception as e:
            log.error(f"[HPM] GET /api/packages/{pkg_id}/guide-html error: {e}")
            return Response(f"Error loading guide: {e}", status=500, mimetype="text/plain")

    @app.route("/api/packages/guides/tips", methods=["GET"])
    @login_required
    def api_get_installed_guide_tips():
        """Return official tips & shortcuts from all currently installed and enabled modules (for Presenter Tip of the Day)."""
        try:
            registry, _, _ = _get_hpm_components(_hecos_src)
            system_plugins = (cfg_mgr.config.get("plugins", {}) if cfg_mgr and hasattr(cfg_mgr, "config") else {}) or {}
            items = []
            for p in registry.list_all():
                pid = p.get("id", "")
                if not pid or p.get("status") in ("disabled", "broken"):
                    continue
                _, install_path, manifest = _resolve_package_and_path(_hecos_src, pid)
                pkg_tag = str(manifest.get("tag") or pid.upper())
                if pkg_tag in system_plugins and system_plugins[pkg_tag].get("enabled") is False:
                    continue
                guide_raw = manifest.get("guide") if isinstance(manifest.get("guide"), dict) else {}
                tips = [str(x).strip() for x in (guide_raw.get("tips") or []) if str(x).strip()]
                shortcuts = [str(x).strip() for x in (guide_raw.get("shortcuts") or []) if str(x).strip()]
                name = str(manifest.get("name") or p.get("name") or pid)
                for idx, tip in enumerate(tips):
                    items.append({
                        "id": f"{pid}:tip:{idx}",
                        "package_id": pid,
                        "module_name": name,
                        "kind": "tip",
                        "text": tip,
                    })
                for idx, sc in enumerate(shortcuts):
                    items.append({
                        "id": f"{pid}:shortcut:{idx}",
                        "package_id": pid,
                        "module_name": name,
                        "kind": "shortcut",
                        "text": f"Shortcut: {sc}",
                    })
            # Also include official tips from enabled built-in Core System modules
            from hecos.core.system.builtin_core_guides import list_builtin_core_entries
            for c_entry in list_builtin_core_entries():
                cid = c_entry["id"]
                ctag = str(c_entry.get("tag") or cid.upper())
                if ctag in system_plugins and system_plugins[ctag].get("enabled") is False:
                    continue
                g = c_entry.get("guide") or {}
                cname = c_entry["name"]
                for idx, tip in enumerate(g.get("tips") or []):
                    t = str(tip or "").strip()
                    if t:
                        items.append({
                            "id": f"core:{cid}:tip:{idx}",
                            "package_id": cid,
                            "module_name": cname,
                            "kind": "tip",
                            "text": t,
                        })
                for idx, sc in enumerate(g.get("shortcuts") or []):
                    s = str(sc or "").strip()
                    if s:
                        items.append({
                            "id": f"core:{cid}:shortcut:{idx}",
                            "package_id": cid,
                            "module_name": cname,
                            "kind": "shortcut",
                            "text": f"Shortcut: {s}",
                        })
            return jsonify({"ok": True, "tips": items, "count": len(items)})
        except Exception as e:
            log.error(f"[HPM] GET /api/packages/guides/tips error: {e}")
            return jsonify({"ok": False, "error": str(e), "tips": []}), 500

    @app.route("/api/packages/<pkg_id>/verify", methods=["GET"])
    @login_required
    def api_verify_package(pkg_id):
        """Verify the integrity of an installed package using file hashes."""
        try:
            import hashlib
            registry, _, _ = _get_hpm_components(_hecos_src)
            pkg = registry.get(pkg_id)
            if not pkg:
                return jsonify({"ok": False, "error": f"Package '{pkg_id}' not found"}), 404
            
            manifest = registry.get_manifest(pkg_id) or {}
            file_hashes = manifest.get("file_hashes", {})
            if not file_hashes:
                return jsonify({"ok": True, "status": "unverified", "message": "No file hashes available in manifest"})
                
            install_path = pkg.get("install_path")
            if not install_path or not os.path.exists(install_path):
                return jsonify({"ok": False, "error": "Install path missing or not found"}), 404
                
            missing = []
            modified = []
            
            for rel_path, expected_hash in file_hashes.items():
                # Prevent path traversal in relative path
                safe_rel = rel_path.replace("\\", "/").lstrip("/")
                abs_path = os.path.join(install_path, safe_rel)
                
                if not os.path.exists(abs_path):
                    missing.append(rel_path)
                    continue
                    
                sha256 = hashlib.sha256()
                with open(abs_path, "rb") as f:
                    while chunk := f.read(8192):
                        sha256.update(chunk)
                        
                if sha256.hexdigest().lower() != expected_hash.lower():
                    modified.append(rel_path)
                    
            if not missing and not modified:
                return jsonify({"ok": True, "status": "valid", "message": "All files verified successfully"})
            else:
                return jsonify({
                    "ok": True, 
                    "status": "invalid", 
                    "missing_files": missing,
                    "modified_files": modified,
                    "message": f"Verification failed: {len(missing)} missing, {len(modified)} modified"
                })
        except Exception as e:
            log.error(f"[HPM] GET /api/packages/{pkg_id}/verify error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500


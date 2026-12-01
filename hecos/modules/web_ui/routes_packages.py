"""
routes_packages.py
─────────────────────────────────────────────────────────────────────────────
Hecos WebUI — Package Manager REST API
Orchestrator file.

Endpoints:
  GET  /api/packages                  List all installed packages
  POST /api/packages/install          Upload and install a .hpkg file
  GET  /api/packages/<id>             Get details of a specific package
  GET  /api/packages/<id>/manifest    Get the stored manifest snapshot
  PATCH /api/packages/<id>/status     Enable or disable a package
  DELETE /api/packages/<id>           Uninstall a package

All routes require login.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import os
from hecos.core.logging import logger

from hecos.modules.web_ui.routes_packages_list import register_list_routes
from hecos.modules.web_ui.routes_packages_install import register_install_routes
from hecos.modules.web_ui.routes_packages_manage import register_manage_routes
from hecos.modules.web_ui.routes_packages_search import register_search_routes
from hecos.modules.web_ui.routes_packages_store import register_store_routes

def init_package_routes(app, hecos_root: str, cfg_mgr, _log=None):
    """Register all HPM REST routes on the Flask app."""

    log = _log or logger

    # Resolve the actual hecos/ source directory (not the project root)
    _hecos_src = os.path.join(hecos_root, "hecos")
    if not os.path.isdir(_hecos_src):
        _hecos_src = hecos_root  # fallback: already pointing at hecos/

    # Store for use by _refresh_jinja_loader and _get_hpm_components
    import sys as _sys
    _sys._hecos_src_dir = _hecos_src
    _sys._hecos_cfg_mgr = cfg_mgr

    register_list_routes(app, _hecos_src, cfg_mgr, log)
    register_install_routes(app, _hecos_src, cfg_mgr, log)
    register_manage_routes(app, _hecos_src, cfg_mgr, log)
    register_search_routes(app, _hecos_src, cfg_mgr, log)
    register_store_routes(app, _hecos_src, cfg_mgr, log)

    from hecos.modules.web_ui.routes_packages_helpers import _refresh_jinja_loader
    _refresh_jinja_loader(app)

    # Automatically load standalone API routes for HPM packages
    try:
        from hecos.core.package_manager.registry import PackageRegistry
        data_dir = os.path.join(hecos_root, "hecos", "data")
        if not os.path.isdir(data_dir):
            data_dir = os.path.join(hecos_root, "data")
        reg = PackageRegistry(data_dir)
    except Exception as e:
        log.error(f"[HPM:Routes] Failed to initialize PackageRegistry: {e}")
        reg = None

    if reg is not None:
        import json as _json
        for pkg in reg.list_all():
            if not pkg:
                continue
            if pkg.get("status") == "disabled":
                continue

            plugin_id = pkg.get("id", "unknown")
            try:
                manifest = pkg.get("manifest_snapshot") or {}
                if isinstance(manifest, str):
                    try: manifest = _json.loads(manifest)
                    except: manifest = {}
                if not manifest:
                    manifest = {}

                cp = manifest.get("config_panel") or {}
                api_routes_file = cp.get("api_routes_file")

                if not api_routes_file:
                    continue

                install_path = pkg.get("install_path")

                if install_path:
                    plugin_dir = manifest.get("plugin_dir") or plugin_id
                    prefix = plugin_dir.rstrip("/\\") + "/"
                    api_stripped = api_routes_file
                    if api_stripped.startswith(prefix):
                        api_stripped = api_stripped[len(prefix):]
                    abs_route_path = os.path.join(install_path, api_stripped)
                else:
                    # Fallback if install_path is missing for some reason
                    abs_route_path = os.path.join(_hecos_src, "hpm", plugin_id, api_routes_file)

                if not os.path.isfile(abs_route_path) and install_path:
                    # Try raw fallback
                    abs_route_path = os.path.join(install_path, api_routes_file)

                if os.path.isfile(abs_route_path):
                    import importlib.util
                    import types
                    route_dir = os.path.dirname(os.path.abspath(abs_route_path))
                    mod_stem = os.path.splitext(os.path.basename(abs_route_path))[0]
                    pkg_ns = f"_hpm_routes_pkg_{plugin_id.replace('-', '_')}"
                    pkg_mod = _sys.modules.get(pkg_ns)
                    if pkg_mod is None:
                        pkg_mod = types.ModuleType(pkg_ns)
                        pkg_mod.__path__ = [route_dir]
                        pkg_mod.__package__ = pkg_ns
                        _sys.modules[pkg_ns] = pkg_mod
                    elif route_dir not in getattr(pkg_mod, "__path__", []):
                        pkg_mod.__path__.append(route_dir)

                    full_mod_name = f"{pkg_ns}.{mod_stem}"
                    spec = importlib.util.spec_from_file_location(full_mod_name, abs_route_path)
                    mod = importlib.util.module_from_spec(spec)
                    mod.__package__ = pkg_ns
                    _sys.modules[full_mod_name] = mod
                    spec.loader.exec_module(mod)
                    if hasattr(mod, 'init_plugin_routes'):
                        try:
                            # HPM plugins routes must accept (app, cfg_mgr, hecos_root, logger)
                            import hecos.core.logging.logger as hecos_logger
                            mod.init_plugin_routes(app, cfg_mgr, hecos_root, hecos_logger)
                            log.info(f"[HPM:Routes] Registered standalone API routes for '{plugin_id}'")
                        except Exception as e:
                            log.error(f"[HPM:Routes] Error initializing routes for '{plugin_id}': {e}")
                else:
                    log.warning(f"[HPM:Routes] api_routes_file not found for '{plugin_id}': {abs_route_path}")
            except Exception as e:
                log.error(f"[HPM:Routes] Skipping package '{plugin_id}' due to error: {e}")

    log.info("[HPM] Package Manager routes registered.")

"""
MODULE: Plugin Scanner
DESCRIPTION: Handles dynamic scanning of plugins (native and legacy) and
creation of the central JSON registry.
"""

import importlib.util
import sys
import os
import glob
import json
from hecos.core.logging import logger

from .module_state import (
    REGISTRY_PATH,
    _plugin_config_schemas,
    _loaded_plugins,
    _loaded_legacy_plugins,
    _lazy_plugins_paths,
    _lazy_tool_schemas,
    _lazy_llm_callable
)

def update_capability_registry(config=None, debug_log=True):
    """
    Scans the plugins directory, queries the info() manifest, and
    generates a centralized JSON file with all active abilities.
    If config is passed, it uses it to check the 'enabled' flag.
    """
    
    def _is_enabled(tag, config, module_type, manifest_id=None, plugin_dir=None):
        if module_type in ("hpm", "core_module"):
            try:
                from hecos.core.package_manager.registry import PackageRegistry
                import os
                # __file__ is hecos/core/system/module_scanner.py, so base is hecos/
                base = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
                data_dir = os.path.join(base, "data")
                reg = PackageRegistry(data_dir)
                for candidate in (manifest_id, plugin_dir, tag.lower()):
                    if not candidate:
                        continue
                    pkg_info = reg.get(candidate)
                    if pkg_info:
                        return pkg_info.get("status") == "installed"
            except Exception:
                pass
        return config.get('plugins', {}).get(tag, {}).get('enabled', True)

    _plugin_config_schemas.clear()
    _loaded_plugins.clear()
    _loaded_legacy_plugins.clear()
    _lazy_plugins_paths.clear()
    _lazy_tool_schemas.clear()
    _lazy_llm_callable.clear()
    skills_map = {}

    # If we don't have config, load it (for backward compatibility)
    if config is None:
        try:
            from app.config import ConfigManager
            config = ConfigManager().config
        except ImportError:
            from hecos.app.config import ConfigManager
            config = ConfigManager().config

    # Determine the actual plugin and module directories
    base = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))

    modules_dir = os.path.join(base, "modules")
    if not os.path.exists(modules_dir):
        modules_dir = "modules"

    primary_plugins_dir = os.path.join(base, "plugins")
    if not os.path.exists(primary_plugins_dir):
        primary_plugins_dir = "plugins"

    hpm_dir = os.path.join(base, "hpm")

    # Build list of all directories to scan
    scan_targets = []
    if os.path.exists(modules_dir):
        scan_targets.append({"path": modules_dir, "type": "core_module"})

    # hpm/ is the primary home for all HPM-installed packages
    if os.path.exists(hpm_dir):
        scan_targets.append({"path": hpm_dir, "type": "hpm"})

    # plugins/ kept for legacy (pre-HPM) built-in modules
    if os.path.exists(primary_plugins_dir):
        scan_targets.append({"path": primary_plugins_dir, "type": "plugin"})
        
    # Add external directories from config
    extra_dirs = config.get('plugins', {}).get('extra_dirs', [])
    for ed in extra_dirs:
        if os.path.exists(ed):
            scan_targets.append({"path": ed, "type": "plugin"})
        else:
            logger.warning(f"LOADER: Extra plugins directory not found: {ed}")

    for target_info in scan_targets:
        plugins_dir = target_info["path"]
        module_type = target_info["type"]
        if not os.path.isdir(plugins_dir): continue
        
        # Ensure the parent directory is in sys.path so package imports work
        abs_p_dir = os.path.abspath(plugins_dir)
        parent_dir = os.path.dirname(abs_p_dir)
        if parent_dir not in sys.path:
            sys.path.append(parent_dir)
        if abs_p_dir not in sys.path:
            sys.path.append(abs_p_dir)

        # For HPM packages, also add hecos root (parent of hpm/) so that
        # 'from hecos.hpm.reminder import store' resolves via hecos/__init__.py
        if module_type == "hpm":
            hecos_root = os.path.dirname(parent_dir)  # .../Hecos/
            if hecos_root not in sys.path:
                sys.path.insert(0, hecos_root)
            
        plugin_dirs = []
        for item in os.listdir(plugins_dir):
            if item.startswith("__") or item == "plugins_disabled":
                continue
            item_path = os.path.join(plugins_dir, item)
            if not os.path.isdir(item_path):
                continue
                
            # Check if this folder is itself a plugin (has main.py or manifest.json)
            if os.path.exists(os.path.join(item_path, "main.py")) or os.path.exists(os.path.join(item_path, "manifest.json")):
                plugin_dirs.append(item)
            else:
                # Assume it's a category folder (e.g., core_modules, libraries) and scan its subdirectories
                for subitem in os.listdir(item_path):
                    if subitem.startswith("__"): continue
                    sub_path = os.path.join(item_path, subitem)
                    if os.path.isdir(sub_path):
                        if os.path.exists(os.path.join(sub_path, "main.py")) or os.path.exists(os.path.join(sub_path, "manifest.json")):
                            # Use forward slash to keep relative path structure
                            plugin_dirs.append(f"{item}/{subitem}")

        for plugin_dir in plugin_dirs:
            main_file = os.path.join(plugins_dir, plugin_dir, "main.py")
            if not os.path.exists(main_file) and module_type == "hpm":
                for _alt_sub in ("core_logic", "plugin"):
                    _alt_main = os.path.join(plugins_dir, plugin_dir, _alt_sub, "main.py")
                    if os.path.exists(_alt_main):
                        main_file = _alt_main
                        break
            manifest_file = os.path.join(plugins_dir, plugin_dir, "manifest.json")
            runner_file = os.path.join(plugins_dir, plugin_dir, "runner.py")
            venv_dir = os.path.join(plugins_dir, plugin_dir, "venv")
            module_abs_dir = os.path.join(plugins_dir, plugin_dir)
            
            # --- I18N LOCALES INJECTION ---
            locales_dir = os.path.join(module_abs_dir, "locales")
            if os.path.exists(locales_dir):
                try:
                    from hecos.core.i18n.translator import register_package_locales
                    register_package_locales(locales_dir)
                except Exception as e:
                    logger.error(f"LOADER: Failed to register locales for {plugin_dir}: {e}")

            if not os.path.exists(main_file):
                continue

            # ── HPM Isolated Subprocess (ModuleBus) ────────────────────────
            # A module is ready for subprocess isolation if either:
            #   (a) it has a local runner.py (legacy Phase B signal), OR
            #   (b) it has a venv/ directory (Phase C: uses hecos_sdk.runner)
            is_isolated = module_type == "hpm" and (
                os.path.exists(runner_file) or os.path.exists(venv_dir)
            )
            # Respect the sdk_enabled config flag (default False)
            sdk_globally_enabled = config.get('system', {}).get('sdk_enabled', False)
            if is_isolated and not sdk_globally_enabled:
                logger.info(f"LOADER: Skipping isolated subprocess for '{plugin_dir}' (sdk_enabled=False).")
                is_isolated = False  # Fall through to legacy importlib loading
            if is_isolated:
                if not os.path.exists(manifest_file):
                    logger.warning(f"LOADER: HPM module '{plugin_dir}' is isolated but has no manifest.json — skipping subprocess start.")

                    # Fall through to legacy importlib loading below
                else:
                    try:
                        with open(manifest_file, "r", encoding="utf-8") as f:
                            manifest_data = json.load(f)

                        tag = manifest_data.get("tag", plugin_dir.upper()).upper()
                        plugin_enabled = _is_enabled(tag, config, module_type, manifest_data.get("id"), plugin_dir=plugin_dir)
                        if not plugin_enabled:
                            if debug_log: logger.debug("LOADER", f"HPM module {plugin_dir} disabled by config.")
                            continue

                        from hecos.core.module_bus import get_bus
                        bus = get_bus()
                        proxy = bus.start_module(tag, module_abs_dir)

                        if proxy:
                            # Register the proxy in the loaded plugins map so
                            # processing/__init__.py can find it via get_plugin_module()
                            _loaded_plugins[tag] = proxy

                            # Populate skills_map so the agent brain knows about this tool
                            skills_map[tag] = {
                                "description": manifest_data.get("description", ""),
                                "commands":    manifest_data.get("commands", {}),
                                "status":      "ONLINE (ISOLATED)",
                                "example":     manifest_data.get("example", ""),
                                "routing_instructions": manifest_data.get("routing_instructions", ""),
                                "is_class_based": True,
                                "is_lazy":     False,
                                "icon":        manifest_data.get("icon", ""),
                                "category":    manifest_data.get("category", "PLUGINS"),
                                "slash_commands": manifest_data.get("slash_commands", []),
                                "module_type": "hpm_isolated",
                            }
                            if debug_log: logger.debug("LOADER", f"HPM module '{plugin_dir}' started as isolated subprocess (tag={tag}).")
                        else:
                            logger.error(f"LOADER: ModuleBus failed to start HPM module '{plugin_dir}'.")

                    except Exception as e:
                        logger.error(f"LOADER: Error starting isolated HPM module '{plugin_dir}': {e}")
                    continue  # Do not fall through to importlib path
            # ── END PHASE B ────────────────────────────────────────────────

            # --- LAZY LOADING via manifest.json (non-HPM or HPM without runner.py) ---
            if os.path.exists(manifest_file):
                try:
                    with open(manifest_file, "r", encoding="utf-8") as f:
                        manifest_data = json.load(f)
                    
                    tag = manifest_data.get("tag", "").upper()
                    if tag:
                        plugin_enabled = _is_enabled(tag, config, module_type, manifest_data.get("id"), plugin_dir=plugin_dir)
                        if not plugin_enabled:
                            if debug_log: logger.debug("LOADER", f"Module {plugin_dir} disabled by config.")
                            continue
                        
                        is_lazy = config.get('plugins', {}).get(tag, {}).get('lazy_load', manifest_data.get("lazy_load", False))
                        
                        # For HPM packages whose manifest has empty commands/tool_schema (e.g. sys_net),
                        # fall through to eager introspection so class methods in core_logic/main.py are discovered.
                        has_manifest_tools = bool(manifest_data.get("commands") or manifest_data.get("tool_schema"))
                        if is_lazy and (has_manifest_tools or module_type != "hpm"):
                            lazy_schemas = manifest_data.get("tool_schema", []) or []
                            lazy_commands = dict(manifest_data.get("commands") or {})
                            if not lazy_commands and lazy_schemas:
                                for _ts in lazy_schemas:
                                    if not isinstance(_ts, dict):
                                        continue
                                    _fn = _ts.get("function") if isinstance(_ts.get("function"), dict) else _ts
                                    _fname = str(_fn.get("name") or "").strip()
                                    if not _fname:
                                        continue
                                    _short = _fname.split("__", 1)[1] if "__" in _fname else _fname
                                    _fdesc = str(_fn.get("description") or "Tool method").strip().splitlines()[0]
                                    lazy_commands[_short] = _fdesc

                            skills_map[tag] = {
                                "description": manifest_data.get("description", ""),
                                "commands": lazy_commands,
                                "status": "ONLINE (DORMANT)",
                                "example": manifest_data.get("example", ""),
                                "routing_instructions": manifest_data.get("routing_instructions", ""),
                                "is_class_based": manifest_data.get("is_class_based", True),
                                "is_lazy": True,
                                "icon": manifest_data.get("icon", ""),
                                "category": manifest_data.get("category", "PLUGINS"),
                                "module_type": module_type,
                                "slash_commands": manifest_data.get("slash_commands", [])
                            }
                            
                            _lazy_plugins_paths[tag] = os.path.abspath(main_file)
                            _lazy_tool_schemas[tag] = lazy_schemas
                            # Default to True when the manifest declares LLM tool_schema entries
                            # unless the manifest explicitly opts out with llm_callable=false.
                            _lazy_llm_callable[tag] = manifest_data.get("llm_callable", bool(lazy_schemas))
                            
                            if debug_log: logger.debug("LOADER", f"Module {plugin_dir} registered efficiently (Lazy Load).")
                            continue
                            
                except Exception as e:
                    logger.error(f"LOADER: Failed to parse {manifest_file}, falling back to eager load: {e}")

            # --- EAGER LOADING (Backward compatibility or Critical Plugins) ---
            try:
                # Dynamic module import - determine prefix based on type
                if module_type == "core_module":
                    pkg_prefix = "modules"
                elif module_type == "hpm":
                    pkg_prefix = "hpm"
                else:
                    pkg_prefix = "plugins"
                spec = importlib.util.spec_from_file_location(
                    f"{pkg_prefix}.{plugin_dir}.main",
                    main_file
                )
                if spec is None:
                    continue

                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)

                # Manifest extraction
                if hasattr(module, "tools"):
                    # --- NEW CLASS-BASED SYSTEM (FUNCTION CALLING) ---
                    tools_instance = module.tools
                    tag = tools_instance.tag
                    plugin_enabled = _is_enabled(tag, config, module_type, plugin_dir=plugin_dir)
                    if not plugin_enabled:
                        if debug_log: logger.debug("LOADER", f"Plugin {plugin_dir} disabled by config.")
                        continue

                    _loaded_plugins[tag] = module
                    _s = getattr(tools_instance, "status", "ONLINE")
                    status = _s() if callable(_s) else _s

                    # Extract commands by inspecting public methods
                    import inspect
                    commands = {}
                    for name, method in inspect.getmembers(tools_instance, predicate=inspect.ismethod):
                        if not name.startswith('_'):
                            doc = method.__doc__
                            commands[name] = doc.strip().split('\n')[0] if doc else "Method"

                    skills_map[tag] = {
                        "description": tools_instance.desc,
                        "commands": commands,
                        "status": status,
                        "example": "",
                        "routing_instructions": getattr(tools_instance, "routing_instructions", ""),
                        "is_class_based": True,
                        "icon": getattr(tools_instance, "icon", ""),
                        "category": getattr(tools_instance, "category", "PLUGINS"),
                        "slash_commands": getattr(tools_instance, "slash_commands", [])
                    }
                    logger.debug("LOADER", f"Class-based Plugin {plugin_dir} loaded with tag {tag}")

                    if hasattr(tools_instance, "config_schema"):
                        _plugin_config_schemas[tag] = tools_instance.config_schema

                    # ── on_load hook ─────────────────────────────────────────────────
                    # Plugins that declare on_load: true in their manifest (e.g. REMINDER)
                    # need to run startup code (e.g. start a scheduler daemon).
                    # We call on_load(config) if it is defined at module level.
                    if hasattr(module, "on_load") and callable(module.on_load):
                        try:
                            module.on_load(config)
                            logger.debug("LOADER", f"on_load() called for plugin {tag}")
                        except Exception as _ol_e:
                            logger.error(f"LOADER: on_load() error for {tag}: {_ol_e}")
                    # ─────────────────────────────────────────────────────────────────


                elif hasattr(module, "info"):
                    # --- OLD LEGACY SYSTEM ---
                    plugin_info = module.info()
                    tag = plugin_info['tag']
                    # Check enabled flag
                    plugin_enabled = _is_enabled(tag, config, module_type, plugin_dir=plugin_dir)
                    if not plugin_enabled:
                        if debug_log: logger.debug("LOADER", f"Plugin {plugin_dir} disabled by config.")
                        continue

                    # Save module and load
                    _loaded_plugins[tag] = module

                    status = module.status() if hasattr(module, "status") else "ONLINE"

                    skills_map[tag] = {
                        "description": plugin_info.get('desc') or plugin_info.get('description', ''),
                        "commands": plugin_info.get('comandi') or plugin_info.get('commands', {}),
                        "status": status,
                        "example": plugin_info.get("esempio") or plugin_info.get("example", ""),
                        "routing_instructions": plugin_info.get("routing_instructions", ""),
                        "icon": plugin_info.get("icon", ""),
                        "category": plugin_info.get("category", "PLUGINS")
                    }
                    logger.debug("LOADER", f"Plugin {plugin_dir} loaded with tag {tag}")

                    # Collect configuration schema if present
                    if hasattr(module, "config_schema"):
                        _plugin_config_schemas[tag] = module.config_schema()
                        logger.debug("LOADER", f"Plugin {plugin_dir} has config_schema")

            except Exception as e:
                logger.error(f"LOADER: Failed to load {plugin_dir}: {e}")
                continue

    # --- NEW SECTION: Load Legacy Plugins from plugins_legacy/ folder ---
    legacy_root = "plugins_legacy"
    if not os.path.exists(legacy_root):
        legacy_root = os.path.join("hecos", "plugins_legacy")

    if os.path.exists(legacy_root):
        legacy_dirs = [d for d in os.listdir(legacy_root)
                      if os.path.isdir(os.path.join(legacy_root, d))
                      and not d.startswith("__")]

        for legacy_dir in legacy_dirs:
            main_file = os.path.join(legacy_root, legacy_dir, "main.py")
            if not os.path.exists(main_file):
                continue

            try:
                spec = importlib.util.spec_from_file_location(
                    f"plugins_legacy.{legacy_dir}.main",
                    main_file
                )
                if spec is None: continue
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)

                # Look for a class ending in 'Plugin' or instantiate via get_plugin()
                legacy_instance = None
                if hasattr(module, "get_plugin"):
                    legacy_instance = module.get_plugin()
                else:
                    import inspect
                    for name, obj in inspect.getmembers(module, inspect.isclass):
                        if name.endswith("Plugin") and obj.__module__ == module.__name__:
                            legacy_instance = obj()
                            break

                if legacy_instance and hasattr(legacy_instance, "info"):
                    plugin_info = legacy_instance.info()
                    tag = plugin_info['tag']

                    plugin_enabled = config.get('plugins', {}).get(tag, {}).get('enabled', True)
                    if not plugin_enabled:
                        if debug_log: logger.debug("LOADER", f"Legacy Plugin {legacy_dir} disabled by config.")
                        continue

                    _loaded_legacy_plugins[tag] = legacy_instance
                    status = legacy_instance.status() if hasattr(legacy_instance, "status") else "ONLINE"

                    # Extraction of commands with prioritization for English nomenclature
                    info_dict = legacy_instance.info()
                    legacy_commands = info_dict.get('commands') or info_dict.get('comandi', {})

                    skills_map[tag] = {
                        "description": info_dict.get('description') or info_dict.get('desc', ''),
                        "commands": legacy_commands,
                        "status": status,
                        "example": info_dict.get("example") or info_dict.get("esempio", ""),
                        "is_legacy": True,
                        "icon": info_dict.get("icon", ""),
                        "category": info_dict.get("category", "PLUGINS")
                    }
                    if debug_log: logger.debug("LOADER", f"OOP Legacy Plugin {legacy_dir} loaded with tag {tag}")
            except Exception as e:
                logger.error(f"LOADER: Failed to load OOP Legacy {legacy_dir}: {e}")
                continue

    # 2. (Optional) Search also in the old structure for compatibility
    old_plugins_files = glob.glob(os.path.join(plugins_dir, "*.py"))
    for file in old_plugins_files:
        module_name = os.path.basename(file)[:-3]
        if module_name.startswith("__") or module_name.startswith("_"):
            continue

        # Avoid reloading plugins already found in the new structure
        if any(module_name == d for d in plugin_dirs):
            continue

        try:
            spec = importlib.util.spec_from_file_location(module_name, file)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

            if hasattr(module, "info"):
                plugin_info = module.info()
                tag = plugin_info['tag']

                # Check enabled flag
                plugin_enabled = config.get('plugins', {}).get(tag, {}).get('enabled', True)
                if not plugin_enabled:
                    logger.debug("LOADER", f"Legacy plugin {module_name} disabled, ignored.")
                    continue

                status = module.status() if hasattr(module, "status") else "ONLINE"

                skills_map[tag] = {
                    "description": plugin_info.get('desc') or plugin_info.get('description', ''),
                    "commands": plugin_info.get('comandi') or plugin_info.get('commands', {}),
                    "status": status,
                    "example": plugin_info.get("esempio") or plugin_info.get("example", "")
                }
                logger.debug("LOADER", f"Legacy plugin {module_name} loaded with tag {tag}")

                if hasattr(module, "config_schema"):
                    _plugin_config_schemas[tag] = module.config_schema()
                    logger.debug("LOADER", f"Legacy plugin {module_name} has config_schema")

        except Exception as e:
            logger.error(f"LOADER: Failed to load legacy {module_name}: {e}")
            continue

    # Centralized registry writing
    try:
        with open(REGISTRY_PATH, "w", encoding="utf-8") as f:
            json.dump(skills_map, f, indent=4, ensure_ascii=False)
        if debug_log:
            logger.info(f"REGISTRY: Capabilities registry updated ({len(skills_map)} modules).")
    except Exception as e:
        logger.error(f"REGISTRY: File write error: {e}")

    return skills_map

"""
MODULE: Plugin Scanner Helpers
DESCRIPTION: Cohesive helper functions for discovering, validating, and registering
Core modules, HPM isolated/lazy packages, eager modules, and legacy plugins.
"""

import glob
import importlib.util
import inspect
import json
import os
import sys
from hecos.core.logging import logger

from .module_state import (
    _plugin_config_schemas,
    _loaded_plugins,
    _loaded_legacy_plugins,
    _lazy_plugins_paths,
    _lazy_tool_schemas,
    _lazy_llm_callable,
)


def init_package_registry(base_dir):
    """Initialize HPM PackageRegistry safely, returning None if unavailable."""
    try:
        from hecos.core.package_manager.registry import PackageRegistry
        return PackageRegistry(os.path.join(base_dir, "data"))
    except Exception:
        return None


def is_module_enabled(tag, config, module_type, pkg_registry, manifest_id=None, plugin_dir=None):
    """Determine whether a Core/HPM/plugin module is enabled."""
    if module_type in ("hpm", "core_module") and pkg_registry is not None:
        try:
            for candidate in (manifest_id, plugin_dir, tag.lower()):
                if not candidate:
                    continue
                pkg_info = pkg_registry.get(candidate)
                if pkg_info:
                    return pkg_info.get("status") == "installed"
        except Exception:
            pass
    return config.get("plugins", {}).get(tag, {}).get("enabled", True)


def resolve_config(config):
    """Load default ConfigManager config when None is passed."""
    if config is not None:
        return config
    try:
        from app.config import ConfigManager
        return ConfigManager().config
    except ImportError:
        from hecos.app.config import ConfigManager
        return ConfigManager().config


def build_scan_targets(base, config):
    """Return ordered list of directory scan targets for modules, HPM, and plugins."""
    modules_dir = os.path.join(base, "modules")
    if not os.path.exists(modules_dir):
        modules_dir = "modules"

    primary_plugins_dir = os.path.join(base, "plugins")
    if not os.path.exists(primary_plugins_dir):
        primary_plugins_dir = "plugins"

    hpm_dir = os.path.join(base, "hpm")

    scan_targets = []
    if os.path.exists(modules_dir):
        scan_targets.append({"path": modules_dir, "type": "core_module"})
    if os.path.exists(hpm_dir):
        scan_targets.append({"path": hpm_dir, "type": "hpm"})
    if os.path.exists(primary_plugins_dir):
        scan_targets.append({"path": primary_plugins_dir, "type": "plugin"})

    for ed in config.get("plugins", {}).get("extra_dirs", []):
        if os.path.exists(ed):
            scan_targets.append({"path": ed, "type": "plugin"})
        else:
            logger.warning(f"LOADER: Extra plugins directory not found: {ed}")
    return scan_targets


def ensure_scan_sys_paths(plugins_dir, module_type):
    """Add parent and module scan roots to sys.path so relative/package imports work."""
    abs_p_dir = os.path.abspath(plugins_dir)
    parent_dir = os.path.dirname(abs_p_dir)
    if parent_dir not in sys.path:
        sys.path.append(parent_dir)
    if abs_p_dir not in sys.path:
        sys.path.append(abs_p_dir)

    if module_type == "hpm":
        hecos_root = os.path.dirname(parent_dir)
        if hecos_root not in sys.path:
            sys.path.insert(0, hecos_root)


def discover_plugin_dirs(plugins_dir):
    """Discover direct and category-nested plugin subdirectories inside plugins_dir."""
    plugin_dirs = []
    for item in os.listdir(plugins_dir):
        if item.startswith("__") or item == "plugins_disabled":
            continue
        item_path = os.path.join(plugins_dir, item)
        if not os.path.isdir(item_path):
            continue

        if os.path.exists(os.path.join(item_path, "main.py")) or os.path.exists(os.path.join(item_path, "manifest.json")):
            plugin_dirs.append(item)
            continue

        for subitem in os.listdir(item_path):
            if subitem.startswith("__"):
                continue
            sub_path = os.path.join(item_path, subitem)
            if os.path.isdir(sub_path) and (
                os.path.exists(os.path.join(sub_path, "main.py"))
                or os.path.exists(os.path.join(sub_path, "manifest.json"))
            ):
                plugin_dirs.append(f"{item}/{subitem}")
    return plugin_dirs


def resolve_main_file(plugins_dir, plugin_dir, module_type):
    """Resolve main.py path, supporting HPM core_logic/plugin subdirectories."""
    main_file = os.path.join(plugins_dir, plugin_dir, "main.py")
    if not os.path.exists(main_file) and module_type == "hpm":
        for _alt_sub in ("core_logic", "plugin"):
            _alt_main = os.path.join(plugins_dir, plugin_dir, _alt_sub, "main.py")
            if os.path.exists(_alt_main):
                return _alt_main
    return main_file


def inject_module_locales(module_abs_dir, plugin_dir):
    """Register locales/ directory for a module if present."""
    locales_dir = os.path.join(module_abs_dir, "locales")
    if not os.path.exists(locales_dir):
        return
    try:
        from hecos.core.i18n.translator import register_package_locales
        register_package_locales(locales_dir)
    except Exception as e:
        logger.error(f"LOADER: Failed to register locales for {plugin_dir}: {e}")


def try_start_isolated_hpm(plugin_dir, module_abs_dir, manifest_file, config, pkg_registry, skills_map, debug_log):
    """Start an isolated HPM subprocess via ModuleBus; return True if handled."""
    if not os.path.exists(manifest_file):
        logger.warning(f"LOADER: HPM module '{plugin_dir}' is isolated but has no manifest.json — skipping subprocess start.")
        return False

    try:
        with open(manifest_file, "r", encoding="utf-8") as f:
            manifest_data = json.load(f)

        tag = manifest_data.get("tag", plugin_dir.upper()).upper()
        if not is_module_enabled(tag, config, "hpm", pkg_registry, manifest_data.get("id"), plugin_dir=plugin_dir):
            if debug_log:
                logger.debug("LOADER", f"HPM module {plugin_dir} disabled by config.")
            return True

        from hecos.core.module_bus import get_bus
        proxy = get_bus().start_module(tag, module_abs_dir)
        if proxy:
            _loaded_plugins[tag] = proxy
            skills_map[tag] = {
                "description": manifest_data.get("description", ""),
                "commands": manifest_data.get("commands", {}),
                "status": "ONLINE (ISOLATED)",
                "example": manifest_data.get("example", ""),
                "routing_instructions": _extract_manifest_routing(manifest_data),
                "is_class_based": True,
                "is_lazy": False,
                "icon": manifest_data.get("icon", ""),
                "category": manifest_data.get("category", "PLUGINS"),
                "slash_commands": manifest_data.get("slash_commands", []),
                "module_type": "hpm_isolated",
            }
            if debug_log:
                logger.debug("LOADER", f"HPM module '{plugin_dir}' started as isolated subprocess (tag={tag}).")
        else:
            logger.error(f"LOADER: ModuleBus failed to start HPM module '{plugin_dir}'.")
    except Exception as e:
        logger.error(f"LOADER: Error starting isolated HPM module '{plugin_dir}': {e}")
    return True


def _extract_manifest_routing(manifest_data):
    """Read routing instructions from either flat `routing_instructions` or `[routing].instructions`."""
    if not isinstance(manifest_data, dict):
        return ""
    flat = str(manifest_data.get("routing_instructions") or "").strip()
    if flat:
        return flat
    rblock = manifest_data.get("routing")
    if isinstance(rblock, dict):
        return str(rblock.get("instructions") or "").strip()
    return ""


def _derive_lazy_commands(manifest_data, lazy_schemas):
    """Build commands dict from manifest commands or LLM tool_schema entries."""
    lazy_commands = dict(manifest_data.get("commands") or {})
    if lazy_commands or not lazy_schemas:
        return lazy_commands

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
    return lazy_commands


def try_register_lazy_manifest(plugin_dir, module_type, main_file, manifest_file, config, pkg_registry, skills_map, debug_log):
    """Register a module lazily from manifest.json; return True if handled (disabled or lazy)."""
    if not os.path.exists(manifest_file):
        return False

    try:
        with open(manifest_file, "r", encoding="utf-8") as f:
            manifest_data = json.load(f)

        tag = manifest_data.get("tag", "").upper()
        if not tag:
            return False

        if not is_module_enabled(tag, config, module_type, pkg_registry, manifest_data.get("id"), plugin_dir=plugin_dir):
            if debug_log:
                logger.debug("LOADER", f"Module {plugin_dir} disabled by config.")
            return True

        is_lazy = config.get("plugins", {}).get(tag, {}).get("lazy_load", manifest_data.get("lazy_load", False))
        has_manifest_tools = bool(manifest_data.get("commands") or manifest_data.get("tool_schema"))
        if is_lazy and (has_manifest_tools or module_type != "hpm"):
            lazy_schemas = manifest_data.get("tool_schema", []) or []
            skills_map[tag] = {
                "description": manifest_data.get("description", ""),
                "commands": _derive_lazy_commands(manifest_data, lazy_schemas),
                "status": "ONLINE (DORMANT)",
                "example": manifest_data.get("example", ""),
                "routing_instructions": _extract_manifest_routing(manifest_data),
                "is_class_based": manifest_data.get("is_class_based", True),
                "is_lazy": True,
                "icon": manifest_data.get("icon", ""),
                "category": manifest_data.get("category", "PLUGINS"),
                "module_type": module_type,
                "slash_commands": manifest_data.get("slash_commands", []),
            }
            _lazy_plugins_paths[tag] = os.path.abspath(main_file)
            _lazy_tool_schemas[tag] = lazy_schemas
            _lazy_llm_callable[tag] = manifest_data.get("llm_callable", bool(lazy_schemas))
            if debug_log:
                logger.debug("LOADER", f"Module {plugin_dir} registered efficiently (Lazy Load).")
            return True
    except Exception as e:
        logger.error(f"LOADER: Failed to parse {manifest_file}, falling back to eager load: {e}")
    return False


def _register_class_based_module(module, plugin_dir, module_type, config, pkg_registry, skills_map, debug_log):
    tools_instance = module.tools
    tag = tools_instance.tag
    if not is_module_enabled(tag, config, module_type, pkg_registry, plugin_dir=plugin_dir):
        if debug_log:
            logger.debug("LOADER", f"Plugin {plugin_dir} disabled by config.")
        return

    _loaded_plugins[tag] = module
    _s = getattr(tools_instance, "status", "ONLINE")
    status = _s() if callable(_s) else _s

    commands = {}
    for name, method in inspect.getmembers(tools_instance, predicate=inspect.ismethod):
        if not name.startswith("_"):
            doc = method.__doc__
            commands[name] = doc.strip().split("\n")[0] if doc else "Method"

    skills_map[tag] = {
        "description": getattr(tools_instance, "desc", getattr(tools_instance, "description", "")),
        "commands": commands,
        "status": status,
        "example": "",
        "routing_instructions": getattr(tools_instance, "routing_instructions", ""),
        "is_class_based": True,
        "icon": getattr(tools_instance, "icon", ""),
        "category": getattr(tools_instance, "category", "PLUGINS"),
        "slash_commands": getattr(tools_instance, "slash_commands", []),
    }
    logger.debug("LOADER", f"Class-based Plugin {plugin_dir} loaded with tag {tag}")

    if hasattr(tools_instance, "config_schema"):
        _plugin_config_schemas[tag] = tools_instance.config_schema

    if hasattr(module, "on_load") and callable(module.on_load):
        try:
            module.on_load(config)
            logger.debug("LOADER", f"on_load() called for plugin {tag}")
        except Exception as _ol_e:
            logger.error(f"LOADER: on_load() error for {tag}: {_ol_e}")


def load_eager_module(plugin_dir, module_type, main_file, config, pkg_registry, skills_map, debug_log):
    """Synchronously import a module and extract its class/function tool metadata."""
    try:
        pkg_prefix = "modules" if module_type == "core_module" else ("hpm" if module_type == "hpm" else "plugins")
        spec = importlib.util.spec_from_file_location(f"{pkg_prefix}.{plugin_dir}.main", main_file)
        if spec is None:
            return

        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        if hasattr(module, "tools"):
            _register_class_based_module(module, plugin_dir, module_type, config, pkg_registry, skills_map, debug_log)
        elif hasattr(module, "info"):
            plugin_info = module.info()
            tag = plugin_info["tag"]
            if not is_module_enabled(tag, config, module_type, pkg_registry, plugin_dir=plugin_dir):
                if debug_log:
                    logger.debug("LOADER", f"Plugin {plugin_dir} disabled by config.")
                return

            _loaded_plugins[tag] = module
            status = module.status() if hasattr(module, "status") else "ONLINE"
            skills_map[tag] = {
                "description": plugin_info.get("desc") or plugin_info.get("description", ""),
                "commands": plugin_info.get("comandi") or plugin_info.get("commands", {}),
                "status": status,
                "example": plugin_info.get("esempio") or plugin_info.get("example", ""),
                "routing_instructions": plugin_info.get("routing_instructions", ""),
                "icon": plugin_info.get("icon", ""),
                "category": plugin_info.get("category", "PLUGINS"),
            }
            logger.debug("LOADER", f"Plugin {plugin_dir} loaded with tag {tag}")
            if hasattr(module, "config_schema"):
                _plugin_config_schemas[tag] = module.config_schema()
                logger.debug("LOADER", f"Plugin {plugin_dir} has config_schema")
    except Exception as e:
        logger.error(f"LOADER: Failed to load {plugin_dir}: {e}")


def scan_oop_legacy_plugins(config, skills_map, debug_log):
    """Scan plugins_legacy/ OOP plugins."""
    legacy_root = "plugins_legacy"
    if not os.path.exists(legacy_root):
        legacy_root = os.path.join("hecos", "plugins_legacy")
    if not os.path.exists(legacy_root):
        return

    legacy_dirs = [
        d for d in os.listdir(legacy_root)
        if os.path.isdir(os.path.join(legacy_root, d)) and not d.startswith("__")
    ]
    for legacy_dir in legacy_dirs:
        main_file = os.path.join(legacy_root, legacy_dir, "main.py")
        if not os.path.exists(main_file):
            continue
        try:
            spec = importlib.util.spec_from_file_location(f"plugins_legacy.{legacy_dir}.main", main_file)
            if spec is None:
                continue
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

            legacy_instance = module.get_plugin() if hasattr(module, "get_plugin") else None
            if legacy_instance is None:
                for name, obj in inspect.getmembers(module, inspect.isclass):
                    if name.endswith("Plugin") and obj.__module__ == module.__name__:
                        legacy_instance = obj()
                        break

            if not (legacy_instance and hasattr(legacy_instance, "info")):
                continue

            plugin_info = legacy_instance.info()
            tag = plugin_info["tag"]
            if not config.get("plugins", {}).get(tag, {}).get("enabled", True):
                if debug_log:
                    logger.debug("LOADER", f"Legacy Plugin {legacy_dir} disabled by config.")
                continue

            _loaded_legacy_plugins[tag] = legacy_instance
            status = legacy_instance.status() if hasattr(legacy_instance, "status") else "ONLINE"
            legacy_commands = plugin_info.get("commands") or plugin_info.get("comandi", {})
            skills_map[tag] = {
                "description": plugin_info.get("description") or plugin_info.get("desc", ""),
                "commands": legacy_commands,
                "status": status,
                "example": plugin_info.get("example") or plugin_info.get("esempio", ""),
                "is_legacy": True,
                "icon": plugin_info.get("icon", ""),
                "category": plugin_info.get("category", "PLUGINS"),
            }
            if debug_log:
                logger.debug("LOADER", f"OOP Legacy Plugin {legacy_dir} loaded with tag {tag}")
        except Exception as e:
            logger.error(f"LOADER: Failed to load OOP Legacy {legacy_dir}: {e}")


def scan_flat_legacy_plugins(plugins_dir, plugin_dirs, config, skills_map):
    """Scan flat *.py legacy plugins inside the last scanned plugins_dir."""
    if not plugins_dir:
        return
    for file in glob.glob(os.path.join(plugins_dir, "*.py")):
        module_name = os.path.basename(file)[:-3]
        if module_name.startswith("_") or any(module_name == d for d in plugin_dirs):
            continue
        try:
            spec = importlib.util.spec_from_file_location(module_name, file)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            if not hasattr(module, "info"):
                continue

            plugin_info = module.info()
            tag = plugin_info["tag"]
            if not config.get("plugins", {}).get(tag, {}).get("enabled", True):
                logger.debug("LOADER", f"Legacy plugin {module_name} disabled, ignored.")
                continue

            status = module.status() if hasattr(module, "status") else "ONLINE"
            skills_map[tag] = {
                "description": plugin_info.get("desc") or plugin_info.get("description", ""),
                "commands": plugin_info.get("comandi") or plugin_info.get("commands", {}),
                "status": status,
                "example": plugin_info.get("esempio") or plugin_info.get("example", ""),
            }
            logger.debug("LOADER", f"Legacy plugin {module_name} loaded with tag {tag}")
            if hasattr(module, "config_schema"):
                _plugin_config_schemas[tag] = module.config_schema()
                logger.debug("LOADER", f"Legacy plugin {module_name} has config_schema")
        except Exception as e:
            logger.error(f"LOADER: Failed to load legacy {module_name}: {e}")

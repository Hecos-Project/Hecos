"""
MODULE: Plugin Scanner
DESCRIPTION: Handles dynamic scanning of plugins (native and legacy) and
creation of the central JSON registry.
"""

import json
import os
from hecos.core.logging import logger

from .module_scanner_helpers import (
    build_scan_targets,
    discover_plugin_dirs,
    ensure_scan_sys_paths,
    init_package_registry,
    inject_module_locales,
    load_eager_module,
    resolve_config,
    resolve_main_file,
    scan_flat_legacy_plugins,
    scan_oop_legacy_plugins,
    try_register_lazy_manifest,
    try_start_isolated_hpm,
)
from .module_state import (
    REGISTRY_PATH,
    _plugin_config_schemas,
    _loaded_plugins,
    _loaded_legacy_plugins,
    _lazy_plugins_paths,
    _lazy_tool_schemas,
    _lazy_llm_callable,
    get_plugin_module,
)


def get_module_instance(tag, legacy=False):
    """Return active/lazy-awakened module instance by tag (backwards-compatible alias)."""
    return get_plugin_module(tag, legacy=legacy)


def _scan_directory_target(plugins_dir, module_type, config, pkg_registry, skills_map, debug_log):
    """Scan a single root target directory (core_module, hpm, or plugin)."""
    ensure_scan_sys_paths(plugins_dir, module_type)
    plugin_dirs = discover_plugin_dirs(plugins_dir)
    sdk_globally_enabled = config.get("system", {}).get("sdk_enabled", False)

    for plugin_dir in plugin_dirs:
        main_file = resolve_main_file(plugins_dir, plugin_dir, module_type)
        manifest_file = os.path.join(plugins_dir, plugin_dir, "manifest.json")
        runner_file = os.path.join(plugins_dir, plugin_dir, "runner.py")
        venv_dir = os.path.join(plugins_dir, plugin_dir, "venv")
        module_abs_dir = os.path.join(plugins_dir, plugin_dir)

        inject_module_locales(module_abs_dir, plugin_dir)
        if not os.path.exists(main_file):
            continue

        is_isolated = module_type == "hpm" and (
            os.path.exists(runner_file) or os.path.exists(venv_dir)
        )
        if is_isolated and not sdk_globally_enabled:
            logger.info(f"LOADER: Skipping isolated subprocess for '{plugin_dir}' (sdk_enabled=False).")
            is_isolated = False

        if is_isolated and try_start_isolated_hpm(
            plugin_dir, module_abs_dir, manifest_file, config, pkg_registry, skills_map, debug_log
        ):
            continue

        if try_register_lazy_manifest(
            plugin_dir, module_type, main_file, manifest_file, config, pkg_registry, skills_map, debug_log
        ):
            continue

        load_eager_module(plugin_dir, module_type, main_file, config, pkg_registry, skills_map, debug_log)

    return plugin_dirs


def update_capability_registry(config=None, debug_log=True):
    """
    Scans the plugins directory, queries the info() manifest, and
    generates a centralized JSON file with all active abilities.
    If config is passed, it uses it to check the 'enabled' flag.
    """
    base = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
    pkg_registry = init_package_registry(base)

    _plugin_config_schemas.clear()
    _loaded_plugins.clear()
    _loaded_legacy_plugins.clear()
    _lazy_plugins_paths.clear()
    _lazy_tool_schemas.clear()
    _lazy_llm_callable.clear()
    skills_map = {}

    config = resolve_config(config)
    last_plugins_dir = None
    last_plugin_dirs = []

    for target_info in build_scan_targets(base, config):
        plugins_dir = target_info["path"]
        module_type = target_info["type"]
        if not os.path.isdir(plugins_dir):
            continue
        last_plugins_dir = plugins_dir
        last_plugin_dirs = _scan_directory_target(
            plugins_dir, module_type, config, pkg_registry, skills_map, debug_log
        )

    scan_oop_legacy_plugins(config, skills_map, debug_log)
    scan_flat_legacy_plugins(last_plugins_dir, last_plugin_dirs, config, skills_map)

    try:
        with open(REGISTRY_PATH, "w", encoding="utf-8") as f:
            json.dump(skills_map, f, indent=4, ensure_ascii=False)
        if debug_log:
            logger.info(f"REGISTRY: Capabilities registry updated ({len(skills_map)} modules).")
    except Exception as e:
        logger.error(f"REGISTRY: File write error: {e}")

    return skills_map

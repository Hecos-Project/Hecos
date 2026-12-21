"""
MODULE: Plugin Guide & Terminal Capabilities
DESCRIPTION: Generates formatted capability listings for terminal help and
builds the dynamic user guide (F1) from active, disabled, and legacy plugins.
"""

import glob
import importlib.util
import inspect
import json
import os

from hecos.core.i18n import translator
from hecos.core.logging import logger

from .module_scanner import update_capability_registry
from .module_state import REGISTRY_PATH


def get_formatted_capabilities():
    """Returns a readable string for the terminal."""
    if not os.path.exists(REGISTRY_PATH):
        update_capability_registry()

    with open(REGISTRY_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    result_string = f"\n=== {translator.t('help_registry_title')} ===\n"
    for tag, info in data.items():
        result_string += f"\n[MODULE: {tag}] - {translator.t('system_status', status=info['status'])}\n"
        result_string += f"{translator.t('help_role')} {info['description']}\n"
        for command, explanation in info["commands"].items():
            result_string += f"  • {tag}:{command} --> {explanation}\n"
    return result_string


def _build_guide_entry_from_info(module, forced_status=None):
    """Build a guide dictionary from a module exposing an `info()` hook."""
    plugin_info = module.info()
    effective_status = (
        forced_status
        if forced_status
        else (module.status() if hasattr(module, "status") else translator.t("online"))
    )
    return {
        "tag": plugin_info["tag"],
        "description": plugin_info.get("desc", "No description."),
        "commands": plugin_info.get("comandi", {}),
        "status": effective_status,
        "example": plugin_info.get("esempio", ""),
    }


def _scan_guide_directory(base_path, guide, forced_status=None):
    """Scan folder-based plugins under `base_path` and append guide entries."""
    if not os.path.exists(base_path):
        return

    plugin_dirs = [
        d
        for d in os.listdir(base_path)
        if os.path.isdir(os.path.join(base_path, d))
        and not d.startswith("__")
        and d != "plugins_disabled"
    ]

    for plugin_dir in plugin_dirs:
        main_file = os.path.join(base_path, plugin_dir, "main.py")
        if not os.path.exists(main_file):
            continue
        try:
            spec = importlib.util.spec_from_file_location(
                f"guide_{os.path.basename(base_path)}_{plugin_dir}",
                main_file,
            )
            if spec is None:
                continue
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

            if hasattr(module, "info"):
                guide.append(_build_guide_entry_from_info(module, forced_status=forced_status))
        except Exception as e:
            logger.error(f"GUIDE LOADER: Failed for {plugin_dir}: {e}")


def _scan_legacy_guide_file(file_path, guide):
    """Load a single legacy root-level plugin file for F1 guide compatibility."""
    module_name = os.path.basename(file_path)[:-3]
    if module_name.startswith("__") or module_name.startswith("_"):
        return
    try:
        spec = importlib.util.spec_from_file_location(f"guide_{module_name}", file_path)
        if spec is None:
            return
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        if hasattr(module, "tools"):
            tools_instance = module.tools
            effective_status = getattr(tools_instance, "status", translator.t("online"))
            commands = {}
            for name, method in inspect.getmembers(tools_instance, predicate=inspect.ismethod):
                if not name.startswith("_"):
                    doc = method.__doc__
                    commands[name] = doc.strip().split("\n")[0] if doc else "Method"

            if not any(g["tag"] == tools_instance.tag for g in guide):
                guide.append({
                    "tag": tools_instance.tag,
                    "description": getattr(tools_instance, "desc", "No description."),
                    "commands": commands,
                    "status": effective_status,
                    "example": getattr(tools_instance, "esempio", ""),
                })
        elif hasattr(module, "info"):
            entry = _build_guide_entry_from_info(module)
            if not any(g["tag"] == entry["tag"] for g in guide):
                guide.append(entry)
    except Exception:
        pass


def generate_dynamic_guide():
    """
    Scans all plugin folders (active and disabled) to get
    necessary metadata to build the user guide (F1).
    Returns a list of dictionaries with module details.
    """
    guide = []
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    plugins_dir = os.path.join(base_dir, "plugins")
    disabled_dir = os.path.join(plugins_dir, "plugins_disabled")

    # 1. Scan active plugins
    _scan_guide_directory(plugins_dir, guide)

    # 2. Scan disabled plugins (force OFFLINE status)
    _scan_guide_directory(disabled_dir, guide, forced_status=translator.t("offline"))

    # 3. Scan old plugins in root "plugins" for compatibility
    for file_path in glob.glob(os.path.join(plugins_dir, "*.py")):
        _scan_legacy_guide_file(file_path, guide)

    guide.sort(key=lambda x: x["tag"])
    return guide

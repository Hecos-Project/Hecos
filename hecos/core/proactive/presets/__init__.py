"""Companion Presets subpackage (built-in packs, CRUD manager, privacy-safe exporter)."""
from hecos.core.proactive.presets.builtin_presets import build_builtin_companion_presets
from hecos.core.proactive.presets.dependencies import (
    inspect_preset_dependencies,
    install_missing_preset_dependencies,
)
from hecos.core.proactive.presets.exporter import export_companion_pack, import_companion_pack
from hecos.core.proactive.presets.manager import (
    apply_preset_to_config,
    build_pack_from_config,
    create_custom_companion_preset,
    delete_companion_preset,
    duplicate_companion_preset,
    ensure_builtin_presets,
    get_companion_preset,
    get_presets_dir,
    list_companion_presets,
    rename_companion_preset,
    save_companion_preset,
)
from hecos.core.proactive.presets.schema import CompanionPresetPack, sanitize_preset_id

__all__ = [
    "CompanionPresetPack",
    "apply_preset_to_config",
    "build_builtin_companion_presets",
    "build_pack_from_config",
    "create_custom_companion_preset",
    "delete_companion_preset",
    "duplicate_companion_preset",
    "ensure_builtin_presets",
    "export_companion_pack",
    "get_companion_preset",
    "get_presets_dir",
    "import_companion_pack",
    "inspect_preset_dependencies",
    "install_missing_preset_dependencies",
    "list_companion_presets",
    "rename_companion_preset",
    "sanitize_preset_id",
    "save_companion_preset",
]

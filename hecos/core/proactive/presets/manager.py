"""
hecos/core/proactive/presets/manager.py
High-level CRUD operations (create, rename, duplicate, delete) and facade
re-exports for Companion Preset Packs (`storage.py` + `overlay.py`).
"""
from __future__ import annotations

import os
from typing import Optional

from hecos.core.logging import logger
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.presets.builtin_presets import build_builtin_companion_presets
from hecos.core.proactive.presets.overlay import (
    apply_preset_to_config,
    build_pack_from_config,
)
from hecos.core.proactive.presets.schema import CompanionPresetPack, sanitize_preset_id
from hecos.core.proactive.presets.storage import (
    _atomic_write_json,
    _installed_event_pack_ids,
    _lock,
    _preset_file_path,
    ensure_builtin_presets,
    get_companion_preset,
    get_presets_dir,
    list_companion_presets,
    save_companion_preset,
)


def _suggest_unique_copy_id_and_name(
    base_name: str,
    existing_ids: set[str],
    existing_names_lower: set[str],
) -> tuple[str, str]:
    clean = base_name.strip() or "Custom Companion"
    if clean.lower() not in existing_names_lower:
        cand_name = clean
    else:
        cand_name = f"{clean} (Copy)"
        idx = 2
        while cand_name.lower() in existing_names_lower:
            cand_name = f"{clean} (Copy {idx})"
            idx += 1

    base_id = sanitize_preset_id(cand_name)
    cand_id = base_id
    n = 2
    while cand_id in existing_ids:
        cand_id = f"{base_id[:58]}_{n}"
        n += 1
    return cand_id, cand_name


def create_custom_companion_preset(
    cfg: CompanionConfig,
    *,
    name: str,
    description: str = "",
    preset_id: str = "",
    overwrite: bool = False,
    presets_dir: Optional[str] = None,
) -> CompanionPresetPack:
    """
    Create a brand-new user custom Companion Preset from `cfg`.
    Built-in preset IDs are strictly protected against accidental overwrite.
    """
    base = presets_dir or get_presets_dir()
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("Preset name is required.")

    builtins = build_builtin_companion_presets()
    all_existing = list_companion_presets(presets_dir=base, include_unmet=True)
    target_id = sanitize_preset_id(preset_id or clean_name)

    if target_id in builtins:
        raise ValueError(f"Built-in preset '{target_id}' cannot be overwritten. Choose another name.")

    existing_ids = {p.id for p in all_existing}
    if target_id in existing_ids and not overwrite:
        raise ValueError(f"A preset with ID '{target_id}' already exists. Choose another name or use Update.")

    pack = build_pack_from_config(
        cfg,
        preset_id=target_id,
        name=clean_name,
        description=description,
        icon="fa-sliders",
        author="User",
    )
    pack.is_builtin = False
    return save_companion_preset(pack, presets_dir=base)


def rename_companion_preset(
    preset_id: str,
    new_name: str,
    *,
    new_description: Optional[str] = None,
    presets_dir: Optional[str] = None,
) -> CompanionPresetPack:
    """Rename a user custom preset in-place, updating its JSON ID/file safely."""
    base = presets_dir or get_presets_dir()
    old_id = sanitize_preset_id(preset_id)
    clean_name = str(new_name or "").strip()
    if not clean_name:
        raise ValueError("New preset name cannot be empty.")

    builtins = build_builtin_companion_presets()
    if old_id in builtins:
        raise ValueError("Built-in presets cannot be renamed. Duplicate it first to create an editable custom copy.")

    pack = get_companion_preset(old_id, presets_dir=base)
    if pack is None:
        raise ValueError(f"Preset '{old_id}' not found.")
    if pack.is_builtin:
        raise ValueError("Built-in or pack presets cannot be renamed. Duplicate it first.")

    old_path = _preset_file_path(old_id, presets_dir=base)
    if not os.path.isfile(old_path):
        raise ValueError("Pack-bundled presets cannot be renamed directly. Duplicate it first.")

    all_existing = list_companion_presets(presets_dir=base, include_unmet=True)
    for other in all_existing:
        if other.id != old_id and other.name.strip().lower() == clean_name.lower():
            raise ValueError(f"Another preset named '{clean_name}' already exists.")

    new_id = sanitize_preset_id(clean_name)
    if new_id != old_id and (new_id in builtins or os.path.isfile(_preset_file_path(new_id, presets_dir=base))):
        new_id = old_id

    updated = pack.model_copy(deep=True)
    updated.id = new_id
    updated.name = clean_name
    updated.is_builtin = False
    if new_description is not None:
        updated.description = str(new_description).strip()

    with _lock:
        saved = save_companion_preset(updated, presets_dir=base)
        if new_id != old_id and os.path.isfile(old_path):
            os.remove(old_path)
    logger.info(f"[PROACTIVE:PRESETS] Renamed custom preset '{old_id}' -> '{saved.id}' ({saved.name}).")
    return saved


def duplicate_companion_preset(
    source_id: str,
    new_name: Optional[str] = None,
    *,
    presets_dir: Optional[str] = None,
    packages_data_dir: Optional[str] = None,
    event_packs_dir: Optional[str] = None,
) -> CompanionPresetPack:
    """Duplicate any preset (built-in, pack-bundled, or custom) into a new editable custom preset."""
    base = presets_dir or get_presets_dir()
    src = get_companion_preset(
        source_id,
        presets_dir=base,
        packages_data_dir=packages_data_dir,
        event_packs_dir=event_packs_dir,
    )
    if src is None:
        raise ValueError(f"Source preset '{source_id}' not found.")

    all_existing = list_companion_presets(
        presets_dir=base,
        include_unmet=True,
        packages_data_dir=packages_data_dir,
        event_packs_dir=event_packs_dir,
    )
    existing_ids = {p.id for p in all_existing}
    existing_names = {p.name.strip().lower() for p in all_existing}

    requested = str(new_name or "").strip()
    target_id, final_name = _suggest_unique_copy_id_and_name(
        requested if requested else src.name,
        existing_ids,
        existing_names,
    )
    if requested and requested.lower() in existing_names:
        raise ValueError(f"A preset named '{requested}' already exists.")

    dup = src.model_copy(deep=True)
    dup.id = target_id
    dup.name = requested or final_name
    dup.is_builtin = False
    dup.author = "User"
    saved = save_companion_preset(dup, presets_dir=base)
    logger.info(f"[PROACTIVE:PRESETS] Duplicated preset '{src.id}' -> '{saved.id}' ({saved.name}).")
    return saved


def delete_companion_preset(preset_id: str, presets_dir: Optional[str] = None) -> tuple[bool, str]:
    """Delete a custom preset, or reset a built-in preset back to factory defaults."""
    pid = sanitize_preset_id(preset_id)
    base = presets_dir or get_presets_dir()
    builtins = build_builtin_companion_presets()
    fpath = _preset_file_path(pid, presets_dir=base)

    if pid in builtins:
        with _lock:
            _atomic_write_json(fpath, builtins[pid].model_dump(mode="json"))
        return True, "reset_builtin"

    with _lock:
        if os.path.isfile(fpath):
            os.remove(fpath)
            logger.info(f"[PROACTIVE:PRESETS] Deleted custom companion preset '{pid}'.")
            return True, "deleted"
    return False, "not_found"


__all__ = [
    "_installed_event_pack_ids",
    "apply_preset_to_config",
    "build_pack_from_config",
    "create_custom_companion_preset",
    "delete_companion_preset",
    "duplicate_companion_preset",
    "ensure_builtin_presets",
    "get_companion_preset",
    "get_presets_dir",
    "list_companion_presets",
    "rename_companion_preset",
    "save_companion_preset",
]

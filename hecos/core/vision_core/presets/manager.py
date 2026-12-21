"""
hecos/core/vision_core/presets/manager.py
CRUD & safe privacy-preserving overlay operations for Visual Perception Preset Packs.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from hecos.config.schemas.vision_schema import VisionConfig
from hecos.core.vision_core.presets.builtin_presets import build_builtin_vision_presets
from hecos.core.vision_core.presets.schema import VisionPresetPack, sanitize_preset_id
from hecos.core.vision_core.presets.storage import (
    delete_vision_preset_file,
    get_vision_preset,
    list_vision_presets,
    save_vision_preset,
)


def _suggest_unique_copy(
    base_name: str,
    existing_ids: set[str],
    existing_names_lower: set[str],
) -> tuple[str, str]:
    clean = str(base_name or "").strip() or "Custom Vision"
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


def build_vision_pack_from_config(
    cfg: VisionConfig,
    *,
    preset_id: str,
    name: str,
    description: str = "",
    tier: str = "custom",
    icon: str = "fa-eye",
    author: str = "User",
    is_builtin: bool = False,
) -> VisionPresetPack:
    """Snapshot all non-privacy/non-hardware Vision settings from `cfg` into a VisionPresetPack."""
    br = cfg.bridge.model_dump(mode="json")
    br.pop("cloud_enabled", None)  # never store cloud unlock inside portable presets

    fi = cfg.face_identity.model_dump(mode="json")
    fi.pop("face_login_enabled", None)  # keep biometric login security gate independent

    lv = cfg.live_vision.model_dump(mode="json")
    lv.pop("watched_camera_ids", None)  # preserve local machine camera IDs

    hud = cfg.optical_hud.model_dump(mode="json")
    ir = cfg.instant_read.model_dump(mode="json")

    return VisionPresetPack(
        id=sanitize_preset_id(preset_id),
        name=str(name or "").strip() or "Custom Vision",
        description=str(description or "").strip(),
        tier=tier,
        icon=icon,
        is_builtin=is_builtin,
        author=author,
        max_resolution_px=int(cfg.max_resolution_px),
        jpeg_quality=int(cfg.jpeg_quality),
        timeout_seconds=int(cfg.timeout_seconds),
        anti_hallucination_guard_enabled=bool(cfg.anti_hallucination_guard_enabled),
        anti_hallucination_prompt=str(cfg.anti_hallucination_prompt or ""),
        bridge=br,
        face_identity=fi,
        live_vision=lv,
        optical_hud=hud,
        instant_read=ir,
    )


def apply_vision_preset_to_config(
    curr: VisionConfig,
    pack: VisionPresetPack,
    *,
    preserve_privacy_and_hw: bool = True,
) -> VisionConfig:
    """
    Overlay `pack` parameters onto `curr` while strictly preserving:
    - Privacy boundaries (`optical_privacy`, `bridge.cloud_enabled`)
    - Biometric login setting (`face_identity.face_login_enabled`)
    - Local camera hub (`camera_hub`, `live_vision.watched_camera_ids`)
    """
    data: Dict[str, Any] = curr.model_dump(mode="json")
    data["active_vision_preset"] = pack.id
    data["max_resolution_px"] = int(pack.max_resolution_px)
    data["jpeg_quality"] = int(pack.jpeg_quality)
    data["timeout_seconds"] = int(pack.timeout_seconds)
    data["anti_hallucination_guard_enabled"] = bool(pack.anti_hallucination_guard_enabled)
    if pack.anti_hallucination_prompt:
        data["anti_hallucination_prompt"] = str(pack.anti_hallucination_prompt)

    for section_key in ("bridge", "face_identity", "live_vision", "optical_hud", "instant_read"):
        patch = dict(getattr(pack, section_key) or {})
        if preserve_privacy_and_hw:
            if section_key == "bridge":
                patch.pop("cloud_enabled", None)
                # Never allow preset to switch mode to 'cloud' when cloud fallback is disabled
                if patch.get("mode") == "cloud" and not data.get("bridge", {}).get("cloud_enabled", False):
                    patch["mode"] = "auto"
            elif section_key == "face_identity":
                patch.pop("face_login_enabled", None)
            elif section_key == "live_vision":
                patch.pop("watched_camera_ids", None)
        if section_key == "instant_read":
            # Backward-compat alias for legacy preset packs using max_resolution_px/jpeg_quality
            if "max_resolution_px" in patch and "vlm_max_resolution_px" not in patch:
                patch["vlm_max_resolution_px"] = patch.pop("max_resolution_px")
            if "jpeg_quality" in patch and "vlm_jpeg_quality" not in patch:
                patch["vlm_jpeg_quality"] = patch.pop("jpeg_quality")
        merged = dict(data.get(section_key) or {})
        merged.update(patch)
        data[section_key] = merged

    return VisionConfig.model_validate(data)


def create_custom_vision_preset(
    cfg: VisionConfig,
    *,
    name: str,
    description: str = "",
    preset_id: str = "",
    presets_dir: Optional[str] = None,
) -> VisionPresetPack:
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("Preset name is required.")
    builtins = build_builtin_vision_presets()
    existing = list_vision_presets(presets_dir=presets_dir)
    existing_ids = {p.id for p in existing}
    target_id = sanitize_preset_id(preset_id or clean_name)
    if target_id in builtins:
        raise ValueError(f"Built-in preset '{target_id}' cannot be overwritten.")
    if target_id in existing_ids:
        target_id, clean_name = _suggest_unique_copy(
            clean_name,
            existing_ids,
            {p.name.lower() for p in existing},
        )
    pack = build_vision_pack_from_config(
        cfg,
        preset_id=target_id,
        name=clean_name,
        description=description,
        tier="custom",
        is_builtin=False,
        author="User",
    )
    return save_vision_preset(pack, presets_dir=presets_dir)


def update_custom_vision_preset(
    cfg: VisionConfig,
    *,
    preset_id: str,
    name: Optional[str] = None,
    description: Optional[str] = None,
    presets_dir: Optional[str] = None,
) -> VisionPresetPack:
    pid = sanitize_preset_id(preset_id)
    existing = get_vision_preset(pid, presets_dir=presets_dir)
    if existing is None:
        raise ValueError(f"Preset '{pid}' not found.")
    if existing.is_builtin or pid in build_builtin_vision_presets():
        raise ValueError("Built-in presets are protected. Use New or Duplicate to save edits.")
    pack = build_vision_pack_from_config(
        cfg,
        preset_id=pid,
        name=str(name or existing.name).strip() or existing.name,
        description=str(description if description is not None else existing.description),
        tier="custom",
        icon=existing.icon,
        author=existing.author or "User",
        is_builtin=False,
    )
    return save_vision_preset(pack, presets_dir=presets_dir)


def rename_vision_preset(
    old_id: str,
    new_name: str,
    presets_dir: Optional[str] = None,
) -> VisionPresetPack:
    pid = sanitize_preset_id(old_id)
    if pid in build_builtin_vision_presets():
        raise ValueError("Built-in presets cannot be renamed.")
    pack = get_vision_preset(pid, presets_dir=presets_dir)
    if pack is None:
        raise ValueError(f"Preset '{pid}' not found.")
    clean = str(new_name or "").strip()
    if not clean:
        raise ValueError("New name is required.")
    pack.name = clean
    return save_vision_preset(pack, presets_dir=presets_dir)


def duplicate_vision_preset(
    source_id: str,
    new_name: str = "",
    presets_dir: Optional[str] = None,
) -> VisionPresetPack:
    src = get_vision_preset(source_id, presets_dir=presets_dir)
    if src is None:
        raise ValueError(f"Source preset '{source_id}' not found.")
    existing = list_vision_presets(presets_dir=presets_dir)
    target_id, target_name = _suggest_unique_copy(
        new_name or src.name,
        {p.id for p in existing},
        {p.name.lower() for p in existing},
    )
    clone = src.model_copy(deep=True)
    clone.id = target_id
    clone.name = target_name
    clone.is_builtin = False
    clone.tier = "custom"
    clone.author = "User"
    return save_vision_preset(clone, presets_dir=presets_dir)


def reset_vision_preset_factory(preset_id: str, presets_dir: Optional[str] = None) -> VisionPresetPack:
    pid = sanitize_preset_id(preset_id)
    builtins = build_builtin_vision_presets()
    if pid in builtins:
        return save_vision_preset(builtins[pid], presets_dir=presets_dir)
    pack = get_vision_preset(pid, presets_dir=presets_dir)
    if pack is None:
        raise ValueError(f"Preset '{pid}' not found.")
    return pack


def delete_vision_preset(preset_id: str, presets_dir: Optional[str] = None) -> bool:
    return delete_vision_preset_file(preset_id, presets_dir=presets_dir)


def export_vision_pack(pack: VisionPresetPack) -> Dict[str, Any]:
    """Serialize a portable, privacy-sanitized Vision Preset Pack dictionary."""
    data = pack.model_dump(mode="json")
    data["schema"] = "hecos.vision_preset.v1"
    data["is_builtin"] = False
    if isinstance(data.get("bridge"), dict):
        data["bridge"].pop("cloud_enabled", None)
    if isinstance(data.get("face_identity"), dict):
        data["face_identity"].pop("face_login_enabled", None)
    if isinstance(data.get("live_vision"), dict):
        data["live_vision"].pop("watched_camera_ids", None)
    return data


def import_vision_pack(
    raw_pack: Dict[str, Any],
    *,
    overwrite: bool = False,
    presets_dir: Optional[str] = None,
) -> VisionPresetPack:
    """Validate and save an imported .hecos-vision.json preset pack as an editable custom preset."""
    if not isinstance(raw_pack, dict):
        raise ValueError("Invalid Vision Preset Pack JSON object.")
    clean = dict(raw_pack)
    clean.pop("schema", None)
    if isinstance(clean.get("bridge"), dict):
        clean["bridge"] = {k: v for k, v in clean["bridge"].items() if k != "cloud_enabled"}
    if isinstance(clean.get("face_identity"), dict):
        clean["face_identity"] = {k: v for k, v in clean["face_identity"].items() if k != "face_login_enabled"}
    if isinstance(clean.get("live_vision"), dict):
        clean["live_vision"] = {k: v for k, v in clean["live_vision"].items() if k != "watched_camera_ids"}

    raw_name = str(clean.get("name") or clean.get("id") or "Imported Vision").strip()
    raw_id = sanitize_preset_id(clean.get("id") or raw_name)
    builtins = build_builtin_vision_presets()
    existing = list_vision_presets(presets_dir=presets_dir)
    existing_ids = {p.id for p in existing}

    if raw_id in builtins or (raw_id in existing_ids and not overwrite):
        raw_id, raw_name = _suggest_unique_copy(
            raw_name,
            existing_ids,
            {p.name.lower() for p in existing},
        )

    clean["id"] = raw_id
    clean["name"] = raw_name
    clean["is_builtin"] = False
    clean["tier"] = clean.get("tier") or "custom"
    pack = VisionPresetPack.model_validate(clean)
    return save_vision_preset(pack, presets_dir=presets_dir)

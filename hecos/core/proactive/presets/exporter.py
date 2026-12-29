"""
hecos/core/proactive/presets/exporter.py
Privacy-sanitized JSON Export & strictly-validated Import for Companion Preset Packs.
Guarantees:
  - Never exports Cloud Failover unlock flags or LAN trusted MACs.
  - Optionally strips personal phone numbers from `useful_contacts` (keeping
    public emergency numbers like 112/118 and role labels intact) by default.
  - Strictly validates all imported custom events & whitelisted actions via Pydantic.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from hecos.core.proactive.presets.manager import (
    get_companion_preset,
    save_companion_preset,
)
from hecos.core.proactive.presets.schema import CompanionPresetPack, sanitize_preset_id


def export_companion_pack(
    pack: CompanionPresetPack,
    *,
    strip_personal_phones: bool = True,
) -> Dict[str, Any]:
    """Produce a clean, privacy-sanitized JSON-serializable Companion Pack dict."""
    cloned = pack.model_copy(deep=True)
    cloned.is_builtin = False

    if strip_personal_phones and cloned.useful_contacts:
        for entry in cloned.useful_contacts:
            if not entry.is_public_emergency:
                entry.phone = ""

    data = cloned.model_dump(mode="json")
    data["exported_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    data["format"] = "hecos-companion-pack"
    # Defensive scrub of any forbidden privacy keys
    data.pop("failover", None)
    data.pop("trusted_macs", None)
    data.pop("device_names", None)
    data.pop("cloud_failover_unlocked", None)
    data.pop("allow_local_to_cloud_failover", None)
    return data


def import_companion_pack(
    raw_data: Dict[str, Any],
    *,
    overwrite: bool = False,
    presets_dir: Optional[str] = None,
) -> CompanionPresetPack:
    """
    Validate and save an imported Companion Pack JSON dictionary.
    Rejects untrusted actions automatically through Pydantic `Literal` whitelists.
    If `overwrite` is False and the ID collides with an existing preset, appends
    a unique suffix so user/built-in presets are never silently overwritten.
    """
    if not isinstance(raw_data, dict):
        raise ValueError("Companion pack payload must be a JSON object.")

    # Support either direct pack dict or wrapped {"pack": {...}}
    candidate = dict(raw_data.get("pack") if isinstance(raw_data.get("pack"), dict) else raw_data)
    candidate.pop("failover", None)
    candidate.pop("trusted_macs", None)
    candidate.pop("device_names", None)
    candidate.pop("cloud_failover_unlocked", None)
    candidate.pop("allow_local_to_cloud_failover", None)
    candidate["is_builtin"] = False

    if not candidate.get("name"):
        candidate["name"] = str(candidate.get("id") or "Imported Companion Preset")
    if not candidate.get("id"):
        candidate["id"] = sanitize_preset_id(candidate["name"])

    validated = CompanionPresetPack.model_validate(candidate)

    # Resolve ID collisions safely when overwrite=False (and never overwrite built-in ID on import)
    existing = get_companion_preset(validated.id, presets_dir=presets_dir)
    if existing is not None and (not overwrite or existing.is_builtin):
        base_id = validated.id[:52]
        idx = 2
        while get_companion_preset(f"{base_id}_{idx}", presets_dir=presets_dir) is not None:
            idx += 1
        validated.id = f"{base_id}_{idx}"
        if not validated.name.endswith("(Imported)"):
            validated.name = f"{validated.name} (Imported)"

    return save_companion_preset(validated, presets_dir=presets_dir)

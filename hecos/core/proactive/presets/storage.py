"""
hecos/core/proactive/presets/storage.py
Thread-safe JSON persistence, built-in seeding/migration, and discovery for
Companion Preset Packs under `hecos/config/data/companion_presets/`.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from typing import Dict, List, Optional

from hecos.core.constants import CONFIG_DATA_DIR
from hecos.core.logging import logger
from hecos.core.proactive.events.pack_loader import (
    load_installed_event_packs,
    load_installed_pack_presets,
)
from hecos.core.proactive.presets.builtin_presets import build_builtin_companion_presets
from hecos.core.proactive.presets.schema import CompanionPresetPack, sanitize_preset_id

_lock = threading.RLock()


def get_presets_dir() -> str:
    return os.path.join(CONFIG_DATA_DIR, "companion_presets")


def _preset_file_path(preset_id: str, presets_dir: Optional[str] = None) -> str:
    safe_id = sanitize_preset_id(preset_id)
    base = presets_dir or get_presets_dir()
    return os.path.join(base, f"{safe_id}.json")


def _atomic_write_json(path: str, payload: dict) -> bool:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".cmp_preset_", suffix=".json.tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
        os.replace(tmp_path, path)
        return True
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


def _hydrate_dynamic_all_modules(pack: CompanionPresetPack) -> CompanionPresetPack:
    """Keep the built-in `all_modules` preset dynamically synced with every built-in, Flow Pack, and custom event."""
    if pack.id != "all_modules":
        return pack
    from hecos.core.proactive.presets.builtin_presets import ALL_DELIVERY_CHANNELS, _rules_all_enabled
    custom_evs = {}
    try:
        from hecos.core.proactive.config.store import load_companion_config
        custom_evs = dict(load_companion_config().custom_events or {})
    except Exception:
        pass
    live_rules = _rules_all_enabled(custom_events=custom_evs)
    for topic, r in list(pack.rules.items()):
        if topic not in live_rules:
            rd = r.model_dump()
            rd["enabled"] = True
            rd["channels"] = list(ALL_DELIVERY_CHANNELS)
            live_rules[topic] = type(r).model_validate(rd)
    pack.rules = live_rules
    pack.name = "All Modules & All Channels (Everything ON)"
    pack.description = (
        "Testing/diagnostics mode: enables EVERY rule (including unfiltered raw sensors like "
        "audio.transcript.heard, Flow Packs, and custom flows) across ALL 6 channels "
        "(Voice, Chat, Toast, Presenter, Tray, External). Auto-updates when new packs are installed."
    )
    return pack


def _hydrate_builtin_preset_rules(pack: CompanionPresetPack) -> CompanionPresetPack:
    """
    Ensure every built-in preset covers the full modern built-in catalog (41 events)
    while preserving each preset's intentional enabled/disabled states and channels.
    """
    if pack.id == "all_modules":
        return _hydrate_dynamic_all_modules(pack)
    from hecos.core.proactive.config.schema import build_default_rules
    from hecos.core.proactive.presets.builtin_presets import build_builtin_companion_presets
    factory_defaults = build_default_rules()
    changed = False
    for topic, def_rule in factory_defaults.items():
        if topic not in pack.rules:
            r_copy = def_rule.model_copy(deep=True)
            r_copy.enabled = False
            pack.rules[topic] = r_copy
            changed = True
    # Keep custom_events aligned with modern factory definition (no legacy context_action)
    if pack.id == "senior_care_guardian" and "care.senior.pharmacy_lookup" in pack.custom_events:
        ev = pack.custom_events["care.senior.pharmacy_lookup"]
        if getattr(ev, "execution_action", "none") == "none":
            b_pack = build_builtin_companion_presets().get(pack.id)
            if b_pack and "care.senior.pharmacy_lookup" in b_pack.custom_events:
                pack.custom_events["care.senior.pharmacy_lookup"] = b_pack.custom_events["care.senior.pharmacy_lookup"]
                changed = True
    return pack


def ensure_builtin_presets(presets_dir: Optional[str] = None) -> Dict[str, CompanionPresetPack]:
    """Ensure all built-in starter packs exist on disk and stay aligned with current built-in catalog."""
    builtins = build_builtin_companion_presets()
    base = presets_dir or get_presets_dir()
    with _lock:
        os.makedirs(base, exist_ok=True)
        for pid, pack in builtins.items():
            fpath = _preset_file_path(pid, presets_dir=base)
            pack = _hydrate_builtin_preset_rules(pack)
            if not os.path.isfile(fpath):
                try:
                    _atomic_write_json(fpath, pack.model_dump(mode="json"))
                except Exception as exc:
                    logger.warning(f"[PROACTIVE:PRESETS] Could not seed built-in preset '{pid}': {exc}")
            else:
                try:
                    with open(fpath, "r", encoding="utf-8") as fh:
                        existing_raw = json.load(fh)
                    if isinstance(existing_raw, dict):
                        changed = False
                        if pid == "all_modules":
                            from hecos.core.proactive.presets.builtin_presets import ALL_DELIVERY_CHANNELS
                            new_dump = pack.model_dump(mode="json")
                            ex_rules = existing_raw.get("rules") or {}
                            expected_ch = set(ALL_DELIVERY_CHANNELS)
                            needs_sync = (
                                set(ex_rules.keys()) != set(new_dump["rules"].keys())
                                or existing_raw.get("description") != new_dump["description"]
                                or any(
                                    not r.get("enabled") or not expected_ch.issubset(set(r.get("channels") or []))
                                    for r in ex_rules.values()
                                )
                            )
                            if needs_sync:
                                _atomic_write_json(fpath, new_dump)
                                continue
                        else:
                            # Re-hydrate built-in preset JSON if missing new catalog topics or carrying legacy context_action
                            existing_rules = existing_raw.get("rules") or {}
                            new_rules = pack.model_dump(mode="json")["rules"]
                            for tk, tv in new_rules.items():
                                if tk not in existing_rules:
                                    existing_rules[tk] = tv
                                    changed = True
                            if changed:
                                existing_raw["rules"] = existing_rules
                            # Migrate legacy custom_events inside senior_care_guardian JSON on disk
                            if pid == "senior_care_guardian" and isinstance(existing_raw.get("custom_events"), dict):
                                ph = existing_raw["custom_events"].get("care.senior.pharmacy_lookup")
                                if isinstance(ph, dict) and ph.get("context_action") not in (None, "", "none"):
                                    existing_raw["custom_events"]["care.senior.pharmacy_lookup"] = pack.model_dump(mode="json")["custom_events"]["care.senior.pharmacy_lookup"]
                                    changed = True
                        if "min_severity" not in existing_raw:
                            existing_raw["min_severity"] = pack.min_severity
                            existing_raw["autonomy_profile"] = "hecos"
                            changed = True
                        for dep_key in (
                            "required_flow_packs",
                            "required_event_packs",
                            "required_plugins",
                            "recommended_emergency_pack",
                            "recommended_emergency_library",
                        ):
                            if dep_key not in existing_raw:
                                existing_raw[dep_key] = getattr(pack, dep_key, None)
                                changed = True
                        if changed:
                            _atomic_write_json(fpath, existing_raw)
                except Exception:
                    pass
    return builtins


def _installed_event_pack_ids(
    packages_data_dir: Optional[str] = None,
    event_packs_dir: Optional[str] = None,
) -> set[str]:
    """Return active installed HPM package IDs plus any loaded Event Pack IDs."""
    ids: set[str] = set()
    try:
        from hecos.core.package_manager.registry import PackageRegistry
        reg = PackageRegistry(data_dir=packages_data_dir)
        for rec in reg.list_all():
            if rec.get("status") == "installed" and rec.get("id"):
                ids.add(str(rec["id"]).strip())
    except Exception:
        pass
    try:
        _, _, loaded = load_installed_event_packs(
            packages_data_dir=packages_data_dir,
            event_packs_dir=event_packs_dir,
        )
        for p in loaded:
            pid = str(p.get("pack_id") or "").strip()
            if pid:
                ids.add(pid)
    except Exception:
        pass
    return ids


def list_companion_presets(
    presets_dir: Optional[str] = None,
    *,
    include_unmet: bool = False,
    packages_data_dir: Optional[str] = None,
    event_packs_dir: Optional[str] = None,
) -> List[CompanionPresetPack]:
    """
    Return built-in, custom, and installed Event Pack bundled Companion Presets.
    By default (`include_unmet=False`), presets requiring uninstalled HPM Event Packs
    are omitted from general dropdowns (users browse & install packs in the Store).
    """
    base = presets_dir or get_presets_dir()
    builtins = ensure_builtin_presets(presets_dir=base)
    packs: Dict[str, CompanionPresetPack] = {}

    with _lock:
        if os.path.isdir(base):
            for fname in sorted(os.listdir(base)):
                if not fname.endswith(".json") or fname.startswith("."):
                    continue
                fpath = os.path.join(base, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as fh:
                        raw = json.load(fh)
                    pack = CompanionPresetPack.model_validate(raw)
                    if pack.id in builtins:
                        pack.is_builtin = True
                        pack = _hydrate_builtin_preset_rules(pack)
                    packs[pack.id] = pack
                except Exception as exc:
                    logger.warning(f"[PROACTIVE:PRESETS] Skipping invalid preset file '{fname}': {exc}")

    for pid, bpack in builtins.items():
        if pid not in packs:
            packs[pid] = bpack

    try:
        pack_presets = load_installed_pack_presets(
            packages_data_dir=packages_data_dir,
            event_packs_dir=event_packs_dir,
        )
        for pid, ppack in pack_presets.items():
            if pid not in packs:
                packs[pid] = ppack
    except Exception as exc:
        logger.debug(f"[PROACTIVE:PRESETS] Bundled pack preset discovery skipped: {exc}")

    result = list(packs.values())
    if not include_unmet:
        available_epacks = _installed_event_pack_ids(
            packages_data_dir=packages_data_dir,
            event_packs_dir=event_packs_dir,
        )
        result = [
            p for p in result
            if all(req in available_epacks for req in list(p.required_flow_packs or []) + list(p.required_event_packs or []))
        ]

    priority = {
        "hecos_default": 0,
        "senior_care_guardian": 1,
        "cyber_sentinel": 2,
        "wellbeing_focus": 3,
        "minimal_essential": 4,
    }
    result.sort(key=lambda p: (0 if p.is_builtin else 1, priority.get(p.id, 50), p.name.lower()))
    return result


def get_companion_preset(
    preset_id: str,
    presets_dir: Optional[str] = None,
    *,
    packages_data_dir: Optional[str] = None,
    event_packs_dir: Optional[str] = None,
) -> Optional[CompanionPresetPack]:
    pid = sanitize_preset_id(preset_id)
    base = presets_dir or get_presets_dir()
    builtins = ensure_builtin_presets(presets_dir=base)
    fpath = _preset_file_path(pid, presets_dir=base)
    with _lock:
        if os.path.isfile(fpath):
            try:
                with open(fpath, "r", encoding="utf-8") as fh:
                    raw = json.load(fh)
                pack = CompanionPresetPack.model_validate(raw)
                if pack.id in builtins:
                    pack.is_builtin = True
                    pack = _hydrate_builtin_preset_rules(pack)
                return pack
            except Exception as exc:
                logger.warning(f"[PROACTIVE:PRESETS] Error loading preset '{pid}': {exc}")
    if pid in builtins:
        return _hydrate_builtin_preset_rules(builtins[pid])
    try:
        pack_presets = load_installed_pack_presets(
            packages_data_dir=packages_data_dir,
            event_packs_dir=event_packs_dir,
        )
        if pid in pack_presets:
            return pack_presets[pid]
    except Exception:
        pass
    return None


def save_companion_preset(pack: CompanionPresetPack, presets_dir: Optional[str] = None) -> CompanionPresetPack:
    """Validate and atomically persist a Companion Preset Pack."""
    base = presets_dir or get_presets_dir()
    builtins = build_builtin_companion_presets()
    validated = CompanionPresetPack.model_validate(pack.model_dump(mode="json"))
    validated.is_builtin = validated.id in builtins
    fpath = _preset_file_path(validated.id, presets_dir=base)
    with _lock:
        _atomic_write_json(fpath, validated.model_dump(mode="json"))
    logger.info(f"[PROACTIVE:PRESETS] Saved companion preset '{validated.id}' ({validated.name}).")
    return validated

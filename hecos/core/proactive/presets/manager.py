"""
hecos/core/proactive/presets/manager.py
Thread-safe JSON persistence, CRUD, and config overlay resolver for Companion
Preset Packs stored under `hecos/config/data/companion_presets/`.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from typing import Dict, List, Optional

from hecos.core.constants import CONFIG_DATA_DIR
from hecos.core.logging import logger
from hecos.core.proactive.config.schema import CompanionConfig, RuleConfig, build_default_rules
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


def ensure_builtin_presets(presets_dir: Optional[str] = None) -> Dict[str, CompanionPresetPack]:
    """Ensure all built-in starter packs exist on disk without overwriting user customizations."""
    builtins = build_builtin_companion_presets()
    base = presets_dir or get_presets_dir()
    with _lock:
        os.makedirs(base, exist_ok=True)
        for pid, pack in builtins.items():
            fpath = _preset_file_path(pid, presets_dir=base)
            if not os.path.isfile(fpath):
                try:
                    _atomic_write_json(fpath, pack.model_dump(mode="json"))
                except Exception as exc:
                    logger.warning(f"[PROACTIVE:PRESETS] Could not seed built-in preset '{pid}': {exc}")
    return builtins


def list_companion_presets(presets_dir: Optional[str] = None) -> List[CompanionPresetPack]:
    """Return all built-in and custom Companion Preset Packs sorted cleanly."""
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
                    packs[pack.id] = pack
                except Exception as exc:
                    logger.warning(f"[PROACTIVE:PRESETS] Skipping invalid preset file '{fname}': {exc}")

    # Guarantee every built-in exists at least in memory
    for pid, bpack in builtins.items():
        if pid not in packs:
            packs[pid] = bpack

    result = list(packs.values())
    # Order: hecos_default first, then senior_care_guardian, other built-ins, then custom alphabetical
    priority = {
        "hecos_default": 0,
        "senior_care_guardian": 1,
        "cyber_sentinel": 2,
        "wellbeing_focus": 3,
        "minimal_essential": 4,
        "hospitality_bar_ops": 5,
    }
    result.sort(key=lambda p: (0 if p.is_builtin else 1, priority.get(p.id, 50), p.name.lower()))
    return result


def get_companion_preset(preset_id: str, presets_dir: Optional[str] = None) -> Optional[CompanionPresetPack]:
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
                return pack
            except Exception as exc:
                logger.warning(f"[PROACTIVE:PRESETS] Error loading preset '{pid}': {exc}")
    return builtins.get(pid)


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


def build_pack_from_config(
    cfg: CompanionConfig,
    *,
    preset_id: str,
    name: str,
    description: str = "",
    icon: str = "fa-heart-pulse",
    author: str = "User",
    tags: Optional[List[str]] = None,
    required_event_packs: Optional[List[str]] = None,
    required_plugins: Optional[List[str]] = None,
    recommended_emergency_pack: Optional[str] = None,
) -> CompanionPresetPack:
    """Snapshot the current Central Hub CompanionConfig into a portable CompanionPresetPack."""
    from hecos.core.proactive.events.pack_loader import load_installed_event_packs

    inferred_packs = list(required_event_packs or [])
    try:
        pack_events, _, _ = load_installed_event_packs()
        for topic, r_cfg in (cfg.rules or {}).items():
            if r_cfg.enabled and topic in pack_events:
                spid = str(pack_events[topic].get("source_pack_id") or "").strip()
                if spid and spid not in inferred_packs:
                    inferred_packs.append(spid)
    except Exception:
        pass

    return CompanionPresetPack(
        id=sanitize_preset_id(preset_id),
        name=name.strip() or preset_id,
        description=description.strip(),
        icon=icon or "fa-heart-pulse",
        author=author or "User",
        tags=list(tags or []),
        autonomy_profile=cfg.autonomy_profile,
        default_style_mode=cfg.default_style_mode,
        address_user_as=cfg.address_user_as,
        max_spoken_tokens=cfg.max_spoken_tokens,
        custom_instructions=cfg.custom_instructions,
        quiet_hours_enabled=cfg.context_guards.quiet_hours_enabled,
        quiet_hours_start=cfg.context_guards.quiet_hours_start,
        quiet_hours_end=cfg.context_guards.quiet_hours_end,
        useful_contacts=[c.model_copy(deep=True) for c in (cfg.useful_contacts or [])],
        custom_events={k: v.model_copy(deep=True) for k, v in (cfg.custom_events or {}).items()},
        rules={k: v.model_copy(deep=True) for k, v in (cfg.rules or {}).items()},
        required_event_packs=inferred_packs,
        required_plugins=list(required_plugins or []),
        recommended_emergency_pack=recommended_emergency_pack,
    )


def apply_preset_to_config(
    cfg: CompanionConfig,
    pack: CompanionPresetPack,
    *,
    preserve_privacy_and_hw: bool = True,
) -> CompanionConfig:
    """
    Overlay a CompanionPresetPack onto a CompanionConfig copy.
    Always preserves user hardware/privacy settings (Master Switch, Privacy-Locked
    Cloud Failover, LAN Trusted MACs, Voice Output destination, Spoken Language).
    """
    out = cfg.model_copy(deep=True)
    out.active_companion_preset = pack.id
    out.autonomy_profile = pack.autonomy_profile
    out.default_style_mode = pack.default_style_mode
    out.address_user_as = pack.address_user_as or out.address_user_as
    out.max_spoken_tokens = pack.max_spoken_tokens
    out.custom_instructions = pack.custom_instructions

    if pack.quiet_hours_enabled is not None:
        out.context_guards.quiet_hours_enabled = bool(pack.quiet_hours_enabled)
    if pack.quiet_hours_start:
        out.context_guards.quiet_hours_start = str(pack.quiet_hours_start)
    if pack.quiet_hours_end:
        out.context_guards.quiet_hours_end = str(pack.quiet_hours_end)

    out.useful_contacts = [c.model_copy(deep=True) for c in (pack.useful_contacts or [])]
    out.custom_events = {k: v.model_copy(deep=True) for k, v in (pack.custom_events or {}).items()}

    # Build clean rules table: built-ins + installed HPM event pack topics + preset overrides + custom events
    merged_rules = build_default_rules()
    try:
        from hecos.core.proactive.events.pack_loader import load_installed_event_packs
        pack_events, _, _ = load_installed_event_packs()
        for topic, ev_meta in pack_events.items():
            if topic not in merged_rules:
                merged_rules[topic] = RuleConfig(
                    enabled=bool(ev_meta.get("default_enabled", False)),
                    severity=ev_meta.get("severity") or "info",
                    cooldown_sec=int(ev_meta.get("default_cooldown_sec") or 300),
                    channels=list(ev_meta.get("default_channels") or ["voice_tts", "webui_chat"]),
                    fallback_template="",
                )
    except Exception:
        pass
    if pack.rules:
        for topic, r_cfg in pack.rules.items():
            merged_rules[topic] = r_cfg.model_copy(deep=True)
    for topic, ev_def in out.custom_events.items():
        if topic not in merged_rules:
            merged_rules[topic] = RuleConfig(
                enabled=ev_def.default_enabled,
                severity=ev_def.severity,
                cooldown_sec=ev_def.default_cooldown_sec,
                channels=list(ev_def.default_channels or ["voice_tts", "webui_chat"]),
                fallback_template="",
            )
    out.rules = merged_rules

    if preserve_privacy_and_hw:
        # Explicitly keep existing privacy failover lock & LAN trusted MACs untouched
        out.failover = cfg.failover.model_copy(deep=True)
        out.network_watchdog = cfg.network_watchdog.model_copy(deep=True)

    return CompanionConfig.model_validate(out.model_dump(mode="json"))

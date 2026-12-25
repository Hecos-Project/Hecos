"""
hecos/core/proactive/presets/overlay.py
Snapshot builder (`build_pack_from_config`) and safe config overlay resolver
(`apply_preset_to_config`) for Companion Preset Packs.
"""
from __future__ import annotations

from typing import List, Optional

from hecos.core.proactive.config.schema import CompanionConfig, RuleConfig, build_default_rules
from hecos.core.proactive.presets.schema import CompanionPresetPack, sanitize_preset_id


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
        min_severity=getattr(cfg, "min_severity", "info"),
        autonomy_profile=cfg.autonomy_profile,
        default_style_mode=cfg.default_style_mode,
        category_styles=dict(getattr(cfg, "category_styles", None) or {}),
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
    out.min_severity = getattr(pack, "min_severity", "info") or "info"
    out.autonomy_profile = pack.autonomy_profile or "hecos"
    out.default_style_mode = pack.default_style_mode
    out.category_styles = dict(getattr(pack, "category_styles", None) or {})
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
    if pack.id == "all_modules":
        # Preserve user's custom events / synced Flows when activating All Modules
        merged_custom = {k: v.model_copy(deep=True) for k, v in (cfg.custom_events or {}).items()}
        for k, v in (pack.custom_events or {}).items():
            merged_custom[k] = v.model_copy(deep=True)
        out.custom_events = merged_custom
    else:
        out.custom_events = {k: v.model_copy(deep=True) for k, v in (pack.custom_events or {}).items()}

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

    if pack.id == "all_modules":
        try:
            from hecos.core.proactive.events.builtin_catalog import BUILTIN_EVENT_CATALOG
            for topic, ev_meta in BUILTIN_EVENT_CATALOG.items():
                if topic not in merged_rules:
                    merged_rules[topic] = RuleConfig(
                        enabled=True,
                        severity=ev_meta.get("severity") or "info",
                        cooldown_sec=int(ev_meta.get("default_cooldown_sec") or 300),
                        channels=["voice_tts", "webui_chat", "webui_toast", "presenter_feed", "os_tray"],
                        fallback_template="",
                    )
        except Exception:
            pass
        all_channels = ["voice_tts", "webui_chat", "webui_toast", "presenter_feed", "os_tray"]
        for topic, r_cfg in list(merged_rules.items()):
            r_cfg.enabled = True
            r_cfg.channels = list(all_channels)
            merged_rules[topic] = r_cfg

    out.rules = merged_rules

    if preserve_privacy_and_hw:
        out.failover = cfg.failover.model_copy(deep=True)
        out.allow_console_actions = bool(getattr(cfg, "allow_console_actions", False))
        out.network_watchdog = cfg.network_watchdog.model_copy(deep=True)

    return CompanionConfig.model_validate(out.model_dump(mode="json"))

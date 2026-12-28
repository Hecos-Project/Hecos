"""
hecos/core/proactive/presets/builtin_presets.py
Out-of-the-box Companion Preset Starter Packs for Hecos, including the flagship
Senior Care & Elderly Assistance pack (`senior_care_guardian`).
"""
from __future__ import annotations

from typing import Dict

from hecos.core.proactive.config.schema import RuleConfig, build_default_rules
from hecos.core.proactive.events.schema import ProactiveEventDefinition, UsefulContactEntry
from hecos.core.proactive.events_catalog import (
    EVT_CARE_ANTISCAM,
    EVT_CARE_EVENING_CALM,
    EVT_CARE_HYDRATION,
    EVT_CARE_INACTIVITY,
    EVT_CARE_MEDICATION,
    EVT_CARE_MORNING_BRIEFING,
    EVT_CARE_POSITIVE_NEWS,
    EVT_CARE_USEFUL_NUMBERS,
    EVT_COMPANION_BIRTHDAYS,
    EVT_COMPANION_FRIENDLY_CHECKIN,
    EVT_COMPANION_LATE_NIGHT,
    EVT_COMPANION_LONG_SESSION,
    EVT_COMPANION_STARTUP,
    EVT_COMPANION_WELCOME_BACK,
    EVT_HPM_UPDATES,
    EVT_NET_IP_CHANGED,
    EVT_NET_LAN_UNKNOWN,
    EVT_NET_LOST,
    EVT_NET_PROXY_DROPPED,
    EVT_NET_RESTORED,
    EVT_ROUTINE_HEALTH_DIGEST,
    EVT_ROUTINE_WEATHER,
    EVT_SYS_DISK_LOW,
    EVT_SYS_ON_BATTERY,
    EVT_SYS_THERMAL_HIGH,
    EVT_SYS_VRAM_CRITICAL,
)
from hecos.core.proactive.presets.schema import CompanionPresetPack


def _rules_from_enabled(
    enabled_overrides: Dict[str, Dict],
    *,
    disable_others: bool = True,
) -> Dict[str, RuleConfig]:
    base = build_default_rules()
    if disable_others:
        for r in base.values():
            r.enabled = False
    for topic, patch in enabled_overrides.items():
        if topic in base:
            merged = {**base[topic].model_dump(), **patch}
            base[topic] = RuleConfig.model_validate(merged)
        else:
            base[topic] = RuleConfig.model_validate(patch)
    return base


ALL_DELIVERY_CHANNELS = ["voice_tts", "webui_chat", "webui_toast", "presenter_feed", "os_tray", "notifications_ext"]


def _rules_all_enabled(extra_topics: list[str] | None = None, custom_events: dict | None = None) -> Dict[str, RuleConfig]:
    """
    Dynamically enable EVERY known rule (all built-ins + installed Flow Packs +
    any provided custom/flow topics) across ALL delivery channels (ALL_DELIVERY_CHANNELS).
    """
    base = build_default_rules()
    try:
        from hecos.core.proactive.events.builtin_catalog import BUILTIN_EVENT_CATALOG
        for topic, ev_meta in BUILTIN_EVENT_CATALOG.items():
            if topic not in base:
                base[topic] = RuleConfig(
                    enabled=True,
                    severity=ev_meta.get("severity") or "info",
                    cooldown_sec=int(ev_meta.get("default_cooldown_sec") or 300),
                    channels=list(ALL_DELIVERY_CHANNELS),
                    fallback_template="",
                )
    except Exception:
        pass
    try:
        from hecos.core.proactive.events.pack_loader import load_installed_event_packs
        pack_events, _, _ = load_installed_event_packs()
        for topic, ev_meta in pack_events.items():
            if topic not in base:
                base[topic] = RuleConfig(
                    enabled=True,
                    severity=ev_meta.get("severity") or "info",
                    cooldown_sec=int(ev_meta.get("default_cooldown_sec") or 300),
                    channels=list(ALL_DELIVERY_CHANNELS),
                    fallback_template="",
                )
    except Exception:
        pass
    if custom_events:
        for topic, ev_def in custom_events.items():
            if topic not in base:
                sev = getattr(ev_def, "severity", None) or (ev_def.get("severity") if isinstance(ev_def, dict) else "info") or "info"
                cd = getattr(ev_def, "default_cooldown_sec", None) or (ev_def.get("default_cooldown_sec") if isinstance(ev_def, dict) else 300) or 300
                base[topic] = RuleConfig(
                    enabled=True,
                    severity=sev,
                    cooldown_sec=int(cd),
                    channels=list(ALL_DELIVERY_CHANNELS),
                    fallback_template="",
                )
    if extra_topics:
        for topic in extra_topics:
            if topic not in base:
                base[topic] = RuleConfig(
                    enabled=True,
                    severity="info",
                    cooldown_sec=300,
                    channels=list(ALL_DELIVERY_CHANNELS),
                    fallback_template="",
                )
    for topic, rule in list(base.items()):
        merged = rule.model_dump()
        merged["enabled"] = True
        merged["channels"] = list(ALL_DELIVERY_CHANNELS)
        base[topic] = RuleConfig.model_validate(merged)
    return base


def build_builtin_companion_presets() -> Dict[str, CompanionPresetPack]:
    """Build the canonical factory starter packs."""

    # 1. Hecos Balanced Companion (Default)
    hecos_default = CompanionPresetPack(
        id="hecos_default",
        name="Hecos Balanced Companion",
        description="Balanced everyday assistant: network & security sentinels, hardware alerts, and unobtrusive check-ins.",
        icon="fa-heart-pulse",
        author="Hecos",
        version="1.0.0",
        tags=["default", "balanced", "sentinel"],
        is_builtin=True,
        autonomy_profile="hecos",
        default_style_mode="creative_live",
        address_user_as="Admin",
        max_spoken_tokens=70,
        custom_instructions="",
        rules=build_default_rules(),
    )

    # 2. Senior Care & Elderly Assistance (Flagship Care Pack)
    senior_custom_pharmacy = ProactiveEventDefinition(
        id="care.senior.pharmacy_lookup",
        category="care",
        severity="info",
        offline_safe=False,
        label_en="Local Open Pharmacy / Services Lookup",
        label_it="Ricerca Farmacie di Turno & Servizi Locali",
        label_es="Búsqueda de Farmacias de Guardia y Servicios",
        description="Targeted web lookup for open pharmacies or local civic services in the user's city.",
        trigger_type="manual",
        trigger_config={},
        execution_action="run_module_tool",
        execution_mode="before_context",
        execution_params={
            "module": "NETSEARCH",
            "method": "web_search",
            "args": {"query": "farmacia di turno aperta oggi {user_city}", "max_results": 3},
        },
        llm_directive="Present the local pharmacy or service details clearly, slowly, and reassuringly.",
        templates={
            "it": "Ecco le farmacie e i servizi locali che ho trovato per {user}: {action_output}",
            "en": "Here are the local open pharmacies and services I found for {user}: {action_output}",
            "es": "Aquí tienes las farmacias y servicios locales que encontré para {user}: {action_output}",
        },
        is_builtin=False,
        default_enabled=True,
        default_cooldown_sec=300,
        default_channels=["voice_tts", "webui_chat"],
    )

    senior_care_guardian = CompanionPresetPack(
        id="senior_care_guardian",
        name="Senior Care & Assistance (Terza Età)",
        description=(
            "Warm, patient companion pack tailored for elderly care: morning weather briefing, "
            "gentle medication & hydration reminders, instant Useful & Emergency Numbers card, "
            "calm anti-scam tips, positive news company, and daytime inactivity check-ins."
        ),
        icon="fa-hand-holding-heart",
        author="Hecos",
        version="1.0.0",
        tags=["senior", "care", "elderly", "assistance", "health", "wellbeing"],
        is_builtin=True,
        min_severity="info",
        autonomy_profile="hecos",
        default_style_mode="creative_live",
        address_user_as="Caro",
        max_spoken_tokens=95,
        custom_instructions=(
            "Speak with warmth, patience, respect, and crystal-clear everyday words. "
            "Avoid technical jargon. Never cause panic or rush the user. "
            "Always remind them gently that they can answer by voice or in chat if they need help."
        ),
        quiet_hours_enabled=True,
        quiet_hours_start="21:30",
        quiet_hours_end="08:00",
        required_plugins=["contacts"],
        recommended_emergency_pack="auto",
        recommended_emergency_library="emergency_numbers_pack",
        useful_contacts=[
            UsefulContactEntry(
                role="Emergency Services (EU / General)",
                name="Numero Unico Emergenze",
                phone="112",
                notes="Police, Ambulance, Fire — free 24/7",
                is_public_emergency=True,
            ),
            UsefulContactEntry(
                role="Medical Emergency",
                name="Emergenza Sanitaria",
                phone="118",
                notes="Ambulance & urgent medical help",
                is_public_emergency=True,
            ),
            UsefulContactEntry(
                role="Continuity of Care / Night Doctor",
                name="Guardia Medica",
                phone="116117",
                notes="Non-urgent medical assistance (EU 116117)",
                is_public_emergency=True,
            ),
            UsefulContactEntry(
                role="Family / Primary Caregiver",
                name="(Edit name in Useful Contacts)",
                phone="",
                notes="Primary family contact",
                is_public_emergency=False,
            ),
            UsefulContactEntry(
                role="Family Doctor",
                name="(Edit doctor name)",
                phone="",
                notes="Office hours & prescriptions",
                is_public_emergency=False,
            ),
            UsefulContactEntry(
                role="Local Pharmacy",
                name="(Edit trusted pharmacy)",
                phone="",
                notes="Prescriptions & home delivery",
                is_public_emergency=False,
            ),
        ],
        custom_events={
            senior_custom_pharmacy.id: senior_custom_pharmacy,
        },
        rules=_rules_from_enabled(
            {
                EVT_COMPANION_STARTUP: {"enabled": True, "channels": ["voice_tts", "webui_chat"]},
                EVT_COMPANION_BIRTHDAYS: {"enabled": True, "channels": ["voice_tts", "webui_chat"]},
                EVT_CARE_MORNING_BRIEFING: {"enabled": True, "channels": ["voice_tts", "webui_chat"]},
                EVT_CARE_MEDICATION: {"enabled": True, "channels": ["voice_tts", "webui_chat", "webui_toast"]},
                EVT_CARE_HYDRATION: {"enabled": True, "channels": ["voice_tts", "webui_chat"]},
                EVT_CARE_USEFUL_NUMBERS: {"enabled": True, "channels": ["voice_tts", "webui_chat"]},
                EVT_CARE_ANTISCAM: {"enabled": True, "channels": ["voice_tts", "webui_chat"]},
                EVT_CARE_POSITIVE_NEWS: {"enabled": True, "channels": ["voice_tts", "webui_chat"]},
                EVT_CARE_INACTIVITY: {"enabled": True, "channels": ["voice_tts", "webui_chat", "webui_toast"]},
                EVT_CARE_EVENING_CALM: {"enabled": True, "channels": ["voice_tts", "webui_chat"]},
                senior_custom_pharmacy.id: {
                    "enabled": True,
                    "severity": "info",
                    "cooldown_sec": 300,
                    "channels": ["voice_tts", "webui_chat"],
                },
                EVT_NET_LOST: {"enabled": True, "channels": ["voice_tts", "webui_chat"]},
                EVT_NET_RESTORED: {"enabled": True, "channels": ["voice_tts", "webui_chat"]},
            },
            disable_others=True,
        ),
    )

    # 3. Cyber & Infrastructure Sentinel
    cyber_sentinel = CompanionPresetPack(
        id="cyber_sentinel",
        name="Cyber & Infrastructure Sentinel",
        description="Strict operational monitoring: LAN ARP intrusion guard, VPN/Proxy watch, IP changes, thermal/disk/VRAM pressure. Zero small talk.",
        icon="fa-shield-halved",
        author="Hecos",
        version="1.0.0",
        tags=["security", "sentinel", "network", "sysadmin"],
        is_builtin=True,
        min_severity="important",
        autonomy_profile="hecos",
        default_style_mode="template_fast",
        address_user_as="Admin",
        max_spoken_tokens=55,
        custom_instructions="Tactical, crisp, factual system reporting only. Prioritize IP, MAC, and resource metrics.",
        rules=_rules_from_enabled(
            {
                EVT_NET_LOST: {"enabled": True, "channels": ["voice_tts", "webui_toast", "webui_chat", "os_tray"]},
                EVT_NET_RESTORED: {"enabled": True, "channels": ["voice_tts", "webui_toast", "webui_chat", "os_tray"]},
                EVT_NET_IP_CHANGED: {"enabled": True, "channels": ["webui_toast", "webui_chat", "os_tray"]},
                EVT_NET_PROXY_DROPPED: {"enabled": True, "channels": ["voice_tts", "webui_toast", "webui_chat", "os_tray"]},
                EVT_NET_LAN_UNKNOWN: {"enabled": True, "channels": ["voice_tts", "webui_toast", "webui_chat", "os_tray"]},
                EVT_SYS_DISK_LOW: {"enabled": True, "channels": ["voice_tts", "webui_toast", "os_tray"]},
                EVT_SYS_VRAM_CRITICAL: {"enabled": True, "channels": ["webui_toast", "voice_tts"]},
                EVT_SYS_THERMAL_HIGH: {"enabled": True, "channels": ["voice_tts", "webui_toast", "os_tray"]},
                EVT_ROUTINE_HEALTH_DIGEST: {"enabled": True, "channels": ["webui_chat"]},
            },
            disable_others=True,
        ),
    )

    # 4. Focus & Digital Wellbeing Coach
    wellbeing_focus = CompanionPresetPack(
        id="wellbeing_focus",
        name="Focus & Digital Wellbeing Coach",
        description="Ergonomic desk companion: eye/posture breaks, hydration, late-night wind-down, daily weather, and concise AFK catch-up.",
        icon="fa-spa",
        author="Hecos",
        version="1.0.0",
        tags=["wellbeing", "focus", "productivity", "health"],
        is_builtin=True,
        min_severity="info",
        autonomy_profile="hecos",
        default_style_mode="creative_live",
        address_user_as="Admin",
        max_spoken_tokens=65,
        custom_instructions="Keep reminders light, encouraging, and non-disruptive so flow state stays protected.",
        rules=_rules_from_enabled(
            {
                EVT_COMPANION_STARTUP: {"enabled": True, "channels": ["voice_tts", "webui_chat"]},
                EVT_COMPANION_WELCOME_BACK: {"enabled": True, "channels": ["voice_tts", "webui_chat"]},
                EVT_COMPANION_LONG_SESSION: {"enabled": True, "channels": ["voice_tts", "webui_toast"]},
                EVT_COMPANION_LATE_NIGHT: {"enabled": True, "channels": ["voice_tts", "webui_chat"]},
                EVT_COMPANION_FRIENDLY_CHECKIN: {"enabled": True, "channels": ["webui_chat"]},
                EVT_CARE_HYDRATION: {"enabled": True, "channels": ["webui_toast"]},
                EVT_ROUTINE_WEATHER: {"enabled": True, "channels": ["webui_chat"]},
                EVT_SYS_ON_BATTERY: {"enabled": True, "channels": ["voice_tts", "webui_toast"]},
                EVT_HPM_UPDATES: {"enabled": True, "channels": ["webui_toast"]},
            },
            disable_others=True,
        ),
    )

    # 5. Minimal Critical Only
    minimal_essential = CompanionPresetPack(
        id="minimal_essential",
        name="Minimal Essential (Critical Only)",
        description="Ultra-quiet profile that speaks only for critical security, network drop, or low storage emergencies.",
        icon="fa-volume-low",
        author="Hecos",
        version="1.0.0",
        tags=["minimal", "quiet", "critical"],
        is_builtin=True,
        min_severity="critical",
        autonomy_profile="hecos",
        default_style_mode="template_fast",
        address_user_as="Admin",
        max_spoken_tokens=50,
        rules=_rules_from_enabled(
            {
                EVT_NET_LOST: {"enabled": True, "channels": ["webui_toast", "os_tray"]},
                EVT_NET_PROXY_DROPPED: {"enabled": True, "channels": ["voice_tts", "webui_toast", "webui_chat", "os_tray"]},
                EVT_NET_LAN_UNKNOWN: {"enabled": True, "channels": ["voice_tts", "webui_toast", "webui_chat", "os_tray"]},
                EVT_SYS_DISK_LOW: {"enabled": True, "channels": ["webui_toast", "os_tray"]},
            },
            disable_others=True,
        ),
    )

    # 6. All Modules & All Channels (Everything ON — Testing & Diagnostics)
    all_modules = CompanionPresetPack(
        id="all_modules",
        name="All Modules & All Channels (Everything ON)",
        description="Testing/diagnostics mode: enables EVERY rule (including unfiltered raw sensors like audio.transcript.heard, Flow Packs, and custom flows) across ALL 6 channels (Voice, Chat, Toast, Presenter, Tray, External). Auto-updates when new packs are installed.",
        icon="fa-layer-group",
        author="Hecos",
        version="1.0.0",
        tags=["all", "full", "testing", "modules"],
        is_builtin=True,
        min_severity="info",
        autonomy_profile="hecos",
        default_style_mode="creative_live",
        address_user_as="Admin",
        max_spoken_tokens=70,
        custom_instructions="",
        rules=_rules_all_enabled(),
    )

    return {
        hecos_default.id: hecos_default,
        all_modules.id: all_modules,
        senior_care_guardian.id: senior_care_guardian,
        cyber_sentinel.id: cyber_sentinel,
        wellbeing_focus.id: wellbeing_focus,
        minimal_essential.id: minimal_essential,
    }

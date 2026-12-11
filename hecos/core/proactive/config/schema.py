"""
hecos/core/proactive/config/schema.py
Pydantic v2 configuration models for Hecos Proactive Companion (companion.yaml).
Enforces Privacy-First failover locking: Local -> Cloud escalation is locked
and disabled by default unless intentionally unlocked AND enabled by the user.
"""
from __future__ import annotations

from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator

from hecos.core.proactive.events.schema import (
    ProactiveEventDefinition,
    UsefulContactEntry,
)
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
    EVT_SYS_USB_MOUNTED,
    EVT_SYS_VRAM_CRITICAL,
    EVT_VISION_CHANGED,
    EVT_VISION_LEFT,
    EVT_VISION_RECOGNIZED,
    EVT_VISION_SCENE_CHECKIN,
    EVT_VISION_UNKNOWN,
)

AutonomyProfile = Literal["hecos", "silent", "teletraan", "jarvis", "kitt", "synergy"]
StyleMode = Literal["creative_live", "persona_llm", "template_fast"]
RuleSeverity = Literal["info", "important", "critical"]
VoiceOutputMode = Literal["auto", "browser", "pc_speakers", "both"]
JournalRetention = Literal["today_only", "1_month", "3_months", "6_months", "forever"]


class FailoverPrivacyConfig(BaseModel):
    """
    Privacy-First LLM failover controls for proactive announcements.
    - Cloud -> Local (offline_fallback_to_local): SAFE default (moves traffic
      toward local Ollama / offline templates when internet drops).
    - Local -> Cloud (allow_local_to_cloud_failover): LOCKED and DISABLED by
      default. Requires explicit unlock (`cloud_failover_unlocked=True`) so
      local/private users never leak data to external cloud APIs silently.
    """
    model_config = ConfigDict(extra="ignore")

    offline_fallback_to_local: bool = True
    local_fallback_model: str = ""

    # Explicit privacy lock gate for Local -> Cloud escalation
    cloud_failover_unlocked: bool = False
    allow_local_to_cloud_failover: bool = False

    @model_validator(mode="after")
    def _enforce_cloud_privacy_lock(self) -> "FailoverPrivacyConfig":
        if not self.cloud_failover_unlocked:
            self.allow_local_to_cloud_failover = False
        return self


class ContextGuardsConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    quiet_hours_enabled: bool = True
    quiet_hours_start: str = "23:30"
    quiet_hours_end: str = "08:00"
    allow_critical_during_quiet_hours: bool = True
    mute_voice_on_fullscreen: bool = True
    mute_voice_on_mic_busy: bool = True
    hold_non_critical_when_afk: bool = True
    afk_threshold_minutes: int = Field(default=15, ge=1, le=240)
    global_voice_cooldown_sec: int = Field(default=45, ge=0, le=3600)


class WatchdogNetConfig(BaseModel):
    """Settings for the Sys Net proactive sentinel (net_watchdog + lan_arp_guard)."""
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    poll_interval_sec: int = Field(default=10, ge=3, le=300)
    probe_hosts: List[str] = Field(default_factory=lambda: ["1.1.1.1", "8.8.8.8"])
    probe_port: int = Field(default=53, ge=1, le=65535)
    probe_timeout_sec: float = Field(default=2.5, ge=0.5, le=15.0)
    check_public_ip: bool = True
    public_ip_interval_sec: int = Field(default=180, ge=30, le=3600)
    check_proxy_vpn: bool = True
    arp_scan_enabled: bool = True
    arp_scan_interval_sec: int = Field(default=60, ge=15, le=1800)
    auto_trust_initial_lan: bool = True
    trusted_macs: List[str] = Field(default_factory=list)


class RuleConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    severity: RuleSeverity = "important"
    debounce_sec: int = Field(default=0, ge=0, le=600)
    min_outage_sec: int = Field(default=0, ge=0, le=3600)
    stabilization_sec: int = Field(default=0, ge=0, le=120)
    cooldown_sec: int = Field(default=60, ge=0, le=86400)
    channels: List[str] = Field(default_factory=lambda: ["voice_tts", "webui_toast"])
    auto_action: str = ""
    style_mode: Optional[str] = None  # None = inherit default_style_mode
    fallback_template: str = ""


def build_default_rules() -> Dict[str, RuleConfig]:
    """
    Build the default granular rule table for companion.yaml.
    `fallback_template` defaults to "" so templates dynamically localize to the
    user's resolved spoken language (IT/EN/ES/FR/DE) unless explicitly overridden.
    """
    return {
        EVT_COMPANION_STARTUP: RuleConfig(
            enabled=True,
            severity="info",
            cooldown_sec=300,
            channels=["voice_tts", "webui_toast"],
            fallback_template="",
        ),
        EVT_NET_LOST: RuleConfig(
            enabled=True,
            severity="important",
            debounce_sec=8,
            cooldown_sec=30,
            channels=["voice_tts", "webui_toast", "os_tray"],
            auto_action="enable_offline_mode",
            fallback_template="",
        ),
        EVT_NET_RESTORED: RuleConfig(
            enabled=True,
            severity="important",
            min_outage_sec=10,
            stabilization_sec=5,
            cooldown_sec=30,
            channels=["voice_tts", "webui_toast", "webui_chat", "os_tray"],
            auto_action="restore_online_and_flush_queue",
            fallback_template="",
        ),
        EVT_NET_IP_CHANGED: RuleConfig(
            enabled=True,
            severity="info",
            cooldown_sec=120,
            channels=["webui_toast"],
            fallback_template="",
        ),
        EVT_NET_PROXY_DROPPED: RuleConfig(
            enabled=True,
            severity="critical",
            cooldown_sec=60,
            channels=["voice_tts", "webui_toast", "webui_chat", "os_tray"],
            fallback_template="",
        ),
        EVT_NET_LAN_UNKNOWN: RuleConfig(
            enabled=True,
            severity="critical",
            cooldown_sec=120,
            channels=["voice_tts", "webui_toast", "webui_chat", "os_tray"],
            fallback_template="",
        ),
        EVT_SYS_DISK_LOW: RuleConfig(
            enabled=True,
            severity="important",
            cooldown_sec=21600,
            channels=["voice_tts", "webui_toast", "os_tray"],
            fallback_template="",
        ),
        EVT_SYS_VRAM_CRITICAL: RuleConfig(
            enabled=True,
            severity="important",
            cooldown_sec=300,
            channels=["webui_toast", "voice_tts"],
            fallback_template="",
        ),
        EVT_SYS_ON_BATTERY: RuleConfig(
            enabled=True,
            severity="important",
            cooldown_sec=300,
            channels=["voice_tts", "webui_toast", "os_tray"],
            fallback_template="",
        ),
        EVT_SYS_USB_MOUNTED: RuleConfig(
            enabled=False,
            severity="info",
            cooldown_sec=30,
            channels=["webui_toast"],
            fallback_template="",
        ),
        EVT_COMPANION_WELCOME_BACK: RuleConfig(
            enabled=True,
            severity="info",
            cooldown_sec=1800,
            channels=["voice_tts", "webui_toast"],
            fallback_template="",
        ),
        EVT_COMPANION_LATE_NIGHT: RuleConfig(
            enabled=False,
            severity="info",
            cooldown_sec=14400,
            channels=["voice_tts", "webui_toast"],
            fallback_template="",
        ),
        EVT_COMPANION_LONG_SESSION: RuleConfig(
            enabled=False,
            severity="info",
            cooldown_sec=5400,
            channels=["voice_tts", "webui_toast"],
            fallback_template="",
        ),
        EVT_COMPANION_FRIENDLY_CHECKIN: RuleConfig(
            enabled=False,
            severity="info",
            cooldown_sec=10800,
            channels=["voice_tts", "webui_chat"],
            fallback_template="",
        ),
        EVT_COMPANION_BIRTHDAYS: RuleConfig(
            enabled=True,
            severity="info",
            cooldown_sec=43200,
            channels=["voice_tts", "webui_chat"],
            fallback_template="",
        ),
        EVT_SYS_THERMAL_HIGH: RuleConfig(
            enabled=True,
            severity="important",
            cooldown_sec=600,
            channels=["voice_tts", "webui_toast", "os_tray"],
            fallback_template="",
        ),
        EVT_ROUTINE_WEATHER: RuleConfig(
            enabled=False,
            severity="info",
            cooldown_sec=43200,
            channels=["voice_tts", "webui_chat"],
            fallback_template="",
        ),
        EVT_ROUTINE_HEALTH_DIGEST: RuleConfig(
            enabled=False,
            severity="info",
            cooldown_sec=43200,
            channels=["webui_chat"],
            fallback_template="",
        ),
        EVT_CARE_MORNING_BRIEFING: RuleConfig(
            enabled=False,
            severity="info",
            cooldown_sec=43200,
            channels=["voice_tts", "webui_chat"],
            fallback_template="",
        ),
        EVT_CARE_MEDICATION: RuleConfig(
            enabled=False,
            severity="important",
            cooldown_sec=14400,
            channels=["voice_tts", "webui_chat", "webui_toast"],
            fallback_template="",
        ),
        EVT_CARE_HYDRATION: RuleConfig(
            enabled=False,
            severity="info",
            cooldown_sec=7200,
            channels=["voice_tts", "webui_chat"],
            fallback_template="",
        ),
        EVT_CARE_USEFUL_NUMBERS: RuleConfig(
            enabled=False,
            severity="important",
            cooldown_sec=60,
            channels=["voice_tts", "webui_chat"],
            fallback_template="",
        ),
        EVT_CARE_ANTISCAM: RuleConfig(
            enabled=False,
            severity="important",
            cooldown_sec=86400,
            channels=["voice_tts", "webui_chat"],
            fallback_template="",
        ),
        EVT_CARE_POSITIVE_NEWS: RuleConfig(
            enabled=False,
            severity="info",
            cooldown_sec=43200,
            channels=["voice_tts", "webui_chat"],
            fallback_template="",
        ),
        EVT_CARE_INACTIVITY: RuleConfig(
            enabled=False,
            severity="important",
            cooldown_sec=7200,
            channels=["voice_tts", "webui_chat", "webui_toast"],
            fallback_template="",
        ),
        EVT_CARE_EVENING_CALM: RuleConfig(
            enabled=False,
            severity="info",
            cooldown_sec=43200,
            channels=["voice_tts", "webui_chat"],
            fallback_template="",
        ),
        EVT_VISION_RECOGNIZED: RuleConfig(
            enabled=False,
            severity="info",
            cooldown_sec=300,
            channels=["webui_toast", "webui_chat"],
            fallback_template="",
        ),
        EVT_VISION_CHANGED: RuleConfig(
            enabled=False,
            severity="important",
            cooldown_sec=60,
            channels=["voice_tts", "webui_toast", "webui_chat"],
            fallback_template="",
        ),
        EVT_VISION_UNKNOWN: RuleConfig(
            enabled=False,
            severity="important",
            cooldown_sec=120,
            channels=["voice_tts", "webui_toast", "webui_chat"],
            fallback_template="",
        ),
        EVT_VISION_LEFT: RuleConfig(
            enabled=False,
            severity="info",
            cooldown_sec=300,
            channels=["webui_toast"],
            fallback_template="",
        ),
        EVT_VISION_SCENE_CHECKIN: RuleConfig(
            enabled=False,
            severity="info",
            cooldown_sec=5400,
            channels=["voice_tts", "webui_chat"],
            fallback_template="",
        ),
        EVT_HPM_UPDATES: RuleConfig(
            enabled=True,
            severity="info",
            cooldown_sec=43200,
            channels=["webui_toast"],
            fallback_template="",
        ),
    }


class CompanionConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    session_paused: bool = False
    active_companion_preset: str = "hecos_default"
    default_companion_preset: str = "hecos_default"
    min_severity: RuleSeverity = "info"  # info (All) | important | critical
    autonomy_profile: AutonomyProfile = "hecos"  # legacy internal field (kept for backwards compatibility)
    dedicated_preset_id: str = ""  # "" = Follow active system Global Preset
    default_style_mode: StyleMode = "creative_live"  # creative_live | persona_llm | template_fast
    language: str = "auto"  # "auto" (infer from TTS voice / system) | "it" | "en" | "es" | "fr" | "de" | "pt"
    voice_output: VoiceOutputMode = "auto"  # auto | browser | pc_speakers | both
    address_user_as: str = "Admin"
    max_spoken_tokens: int = Field(default=65, ge=16, le=300)
    custom_instructions: str = ""
    journal_retention: JournalRetention = "3_months"

    @model_validator(mode="before")
    @classmethod
    def _upgrade_legacy_retention(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.get("journal_retention") == "5_months":
            data["journal_retention"] = "6_months"
        return data

    failover: FailoverPrivacyConfig = Field(default_factory=FailoverPrivacyConfig)
    context_guards: ContextGuardsConfig = Field(default_factory=ContextGuardsConfig)
    network_watchdog: WatchdogNetConfig = Field(default_factory=WatchdogNetConfig)
    useful_contacts: List[UsefulContactEntry] = Field(default_factory=list)
    custom_events: Dict[str, ProactiveEventDefinition] = Field(default_factory=dict)
    rules: Dict[str, RuleConfig] = Field(default_factory=build_default_rules)

    @model_validator(mode="after")
    def _ensure_default_rules_present(self) -> "CompanionConfig":
        defaults = build_default_rules()
        for topic, default_rule in defaults.items():
            if topic not in self.rules:
                self.rules[topic] = default_rule
        # Ensure any custom event or installed HPM event pack topic has a rule entry in the matrix
        for topic, ev_def in (self.custom_events or {}).items():
            if topic not in self.rules:
                self.rules[topic] = RuleConfig(
                    enabled=ev_def.default_enabled,
                    severity=ev_def.severity,
                    cooldown_sec=ev_def.default_cooldown_sec,
                    channels=list(ev_def.default_channels or ["voice_tts", "webui_chat"]),
                    fallback_template="",
                )
        try:
            from hecos.core.proactive.events.pack_loader import load_installed_event_packs
            pack_events, _, _ = load_installed_event_packs()
            for topic, ev_meta in pack_events.items():
                if topic not in self.rules:
                    self.rules[topic] = RuleConfig(
                        enabled=bool(ev_meta.get("default_enabled", False)),
                        severity=ev_meta.get("severity") or "info",
                        cooldown_sec=int(ev_meta.get("default_cooldown_sec") or 300),
                        channels=list(ev_meta.get("default_channels") or ["voice_tts", "webui_chat"]),
                        fallback_template="",
                    )
        except Exception:
            pass
        return self

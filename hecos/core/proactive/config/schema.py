"""
hecos/core/proactive/config/schema.py
Pydantic v2 configuration models for Hecos Proactive Companion (companion.yaml).
Enforces Privacy-First failover locking: Local -> Cloud escalation is locked
and disabled by default unless intentionally unlocked AND enabled by the user.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator

from hecos.core.proactive.config.default_rules import build_default_rules
from hecos.core.proactive.events.legacy_migration import migrate_legacy_execution_action
from hecos.core.proactive.events.schema import (
    ProactiveEventDefinition,
    UsefulContactEntry,
)

AutonomyProfile = Literal["hecos", "silent", "teletraan", "jarvis", "kitt", "synergy"]
StyleMode = Literal["creative_live", "persona_llm", "template_fast"]
PrecisionMode = Literal["auto", "operational", "balanced", "conversational"]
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
    device_names: Dict[str, str] = Field(default_factory=dict)  # mac (normalized) -> friendly alias (e.g. "TV Lab")


class ExternalAntiSpamConfig(BaseModel):
    """
    Configurable Outbound Anti-Spam, Rate-Limit, Deduplication & Circuit-Breaker
    guard for External Notifications (`MAIL`, `MESSENGER`). Prevents runaway loops
    from exhausting SMTP / Gmail daily quotas or flooding recipients.
    """
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    min_severity_for_external: RuleSeverity = "info"  # info (All) | important | critical
    max_per_hour: int = Field(default=20, ge=0, le=1000)  # 0 = unlimited (per channel)
    max_per_day: int = Field(default=80, ge=0, le=5000)   # 0 = unlimited (per channel)
    min_interval_per_event_sec: int = Field(default=300, ge=0, le=86400)  # per (channel, event_type, target)
    dedup_window_sec: int = Field(default=600, ge=0, le=86400)            # suppress identical content
    circuit_breaker_threshold: int = Field(default=3, ge=0, le=50)        # consecutive errors (quota errors trip immediately)
    circuit_breaker_cooldown_min: int = Field(default=60, ge=1, le=1440)  # auto-pause minutes when tripped
    allow_critical_bypass_hourly: bool = True  # critical bypasses hourly + per-event cooldown (still respects daily & breaker)


class ExternalNotificationsConfig(BaseModel):
    """
    External delivery channel configuration (`notifications_ext`) absorbed from
    the legacy Notification Center into Proactive Companion.
    Supports named destinations (`MAIL:<addr>`, `MESSENGER:<platform>:<target>`,
    `CONTACT:<uuid>`), multi-account Mail senders, Templates rendering, and
    AFK-aware routing.
    """
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    only_when_afk: bool = False
    allow_critical_even_when_present: bool = True
    destinations: Dict[str, str] = Field(default_factory=dict)
    default_destinations: List[str] = Field(default_factory=list)
    default_mail_accounts: List[str] = Field(default_factory=list)
    default_telegram_bot: str = ""  # "" = Messenger auto-match / primary bot
    destination_senders: Dict[str, Dict[str, Any]] = Field(default_factory=dict)  # alias -> {mail_accounts, telegram_bot}
    default_template_id: str = ""
    event_templates: Dict[str, Any] = Field(default_factory=dict)
    anti_spam: ExternalAntiSpamConfig = Field(default_factory=ExternalAntiSpamConfig)


class SoundCuesConfig(BaseModel):
    """Hierarchical output sound cues (`sound_cue` channel) backed by `hecos/assets/sounds/`."""
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    volume: float = Field(default=0.85, ge=0.0, le=1.0)
    max_duration_sec: float = Field(default=5.0, ge=0.0, le=300.0)  # 0 = play full file; default 5s cap
    default_sound: str = "Default_System_Alert.mp3"
    respect_quiet_hours: bool = True
    severity_sounds: Dict[str, str] = Field(default_factory=dict)   # info|important|critical -> filename|"none"
    category_sounds: Dict[str, str] = Field(default_factory=dict)   # category -> filename|"none"


class RuleConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    severity: RuleSeverity = "important"
    debounce_sec: int = Field(default=0, ge=0, le=600)
    min_outage_sec: int = Field(default=0, ge=0, le=3600)
    stabilization_sec: int = Field(default=0, ge=0, le=120)
    cooldown_sec: int = Field(default=60, ge=0, le=86400)
    timer_sec: int = Field(default=0, ge=0, le=86400)  # Optional non-blocking auto-off / rearm timer (0 = disabled)
    time_window_start: str = ""  # Optional per-rule HH:MM window start (supports overnight wrap)
    time_window_end: str = ""    # Optional per-rule HH:MM window end
    time_window_days: List[str] = Field(default_factory=list)  # Optional weekday filter (mon..sun)
    channels: List[str] = Field(default_factory=lambda: ["voice_tts", "webui_toast"])
    auto_action: str = ""
    style_mode: Optional[str] = None  # None = inherit default_style_mode
    precision_mode: Optional[str] = None  # None = inherit ("auto" -> operational on tech events)
    match_filter: Dict[str, Any] = Field(default_factory=dict)  # Optional {field, operator, value} condition
    execution_action: str = ""  # "" | "none" | "run_slash_command" | "run_module_tool" | "run_shell_command" | "trigger_flow"
    execution_mode: str = ""  # "" (inherit) | "after_append" | "before_context" | "silent_only"
    suppress_if_empty: Optional[bool] = None  # None = inherit event definition
    execution_params: Dict[str, Any] = Field(default_factory=dict)
    params: Dict[str, Any] = Field(default_factory=dict)  # Per-event thresholds & options
    sound_file: str = ""  # Optional per-event sound filename for `sound_cue` channel (""=inherit, "none"=mute)
    fallback_template: str = ""

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_rule(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return migrate_legacy_execution_action(data)
        return data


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
    default_precision_mode: PrecisionMode = "auto"  # auto | operational | balanced | conversational
    category_styles: Dict[str, str] = Field(default_factory=dict)  # per-category style override ("creative_live"|"persona_llm"|"template_fast")
    language: str = "auto"  # "auto" (infer from TTS voice / system) | "it" | "en" | "es" | "fr" | "de" | "pt"
    voice_output: VoiceOutputMode = "auto"  # auto | browser | pc_speakers | both
    address_user_as: str = "Admin"
    max_spoken_tokens: int = Field(default=110, ge=16, le=300)
    custom_instructions: str = ""
    journal_retention: JournalRetention = "3_months"

    @model_validator(mode="before")
    @classmethod
    def _upgrade_legacy_retention(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.get("journal_retention") == "5_months":
            data["journal_retention"] = "6_months"
        return data

    failover: FailoverPrivacyConfig = Field(default_factory=FailoverPrivacyConfig)
    allow_console_actions: bool = False  # Explicit opt-in gate for `run_shell_command` actions
    context_guards: ContextGuardsConfig = Field(default_factory=ContextGuardsConfig)
    network_watchdog: WatchdogNetConfig = Field(default_factory=WatchdogNetConfig)
    external_notifications: ExternalNotificationsConfig = Field(default_factory=ExternalNotificationsConfig)
    sound_cues: SoundCuesConfig = Field(default_factory=SoundCuesConfig)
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

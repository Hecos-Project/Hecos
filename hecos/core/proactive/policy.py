"""
hecos/core/proactive/policy.py
Lean policy cascade facade for Hecos Proactive Companion.
Delegates Quiet Hours to `policy_quiet.py` and condition/precision/execution helpers
to `policy_filters.py`. All legacy symbols are re-exported for backwards compatibility.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from hecos.core.proactive.config.schema import CompanionConfig, RuleConfig, build_default_rules
from hecos.core.proactive.events import get_topic_category
from hecos.core.proactive.policy_filters import (
    evaluate_match_filter,
    resolve_execution_action,
    resolve_execution_spec,
    resolve_precision_mode,
)
from hecos.core.proactive.policy_quiet import (
    get_night_mode_override,
    is_within_quiet_hours,
    parse_hhmm,
    resolve_quiet_hours_state,
    set_night_mode_override,
)

PROFILE_ALLOWED_SEVERITIES = {
    "hecos": {"critical", "important", "info"},
    "silent": set(),
    "teletraan": {"critical", "important"},
    "jarvis": {"critical", "important", "info"},
    "kitt": {"critical", "important", "info"},
    "synergy": {"critical", "important", "info"},
}

SEVERITY_RANK = {"info": 0, "important": 1, "critical": 2}
Tuple_SoulCompanion = tuple


@dataclass
class PolicyDecision:
    allowed: bool
    reason: str
    event_type: str
    severity: str
    autonomy_profile: str
    effective_channels: List[str] = field(default_factory=list)
    effective_style_mode: str = "template_fast"
    effective_precision_mode: str = "operational"
    effective_preset_id: str = ""
    effective_address_user_as: str = "Admin"
    effective_instructions: str = ""
    fallback_template: str = ""
    auto_action: str = ""
    execution_action: str = "none"
    execution_mode: str = "after_append"
    suppress_if_empty: bool = False
    execution_params: Dict[str, Any] = field(default_factory=dict)
    active_companion_preset: str = ""
    quiet_hours_active: bool = False
    voice_muted_by_quiet_hours: bool = False
    quiet_hours_window: str = ""
    rule: Optional[RuleConfig] = None


def get_active_global_preset_companion() -> Tuple_SoulCompanion:
    """Read the active system Global Preset and return (preset_id, soul_companion_dict)."""
    try:
        from hecos.core.llm.brain import load_config
        from hecos.core.global_presets.manager import get_soul

        sys_cfg = load_config() or {}
        active_id = str(
            sys_cfg.get("ai", {}).get("active_global_preset")
            or sys_cfg.get("global_presets", {}).get("active_preset")
            or ""
        ).strip()
        if not active_id:
            return "", {}
        soul = get_soul(active_id)
        if not soul or not getattr(soul, "companion", None):
            return active_id, {}
        return active_id, soul.companion.model_dump(exclude_none=True)
    except Exception:
        return "", {}


def resolve_effective_companion_config(
    base_cfg: CompanionConfig,
    active_preset_override: Optional[Dict[str, Any]] = None,
) -> tuple[CompanionConfig, str]:
    """Resolve effective CompanionConfig: Global Preset pack override -> Central Hub base_cfg."""
    preset_comp = get_active_global_preset_companion()[1] if active_preset_override is None else dict(active_preset_override)
    override_pack_id = str(preset_comp.get("companion_preset_id") or "").strip()
    if override_pack_id:
        try:
            from hecos.core.proactive.presets.manager import apply_preset_to_config, get_companion_preset
            pack = get_companion_preset(override_pack_id)
            if pack is not None:
                return apply_preset_to_config(base_cfg, pack, preserve_privacy_and_hw=True), pack.id
        except Exception:
            pass
    return base_cfg, str(base_cfg.active_companion_preset or "hecos_default")


class PolicyEvaluator:
    """Stateful cooldown & cascade policy evaluator."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._last_rule_ts: Dict[str, float] = {}
        self._last_rule_hit_ts: Dict[str, float] = {}
        self._last_voice_ts: float = 0.0

    def reset_cooldowns(self) -> None:
        with self._lock:
            self._last_rule_ts.clear()
            self._last_rule_hit_ts.clear()
            self._last_voice_ts = 0.0

    def evaluate(
        self,
        event: Dict[str, Any],
        cfg: CompanionConfig,
        *,
        active_preset_override: Optional[Dict[str, Any]] = None,
        now_ts: Optional[float] = None,
        now_dt: Optional[datetime] = None,
        ignore_cooldowns: bool = False,
        ignore_rule_disabled: bool = False,
        ignore_quiet_hours: bool = False,
    ) -> PolicyDecision:
        event_type = str(event.get("type") or "").strip()
        event_sev = str(event.get("severity") or "info").strip().lower()
        ts = now_ts if now_ts is not None else time.monotonic()

        if not cfg.enabled:
            return PolicyDecision(False, "master_switch_off", event_type, event_sev, cfg.autonomy_profile)
        if cfg.session_paused:
            return PolicyDecision(False, "session_dnd_paused", event_type, event_sev, cfg.autonomy_profile)

        if active_preset_override is None:
            active_preset_id, preset_comp = get_active_global_preset_companion()
        else:
            active_preset_id = str(active_preset_override.get("_preset_id") or "")
            preset_comp = dict(active_preset_override)

        eff_cfg, resolved_pack_id = resolve_effective_companion_config(cfg, active_preset_override=preset_comp)
        if preset_comp.get("proactive_enabled") is False:
            return PolicyDecision(
                False,
                f"disabled_by_preset:{active_preset_id or 'active'}",
                event_type,
                event_sev,
                eff_cfg.autonomy_profile,
                active_companion_preset=resolved_pack_id,
            )

        eff_profile = str(preset_comp.get("autonomy_profile") or eff_cfg.autonomy_profile or "hecos").strip().lower()
        if eff_profile not in PROFILE_ALLOWED_SEVERITIES:
            eff_profile = "hecos"

        eff_min_sev = str(preset_comp.get("min_severity") or getattr(eff_cfg, "min_severity", "info") or "info").strip().lower()
        if eff_min_sev not in SEVERITY_RANK:
            eff_min_sev = "info"

        preset_dedicated = preset_comp.get("dedicated_preset_id")
        eff_preset_id = str(preset_dedicated).strip() if (preset_dedicated is not None and str(preset_dedicated).strip() != "") else str(eff_cfg.dedicated_preset_id or "").strip()
        eff_address = str(preset_comp.get("address_user_as") or eff_cfg.address_user_as or "Admin").strip()
        eff_instructions = str(preset_comp.get("proactive_instructions") or eff_cfg.custom_instructions or "").strip()

        rule = eff_cfg.rules.get(event_type)
        if rule is None:
            builtin_rule = build_default_rules().get(event_type)
            rule = builtin_rule.model_copy(deep=True) if builtin_rule is not None else RuleConfig(
                enabled=True,
                severity=event_sev if event_sev in ("info", "important", "critical") else "info",
                cooldown_sec=60,
                channels=["webui_toast"],
            )

        rule_enabled = rule.enabled
        rule_channels = list(rule.channels)
        cat_id = get_topic_category(event_type, custom_events=getattr(eff_cfg, "custom_events", None))
        cat_style = str((getattr(eff_cfg, "category_styles", None) or {}).get(cat_id) or "").strip()
        rule_style = rule.style_mode or cat_style or eff_cfg.default_style_mode
        rule_sev = rule.severity or event_sev
        eff_precision = resolve_precision_mode(rule, eff_cfg, cat_id, rule_sev)

        ov = (preset_comp.get("rule_overrides") or {}).get(event_type)
        if isinstance(ov, dict):
            if ov.get("enabled") is not None:
                rule_enabled = bool(ov["enabled"])
            if ov.get("channels") is not None:
                rule_channels = list(ov["channels"])
            if ov.get("style_mode"):
                rule_style = str(ov["style_mode"])

        if not rule_enabled and not ignore_rule_disabled:
            return PolicyDecision(False, f"rule_disabled:{event_type}", event_type, rule_sev, eff_profile, rule=rule)

        if not ignore_rule_disabled and rule_sev not in PROFILE_ALLOWED_SEVERITIES.get(eff_profile, {"critical", "important", "info"}):
            return PolicyDecision(False, f"blocked_by_profile:{eff_profile}", event_type, rule_sev, eff_profile, rule=rule)

        if not ignore_rule_disabled and SEVERITY_RANK.get(rule_sev, 0) < SEVERITY_RANK.get(eff_min_sev, 0):
            return PolicyDecision(False, f"below_min_severity:{eff_min_sev}", event_type, rule_sev, eff_profile, rule=rule)

        # Per-rule active time window & weekday gate (reuses Flows temporal_handlers helper)
        tw_start = str(getattr(rule, "time_window_start", "") or "").strip()
        tw_end = str(getattr(rule, "time_window_end", "") or "").strip()
        tw_days = list(getattr(rule, "time_window_days", None) or [])
        if not ignore_rule_disabled and ((tw_start and tw_end) or tw_days):
            try:
                from hecos.modules.flows.core_logic.engine.temporal_handlers import is_now_in_time_window
                if not is_now_in_time_window(tw_start, tw_end, tw_days, now=now_dt):
                    return PolicyDecision(False, "outside_time_window", event_type, rule_sev, eff_profile, rule=rule)
            except Exception:
                pass

        if eff_profile == "teletraan" and not (isinstance(ov, dict) and ov.get("style_mode")):
            rule_style = "template_fast"

        # Payload condition filter runs BEFORE cooldown commit
        ev_def = (getattr(eff_cfg, "custom_events", None) or {}).get(event_type)
        if ev_def is None:
            try:
                from hecos.core.proactive.events.builtin_catalog import BUILTIN_EVENT_CATALOG
                ev_def = BUILTIN_EVENT_CATALOG.get(event_type)
            except Exception:
                ev_def = None
        eff_filter = dict(getattr(rule, "match_filter", None) or {})
        if not eff_filter and ev_def is not None:
            raw_mf = ev_def.get("match_filter") if isinstance(ev_def, dict) else getattr(ev_def, "match_filter", None)
            eff_filter = dict(raw_mf or {})
        if eff_filter and not ignore_rule_disabled and not evaluate_match_filter(eff_filter, event.get("payload") or {}):
            return PolicyDecision(False, "condition_not_matched", event_type, rule_sev, eff_profile, rule=rule)

        eff_exec_action, eff_exec_params, eff_exec_mode, eff_suppress_empty = resolve_execution_spec(rule, ev_def)

        with self._lock:
            debounce_sec = float(getattr(rule, "debounce_sec", 0) or 0)
            if not ignore_cooldowns and debounce_sec > 0:
                last_hit = self._last_rule_hit_ts.get(event_type)
                if last_hit is not None and (ts - last_hit) < debounce_sec:
                    remaining_db = max(1, int(debounce_sec - (ts - last_hit)))
                    return PolicyDecision(False, f"rule_debounced:{remaining_db}s", event_type, rule_sev, eff_profile, rule=rule)

            if not ignore_cooldowns and rule.cooldown_sec > 0:
                last_ts = self._last_rule_ts.get(event_type)
                if last_ts is not None and (ts - last_ts) < rule.cooldown_sec:
                    remaining = int(rule.cooldown_sec - (ts - last_ts))
                    return PolicyDecision(False, f"rule_cooldown:{remaining}s", event_type, rule_sev, eff_profile, rule=rule)

            eff_channels = list(rule_channels)
            guards = eff_cfg.context_guards
            q_state = resolve_quiet_hours_state(guards, now_dt=now_dt)
            in_quiet = q_state["active"]
            voice_muted_by_quiet = False
            if in_quiet and not ignore_quiet_hours and (rule_sev != "critical" or not guards.allow_critical_during_quiet_hours):
                if "voice_tts" in eff_channels:
                    voice_muted_by_quiet = True
                eff_channels = [ch for ch in eff_channels if ch != "voice_tts"]

            rapid_voice = bool((event.get("payload") or {}).get("rapid_voice"))
            if (
                not ignore_cooldowns
                and "voice_tts" in eff_channels
                and guards.global_voice_cooldown_sec > 0
                and self._last_voice_ts > 0
                and (ts - self._last_voice_ts) < guards.global_voice_cooldown_sec
                and rule_sev != "critical"
                and not rapid_voice
            ):
                eff_channels = [ch for ch in eff_channels if ch != "voice_tts"]

            if not eff_channels:
                return PolicyDecision(False, "no_active_channels_after_guards", event_type, rule_sev, eff_profile, rule=rule)

            if not ignore_cooldowns:
                self._last_rule_hit_ts[event_type] = ts
                self._last_rule_ts[event_type] = ts
                if "voice_tts" in eff_channels:
                    self._last_voice_ts = ts

        return PolicyDecision(
            allowed=True,
            reason="allowed",
            event_type=event_type,
            severity=rule_sev,
            autonomy_profile=eff_profile,
            effective_channels=eff_channels,
            effective_style_mode=rule_style,
            effective_precision_mode=eff_precision,
            effective_preset_id=eff_preset_id,
            effective_address_user_as=eff_address,
            effective_instructions=eff_instructions,
            fallback_template=rule.fallback_template,
            auto_action=rule.auto_action,
            execution_action=eff_exec_action,
            execution_mode=eff_exec_mode,
            suppress_if_empty=eff_suppress_empty,
            execution_params=eff_exec_params,
            active_companion_preset=resolved_pack_id,
            quiet_hours_active=bool(in_quiet),
            voice_muted_by_quiet_hours=bool(voice_muted_by_quiet),
            quiet_hours_window=q_state["window"],
            rule=rule,
        )


__all__ = [
    "PROFILE_ALLOWED_SEVERITIES",
    "SEVERITY_RANK",
    "PolicyDecision",
    "PolicyEvaluator",
    "evaluate_match_filter",
    "get_active_global_preset_companion",
    "get_night_mode_override",
    "is_within_quiet_hours",
    "parse_hhmm",
    "resolve_effective_companion_config",
    "resolve_execution_action",
    "resolve_execution_spec",
    "resolve_precision_mode",
    "resolve_quiet_hours_state",
    "set_night_mode_override",
]

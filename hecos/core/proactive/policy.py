"""
hecos/core/proactive/policy.py
Granular policy evaluator for Hecos Proactive Companion.

Priority Cascade:
  1. Immediate Kill-Switch (Master Switch `enabled == False` or `session_paused == True`)
  2. Central Hub Base Config (`hecos/config/data/companion.yaml`)
  3. Active Global Preset Override (`soul.companion` from active SoulProfile)
  4. Autonomy Profile Gate (`silent` | `teletraan` | `jarvis` | `kitt` | `synergy`)
  5. Per-Rule Enabled Flag, Quiet Hours, Per-Rule Cooldown & Global Voice Cooldown
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from hecos.core.proactive.config.schema import CompanionConfig, RuleConfig, build_default_rules
from hecos.core.proactive.events import get_topic_category

# Allowed severities per autonomy profile
PROFILE_ALLOWED_SEVERITIES = {
    "hecos": {"critical", "important", "info"},
    "silent": set(),
    "teletraan": {"critical", "important"},
    "jarvis": {"critical", "important", "info"},
    "kitt": {"critical", "important", "info"},
    "synergy": {"critical", "important", "info"},
}

SEVERITY_RANK = {
    "info": 0,
    "important": 1,
    "critical": 2,
}

_NIGHT_OVERRIDE_LOCK = threading.RLock()
_NIGHT_OVERRIDE_MODE: Optional[bool] = None       # None=follow config, False=temp OFF, True=temp ON
_NIGHT_OVERRIDE_EXPIRES_TS: Optional[float] = None


def set_night_mode_override(
    enabled: Optional[bool],
    duration_minutes: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Temporarily override Night Mode (Quiet Hours) in RAM without altering companion.yaml.
      - enabled=False: force Night Mode OFF temporarily (voice allowed 24h)
      - enabled=True:  force Night Mode ON temporarily (quiet mode active immediately)
      - enabled=None:  clear override and follow permanent companion.yaml schedule
    """
    global _NIGHT_OVERRIDE_MODE, _NIGHT_OVERRIDE_EXPIRES_TS
    with _NIGHT_OVERRIDE_LOCK:
        _NIGHT_OVERRIDE_MODE = None if enabled is None else bool(enabled)
        if _NIGHT_OVERRIDE_MODE is not None and duration_minutes is not None:
            mins = max(1.0, float(duration_minutes))
            _NIGHT_OVERRIDE_EXPIRES_TS = time.time() + (mins * 60.0)
        else:
            _NIGHT_OVERRIDE_EXPIRES_TS = None
    return get_night_mode_override()


def get_night_mode_override() -> Dict[str, Any]:
    """Return active temporary Night Mode override state, clearing if expired."""
    global _NIGHT_OVERRIDE_MODE, _NIGHT_OVERRIDE_EXPIRES_TS
    with _NIGHT_OVERRIDE_LOCK:
        if _NIGHT_OVERRIDE_MODE is not None and _NIGHT_OVERRIDE_EXPIRES_TS is not None:
            if time.time() >= _NIGHT_OVERRIDE_EXPIRES_TS:
                _NIGHT_OVERRIDE_MODE = None
                _NIGHT_OVERRIDE_EXPIRES_TS = None
        mode_str: Optional[str] = None
        if _NIGHT_OVERRIDE_MODE is False:
            mode_str = "off"
        elif _NIGHT_OVERRIDE_MODE is True:
            mode_str = "on"
        return {
            "mode": mode_str,
            "enabled": _NIGHT_OVERRIDE_MODE,
            "expires_at": int(_NIGHT_OVERRIDE_EXPIRES_TS) if _NIGHT_OVERRIDE_EXPIRES_TS else None,
        }


def resolve_quiet_hours_state(guards: Any, now_dt: Optional[datetime] = None) -> Dict[str, Any]:
    """Combine permanent companion.yaml quiet_hours config with any temporary RAM override."""
    cfg_enabled = bool(getattr(guards, "quiet_hours_enabled", False))
    start_str = str(getattr(guards, "quiet_hours_start", "23:30") or "23:30")
    end_str = str(getattr(guards, "quiet_hours_end", "08:00") or "08:00")
    ov = get_night_mode_override()
    ov_val = ov["enabled"]

    if ov_val is False:
        eff_enabled = False
        in_quiet = False
        quiet_window = f"{start_str}–{end_str}" if cfg_enabled else ""
    elif ov_val is True:
        eff_enabled = True
        in_quiet = True
        quiet_window = f"{start_str}–{end_str}" if cfg_enabled else "Manual"
    else:
        eff_enabled = cfg_enabled
        quiet_window = f"{start_str}–{end_str}" if cfg_enabled else ""
        in_quiet = bool(cfg_enabled and is_within_quiet_hours(start_str, end_str, now_dt=now_dt))

    return {
        "configured_enabled": cfg_enabled,
        "enabled": eff_enabled,
        "active": in_quiet,
        "window": quiet_window,
        "override": ov["mode"],
        "expires_at": ov["expires_at"],
    }


@dataclass
class PolicyDecision:
    allowed: bool
    reason: str
    event_type: str
    severity: str
    autonomy_profile: str
    effective_channels: List[str] = field(default_factory=list)
    effective_style_mode: str = "template_fast"
    effective_preset_id: str = ""
    effective_address_user_as: str = "Admin"
    effective_instructions: str = ""
    fallback_template: str = ""
    auto_action: str = ""
    active_companion_preset: str = ""
    quiet_hours_active: bool = False
    voice_muted_by_quiet_hours: bool = False
    quiet_hours_window: str = ""
    rule: Optional[RuleConfig] = None


def _parse_hhmm(value: str) -> Optional[int]:
    try:
        parts = str(value or "").strip().split(":")
        if len(parts) != 2:
            return None
        hh, mm = int(parts[0]), int(parts[1])
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return hh * 60 + mm
    except Exception:
        pass
    return None


def is_within_quiet_hours(start_str: str, end_str: str, now_dt: Optional[datetime] = None) -> bool:
    """Return True if `now_dt` falls inside the configured [start, end) quiet window."""
    s_min = _parse_hhmm(start_str)
    e_min = _parse_hhmm(end_str)
    if s_min is None or e_min is None or s_min == e_min:
        return False
    dt = now_dt or datetime.now()
    cur = dt.hour * 60 + dt.minute
    if s_min < e_min:
        return s_min <= cur < e_min
    # Overnight span (e.g. 23:30 -> 08:00)
    return cur >= s_min or cur < e_min


def get_active_global_preset_companion() -> Tuple_SoulCompanion:
    """
    Read the active system Global Preset and return (preset_id, soul_companion_dict).
    Never raises if Global Presets are unset or unavailable.
    """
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


# Type alias helper for readability
Tuple_SoulCompanion = tuple


def resolve_effective_companion_config(
    base_cfg: CompanionConfig,
    active_preset_override: Optional[Dict[str, Any]] = None,
) -> tuple[CompanionConfig, str]:
    """
    Resolve the effective CompanionConfig applying the cascade:
      Global Preset `soul.companion.companion_preset_id` (if set) -> Central Hub `base_cfg`.
    Returns (effective_companion_config, resolved_companion_preset_id).
    """
    if active_preset_override is None:
        _, preset_comp = get_active_global_preset_companion()
    else:
        preset_comp = dict(active_preset_override)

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
        self._last_voice_ts: float = 0.0

    def reset_cooldowns(self) -> None:
        with self._lock:
            self._last_rule_ts.clear()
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
        """Evaluate an event envelope against the full configuration cascade."""
        event_type = str(event.get("type") or "").strip()
        event_sev = str(event.get("severity") or "info").strip().lower()
        ts = now_ts if now_ts is not None else time.monotonic()

        # ── Step 1: Kill-Switch / Master Switch ──────────────────────────────
        if not cfg.enabled:
            return PolicyDecision(
                allowed=False,
                reason="master_switch_off",
                event_type=event_type,
                severity=event_sev,
                autonomy_profile=cfg.autonomy_profile,
            )
        if cfg.session_paused:
            return PolicyDecision(
                allowed=False,
                reason="session_dnd_paused",
                event_type=event_type,
                severity=event_sev,
                autonomy_profile=cfg.autonomy_profile,
            )

        # ── Step 2 & 3: Resolve Central Hub + Active Global Preset Override ──
        if active_preset_override is None:
            active_preset_id, preset_comp = get_active_global_preset_companion()
        else:
            active_preset_id = str(active_preset_override.get("_preset_id") or "")
            preset_comp = dict(active_preset_override)

        # Apply Global Preset's selected Companion Rules Preset Pack if configured
        eff_cfg, resolved_pack_id = resolve_effective_companion_config(cfg, active_preset_override=preset_comp)

        # Preset-level proactive_enabled override
        if preset_comp.get("proactive_enabled") is False:
            return PolicyDecision(
                allowed=False,
                reason=f"disabled_by_preset:{active_preset_id or 'active'}",
                event_type=event_type,
                severity=event_sev,
                autonomy_profile=eff_cfg.autonomy_profile,
                active_companion_preset=resolved_pack_id,
            )

        eff_profile = str(preset_comp.get("autonomy_profile") or eff_cfg.autonomy_profile or "hecos").strip().lower()
        if eff_profile not in PROFILE_ALLOWED_SEVERITIES:
            eff_profile = "hecos"

        eff_min_sev = str(preset_comp.get("min_severity") or getattr(eff_cfg, "min_severity", "info") or "info").strip().lower()
        if eff_min_sev not in SEVERITY_RANK:
            eff_min_sev = "info"

        # Dedicated Global Preset dropdown cascade:
        # Preset override (if non-empty) > Central Hub dedicated_preset_id > "" (Follow Active System Preset)
        preset_dedicated = preset_comp.get("dedicated_preset_id")
        if preset_dedicated is not None and str(preset_dedicated).strip() != "":
            eff_preset_id = str(preset_dedicated).strip()
        else:
            eff_preset_id = str(eff_cfg.dedicated_preset_id or "").strip()

        eff_address = str(preset_comp.get("address_user_as") or eff_cfg.address_user_as or "Admin").strip()
        eff_instructions = str(preset_comp.get("proactive_instructions") or eff_cfg.custom_instructions or "").strip()

        # ── Step 4: Rule Lookup & Per-Rule Preset Overrides ──────────────────
        rule = eff_cfg.rules.get(event_type)
        if rule is None:
            builtin_rule = build_default_rules().get(event_type)
            if builtin_rule is not None:
                rule = builtin_rule.model_copy(deep=True)
            else:
                # Generic fallback rule for custom events on known namespaces
                rule = RuleConfig(
                    enabled=True,
                    severity=event_sev if event_sev in ("info", "important", "critical") else "info",
                    cooldown_sec=60,
                    channels=["webui_toast"],
                )

        rule_enabled = rule.enabled
        rule_channels = list(rule.channels)
        cat_id = get_topic_category(event_type, custom_events=getattr(eff_cfg, "custom_events", None))
        cat_styles = getattr(eff_cfg, "category_styles", None) or {}
        cat_style = str(cat_styles.get(cat_id) or "").strip()
        rule_style = rule.style_mode or cat_style or eff_cfg.default_style_mode
        rule_sev = rule.severity or event_sev

        # Apply Global Preset per-rule overrides if configured
        rule_overrides = preset_comp.get("rule_overrides") or {}
        ov = rule_overrides.get(event_type)
        if isinstance(ov, dict):
            if ov.get("enabled") is not None:
                rule_enabled = bool(ov["enabled"])
            if ov.get("channels") is not None:
                rule_channels = list(ov["channels"])
            if ov.get("style_mode"):
                rule_style = str(ov["style_mode"])

        if not rule_enabled and not ignore_rule_disabled:
            return PolicyDecision(
                allowed=False,
                reason=f"rule_disabled:{event_type}",
                event_type=event_type,
                severity=rule_sev,
                autonomy_profile=eff_profile,
                rule=rule,
            )

        # ── Step 5: Minimum Severity & Legacy Profile Gate ───────────────────
        allowed_sevs = PROFILE_ALLOWED_SEVERITIES.get(eff_profile, {"critical", "important", "info"})
        if not ignore_rule_disabled and rule_sev not in allowed_sevs:
            return PolicyDecision(
                allowed=False,
                reason=f"blocked_by_profile:{eff_profile}",
                event_type=event_type,
                severity=rule_sev,
                autonomy_profile=eff_profile,
                rule=rule,
            )

        min_rank = SEVERITY_RANK.get(eff_min_sev, 0)
        rule_rank = SEVERITY_RANK.get(rule_sev, 0)
        if not ignore_rule_disabled and rule_rank < min_rank:
            return PolicyDecision(
                allowed=False,
                reason=f"below_min_severity:{eff_min_sev}",
                event_type=event_type,
                severity=rule_sev,
                autonomy_profile=eff_profile,
                rule=rule,
            )

        # Teletraan profile prefers concise fast templates unless explicitly overridden
        if eff_profile == "teletraan" and not (isinstance(ov, dict) and ov.get("style_mode")):
            rule_style = "template_fast"

        # ── Step 6: Per-Rule Cooldown ────────────────────────────────────────
        with self._lock:
            if not ignore_cooldowns and rule.cooldown_sec > 0:
                last_ts = self._last_rule_ts.get(event_type)
                if last_ts is not None and (ts - last_ts) < rule.cooldown_sec:
                    remaining = int(rule.cooldown_sec - (ts - last_ts))
                    return PolicyDecision(
                        allowed=False,
                        reason=f"rule_cooldown:{remaining}s",
                        event_type=event_type,
                        severity=rule_sev,
                        autonomy_profile=eff_profile,
                        rule=rule,
                    )

            # ── Step 7: Quiet Hours & Voice Cooldown Channel Filtering ───────
            eff_channels = list(rule_channels)
            guards = eff_cfg.context_guards
            q_state = resolve_quiet_hours_state(guards, now_dt=now_dt)
            quiet_window = q_state["window"]
            in_quiet = q_state["active"]
            voice_muted_by_quiet = False
            if in_quiet and not ignore_quiet_hours:
                if rule_sev != "critical" or not guards.allow_critical_during_quiet_hours:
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
                return PolicyDecision(
                    allowed=False,
                    reason="no_active_channels_after_guards",
                    event_type=event_type,
                    severity=rule_sev,
                    autonomy_profile=eff_profile,
                    rule=rule,
                )

            # Commit cooldown timestamps
            if not ignore_cooldowns:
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
            effective_preset_id=eff_preset_id,
            effective_address_user_as=eff_address,
            effective_instructions=eff_instructions,
            fallback_template=rule.fallback_template,
            auto_action=rule.auto_action,
            active_companion_preset=resolved_pack_id,
            quiet_hours_active=bool(in_quiet),
            voice_muted_by_quiet_hours=bool(voice_muted_by_quiet),
            quiet_hours_window=quiet_window,
            rule=rule,
        )

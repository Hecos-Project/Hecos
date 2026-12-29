"""
hecos/core/proactive/control.py
Reusable, side-effect-clear control facade for managing Proactive Companion
channels, rules, and pause state from Direct Commands (HDCS) and LLM tools.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from hecos.core.logging import logger
from hecos.core.proactive.config.store import load_companion_config, save_companion_config
from hecos.core.proactive.events_catalog import get_merged_event_catalog

def _ev_field(ev: Any, key: str, default: Any = None) -> Any:
    if ev is None:
        return default
    if isinstance(ev, dict):
        return ev.get(key, default)
    return getattr(ev, key, default)

VALID_CHANNELS = (
    "voice_tts",
    "webui_toast",
    "webui_chat",
    "os_tray",
    "presenter_feed",
    "notifications_ext",
)

_CHANNEL_ALIASES = {
    "voice": "voice_tts",
    "voce": "voice_tts",
    "tts": "voice_tts",
    "audio": "voice_tts",
    "voice_tts": "voice_tts",
    "toast": "webui_toast",
    "popup": "webui_toast",
    "banner": "webui_toast",
    "webui_toast": "webui_toast",
    "chat": "webui_chat",
    "webui_chat": "webui_chat",
    "tray": "os_tray",
    "icon_tray": "os_tray",
    "icontray": "os_tray",
    "os_tray": "os_tray",
    "windows": "os_tray",
    "desktop": "os_tray",
    "presenter": "presenter_feed",
    "presenter_feed": "presenter_feed",
    "ext": "notifications_ext",
    "external": "notifications_ext",
    "mail": "notifications_ext",
    "email": "notifications_ext",
    "notifications_ext": "notifications_ext",
}


def resolve_channel_name(raw: str) -> str:
    """Normalize user/LLM channel aliases to a canonical Proactive channel ID."""
    key = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    return _CHANNEL_ALIASES.get(key, "")


def _ensure_rule_entry(cfg, topic: str):
    """Ensure `cfg.rules[topic]` exists so edits persist cleanly."""
    if topic in cfg.rules:
        return cfg.rules[topic]
    from hecos.core.proactive.config.schema import RuleConfig
    ev = get_merged_event_catalog(cfg.custom_events).get(topic)
    if ev is not None:
        rule = RuleConfig(
            enabled=bool(_ev_field(ev, "default_enabled", False)),
            severity=str(_ev_field(ev, "severity", "info") or "info"),
            cooldown_sec=int(_ev_field(ev, "default_cooldown_sec", 0) or 0),
            channels=list(_ev_field(ev, "default_channels", []) or []),
        )
    else:
        rule = RuleConfig()
    cfg.rules[topic] = rule
    return rule


def _match_topics(cfg, topics_raw: str = "") -> Tuple[List[str], List[str]]:
    """Return `(matched_topics, unmatched_tokens)`. Empty `topics_raw` matches all known topics."""
    catalog = get_merged_event_catalog(cfg.custom_events)
    all_topics = sorted(set(catalog.keys()) | set(cfg.rules.keys()))
    cleaned = str(topics_raw or "").strip()
    if not cleaned or cleaned.lower() in ("all", "*", "tutti", "tutte"):
        return all_topics, []

    tokens = [t.strip() for t in cleaned.split(",") if t.strip()]
    matched: List[str] = []
    unmatched: List[str] = []
    seen = set()

    for tok in tokens:
        low = tok.lower()
        exact = [t for t in all_topics if t.lower() == low]
        hits = exact if exact else [t for t in all_topics if low in t.lower()]
        if not hits:
            unmatched.append(tok)
            continue
        for h in hits:
            if h not in seen:
                seen.add(h)
                matched.append(h)
    return matched, unmatched


def _sync_runtime_quiet() -> None:
    try:
        from hecos.core.proactive import get_proactive_engine
        get_proactive_engine().sync_sensors_with_config()
    except Exception:
        pass


def get_companion_status_summary() -> str:
    """Return a concise Markdown summary of Proactive Companion state and channel usage."""
    cfg = load_companion_config()
    catalog = get_merged_event_catalog(cfg.custom_events)
    all_topics = sorted(set(catalog.keys()) | set(cfg.rules.keys()))

    enabled_rules = 0
    per_channel = {ch: 0 for ch in VALID_CHANNELS}
    for topic in all_topics:
        rule = cfg.rules.get(topic)
        is_on = bool(rule.enabled) if rule is not None else bool(_ev_field(catalog.get(topic), "default_enabled", False))
        if not is_on:
            continue
        enabled_rules += 1
        ch_list = list(rule.channels) if rule is not None else list(_ev_field(catalog.get(topic), "default_channels", []) or [])
        for ch in ch_list:
            if ch in per_channel:
                per_channel[ch] += 1

    state_txt = "PAUSED" if cfg.session_paused else ("ENABLED" if cfg.enabled else "DISABLED")
    lines = [
        f"**Proactive Companion Status** — `{state_txt}`",
        f"- Active preset: `{cfg.active_companion_preset or 'custom'}`",
        f"- Active rules: **{enabled_rules} / {len(all_topics)}**",
        "- Active rules per channel:",
    ]
    for ch in VALID_CHANNELS:
        lines.append(f"  - `{ch}`: **{per_channel[ch]}** rules")
    lines.append("\nTip: `/companion channel off os_tray` or `/companion channel off os_tray audio.transcript.heard`")
    return "\n".join(lines)


def set_channel_enabled(channel: str, enabled: bool, topics: str = "") -> str:
    """Enable or disable a delivery channel across all rules or selected topics."""
    ch = resolve_channel_name(channel)
    if not ch:
        return (
            f"Unknown channel `{channel}`. Valid channels: "
            + ", ".join(f"`{c}`" for c in VALID_CHANNELS)
        )

    cfg = load_companion_config()
    target_topics, unmatched = _match_topics(cfg, topics)
    if not target_topics:
        return f"No matching event topics found for `{topics}`."

    changed: List[str] = []
    for topic in target_topics:
        rule = _ensure_rule_entry(cfg, topic)
        cur = list(rule.channels or [])
        if enabled:
            if ch not in cur:
                cur.append(ch)
                rule.channels = cur
                changed.append(topic)
        else:
            if ch in cur:
                rule.channels = [c for c in cur if c != ch]
                changed.append(topic)

    if changed:
        if not save_companion_config(cfg):
            return "Failed to save `companion.yaml`."
        _sync_runtime_quiet()
        logger.info(
            f"[PROACTIVE:CTRL] Channel '{ch}' set to {'ON' if enabled else 'OFF'} "
            f"on {len(changed)}/{len(target_topics)} rules."
        )

    scope = "all rules" if not str(topics or "").strip() or str(topics).strip().lower() in ("all", "*", "tutti", "tutte") else f"`{topics}`"
    verb = "enabled" if enabled else "disabled"
    preview = ", ".join(f"`{t}`" for t in changed[:6])
    more = f" (+{len(changed) - 6} more)" if len(changed) > 6 else ""
    msg = f"Channel **`{ch}`** {verb} on **{len(changed)}** rule(s) (scope: {scope})."
    if preview:
        msg += f"\nUpdated: {preview}{more}"
    if unmatched:
        msg += f"\nNot matched: {', '.join(f'`{u}`' for u in unmatched)}"
    return msg


def set_rule_enabled(topic: str, enabled: bool) -> str:
    """Enable or disable one or more proactive rules by exact or partial topic match."""
    raw = str(topic or "").strip()
    if not raw:
        return "Specify an event topic (e.g. `audio.transcript.heard`)."

    cfg = load_companion_config()
    target_topics, unmatched = _match_topics(cfg, raw)
    if not target_topics:
        return f"No proactive rule found matching `{raw}`."

    changed: List[str] = []
    for t in target_topics:
        rule = _ensure_rule_entry(cfg, t)
        if bool(rule.enabled) != bool(enabled):
            rule.enabled = bool(enabled)
            changed.append(t)

    if changed:
        if not save_companion_config(cfg):
            return "Failed to save `companion.yaml`."
        _sync_runtime_quiet()
        logger.info(
            f"[PROACTIVE:CTRL] Rule(s) set to {'ON' if enabled else 'OFF'}: {changed}"
        )

    verb = "enabled" if enabled else "disabled"
    preview = ", ".join(f"`{t}`" for t in target_topics[:8])
    msg = f"Rule(s) {verb} ({len(changed)} changed / {len(target_topics)} matched): {preview}"
    if unmatched:
        msg += f"\nNot matched: {', '.join(f'`{u}`' for u in unmatched)}"
    return msg


def set_companion_paused(paused: bool) -> str:
    """Pause or resume Proactive Companion announcements globally."""
    cfg = load_companion_config()
    cfg.session_paused = bool(paused)
    if not save_companion_config(cfg):
        return "Failed to save `companion.yaml`."
    _sync_runtime_quiet()
    logger.info(f"[PROACTIVE:CTRL] session_paused={cfg.session_paused}")
    return (
        "Proactive Companion **paused** (no proactive announcements will fire until resumed)."
        if paused
        else "Proactive Companion **resumed**."
    )

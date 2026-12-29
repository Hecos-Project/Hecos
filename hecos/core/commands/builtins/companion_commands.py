"""
hecos/core/commands/builtins/companion_commands.py
HDCS Direct Commands for controlling Proactive Companion channels, rules, and pause state.

Usage:
  /companion status
  /companion channel <on|off> <channel> [topic1,topic2|all]
  /companion rule <on|off> <topic1,topic2>
  /companion pause
  /companion resume
"""
from __future__ import annotations

from hecos.core.proactive.control import (
    VALID_CHANNELS,
    get_companion_status_summary,
    set_channel_enabled,
    set_companion_paused,
    set_rule_enabled,
)

_TRUE_WORDS = {"on", "enable", "enabled", "true", "1", "yes", "si", "attiva", "abilita"}
_FALSE_WORDS = {"off", "disable", "disabled", "false", "0", "no", "disattiva", "disabilita", "blocca", "mute"}


def _parse_bool(tok: str):
    low = str(tok or "").strip().lower()
    if low in _TRUE_WORDS:
        return True
    if low in _FALSE_WORDS:
        return False
    return None


def _help_text() -> str:
    chs = ", ".join(f"`{c}`" for c in VALID_CHANNELS)
    return (
        "**Proactive Companion Direct Commands**\n"
        "- `/companion status` — show active state & rule counts per channel\n"
        "- `/companion channel <on|off> <channel> [topics]` — toggle a channel on all or selected rules\n"
        "- `/companion rule <on|off> <topic>` — enable/disable specific rule(s)\n"
        "- `/companion pause` / `/companion resume` — pause or resume proactive announcements\n\n"
        f"Channels: {chs}\n"
        "Examples:\n"
        "- `/companion channel off os_tray`\n"
        "- `/companion channel off os_tray audio.transcript.heard`\n"
        "- `/companion rule off audio.transcript.heard`"
    )


def _cmd_companion(raw_args_str: str = "", **kwargs) -> str:
    args = (raw_args_str or "").strip()
    if not args:
        return get_companion_status_summary()

    parts = args.split()
    sub = parts[0].lower()

    if sub in ("status", "info", "list"):
        return get_companion_status_summary()
    if sub in ("help", "?"):
        return _help_text()
    if sub in ("pause", "stop", "pausa"):
        return set_companion_paused(True)
    if sub in ("resume", "start", "riprendi", "unpause"):
        return set_companion_paused(False)

    if sub in ("channel", "ch", "canale"):
        if len(parts) < 3:
            return "Usage: `/companion channel <on|off> <channel> [topic1,topic2]`"
        flag = _parse_bool(parts[1])
        if flag is None:
            return f"Expected `on` or `off`, got `{parts[1]}`."
        channel = parts[2]
        topics = " ".join(parts[3:]).strip()
        return set_channel_enabled(channel, flag, topics)

    if sub in ("rule", "event", "regola"):
        if len(parts) < 3:
            return "Usage: `/companion rule <on|off> <topic>`"
        flag = _parse_bool(parts[1])
        if flag is None:
            return f"Expected `on` or `off`, got `{parts[1]}`."
        topics = " ".join(parts[2:]).strip()
        return set_rule_enabled(topics, flag)

    return f"Unknown subcommand `{sub}`.\n\n{_help_text()}"


COMPANION_COMMANDS = [
    {
        "id": "companion",
        "aliases": ["/companion", "/cmp", "/proactive"],
        "description": "Manage Proactive Companion channels (e.g. os_tray, voice_tts), rules, and pause state",
        "usage": "/companion <status|channel|rule|pause|resume> [args]",
        "example": "/companion channel off os_tray",
        "icon": "fas fa-sliders",
        "category": "COMPANION",
        "requires_auth": "admin",
        "requires_args": False,
        "save_to_memory": False,
        "_handler": _cmd_companion,
    }
]

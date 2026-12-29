"""
hecos/core/proactive/events_catalog.py
Backward-compatible facade re-exporting all topic constants, dynamic catalog
helpers, and duration formatters from `hecos.core.proactive.events`.
"""
from __future__ import annotations

from hecos.core.proactive.events.builtin_catalog import (
    BUILTIN_EVENT_CATALOG as EVENT_CATALOG,
    CATEGORY_CATALOG,
    EVT_AUDIO_AMBIENT_ALERT,
    EVT_AUDIO_AMBIENT_REACTION,
    EVT_BACKUP_COMPLETED,
    EVT_BACKUP_FAILED,
    EVT_BACKUP_STARTED,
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
    EVT_FLOW_COMPLETED,
    EVT_FLOW_FAILED,
    EVT_FLOW_STARTED,
    EVT_HPM_PKG_INSTALLED,
    EVT_HPM_PKG_REMOVED,
    EVT_HPM_PKG_UPDATED,
    EVT_HPM_UPDATES,
    EVT_NET_IP_CHANGED,
    EVT_NET_LAN_UNKNOWN,
    EVT_NET_LAN_KNOWN_JOINED,
    EVT_NET_LOST,
    EVT_NET_PROXY_DROPPED,
    EVT_NET_RESTORED,
    EVT_ROUTINE_HEALTH_DIGEST,
    EVT_ROUTINE_WEATHER,
    EVT_SEC_LOGIN_FAILED,
    EVT_SYS_DISK_LOW,
    EVT_SYS_ERROR_CRITICAL,
    EVT_SYS_ON_BATTERY,
    EVT_SYS_SHUTDOWN,
    EVT_SYS_THERMAL_HIGH,
    EVT_SYS_USB_MOUNTED,
    EVT_SYS_VRAM_CRITICAL,
    EVT_VISION_CHANGED,
    EVT_VISION_LEFT,
    EVT_VISION_EPISODE_ENDED,
    EVT_VISION_EPISODE_STARTED,
    EVT_VISION_LIVE_ALERT,
    EVT_VISION_LIVE_COMMENTARY,
    EVT_VISION_LIVE_INTERACTION,
    EVT_VISION_RECOGNIZED,
    EVT_VISION_SCENE_CHECKIN,
    EVT_VISION_UNKNOWN,
    PROACTIVE_PREFIXES,
)
from hecos.core.proactive.events.registry import (
    get_default_template,
    get_event_metadata,
    get_merged_event_catalog,
    get_topic_category,
    is_proactive_topic,
)


def format_duration_human(seconds: float, lang: str = "it") -> str:
    """Format a duration in seconds into a concise localized human string."""
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    lang_code = str(lang or "en").lower()[:2]

    if lang_code == "it":
        parts = []
        if hours:
            parts.append(f"{hours} {'ora' if hours == 1 else 'ore'}")
        if minutes:
            parts.append(f"{minutes} {'minuto' if minutes == 1 else 'minuti'}")
        if secs or not parts:
            parts.append(f"{secs} {'secondo' if secs == 1 else 'secondi'}")
        return " e ".join(parts) if len(parts) <= 2 else ", ".join(parts[:-1]) + f" e {parts[-1]}"

    if lang_code == "es":
        parts = []
        if hours:
            parts.append(f"{hours} {'hora' if hours == 1 else 'horas'}")
        if minutes:
            parts.append(f"{minutes} {'minuto' if minutes == 1 else 'minutos'}")
        if secs or not parts:
            parts.append(f"{secs} {'segundo' if secs == 1 else 'segundos'}")
        return " y ".join(parts) if len(parts) <= 2 else ", ".join(parts[:-1]) + f" y {parts[-1]}"

    parts = []
    if hours:
        parts.append(f"{hours} {'hour' if hours == 1 else 'hours'}")
    if minutes:
        parts.append(f"{minutes} {'minute' if minutes == 1 else 'minutes'}")
    if secs or not parts:
        parts.append(f"{secs} {'second' if secs == 1 else 'seconds'}")
    return " and ".join(parts) if len(parts) <= 2 else ", ".join(parts[:-1]) + f" and {parts[-1]}"


__all__ = [
    "CATEGORY_CATALOG",
    "EVENT_CATALOG",
    "PROACTIVE_PREFIXES",
    "EVT_NET_LOST",
    "EVT_NET_RESTORED",
    "EVT_NET_IP_CHANGED",
    "EVT_NET_PROXY_DROPPED",
    "EVT_NET_LAN_UNKNOWN",
    "EVT_NET_LAN_KNOWN_JOINED",
    "EVT_SYS_DISK_LOW",
    "EVT_SYS_VRAM_CRITICAL",
    "EVT_SYS_ON_BATTERY",
    "EVT_SYS_USB_MOUNTED",
    "EVT_SYS_THERMAL_HIGH",
    "EVT_COMPANION_STARTUP",
    "EVT_COMPANION_WELCOME_BACK",
    "EVT_COMPANION_LATE_NIGHT",
    "EVT_COMPANION_LONG_SESSION",
    "EVT_COMPANION_FRIENDLY_CHECKIN",
    "EVT_COMPANION_BIRTHDAYS",
    "EVT_CARE_MORNING_BRIEFING",
    "EVT_CARE_MEDICATION",
    "EVT_CARE_HYDRATION",
    "EVT_CARE_USEFUL_NUMBERS",
    "EVT_AUDIO_AMBIENT_ALERT",
    "EVT_AUDIO_AMBIENT_REACTION",
    "EVT_CARE_ANTISCAM",
    "EVT_CARE_POSITIVE_NEWS",
    "EVT_CARE_INACTIVITY",
    "EVT_CARE_EVENING_CALM",
    "EVT_ROUTINE_WEATHER",
    "EVT_ROUTINE_HEALTH_DIGEST",
    "EVT_HPM_UPDATES",
    "EVT_HPM_PKG_INSTALLED",
    "EVT_HPM_PKG_UPDATED",
    "EVT_HPM_PKG_REMOVED",
    "EVT_SYS_SHUTDOWN",
    "EVT_SYS_ERROR_CRITICAL",
    "EVT_SEC_LOGIN_FAILED",
    "EVT_FLOW_STARTED",
    "EVT_FLOW_COMPLETED",
    "EVT_FLOW_FAILED",
    "EVT_BACKUP_STARTED",
    "EVT_BACKUP_COMPLETED",
    "EVT_BACKUP_FAILED",
    "EVT_VISION_RECOGNIZED",
    "EVT_VISION_CHANGED",
    "EVT_VISION_UNKNOWN",
    "EVT_VISION_LEFT",
    "EVT_VISION_SCENE_CHECKIN",
    "EVT_VISION_LIVE_COMMENTARY",
    "EVT_VISION_LIVE_INTERACTION",
    "EVT_VISION_EPISODE_STARTED",
    "EVT_VISION_EPISODE_ENDED",
    "EVT_VISION_LIVE_ALERT",
    "format_duration_human",
    "get_default_template",
    "get_event_metadata",
    "get_merged_event_catalog",
    "get_topic_category",
    "is_proactive_topic",
]

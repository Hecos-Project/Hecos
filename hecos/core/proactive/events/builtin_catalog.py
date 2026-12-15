"""
hecos/core/proactive/events/builtin_catalog.py
Facade aggregating built-in proactive event definitions across domain catalogs
(sentinel, care/routine, vision) plus UI categories and topic namespaces.
"""
from __future__ import annotations

from typing import Any, Dict, Tuple

from hecos.core.proactive.events.catalog_care import (
    CARE_EVENT_CATALOG,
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
    EVT_ROUTINE_HEALTH_DIGEST,
    EVT_ROUTINE_WEATHER,
)
from hecos.core.proactive.events.catalog_sentinel import (
    EVT_HPM_UPDATES,
    EVT_NET_IP_CHANGED,
    EVT_NET_LAN_UNKNOWN,
    EVT_NET_LOST,
    EVT_NET_PROXY_DROPPED,
    EVT_NET_RESTORED,
    EVT_SYS_DISK_LOW,
    EVT_SYS_ON_BATTERY,
    EVT_SYS_THERMAL_HIGH,
    EVT_SYS_USB_MOUNTED,
    EVT_SYS_VRAM_CRITICAL,
    SENTINEL_EVENT_CATALOG,
)
from hecos.core.proactive.events.catalog_vision import (
    EVT_VISION_CHANGED,
    EVT_VISION_LEFT,
    EVT_VISION_LIVE_ALERT,
    EVT_VISION_LIVE_COMMENTARY,
    EVT_VISION_LIVE_INTERACTION,
    EVT_VISION_RECOGNIZED,
    EVT_VISION_SCENE_CHECKIN,
    EVT_VISION_UNKNOWN,
    VISION_EVENT_CATALOG,
)

# Namespaces handled by the ProactiveEngine
PROACTIVE_PREFIXES: Tuple[str, ...] = (
    "net.",
    "sys.",
    "sec.",
    "companion.",
    "care.",
    "routine.",
    "custom.",
    "vision.",
    "hpm.",
)

# Category metadata catalog for scalable UI grouping & filtering
CATEGORY_CATALOG: Dict[str, Dict[str, Any]] = {
    "companion": {
        "order": 1,
        "icon": "fa-heart-pulse",
        "color": "#14b8a6",
        "label_en": "Companion & Wellbeing",
        "label_it": "Companion & Benessere",
        "label_es": "Compañero y Bienestar",
    },
    "care": {
        "order": 2,
        "icon": "fa-hand-holding-heart",
        "color": "#f472b6",
        "label_en": "Care & Senior Assistance",
        "label_it": "Assistenza & Terza Età",
        "label_es": "Cuidado y Asistencia Senior",
    },
    "routine": {
        "order": 3,
        "icon": "fa-calendar-check",
        "color": "#38bdf8",
        "label_en": "Daily Routine & Smart Lookup",
        "label_it": "Routine Quotidiana & Ricerche",
        "label_es": "Rutina Diaria y Búsquedas",
    },
    "network": {
        "order": 4,
        "icon": "fa-wifi",
        "color": "#60a5fa",
        "label_en": "Network & Connectivity",
        "label_it": "Rete & Connettività",
        "label_es": "Red y Conectividad",
    },
    "security": {
        "order": 5,
        "icon": "fa-shield-halved",
        "color": "#f87171",
        "label_en": "Security & Defense",
        "label_it": "Sicurezza & Difesa",
        "label_es": "Seguridad y Defensa",
    },
    "system": {
        "order": 6,
        "icon": "fa-microchip",
        "color": "#f59e0b",
        "label_en": "System & Hardware",
        "label_it": "Sistema & Hardware",
        "label_es": "Sistema y Hardware",
    },
    "ecosystem": {
        "order": 7,
        "icon": "fa-cubes",
        "color": "#a78bfa",
        "label_en": "HPM & Ecosystem",
        "label_it": "HPM & Ecosistema",
        "label_es": "HPM y Ecosistema",
    },
    "vision": {
        "order": 8,
        "icon": "fa-eye",
        "color": "#22d3ee",
        "label_en": "Vision & Identity",
        "label_it": "Visione & Identità",
        "label_es": "Visión e Identidad",
    },
    "other": {
        "order": 99,
        "icon": "fa-bolt",
        "color": "#94a3b8",
        "label_en": "Custom & Other Triggers",
        "label_it": "Trigger Personalizzati & Altro",
        "label_es": "Disparadores Personalizados",
    },
}

BUILTIN_EVENT_CATALOG: Dict[str, Dict[str, Any]] = {
    **SENTINEL_EVENT_CATALOG,
    **CARE_EVENT_CATALOG,
    **VISION_EVENT_CATALOG,
}

__all__ = [
    "BUILTIN_EVENT_CATALOG",
    "CATEGORY_CATALOG",
    "PROACTIVE_PREFIXES",
    "EVT_CARE_ANTISCAM",
    "EVT_CARE_EVENING_CALM",
    "EVT_CARE_HYDRATION",
    "EVT_CARE_INACTIVITY",
    "EVT_CARE_MEDICATION",
    "EVT_CARE_MORNING_BRIEFING",
    "EVT_CARE_POSITIVE_NEWS",
    "EVT_CARE_USEFUL_NUMBERS",
    "EVT_COMPANION_BIRTHDAYS",
    "EVT_COMPANION_FRIENDLY_CHECKIN",
    "EVT_COMPANION_LATE_NIGHT",
    "EVT_COMPANION_LONG_SESSION",
    "EVT_COMPANION_STARTUP",
    "EVT_COMPANION_WELCOME_BACK",
    "EVT_HPM_UPDATES",
    "EVT_NET_IP_CHANGED",
    "EVT_NET_LAN_UNKNOWN",
    "EVT_NET_LOST",
    "EVT_NET_PROXY_DROPPED",
    "EVT_NET_RESTORED",
    "EVT_ROUTINE_HEALTH_DIGEST",
    "EVT_ROUTINE_WEATHER",
    "EVT_SYS_DISK_LOW",
    "EVT_SYS_ON_BATTERY",
    "EVT_SYS_THERMAL_HIGH",
    "EVT_SYS_USB_MOUNTED",
    "EVT_SYS_VRAM_CRITICAL",
    "EVT_VISION_CHANGED",
    "EVT_VISION_LEFT",
    "EVT_VISION_LIVE_ALERT",
    "EVT_VISION_LIVE_COMMENTARY",
    "EVT_VISION_LIVE_INTERACTION",
    "EVT_VISION_RECOGNIZED",
    "EVT_VISION_SCENE_CHECKIN",
    "EVT_VISION_UNKNOWN",
]

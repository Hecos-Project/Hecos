"""
hecos/core/proactive/test_fixtures.py
Realistic synthetic event payloads for interactive testing of all built-in
and dynamic custom proactive rules.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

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
    EVT_VISION_LIVE_ALERT,
    EVT_VISION_LIVE_COMMENTARY,
    EVT_VISION_LIVE_INTERACTION,
    EVT_VISION_RECOGNIZED,
    EVT_VISION_SCENE_CHECKIN,
    EVT_VISION_UNKNOWN,
)


def build_test_payload(event_type: str, override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Return a realistic payload dict for testing any built-in or custom proactive rule."""
    now_hhmm = datetime.now().strftime("%H:%M")
    defaults: Dict[str, Dict[str, Any]] = {
        EVT_COMPANION_STARTUP: {"watchdog_active": True, "network_online": True},
        EVT_NET_LOST: {"interface": "Wi-Fi", "reason": "simulated_test"},
        EVT_NET_RESTORED: {
            "interface": "Wi-Fi",
            "downtime_sec": 125,
            "old_public_ip": "87.14.10.22",
            "new_public_ip": "87.18.44.91",
            "ip_changed": True,
        },
        EVT_NET_IP_CHANGED: {
            "old_public_ip": "87.14.10.22",
            "new_public_ip": "87.18.44.91",
        },
        EVT_NET_PROXY_DROPPED: {"proxy_url": "socks5://127.0.0.1:9150"},
        EVT_NET_LAN_UNKNOWN: {
            "ip": "192.168.1.147",
            "mac": "aa:bb:cc:11:22:33",
            "device_name": "TV Lab",
            "hostname": "TV Lab",
            "name_source": "ssdp",
            "is_random_mac": False,
        },
        EVT_SYS_DISK_LOW: {"drive": "C:", "free_gb": 6.4},
        EVT_SYS_VRAM_CRITICAL: {"vram_percent": 96},
        EVT_SYS_ON_BATTERY: {"battery_percent": 78},
        EVT_SYS_USB_MOUNTED: {"device_name": "HECOS_BACKUP_USB (E:)"},
        EVT_SYS_THERMAL_HIGH: {"temp_c": 88, "component": "GPU"},
        EVT_COMPANION_WELCOME_BACK: {"missed_count": 3, "away_minutes": 42},
        EVT_COMPANION_LATE_NIGHT: {"current_time": now_hhmm},
        EVT_COMPANION_LONG_SESSION: {"current_time": now_hhmm, "interval_minutes": 90},
        EVT_COMPANION_FRIENDLY_CHECKIN: {"current_time": now_hhmm},
        EVT_COMPANION_BIRTHDAYS: {"current_time": now_hhmm},
        EVT_CARE_MORNING_BRIEFING: {"current_time": now_hhmm},
        EVT_CARE_MEDICATION: {"current_time": now_hhmm},
        EVT_CARE_HYDRATION: {"current_time": now_hhmm},
        EVT_CARE_USEFUL_NUMBERS: {"current_time": now_hhmm},
        EVT_CARE_ANTISCAM: {"current_time": now_hhmm},
        EVT_CARE_POSITIVE_NEWS: {"current_time": now_hhmm},
        EVT_CARE_INACTIVITY: {"current_time": now_hhmm, "inactive_minutes": 180, "inactive_human": "3 hours"},
        EVT_CARE_EVENING_CALM: {"current_time": now_hhmm},
        EVT_ROUTINE_WEATHER: {"current_time": now_hhmm},
        EVT_ROUTINE_HEALTH_DIGEST: {"current_time": now_hhmm},
        EVT_VISION_RECOGNIZED: {"display_name": "Tony", "relation": "owner", "confidence": 0.94},
        EVT_VISION_CHANGED: {
            "previous_person_key": "tony",
            "current_person_key": "guest_marco",
            "primary_person": {"display_name": "Marco"},
            "face_count": 1,
        },
        EVT_VISION_UNKNOWN: {"face_count": 1, "source_id": "webcam_0"},
        EVT_VISION_LEFT: {"previous_person": {"display_name": "Tony"}, "absence_sec": 60.0},
        EVT_VISION_SCENE_CHECKIN: {
            "current_time": now_hhmm,
            "person_visible": True,
            "expression": "smiling and energetic",
            "attire": "smart casual shirt",
            "scene_observation": "User looks relaxed and well-dressed at the desk.",
        },
        EVT_VISION_LIVE_COMMENTARY: {
            "camera_id": "usb_0",
            "camera_name": "Local Camera #0",
            "category": "eating",
            "subject": "user with a plate of pasta",
            "action": "starting lunch at the desk",
            "scene_summary": "The user just sat down with a warm plate of pasta and a glass of water.",
            "notable_change": "meal appeared on desk",
            "suggested_reaction": "bon_appetit",
            "viewer_name": "Tony",
            "urgency": "info",
            "observed_at": now_hhmm,
        },
        EVT_VISION_LIVE_INTERACTION: {
            "camera_id": "usb_0",
            "camera_name": "Local Camera #0",
            "category": "object_shown",
            "subject": "orange tabby cat",
            "action": "holding a cat up near the webcam",
            "scene_summary": "The user is holding an orange cat up toward the camera while smiling.",
            "notable_change": "cat brought into frame toward camera",
            "suggested_reaction": "react_pet",
            "viewer_name": "Tony",
            "urgency": "important",
            "observed_at": now_hhmm,
        },
        EVT_VISION_LIVE_ALERT: {
            "camera_id": "rtsp_living",
            "camera_name": "Living Room IP Cam",
            "category": "alert",
            "subject": "unusual doorway motion",
            "action": "front door opened in the background",
            "scene_summary": "Living room doorway opened while lights flickered on.",
            "notable_change": "doorway opened",
            "suggested_reaction": "safety_alert",
            "viewer_name": "",
            "urgency": "critical",
            "observed_at": now_hhmm,
        },
        EVT_HPM_UPDATES: {"update_count": 2},
    }
    merged = dict(defaults.get(event_type, {"current_time": now_hhmm}))
    if isinstance(override, dict):
        merged.update(override)
    return merged

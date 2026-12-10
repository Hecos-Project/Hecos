"""
hecos/core/proactive/generation/template_renderer.py
Dynamic, localized static-template rendering for instant, offline-safe announcements.
Supports automatic user-language translation across built-in templates AND optional
user-defined custom template overrides.
"""
from __future__ import annotations

from typing import Any, Dict

from hecos.core.proactive.events_catalog import (
    format_duration_human,
    get_default_template,
)
from hecos.core.proactive.policy import PolicyDecision


class _SafeFormatDict(dict):
    """Avoids KeyError when formatting user-editable templates with missing placeholders."""

    def __missing__(self, key: str) -> str:
        return f"{{{key}}}"


# Extra localized templates for FR and DE (extending IT/EN/ES in events_catalog)
_EXTRA_TEMPLATES: Dict[str, Dict[str, str]] = {
    "fr": {
        "companion.system.startup": "Système en ligne, {user} ! Tout est opérationnel et la sentinelle réseau est active.",
        "net.connectivity.lost": "Attention {user}, la connexion réseau est coupée. Passage en mode autonome local.",
        "net.connectivity.restored": "Hey {user}, le réseau est de retour ! Nous étions hors ligne pendant {downtime_human}.",
        "net.ip.changed": "Avis réseau {user} : votre adresse IP publique est passée à {new_public_ip}.",
        "net.vpn_or_proxy.dropped": "Alerte réseau {user} : le proxy ou tunnel VPN ({proxy_url}) ne répond plus.",
        "net.lan.unknown_device": "Alerte sécurité {user} : nouvel appareil inconnu détecté sur le réseau local ({ip} - {mac}).",
        "sys.storage.disk_low": "Alerte système {user} : espace disque faible sur {drive} ({free_gb} Go restants).",
        "sys.gpu.vram_critical": "Attention {user} : la VRAM du GPU a atteint {vram_percent}%.",
        "sys.power.on_battery": "Avis d'alimentation {user} : passage sur batterie ({battery_percent}%).",
        "sys.usb.volume_mounted": "Nouveau périphérique USB connecté ({device_name}).",
        "companion.afk.welcome_back": "Bon retour {user} ! Pendant votre absence, j'ai enregistré {missed_count} événements système.",
        "companion.wellbeing.late_night": "Hey {user}, il se fait tard ({current_time}). Pensez à faire une pause !",
        "hpm.updates_available": "Hey {user}, {update_count} mises à jour HPM sont disponibles.",
    },
    "de": {
        "companion.system.startup": "System online, {user}! Alles betriebsbereit und der Netzwerkwächter ist aktiv.",
        "net.connectivity.lost": "Achtung {user}, die Netzwerkverbindung ist abgebrochen. Wechsel in den lokalen autonomen Modus.",
        "net.connectivity.restored": "Hey {user}, das Netzwerk ist wieder online! Wir waren {downtime_human} offline.",
        "net.ip.changed": "Netzwerkhinweis {user}: Deine öffentliche IP-Adresse hat sich auf {new_public_ip} geändert.",
        "net.vpn_or_proxy.dropped": "Netzwerkalarm {user}: Der konfigurierte Proxy oder VPN-Tunnel ({proxy_url}) antwortet nicht mehr.",
        "net.lan.unknown_device": "Sicherheitsalarm {user}: Unbekanntes Gerät im lokalen Netzwerk erkannt ({ip} - {mac}).",
        "sys.storage.disk_low": "Systemalarm {user}: Wenig Speicherplatz auf Laufwerk {drive} ({free_gb} GB frei).",
        "sys.gpu.vram_critical": "Achtung {user}: GPU-VRAM-Auslastung liegt bei {vram_percent}%.",
        "sys.power.on_battery": "Stromhinweis {user}: Wechsel auf Akkubetrieb ({battery_percent}%).",
        "sys.usb.volume_mounted": "Neues USB-Gerät verbunden ({device_name}).",
        "companion.afk.welcome_back": "Willkommen zurück, {user}! Während deiner Abwesenheit wurden {missed_count} Systemereignisse protokolliert.",
        "companion.wellbeing.late_night": "Hey {user}, es ist schon spät ({current_time}). Vergiss nicht, eine Pause zu machen!",
        "hpm.updates_available": "Hey {user}, es sind {update_count} HPM-Paketupdates verfügbar.",
    },
}


def resolve_localized_template(
    event_type: str,
    lang: str,
    custom_override: str = "",
    custom_events: Dict[str, Any] | None = None,
) -> str:
    """
    Pick custom user override if non-empty; otherwise return the localized template
    from dynamic custom events or built-in catalog matching `lang`.
    """
    override = str(custom_override or "").strip()
    if override:
        return override
    lang_code = str(lang or "en").lower()[:2]
    if custom_events and event_type in custom_events:
        return get_default_template(event_type, lang=lang_code, custom_events=custom_events)
    if lang_code in _EXTRA_TEMPLATES and event_type in _EXTRA_TEMPLATES[lang_code]:
        return _EXTRA_TEMPLATES[lang_code][event_type]
    return get_default_template(event_type, lang=lang_code, custom_events=custom_events)


def render_localized_template(
    event: Dict[str, Any],
    decision: PolicyDecision,
    lang: str = "en",
    custom_events: Dict[str, Any] | None = None,
) -> str:
    """Format a localized, zero-LLM announcement string safely."""
    event_type = str(event.get("type") or "")
    payload = dict(event.get("payload") or {})

    if "downtime_sec" in payload and not payload.get("downtime_human"):
        payload["downtime_human"] = format_duration_human(float(payload["downtime_sec"]), lang=lang)

    template = resolve_localized_template(
        event_type,
        lang=lang,
        custom_override=decision.fallback_template or "",
        custom_events=custom_events,
    )

    default_short = {
        "it": "alcuni secondi",
        "es": "unos segundos",
        "fr": "quelques secondes",
        "de": "einige Sekunden",
    }.get(lang[:2], "a few seconds")

    fmt_vars = _SafeFormatDict(
        {
            "user": decision.effective_address_user_as or "Admin",
            "event_type": event_type,
            "severity": decision.severity,
            "downtime_human": payload.get("downtime_human", default_short),
            "ip": payload.get("ip", "unknown"),
            "mac": payload.get("mac", "unknown"),
            "old_public_ip": payload.get("old_public_ip", "unknown"),
            "new_public_ip": payload.get("new_public_ip", "unknown"),
            "proxy_url": payload.get("proxy_url", "proxy"),
            "interface": payload.get("interface", "network"),
            "drive": payload.get("drive", "C:"),
            "free_gb": payload.get("free_gb", "?"),
            "vram_percent": payload.get("vram_percent", "?"),
            "battery_percent": payload.get("battery_percent", "?"),
            "device_name": payload.get("device_name", "USB"),
            "missed_count": payload.get("missed_count", 0),
            "current_time": payload.get("current_time", ""),
            "update_count": payload.get("update_count", 1),
            "action_summary": payload.get("action_summary", ""),
            "contacts_card": payload.get("contacts_card", ""),
            "inactive_human": payload.get("inactive_human", ""),
            "temp_c": payload.get("temp_c", "?"),
            "component": payload.get("component", "CPU/GPU"),
        }
    )
    fmt_vars.update({k: v for k, v in payload.items() if v is not None})

    try:
        return template.format_map(fmt_vars).strip()
    except Exception:
        return template

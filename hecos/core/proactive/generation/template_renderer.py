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
        "net.lan.unknown_device": "Alerte sécurité {user} : {device_name} a rejoint votre réseau local mais n'est pas encore autorisé (IP {ip}, MAC {mac}).",
        "net.lan.known_device_joined": "{user}, {device_name} est de retour sur votre réseau local (IP {ip}).",
        "sys.storage.disk_low": "Alerte système {user} : espace disque faible sur {drive} ({free_gb} Go restants).",
        "sys.gpu.vram_critical": "Attention {user} : la VRAM du GPU a atteint {vram_percent}%.",
        "sys.power.on_battery": "Avis d'alimentation {user} : passage sur batterie ({battery_percent}%).",
        "sys.usb.volume_mounted": "Nouveau périphérique USB connecté ({device_name}).",
        "sys.thermal.high": "Alerte thermique {user} : température élevée détectée ({temp_c}°C sur {component}).",
        "vision.identity.recognized": "Bonjour {viewer_name}, je vous ai reconnu devant l'écran.",
        "vision.identity.changed": "Attention {user} : la personne devant la caméra a changé ({viewer_name}).",
        "vision.identity.unknown_person": "Alerte sécurité {user} : une personne non reconnue est devant la caméra.",
        "vision.presence.left": "Il semble que {viewer_name} ait quitté le poste.",
        "vision.scene.user_checkin": "Coucou {viewer_name}, {action_summary}",
        "vision.live.commentary": "Hé {viewer_name}, je vois sur {camera_name} : {scene_summary}",
        "vision.live.interaction": "Hé {viewer_name}, je vois ce que tu montres ({scene_summary}).",
        "vision.live.alert": "Attention {user} : alerte visuelle sur {camera_name} — {scene_summary}",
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
        "net.lan.unknown_device": "Sicherheitsalarm {user}: {device_name} hat sich mit deinem lokalen Netzwerk verbunden und ist noch nicht autorisiert (IP {ip}, MAC {mac}).",
        "net.lan.known_device_joined": "{user}, {device_name} ist wieder in deinem lokalen Netzwerk (IP {ip}).",
        "sys.storage.disk_low": "Systemalarm {user}: Wenig Speicherplatz auf Laufwerk {drive} ({free_gb} GB frei).",
        "sys.gpu.vram_critical": "Achtung {user}: GPU-VRAM-Auslastung liegt bei {vram_percent}%.",
        "sys.power.on_battery": "Stromhinweis {user}: Wechsel auf Akkubetrieb ({battery_percent}%).",
        "sys.usb.volume_mounted": "Neues USB-Gerät verbunden ({device_name}).",
        "sys.thermal.high": "Temperaturwarnung {user}: Hohe Temperatur erkannt ({temp_c}°C auf {component}).",
        "vision.identity.recognized": "Hallo {viewer_name}, schön dich zu sehen! Ich habe dich erkannt.",
        "vision.identity.changed": "Hinweis {user}: Eine andere Person sitzt vor der Kamera ({viewer_name}).",
        "vision.identity.unknown_person": "Sicherheitshinweis {user}: Eine unbekannte Person wurde vor der Kamera erkannt.",
        "vision.presence.left": "Anscheinend hat {viewer_name} den Platz verlassen.",
        "vision.scene.user_checkin": "Hey {viewer_name}, {action_summary}",
        "vision.live.commentary": "Hey {viewer_name}, auf {camera_name} sehe ich: {scene_summary}",
        "vision.live.interaction": "Hey {viewer_name}, ich sehe, was du zeigst ({scene_summary}).",
        "vision.live.alert": "Achtung {user}: Visuelle Warnung auf {camera_name} — {scene_summary}",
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

    primary_person = payload.get("primary_person") if isinstance(payload.get("primary_person"), dict) else {}
    previous_person = payload.get("previous_person") if isinstance(payload.get("previous_person"), dict) else {}
    viewer_name = (
        payload.get("display_name")
        or primary_person.get("display_name")
        or previous_person.get("display_name")
        or payload.get("current_person_key")
        or (decision.effective_address_user_as or "Admin")
    )

    lang_code = str(lang or "en").lower()[:2]
    device_name = str(payload.get("device_name") or "").strip()
    if event_type in ("net.lan.unknown_device", "net.lan.known_device_joined") and not device_name:
        if payload.get("is_random_mac"):
            device_name = {
                "it": "un dispositivo con MAC privato/casuale",
                "es": "un dispositivo con MAC privada/aleatoria",
                "fr": "un appareil avec adresse MAC privée/aléatoire",
                "de": "ein Gerät mit privater/zufälliger MAC",
            }.get(lang_code, "a device with a private/random MAC")
        elif event_type == "net.lan.known_device_joined":
            device_name = {
                "it": "un dispositivo autorizzato",
                "es": "un dispositivo autorizado",
                "fr": "un appareil autorisé",
                "de": "ein autorisiertes Gerät",
            }.get(lang_code, "a trusted device")
        else:
            device_name = {
                "it": "un dispositivo non autorizzato",
                "es": "un dispositivo no autorizado",
                "fr": "un appareil non autorisé",
                "de": "ein nicht autorisiertes Gerät",
            }.get(lang_code, "an untrusted device")
    elif not device_name:
        device_name = "USB"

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
            "device_name": device_name,
            "missed_count": payload.get("missed_count", 0),
            "current_time": payload.get("current_time", ""),
            "update_count": payload.get("update_count", 1),
            "action_summary": payload.get("action_summary", ""),
            "action_output": payload.get("action_output", ""),
            "contacts_card": payload.get("contacts_card", ""),
            "inactive_human": payload.get("inactive_human", ""),
            "temp_c": payload.get("temp_c", "?"),
            "component": payload.get("component", "CPU/GPU"),
            "viewer_name": str(viewer_name),
            "face_count": payload.get("face_count", 1),
            "expression": payload.get("expression", ""),
            "attire": payload.get("attire", ""),
            "scene_observation": payload.get("scene_observation", ""),
            "camera_name": payload.get("camera_name", "camera"),
            "scene_summary": payload.get("scene_summary", ""),
        }
    )
    fmt_vars.update({k: v for k, v in payload.items() if v is not None})
    if event_type in ("net.lan.unknown_device", "net.lan.known_device_joined"):
        fmt_vars["device_name"] = device_name

    try:
        return template.format_map(fmt_vars).strip()
    except Exception:
        return template

"""
hecos/core/proactive/events/catalog_sentinel.py
Built-in proactive event definitions for Network, Security, System/Hardware,
and HPM Ecosystem domains.
"""
from __future__ import annotations

from typing import Any, Dict

EVT_NET_LOST = "net.connectivity.lost"
EVT_NET_RESTORED = "net.connectivity.restored"
EVT_NET_IP_CHANGED = "net.ip.changed"
EVT_NET_PROXY_DROPPED = "net.vpn_or_proxy.dropped"
EVT_NET_LAN_UNKNOWN = "net.lan.unknown_device"

EVT_SYS_DISK_LOW = "sys.storage.disk_low"
EVT_SYS_VRAM_CRITICAL = "sys.gpu.vram_critical"
EVT_SYS_ON_BATTERY = "sys.power.on_battery"
EVT_SYS_USB_MOUNTED = "sys.usb.volume_mounted"
EVT_SYS_THERMAL_HIGH = "sys.thermal.high"

EVT_HPM_UPDATES = "hpm.updates_available"

SENTINEL_EVENT_CATALOG: Dict[str, Dict[str, Any]] = {
    # ── Network & Security ────────────────────────────────────────────────────
    EVT_NET_LOST: {
        "id": EVT_NET_LOST,
        "category": "network",
        "severity": "important",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "Network Connection Lost",
        "label_it": "Connessione di Rete Persa",
        "label_es": "Conexión de Red Perdida",
        "description": "Triggers when internet connectivity drops and Hecos switches to local autonomous mode.",
        "templates": {
            "it": "Attenzione {user}, la connessione di rete è caduta. Passo in modalità autonoma locale.",
            "en": "Attention {user}, network connectivity has dropped. Switching to local autonomous mode.",
            "es": "Atención {user}, se perdió la conexión de red. Pasando a modo autónomo local.",
        },
    },
    EVT_NET_RESTORED: {
        "id": EVT_NET_RESTORED,
        "category": "network",
        "severity": "important",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "Network Connection Restored",
        "label_it": "Connessione di Rete Ripristinata",
        "label_es": "Conexión de Red Restablecida",
        "description": "Triggers when internet connectivity returns after an outage.",
        "templates": {
            "it": "Hey {user}, la rete è tornata! Siamo rimasti offline per {downtime_human}.",
            "en": "Hey {user}, the network is back online! We were offline for {downtime_human}.",
            "es": "Hey {user}, ¡la red ha vuelto! Estuvimos sin conexión durante {downtime_human}.",
        },
    },
    EVT_NET_IP_CHANGED: {
        "id": EVT_NET_IP_CHANGED,
        "category": "network",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "Public IP Address Changed",
        "label_it": "Indirizzo IP Pubblico Cambiato",
        "label_es": "Dirección IP Pública Cambiada",
        "description": "Alerts when your external WAN IP changes.",
        "templates": {
            "it": "Avviso rete {user}: il tuo indirizzo IP pubblico è cambiato da {old_public_ip} a {new_public_ip}.",
            "en": "Network notice {user}: your public IP address changed from {old_public_ip} to {new_public_ip}.",
            "es": "Aviso de red {user}: tu dirección IP pública cambió de {old_public_ip} a {new_public_ip}.",
        },
    },
    EVT_NET_PROXY_DROPPED: {
        "id": EVT_NET_PROXY_DROPPED,
        "category": "security",
        "severity": "critical",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "Configured Proxy / VPN Unreachable",
        "label_it": "Proxy o VPN Configurata Irraggiungibile",
        "label_es": "Proxy o VPN Configurada Inalcanzable",
        "description": "Critical security warning if a configured VPN or proxy tunnel stops responding.",
        "templates": {
            "it": "Allarme rete {user}: il proxy o tunnel VPN configurato ({proxy_url}) non risponde più.",
            "en": "Network alert {user}: the configured proxy or VPN tunnel ({proxy_url}) is no longer responding.",
            "es": "Alerta de red {user}: el proxy o túnel VPN configurado ({proxy_url}) ha dejado de responder.",
        },
    },
    EVT_NET_LAN_UNKNOWN: {
        "id": EVT_NET_LAN_UNKNOWN,
        "category": "security",
        "severity": "critical",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "Unknown LAN Device Detected (ARP)",
        "label_it": "Nuovo Dispositivo Sconosciuto sulla LAN (ARP)",
        "label_es": "Nuevo Dispositivo Desconocido en la LAN (ARP)",
        "description": "Alerts immediately when an untrusted MAC address appears on the local network.",
        "templates": {
            "it": "Avviso sicurezza {user}: nuovo dispositivo sconosciuto rilevato sulla rete locale ({ip} - {mac}).",
            "en": "Security alert {user}: an unknown device was detected on your local network ({ip} - {mac}).",
            "es": "Aviso de seguridad {user}: se detectó un dispositivo desconocido en la red local ({ip} - {mac}).",
        },
    },

    # ── System & Hardware ─────────────────────────────────────────────────────
    EVT_SYS_DISK_LOW: {
        "id": EVT_SYS_DISK_LOW,
        "category": "system",
        "severity": "important",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "Low Disk Space",
        "label_it": "Spazio su Disco in Esaurimento",
        "label_es": "Espacio en Disco Bajo",
        "description": "Warns when free storage on a system drive drops below threshold.",
        "templates": {
            "it": "Avviso sistema {user}: spazio libero basso sul disco {drive} ({free_gb} GB rimasti).",
            "en": "System alert {user}: low free disk space on drive {drive} ({free_gb} GB remaining).",
            "es": "Alerta del sistema {user}: poco espacio libre en el disco {drive} ({free_gb} GB restantes).",
        },
    },
    EVT_SYS_VRAM_CRITICAL: {
        "id": EVT_SYS_VRAM_CRITICAL,
        "category": "system",
        "severity": "important",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "GPU VRAM Pressure Critical",
        "label_it": "Saturazione VRAM GPU Critica",
        "label_es": "Saturación Crítica de VRAM GPU",
        "description": "Notifies when GPU VRAM usage approaches saturation.",
        "templates": {
            "it": "Attenzione {user}: la VRAM della GPU è al {vram_percent}%.",
            "en": "Heads up {user}: GPU VRAM utilization has reached {vram_percent}%.",
            "es": "Atención {user}: el uso de VRAM de la GPU ha alcanzado el {vram_percent}%.",
        },
    },
    EVT_SYS_ON_BATTERY: {
        "id": EVT_SYS_ON_BATTERY,
        "category": "system",
        "severity": "important",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "Switched to Battery Power",
        "label_it": "Passaggio ad Alimentazione a Batteria",
        "label_es": "Cambio a Alimentación por Batería",
        "description": "Alerts when AC power disconnects and the PC switches to battery.",
        "templates": {
            "it": "Avviso alimentazione {user}: il sistema è passato a batteria ({battery_percent}%).",
            "en": "Power notice {user}: system switched to battery power ({battery_percent}%).",
            "es": "Aviso de energía {user}: el sistema pasó a batería ({battery_percent}%).",
        },
    },
    EVT_SYS_USB_MOUNTED: {
        "id": EVT_SYS_USB_MOUNTED,
        "category": "system",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "USB Storage Volume Mounted",
        "label_it": "Nuova Unità USB Collegata",
        "label_es": "Unidad USB Conectada",
        "description": "Announces newly mounted USB drives.",
        "templates": {
            "it": "Nuovo dispositivo USB collegato ({device_name}).",
            "en": "New USB storage device connected ({device_name}).",
            "es": "Nuevo dispositivo USB conectado ({device_name}).",
        },
    },
    EVT_SYS_THERMAL_HIGH: {
        "id": EVT_SYS_THERMAL_HIGH,
        "category": "system",
        "severity": "important",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "High Hardware Temperature",
        "label_it": "Temperatura Hardware Elevata",
        "label_es": "Temperatura de Hardware Alta",
        "description": "Warns if CPU or GPU temperature exceeds safe operating margins.",
        "templates": {
            "it": "Avviso termico {user}: temperatura elevata rilevata ({temp_c}°C su {component}).",
            "en": "Thermal warning {user}: high temperature detected ({temp_c}°C on {component}).",
            "es": "Alerta térmica {user}: temperatura alta detectada ({temp_c}°C en {component}).",
        },
    },

    # ── HPM & Ecosystem ───────────────────────────────────────────────────────
    EVT_HPM_UPDATES: {
        "id": EVT_HPM_UPDATES,
        "category": "ecosystem",
        "severity": "info",
        "offline_safe": False,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "HPM Store Updates Available",
        "label_it": "Aggiornamenti Pacchetti HPM Disponibili",
        "label_es": "Actualizaciones de Paquetes HPM Disponibles",
        "description": "Notifies when installed HPM packages have updates ready.",
        "templates": {
            "it": "Hey {user}, ci sono {update_count} aggiornamenti disponibili nei tuoi repository HPM.",
            "en": "Hey {user}, there are {update_count} package updates available in your HPM repositories.",
            "es": "Hey {user}, hay {update_count} actualizaciones de paquetes disponibles en tus repositorios HPM.",
        },
    },
}

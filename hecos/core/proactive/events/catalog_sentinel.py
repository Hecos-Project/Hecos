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
EVT_NET_LAN_KNOWN_JOINED = "net.lan.known_device_joined"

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
        "label_en": "Untrusted LAN Device Detected (ARP)",
        "label_it": "Dispositivo LAN Non Autorizzato (ARP)",
        "label_es": "Dispositivo LAN No Autorizado (ARP)",
        "description": "Alerts immediately when an untrusted MAC address appears on the local network, leading with the device name when known (alias, UPnP/SSDP, DNS, or NetBIOS). Click Trust or use /lan_trust to allowlist it.",
        "payload_fields": ["device_name", "ip", "mac", "hostname", "alias", "manufacturer", "name_source", "is_random_mac"],
        "templates": {
            "it": "Avviso sicurezza {user}: {device_name} si è collegato alla rete locale ma non è ancora autorizzato (IP {ip}, MAC {mac}).",
            "en": "Security alert {user}: {device_name} joined your local network and is not trusted yet (IP {ip}, MAC {mac}).",
            "es": "Aviso de seguridad {user}: {device_name} se unió a tu red local y aún no está autorizado (IP {ip}, MAC {mac}).",
        },
    },
    EVT_NET_LAN_KNOWN_JOINED: {
        "id": EVT_NET_LAN_KNOWN_JOINED,
        "category": "network",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "Trusted LAN Device Joined",
        "label_it": "Dispositivo LAN Autorizzato Connesso",
        "label_es": "Dispositivo LAN Autorizado Conectado",
        "description": "Optional friendly info alert when a trusted (allowlisted) device returns to the local network after being offline.",
        "payload_fields": ["device_name", "ip", "mac", "hostname", "alias", "manufacturer", "name_source", "is_random_mac"],
        "templates": {
            "it": "{user}, {device_name} è tornato sulla rete locale (IP {ip}).",
            "en": "{user}, {device_name} is back on your local network (IP {ip}).",
            "es": "{user}, {device_name} volvió a conectarse a tu red local (IP {ip}).",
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
        "payload_fields": ["drive", "free_gb", "total_gb", "free_pct", "used_pct", "threshold_gb", "threshold_pct", "match_mode"],
        "params_schema": [
            {"key": "min_free_gb", "label": "Minimum Free Space (GB)", "type": "number", "default": 8.0, "min": 0.5, "max": 2000, "step": 0.5, "unit": "GB", "hint": "Alert when free space drops below this GB threshold."},
            {"key": "min_free_pct", "label": "Minimum Free Space (%)", "type": "number", "default": 10.0, "min": 0, "max": 95, "step": 1, "unit": "%", "hint": "Alert when free space drops below this percentage (0 = ignore %)."},
            {"key": "match_mode", "label": "Trigger Condition", "type": "select", "default": "both", "options": [{"value": "both", "label": "Both (GB < min AND % < min)"}, {"value": "either", "label": "Either (GB < min OR % < min)"}]},
            {"key": "drives", "label": "Monitored Drives (CSV or 'all')", "type": "text", "default": "all", "placeholder": "all or C:, D:"},
            {"key": "hysteresis_gb", "label": "Recovery Hysteresis (GB)", "type": "number", "default": 2.0, "min": 0.5, "max": 100, "step": 0.5, "unit": "GB"},
        ],
        "label_en": "Low Disk Space",
        "label_it": "Spazio su Disco in Esaurimento",
        "label_es": "Espacio en Disco Bajo",
        "description": "Warns when free storage on monitored drives drops below your configured GB / % thresholds.",
        "templates": {
            "it": "Avviso disco {drive}: {free_gb} GB liberi su {total_gb} GB ({free_pct}% libero; soglia {threshold_gb} GB / {threshold_pct}%).",
            "en": "Disk warning {drive}: {free_gb} GB free of {total_gb} GB ({free_pct}% free; threshold {threshold_gb} GB / {threshold_pct}%).",
            "es": "Alerta de disco {drive}: {free_gb} GB libres de {total_gb} GB ({free_pct}% libre; umbral {threshold_gb} GB / {threshold_pct}%).",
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
        "payload_fields": ["component", "vram_percent", "used_mb", "total_mb", "threshold_pct"],
        "params_schema": [
            {"key": "max_vram_pct", "label": "VRAM Alert Threshold (%)", "type": "number", "default": 92, "min": 50, "max": 99, "step": 1, "unit": "%"},
            {"key": "hysteresis_pct", "label": "Recovery Hysteresis (%)", "type": "number", "default": 7, "min": 2, "max": 30, "step": 1, "unit": "%"},
        ],
        "label_en": "GPU VRAM Pressure Critical",
        "label_it": "Saturazione VRAM GPU Critica",
        "label_es": "Saturación Crítica de VRAM GPU",
        "description": "Notifies when GPU VRAM usage reaches your configured saturation threshold.",
        "templates": {
            "it": "Avviso VRAM su {component}: utilizzo al {vram_percent}% (soglia: {threshold_pct}%).",
            "en": "VRAM warning on {component}: usage reached {vram_percent}% (threshold: {threshold_pct}%).",
            "es": "Alerta de VRAM en {component}: uso al {vram_percent}% (umbral: {threshold_pct}%).",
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
        "payload_fields": ["battery_percent", "threshold_pct"],
        "params_schema": [
            {"key": "notify_below_pct", "label": "Notify Only Below Battery (%)", "type": "number", "default": 100, "min": 5, "max": 100, "step": 5, "unit": "%", "hint": "100% notifies on every AC unplug; lower values alert only when battery is low."},
        ],
        "label_en": "Switched to Battery Power",
        "label_it": "Passaggio ad Alimentazione a Batteria",
        "label_es": "Cambio a Alimentación por Batería",
        "description": "Alerts when AC power disconnects and battery is below your threshold.",
        "templates": {
            "it": "Avviso alimentazione: sistema a batteria ({battery_percent}%).",
            "en": "Power notice: system switched to battery power ({battery_percent}%).",
            "es": "Aviso de energía: el sistema pasó a batería ({battery_percent}%).",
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
        "payload_fields": ["drive", "device_name"],
        "params_schema": [
            {"key": "ignore_drives", "label": "Ignore Drives (CSV, optional)", "type": "text", "default": "", "placeholder": "e.g. E:, F:"},
        ],
        "label_en": "USB Storage Volume Mounted",
        "label_it": "Nuova Unità USB Collegata",
        "label_es": "Unidad USB Conectada",
        "description": "Announces newly mounted USB drives.",
        "templates": {
            "it": "Nuova unità USB rilevata: {device_name}.",
            "en": "New USB storage device detected: {device_name}.",
            "es": "Nuevo dispositivo USB detectado: {device_name}.",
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
        "payload_fields": ["component", "temp_c", "threshold_c"],
        "params_schema": [
            {"key": "max_temp_c", "label": "Temperature Alert Threshold (°C)", "type": "number", "default": 85, "min": 55, "max": 105, "step": 1, "unit": "°C"},
            {"key": "hysteresis_c", "label": "Recovery Hysteresis (°C)", "type": "number", "default": 7, "min": 2, "max": 20, "step": 1, "unit": "°C"},
        ],
        "label_en": "High Hardware Temperature",
        "label_it": "Temperatura Hardware Elevata",
        "label_es": "Temperatura de Hardware Alta",
        "description": "Warns if GPU/CPU temperature exceeds your configured safe operating margin.",
        "templates": {
            "it": "Avviso termico su {component}: {temp_c}°C (soglia: {threshold_c}°C).",
            "en": "Thermal warning on {component}: {temp_c}°C (threshold: {threshold_c}°C).",
            "es": "Alerta térmica en {component}: {temp_c}°C (umbral: {threshold_c}°C).",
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
        "payload_fields": ["update_count", "packages"],
        "params_schema": [
            {"key": "min_updates", "label": "Minimum Updates to Notify", "type": "number", "default": 1, "min": 1, "max": 50, "step": 1},
        ],
        "label_en": "HPM Store Updates Available",
        "label_it": "Aggiornamenti Pacchetti HPM Disponibili",
        "label_es": "Actualizaciones de Paquetes HPM Disponibles",
        "description": "Notifies when installed HPM packages have updates ready.",
        "templates": {
            "it": "Disponibili {update_count} aggiornamenti nei repository HPM.",
            "en": "{update_count} package updates are available in your HPM repositories.",
            "es": "Hay {update_count} actualizaciones de paquetes disponibles en tus repositorios HPM.",
        },
    },
}

"""
hecos/core/proactive/events/sources_registry.py
Dynamic Event Source & Module Signal Discovery Registry.
Merges:
  1. Built-in Proactive Catalog (`BUILTIN_EVENT_CATALOG`)
  2. Installed HPM Event Packs (`companion_events.json`)
  3. Known Core & HPM Event Bus emitters (vision, net, sys, hpm, ext_deps, audio, etc.)
  4. Live runtime topics passively observed on `hecos.core.events.bus`
Returns structured `{modules: [...], sources: [...]}` so the Dynamic Event Editor
offers real Module -> Signal dropdowns and clickable `{payload}` placeholder chips.
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

from hecos.core.events import bus as event_bus
from hecos.core.proactive.events.registry import get_merged_event_catalog

# Known Core / Subsystem bus topics that may not have catalog rows yet
_EXTRA_KNOWN_SIGNALS: List[Dict[str, Any]] = [
    {
        "module": "hpm",
        "module_label": "HPM Package Manager",
        "topic": "hpm.package.installed",
        "label": "HPM Package Installed / Updated",
        "description": "Emitted when an HPM package is installed or hot-reloaded.",
        "payload_fields": ["package_id", "version", "type"],
    },
    {
        "module": "ext_deps",
        "module_label": "External Dependencies",
        "topic": "ext_deps:ready",
        "label": "Optional Dependency Ready",
        "description": "Emitted when an on-demand dependency finishes downloading.",
        "payload_fields": ["dep_id", "version", "status"],
    },
    {
        "module": "ext_deps",
        "module_label": "External Dependencies",
        "topic": "ext_deps:error",
        "label": "Optional Dependency Failed",
        "description": "Emitted when an on-demand dependency install fails.",
        "payload_fields": ["dep_id", "error"],
    },
    {
        "module": "vision",
        "module_label": "Vision Core",
        "topic": "vision.recording.started",
        "label": "NVR Recording Started",
        "description": "Emitted when a camera recording starts.",
        "payload_fields": ["camera_id", "trigger"],
    },
    {
        "module": "vision",
        "module_label": "Vision Core",
        "topic": "vision.recording.stopped",
        "label": "NVR Recording Stopped",
        "description": "Emitted when a camera recording stops.",
        "payload_fields": ["camera_id", "reason"],
    },
    {
        "module": "vision",
        "module_label": "Vision Core",
        "topic": "vision.tripwire.crossed",
        "label": "Laser Tripwire Crossed",
        "description": "Emitted when a target crosses a Webcam Feed Pro virtual tripwire.",
        "payload_fields": ["camera_id", "label", "direction"],
    },
]

_MODULE_LABELS: Dict[str, str] = {
    "system": "System & Hardware (Guardian)",
    "network": "Network & Connectivity (Sys Net)",
    "security": "Security & Defense (Sys Net / LAN)",
    "ecosystem": "HPM & Ecosystem",
    "hpm": "HPM Package Manager",
    "flows": "Flows & Automations",
    "backup": "Backups & Recovery",
    "messaging": "Messaging (Telegram / WhatsApp)",
    "messenger": "Messenger (Telegram / WhatsApp)",
    "reminder": "Reminders",
    "calendar": "Calendar",
    "vision": "Vision Core & Cameras",
    "audio": "Audio Perception & Wake Word",
    "companion": "Companion & AFK Monitor",
    "care": "Care & Senior Assistance",
    "routine": "Daily Routine & Scheduler",
    "ext_deps": "External Dependencies",
    "runtime": "Observed Live Bus Signals",
    "other": "Custom / Other",
}

_METRIC_WATCH_SPECS: List[Dict[str, Any]] = [
    {
        "id": "ram_pct",
        "label": "RAM Usage (%)",
        "unit": "%",
        "needs_target": False,
        "operators": ["gte", "lte"],
        "default_operator": "gte",
        "default_threshold": 85,
        "placeholder_target": "",
        "payload_fields": ["metric", "current_value", "threshold", "unit", "used_gb", "total_gb"],
    },
    {
        "id": "cpu_pct",
        "label": "CPU Usage (%)",
        "unit": "%",
        "needs_target": False,
        "operators": ["gte", "lte"],
        "default_operator": "gte",
        "default_threshold": 90,
        "placeholder_target": "",
        "payload_fields": ["metric", "current_value", "threshold", "unit"],
    },
    {
        "id": "disk_free_gb",
        "label": "Disk Free Space (GB)",
        "unit": "GB",
        "needs_target": True,
        "target_label": "Drive / Mount Path",
        "operators": ["lte", "gte"],
        "default_operator": "lte",
        "default_threshold": 20,
        "placeholder_target": "C: (or /)",
        "payload_fields": ["metric", "target", "current_value", "threshold", "unit", "total_gb", "free_pct"],
    },
    {
        "id": "disk_free_pct",
        "label": "Disk Free Space (%)",
        "unit": "%",
        "needs_target": True,
        "target_label": "Drive / Mount Path",
        "operators": ["lte", "gte"],
        "default_operator": "lte",
        "default_threshold": 15,
        "placeholder_target": "C: (or /)",
        "payload_fields": ["metric", "target", "current_value", "threshold", "unit", "free_gb", "total_gb"],
    },
    {
        "id": "gpu_vram_pct",
        "label": "GPU VRAM Usage (%)",
        "unit": "%",
        "needs_target": False,
        "operators": ["gte", "lte"],
        "default_operator": "gte",
        "default_threshold": 90,
        "placeholder_target": "",
        "payload_fields": ["metric", "target", "current_value", "threshold", "unit", "used_mb", "total_mb"],
    },
    {
        "id": "gpu_temp_c",
        "label": "GPU Temperature (°C)",
        "unit": "°C",
        "needs_target": False,
        "operators": ["gte"],
        "default_operator": "gte",
        "default_threshold": 82,
        "placeholder_target": "",
        "payload_fields": ["metric", "target", "current_value", "threshold", "unit"],
    },
    {
        "id": "process_state",
        "label": "Process / Service State",
        "unit": "",
        "needs_target": True,
        "target_label": "Process Name (substring)",
        "operators": ["stopped", "running"],
        "default_operator": "stopped",
        "default_threshold": 0,
        "placeholder_target": "e.g. ollama, ffmpeg, chrome",
        "payload_fields": ["metric", "target", "state", "match_count"],
    },
    {
        "id": "http_health",
        "label": "HTTP / Local Service URL",
        "unit": "ms",
        "needs_target": True,
        "target_label": "Endpoint URL",
        "operators": ["down", "up"],
        "default_operator": "down",
        "default_threshold": 200,
        "placeholder_target": "e.g. http://127.0.0.1:11434/api/tags",
        "payload_fields": ["metric", "target", "state", "status_code", "latency_ms"],
    },
    {
        "id": "dir_size_mb",
        "label": "Folder Size (MB)",
        "unit": "MB",
        "needs_target": True,
        "target_label": "Folder Path",
        "operators": ["gte"],
        "default_operator": "gte",
        "default_threshold": 500,
        "placeholder_target": "e.g. C:\\Hecos\\hecos\\logs",
        "payload_fields": ["metric", "target", "current_value", "threshold", "unit", "file_count"],
    },
]


def _extract_placeholders(meta: Dict[str, Any]) -> List[str]:
    explicit = meta.get("payload_fields")
    if isinstance(explicit, list) and explicit:
        return [str(x) for x in explicit if x]
    import re
    found = set()
    for tpl in (meta.get("templates") or {}).values():
        for m in re.findall(r"\{([a-zA-Z0-9_]+)\}", str(tpl or "")):
            if m not in ("user", "current_time", "event_type"):
                found.add(m)
    return sorted(found)


def list_event_sources(
    custom_events: Optional[Mapping[str, Any]] = None,
    *,
    lang: str = "en",
) -> Dict[str, Any]:
    """Return grouped modules, selectable Event Bus signals, and safe metric_watch specs."""
    merged = get_merged_event_catalog(custom_events=custom_events)
    by_topic: Dict[str, Dict[str, Any]] = {}
    lang_code = str(lang or "en").lower()[:2]

    for topic, meta in merged.items():
        mod = str(meta.get("category") or "other").lower()
        if meta.get("source_pack_id"):
            mod_lbl = str(meta.get("source_pack_name") or meta["source_pack_id"])
        else:
            mod_lbl = _MODULE_LABELS.get(mod, mod.title())
        lbl = meta.get(f"label_{lang_code}") or meta.get("label_en") or topic
        by_topic[topic] = {
            "module": mod,
            "module_label": mod_lbl,
            "topic": topic,
            "label": str(lbl),
            "description": str(meta.get("description") or ""),
            "severity": str(meta.get("severity") or "info"),
            "payload_fields": _extract_placeholders(meta),
            "is_builtin": bool(meta.get("is_builtin")),
            "source_origin": "pack" if meta.get("source_pack_id") else ("builtin" if meta.get("is_builtin") else "custom"),
        }

    for extra in _EXTRA_KNOWN_SIGNALS:
        t = extra["topic"]
        if t not in by_topic:
            by_topic[t] = {
                **extra,
                "severity": "info",
                "is_builtin": False,
                "source_origin": "core_bus",
            }

    # Merge declarative `emits` from active HPM packages & built-in modules
    try:
        from hecos.core.proactive.events.emits_loader import load_installed_manifest_emits
        for t, em in load_installed_manifest_emits().items():
            if t not in by_topic:
                mod_key = str(em.get("module") or "other").lower()
                by_topic[t] = {
                    "module": mod_key,
                    "module_label": str(em.get("module_label") or _MODULE_LABELS.get(mod_key, mod_key.title())),
                    "topic": t,
                    "label": str(em.get(f"label_{lang_code}") or em.get("label_en") or t),
                    "description": str(em.get("description") or ""),
                    "severity": str(em.get("severity") or "info"),
                    "payload_fields": list(em.get("payload_fields") or []),
                    "is_builtin": False,
                    "source_origin": str(em.get("source_origin") or "manifest_emits"),
                }
            elif em.get("payload_fields"):
                merged_fields = set(by_topic[t].get("payload_fields") or [])
                merged_fields.update(em["payload_fields"])
                by_topic[t]["payload_fields"] = sorted(merged_fields)
    except Exception:
        pass

    try:
        for seen in event_bus.get_recent_topics():
            t = seen.get("topic") or ""
            if not t:
                continue
            if t in by_topic:
                existing = set(by_topic[t].get("payload_fields") or [])
                existing.update(seen.get("payload_fields") or [])
                by_topic[t]["payload_fields"] = sorted(existing)
                by_topic[t]["observed_live"] = True
            else:
                prefix = t.split(".", 1)[0].split(":", 1)[0].lower() or "runtime"
                mod = prefix if prefix in _MODULE_LABELS else "runtime"
                by_topic[t] = {
                    "module": mod,
                    "module_label": _MODULE_LABELS.get(mod, prefix.title()),
                    "topic": t,
                    "label": t,
                    "description": f"Observed live from {seen.get('source', 'HECOS_CORE')}",
                    "severity": seen.get("severity") or "info",
                    "payload_fields": list(seen.get("payload_fields") or []),
                    "is_builtin": False,
                    "source_origin": "live_bus",
                    "observed_live": True,
                }
    except Exception:
        pass

    sources = sorted(by_topic.values(), key=lambda x: (x["module_label"].lower(), x["topic"].lower()))
    modules_map: Dict[str, str] = {}
    for s in sources:
        modules_map.setdefault(s["module"], s["module_label"])
    modules = [
        {"id": mid, "label": mlbl}
        for mid, mlbl in sorted(modules_map.items(), key=lambda kv: kv[1].lower())
    ]

    return {
        "modules": modules,
        "sources": sources,
        "metric_specs": list(_METRIC_WATCH_SPECS),
    }

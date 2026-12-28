"""
hecos/core/proactive/events/registry.py
Dynamic runtime catalog resolver merging built-in proactive events with custom
events defined in the active Companion Preset or companion.yaml.
"""
from __future__ import annotations

from typing import Any, Dict, Mapping, Optional

from hecos.core.proactive.events.builtin_catalog import (
    BUILTIN_EVENT_CATALOG,
    CATEGORY_CATALOG,
    PROACTIVE_PREFIXES,
)
from hecos.core.proactive.events.pack_loader import load_installed_event_packs
from hecos.core.proactive.events.schema import ProactiveEventDefinition


def _normalize_custom_entry(topic: str, raw: Any) -> Dict[str, Any]:
    if isinstance(raw, ProactiveEventDefinition):
        return raw.to_catalog_entry()
    if isinstance(raw, dict):
        try:
            ev_def = ProactiveEventDefinition.model_validate({**raw, "id": raw.get("id") or topic})
            return ev_def.to_catalog_entry()
        except Exception:
            out = dict(raw)
            out.setdefault("id", topic)
            out.setdefault("category", "other")
            out.setdefault("severity", "info")
            out.setdefault("label_en", topic)
            out.setdefault("trigger_type", "manual")
            out.setdefault("context_action", "none")
            out.setdefault("is_builtin", False)
            return out
    return {
        "id": topic,
        "category": "other",
        "severity": "info",
        "label_en": topic,
        "trigger_type": "manual",
        "context_action": "none",
        "is_builtin": False,
    }


def get_merged_event_catalog(
    custom_events: Optional[Mapping[str, Any]] = None,
    *,
    packages_data_dir: Optional[str] = None,
    event_packs_dir: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    Return a merged dictionary of:
      1. Core built-in events (`BUILTIN_EVENT_CATALOG`)
      2. Active installed HPM Event Packs (`companion_events.json` inside installed packages)
      3. Dynamic custom events (`custom_events` in active Companion Preset or companion.yaml)
    """
    merged: Dict[str, Dict[str, Any]] = {
        k: dict(v) for k, v in BUILTIN_EVENT_CATALOG.items()
    }
    pack_events, _, _ = load_installed_event_packs(
        packages_data_dir=packages_data_dir,
        event_packs_dir=event_packs_dir,
    )
    for topic, p_entry in pack_events.items():
        merged[topic] = dict(p_entry)

    if custom_events:
        for topic, raw in custom_events.items():
            entry = _normalize_custom_entry(topic, raw)
            # Preserve built-in or HPM pack flags if overriding an existing topic
            if topic in merged and "is_builtin" not in (raw if isinstance(raw, dict) else {}):
                entry["is_builtin"] = bool(merged[topic].get("is_builtin"))
            if topic in BUILTIN_EVENT_CATALOG:
                entry["is_builtin"] = True
                entry["is_overridden_builtin"] = True
                # Keep localized built-in templates if override omitted templates
                if not entry.get("templates") and merged.get(topic, {}).get("templates"):
                    entry["templates"] = dict(merged[topic]["templates"])
            if topic in merged and merged[topic].get("source_pack_id"):
                entry.setdefault("source_pack_id", merged[topic]["source_pack_id"])
            merged[entry["id"]] = entry
    return merged


def get_event_metadata(
    event_type: str,
    custom_events: Optional[Mapping[str, Any]] = None,
    *,
    packages_data_dir: Optional[str] = None,
    event_packs_dir: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Resolve metadata for a single topic (custom events > installed HPM packs > built-ins)."""
    if custom_events and event_type in custom_events:
        return _normalize_custom_entry(event_type, custom_events[event_type])
    pack_events, _, _ = load_installed_event_packs(
        packages_data_dir=packages_data_dir,
        event_packs_dir=event_packs_dir,
    )
    if event_type in pack_events:
        return dict(pack_events[event_type])
    meta = BUILTIN_EVENT_CATALOG.get(event_type)
    return dict(meta) if meta else None


def get_topic_category(
    event_type: str,
    custom_events: Optional[Mapping[str, Any]] = None,
) -> str:
    """Resolve the UI category key for a topic from merged catalog or topic prefix."""
    meta = get_event_metadata(event_type, custom_events=custom_events)
    if meta and meta.get("category"):
        return str(meta["category"])
    et = str(event_type or "").strip().lower()
    if et.startswith("companion."):
        return "companion"
    if et.startswith("care."):
        return "care"
    if et.startswith("routine."):
        return "routine"
    if et.startswith("sec."):
        return "security"
    if et.startswith("net."):
        return "network"
    if et.startswith("sys."):
        return "system"
    if et.startswith("hpm."):
        return "ecosystem"
    if et.startswith("vision."):
        return "vision"
    if et.startswith("flows."):
        return "flows"
    if et.startswith("backup."):
        return "backup"
    if et.startswith("messenger."):
        return "messaging"
    if et.startswith("reminder.") or et.startswith("calendar."):
        return "routine"
    return "other"


def is_proactive_topic(
    event_type: str,
    custom_events: Optional[Mapping[str, Any]] = None,
    *,
    packages_data_dir: Optional[str] = None,
    event_packs_dir: Optional[str] = None,
) -> bool:
    """Return True if the topic belongs to proactive namespaces, installed HPM event packs, manifest `emits`, or custom events."""
    et = str(event_type or "").strip().lower()
    if not et:
        return False
    if custom_events and (event_type in custom_events or et in custom_events):
        return True
    pack_events, _, _ = load_installed_event_packs(
        packages_data_dir=packages_data_dir,
        event_packs_dir=event_packs_dir,
    )
    if event_type in pack_events or et in pack_events:
        return True
    try:
        from hecos.core.proactive.events.emits_loader import load_installed_manifest_emits
        emits_map = load_installed_manifest_emits(packages_data_dir=packages_data_dir)
        if event_type in emits_map or et in emits_map:
            return True
    except Exception:
        pass
    return any(et.startswith(prefix) for prefix in PROACTIVE_PREFIXES)


def get_default_template(
    event_type: str,
    lang: str = "it",
    custom_events: Optional[Mapping[str, Any]] = None,
) -> str:
    """Return the localized default fallback template for any built-in or custom topic."""
    meta = get_event_metadata(event_type, custom_events=custom_events)
    lang_code = str(lang or "en").lower()[:2]
    if meta:
        templates = meta.get("templates") or {}
        if lang_code in templates and templates[lang_code]:
            return str(templates[lang_code])
        for fb in ("en", "it", "es"):
            if templates.get(fb):
                return str(templates[fb])
        if templates:
            first = next(iter(templates.values()), "")
            if first:
                return str(first)
    if lang_code == "it":
        return "Avviso per {user}: {event_type}."
    if lang_code == "es":
        return "Aviso para {user}: {event_type}."
    return "Notice for {user}: {event_type}."


def get_category_catalog(
    *,
    packages_data_dir: Optional[str] = None,
    event_packs_dir: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    merged = {k: dict(v) for k, v in CATEGORY_CATALOG.items()}
    _, pack_cats, _ = load_installed_event_packs(
        packages_data_dir=packages_data_dir,
        event_packs_dir=event_packs_dir,
    )
    for k, v in pack_cats.items():
        if k not in merged:
            merged[k] = dict(v)
    return merged

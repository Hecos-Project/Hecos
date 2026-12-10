"""
hecos/core/proactive/events/pack_loader.py
Discovers and loads installable Companion Event Packs from HPM packages.

An HPM package (e.g. `type = "event_pack"` installed under `hpm/event_packs/<id>/`,
or any active plugin/library in `packages.db`) can ship a `companion_events.json`
manifest declaring domain-specific proactive event definitions and UI categories
(such as Hospitality / Bar Management, Clinic, Smart Home, or Extended Senior Care)
strictly validated against the whitelisted `ProactiveEventDefinition` Pydantic model.
"""
from __future__ import annotations

import copy
import json
import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from hecos.core.proactive.events.schema import ProactiveEventDefinition

_PACK_CACHE_LOCK = threading.RLock()
_PACK_CACHE_TTL_SEC = 15.0
_EVENT_PACKS_CACHE: Dict[Tuple[Optional[str], Optional[str]], Tuple[float, Any]] = {}
_PRESET_PACKS_CACHE: Dict[Tuple[Optional[str], Optional[str]], Tuple[float, Any]] = {}


def invalidate_event_packs_cache() -> None:
    """Clear cached Event Pack manifests & bundled presets after HPM install/uninstall."""
    with _PACK_CACHE_LOCK:
        _EVENT_PACKS_CACHE.clear()
        _PRESET_PACKS_CACHE.clear()


def _read_pack_json(manifest_file: str, fallback_pack_id: str = "") -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Optional[Dict[str, Any]]]:
    """
    Parse and Pydantic-validate a `companion_events.json` file.
    Returns (events_map, categories_map, pack_summary).
    """
    with open(manifest_file, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    if not isinstance(raw, dict):
        raise ValueError("companion_events.json must be a JSON object")

    pack_id = str(raw.get("pack_id") or raw.get("id") or fallback_pack_id or "event_pack").strip()
    pack_name = str(raw.get("name") or pack_id).strip()
    pack_ver = str(raw.get("version") or "1.0.0").strip()

    categories_out: Dict[str, Dict[str, Any]] = {}
    raw_cats = raw.get("categories") or {}
    if isinstance(raw_cats, dict):
        for cid, cmeta in raw_cats.items():
            if not isinstance(cmeta, dict):
                continue
            key = str(cid or "").strip().lower()
            if not key:
                continue
            categories_out[key] = {
                "order": int(cmeta.get("order") or 25),
                "icon": str(cmeta.get("icon") or "fa-puzzle-piece"),
                "color": str(cmeta.get("color") or "#a78bfa"),
                "label_en": str(cmeta.get("label_en") or key.title()),
                "label_it": str(cmeta.get("label_it") or cmeta.get("label_en") or key.title()),
                "label_es": str(cmeta.get("label_es") or cmeta.get("label_en") or key.title()),
                "source_pack_id": pack_id,
            }

    events_out: Dict[str, Dict[str, Any]] = {}
    raw_events = raw.get("events") or []
    items = raw_events.values() if isinstance(raw_events, dict) else (raw_events if isinstance(raw_events, list) else [])
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            ev_def = ProactiveEventDefinition.model_validate(item)
            entry = ev_def.to_catalog_entry()
            entry["is_builtin"] = False
            entry["is_pack_event"] = True
            entry["source_pack_id"] = pack_id
            entry["source_pack_name"] = pack_name
            events_out[ev_def.id] = entry
        except Exception as exc:
            logger.warning(f"[PROACTIVE:EVENT_PACK] Skipping invalid event in pack '{pack_id}': {exc}")

    summary = {
        "pack_id": pack_id,
        "name": pack_name,
        "version": pack_ver,
        "events_count": len(events_out),
        "categories": list(categories_out.keys()),
        "topics": list(events_out.keys()),
    }
    return events_out, categories_out, summary


def load_installed_event_packs(
    *,
    packages_data_dir: Optional[str] = None,
    event_packs_dir: Optional[str] = None,
    use_cache: bool = True,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Scan all active HPM packages (`status == 'installed'` in `packages.db`) that provide
    `companion_events.json` (plus any unpacked folders in `event_packs_dir` override for testing).
    Returns (events_catalog, extra_categories, pack_summaries).
    """
    cache_key = (packages_data_dir, event_packs_dir)
    now_m = time.monotonic()
    if use_cache:
        with _PACK_CACHE_LOCK:
            cached = _EVENT_PACKS_CACHE.get(cache_key)
            if cached and (now_m - cached[0]) < _PACK_CACHE_TTL_SEC:
                return copy.deepcopy(cached[1])

    events_merged: Dict[str, Dict[str, Any]] = {}
    cats_merged: Dict[str, Dict[str, Any]] = {}
    summaries: List[Dict[str, Any]] = []
    seen_paths: set[str] = set()

    # 1. Inspect installed & enabled HPM packages from packages.db (authoritative)
    try:
        from hecos.core.package_manager.registry import PackageRegistry

        reg = PackageRegistry(data_dir=packages_data_dir)
        for rec in reg.list_all():
            if rec.get("status") != "installed":
                continue
            install_path = str(rec.get("install_path") or "").strip()
            if not install_path:
                continue
            cand = os.path.join(install_path, "companion_events.json")
            if os.path.isfile(cand):
                norm = os.path.normcase(os.path.abspath(cand))
                seen_paths.add(norm)
                try:
                    evs, cats, summ = _read_pack_json(cand, fallback_pack_id=str(rec.get("id") or ""))
                    events_merged.update(evs)
                    cats_merged.update(cats)
                    if summ:
                        summaries.append(summ)
                except Exception as exc:
                    logger.warning(f"[PROACTIVE:EVENT_PACK] Failed loading '{cand}': {exc}")
    except Exception as exc:
        logger.debug(f"[PROACTIVE:EVENT_PACK] PackageRegistry scan skipped: {exc}")

    # 2. Optional explicit directory scan (used by isolated tests or local dev override)
    if event_packs_dir and os.path.isdir(event_packs_dir):
        for entry_name in sorted(os.listdir(event_packs_dir)):
            sub = os.path.join(event_packs_dir, entry_name)
            cand = os.path.join(sub, "companion_events.json")
            if not os.path.isfile(cand):
                continue
            norm = os.path.normcase(os.path.abspath(cand))
            if norm in seen_paths:
                continue
            seen_paths.add(norm)
            try:
                evs, cats, summ = _read_pack_json(cand, fallback_pack_id=entry_name)
                events_merged.update(evs)
                cats_merged.update(cats)
                if summ:
                    summaries.append(summ)
            except Exception as exc:
                logger.warning(f"[PROACTIVE:EVENT_PACK] Failed loading '{cand}': {exc}")

    result = (events_merged, cats_merged, summaries)
    if use_cache:
        with _PACK_CACHE_LOCK:
            _EVENT_PACKS_CACHE[cache_key] = (now_m, copy.deepcopy(result))
    return result


def load_installed_pack_presets(
    *,
    packages_data_dir: Optional[str] = None,
    event_packs_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Discover Companion Preset Packs bundled inside active installed HPM Event Packs
    under `<install_path>/companion_presets/*.json`.
    Presets only exist while their parent Event Pack is installed & enabled.
    """
    from hecos.core.proactive.presets.schema import CompanionPresetPack

    presets_out: Dict[str, CompanionPresetPack] = {}
    pack_dirs: List[tuple[str, str]] = []

    try:
        from hecos.core.package_manager.registry import PackageRegistry
        reg = PackageRegistry(data_dir=packages_data_dir)
        for rec in reg.list_all():
            if rec.get("status") != "installed":
                continue
            install_path = str(rec.get("install_path") or "").strip()
            if install_path:
                pdir = os.path.join(install_path, "companion_presets")
                if os.path.isdir(pdir):
                    pack_dirs.append((str(rec.get("id") or ""), pdir))
    except Exception:
        pass

    if event_packs_dir and os.path.isdir(event_packs_dir):
        for entry_name in sorted(os.listdir(event_packs_dir)):
            pdir = os.path.join(event_packs_dir, entry_name, "companion_presets")
            if os.path.isdir(pdir):
                pack_dirs.append((entry_name, pdir))

    for parent_pkg_id, pdir in pack_dirs:
        for fn in sorted(os.listdir(pdir)):
            if not fn.endswith(".json") or fn.startswith("."):
                continue
            fpath = os.path.join(pdir, fn)
            try:
                with open(fpath, "r", encoding="utf-8") as fh:
                    raw = json.load(fh)
                pack = CompanionPresetPack.model_validate(raw)
                pack.is_builtin = False
                if parent_pkg_id and parent_pkg_id not in pack.required_event_packs:
                    pack.required_event_packs.append(parent_pkg_id)
                presets_out[pack.id] = pack
            except Exception as exc:
                logger.warning(f"[PROACTIVE:EVENT_PACK] Skipping invalid bundled preset '{fpath}': {exc}")

    return presets_out

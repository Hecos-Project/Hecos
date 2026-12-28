"""
hecos/core/proactive/events/pack_loader.py
Unified pack loader for Proactive Companion.

Primary source: **Flow Packs** (`hecos.core.flows_packs.loader`) — any active HPM
package (`type = "flow_pack"` under `hpm/flow_packs/<id>/`, or any plugin/app/library
shipping a `flows/*.yaml` folder). Every Flow YAML containing `companion:` metadata
or an `event` / `metric_watch` trigger is automatically projected into Proactive
Companion's Event Rules Matrix with a live `linked_flow_id` so both views
(Flows node-graph and Companion layers/rules) stay unified.

Legacy compatibility: if an older third-party package still ships `companion_events.json`,
it is silently loaded as a fallback without surfacing a duplicate package type in UI.
"""
from __future__ import annotations

import copy
import json
import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.flows_packs.loader import (
    invalidate_flow_packs_cache,
    load_installed_flow_packs,
)
from hecos.core.logging import logger
from hecos.core.proactive.events.schema import ProactiveEventDefinition

_PACK_CACHE_LOCK = threading.RLock()
_PACK_CACHE_TTL_SEC = 15.0
_EVENT_PACKS_CACHE: Dict[Tuple[Optional[str], Optional[str]], Tuple[float, Any]] = {}


def invalidate_event_packs_cache() -> None:
    """Clear cached Flow Pack, manifest emits, & legacy Event Pack manifests after HPM changes."""
    invalidate_flow_packs_cache()
    try:
        from hecos.core.proactive.events.emits_loader import invalidate_manifest_emits_cache
        invalidate_manifest_emits_cache()
    except Exception:
        pass
    with _PACK_CACHE_LOCK:
        _EVENT_PACKS_CACHE.clear()


def _read_legacy_pack_json(
    manifest_file: str,
    fallback_pack_id: str = "",
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Fallback parser for deprecated `companion_events.json` packages."""
    with open(manifest_file, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    if not isinstance(raw, dict):
        raise ValueError("companion_events.json must be a JSON object")

    pack_id = str(raw.get("pack_id") or raw.get("id") or fallback_pack_id or "flow_pack").strip()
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
                "icon": str(cmeta.get("icon") or "fa-diagram-project"),
                "color": str(cmeta.get("color") or "#0ea5e9"),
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
            entry["source_format"] = "legacy_event_pack"
            events_out[ev_def.id] = entry
        except Exception as exc:
            logger.warning(f"[PROACTIVE:FLOW_PACK] Skipping invalid legacy event in '{pack_id}': {exc}")

    summary = {
        "pack_id": pack_id,
        "name": pack_name,
        "version": pack_ver,
        "flows_count": len(events_out),
        "events_count": len(events_out),
        "companion_flows_count": len(events_out),
        "categories": list(categories_out.keys()),
        "topics": list(events_out.keys()),
        "source_format": "legacy_event_pack",
    }
    return events_out, categories_out, summary


def load_installed_event_packs(
    *,
    packages_data_dir: Optional[str] = None,
    event_packs_dir: Optional[str] = None,
    use_cache: bool = True,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Return `(events_catalog, extra_categories, pack_summaries)` projected from:
      1. Active HPM **Flow Packs** (`flows/*.yaml` with `companion:` or event/metric trigger)
      2. Quiet fallback for any legacy `companion_events.json` package still installed.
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
    seen_pack_ids: set[str] = set()

    # 1. Primary unified source: HPM Flow Packs (`flows/*.yaml`)
    try:
        from hecos.core.proactive.flows_bridge import flow_dict_to_event_and_rule

        flows_map, fp_cats, fp_summaries = load_installed_flow_packs(
            packages_data_dir=packages_data_dir,
            flow_packs_dir=event_packs_dir,
            use_cache=use_cache,
        )
        cats_merged.update(fp_cats)

        for _fid, (flow_dict, _raw_yaml, pmeta) in flows_map.items():
            if not pmeta.get("is_companion"):
                continue
            try:
                ev_dict, _rule_dict, _is_complex = flow_dict_to_event_and_rule(flow_dict)
                ev_def = ProactiveEventDefinition.model_validate(ev_dict)
                entry = ev_def.to_catalog_entry()
                entry["is_builtin"] = False
                entry["is_pack_event"] = True
                entry["source_pack_id"] = pmeta["pack_id"]
                entry["source_pack_name"] = pmeta["pack_name"]
                entry["source_format"] = "flow_pack"
                events_merged[ev_def.id] = entry
            except Exception as exc:
                logger.warning(f"[PROACTIVE:FLOW_PACK] Skipping invalid Companion flow '{_fid}' in '{pmeta.get('pack_id')}': {exc}")

        for summ in fp_summaries:
            s_copy = dict(summ)
            s_copy["source_format"] = "flow_pack"
            seen_pack_ids.add(str(s_copy.get("pack_id") or ""))
            summaries.append(s_copy)
    except Exception as exc:
        logger.debug(f"[PROACTIVE:FLOW_PACK] Flow Packs scan skipped: {exc}")

    # 2. Quiet fallback for legacy `companion_events.json` packages (if any remain)
    seen_paths: set[str] = set()
    try:
        from hecos.core.package_manager.registry import PackageRegistry

        reg = PackageRegistry(data_dir=packages_data_dir)
        for rec in reg.list_all():
            if rec.get("status") != "installed":
                continue
            pid = str(rec.get("id") or "")
            if pid in seen_pack_ids:
                continue
            install_path = str(rec.get("install_path") or "").strip()
            if not install_path:
                continue
            cand = os.path.join(install_path, "companion_events.json")
            if os.path.isfile(cand):
                norm = os.path.normcase(os.path.abspath(cand))
                seen_paths.add(norm)
                try:
                    evs, cats, summ = _read_legacy_pack_json(cand, fallback_pack_id=pid)
                    events_merged.update(evs)
                    for ck, cv in cats.items():
                        cats_merged.setdefault(ck, cv)
                    if summ:
                        summaries.append(summ)
                except Exception as exc:
                    logger.warning(f"[PROACTIVE:FLOW_PACK] Failed loading legacy '{cand}': {exc}")
    except Exception:
        pass

    if event_packs_dir and os.path.isdir(event_packs_dir):
        for entry_name in sorted(os.listdir(event_packs_dir)):
            cand = os.path.join(event_packs_dir, entry_name, "companion_events.json")
            if not os.path.isfile(cand):
                continue
            norm = os.path.normcase(os.path.abspath(cand))
            if norm in seen_paths:
                continue
            try:
                evs, cats, summ = _read_legacy_pack_json(cand, fallback_pack_id=entry_name)
                events_merged.update(evs)
                for ck, cv in cats.items():
                    cats_merged.setdefault(ck, cv)
                if summ:
                    summaries.append(summ)
            except Exception as exc:
                logger.warning(f"[PROACTIVE:FLOW_PACK] Failed loading legacy '{cand}': {exc}")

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
    Discover Companion Preset Packs bundled inside active installed HPM Flow Packs
    under `<install_path>/companion_presets/*.json`.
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
                if parent_pkg_id and parent_pkg_id not in pack.required_flow_packs and parent_pkg_id not in pack.required_event_packs:
                    pack.required_flow_packs.append(parent_pkg_id)
                presets_out[pack.id] = pack
            except Exception as exc:
                logger.warning(f"[PROACTIVE:FLOW_PACK] Skipping invalid bundled preset '{fpath}': {exc}")

    return presets_out

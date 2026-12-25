"""
hecos/core/flows_packs/loader.py
Discovers and caches Flow YAML automations shipped inside active HPM packages.

Any installed & active HPM package in `packages.db` — whether `type = "flow_pack"`
under `hpm/flow_packs/<id>/` or any plugin/app/library that ships a `flows/` folder —
automatically exposes its `flows/*.yaml` automations to BOTH:
  - Hecos Flows (node-graph view)
  - Proactive Companion (layer/rules view, when the flow carries `companion:` metadata
    or uses an `event` / `metric_watch` trigger).

Package files remain immutable; user edits are always saved as local overrides in
`workspace/flows/<flow_id>.yaml`.
"""
from __future__ import annotations

import copy
import json
import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import yaml

from hecos.core.logging import logger

_CACHE_LOCK = threading.RLock()
_CACHE_TTL_SEC = 15.0
_FLOW_PACKS_CACHE: Dict[Tuple[Optional[str], Optional[str]], Tuple[float, Any]] = {}


def invalidate_flow_packs_cache() -> None:
    """Clear cached Flow Pack scans after HPM install/uninstall/toggle."""
    with _CACHE_LOCK:
        _FLOW_PACKS_CACHE.clear()


def _load_categories_json(pack_dir: str, pack_id: str) -> Dict[str, Dict[str, Any]]:
    cat_file = os.path.join(pack_dir, "categories.json")
    if not os.path.isfile(cat_file):
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    try:
        with open(cat_file, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        raw_cats = raw.get("categories", raw) if isinstance(raw, dict) else {}
        if not isinstance(raw_cats, dict):
            return {}
        for cid, cmeta in raw_cats.items():
            if not isinstance(cmeta, dict):
                continue
            key = str(cid or "").strip().lower()
            if not key:
                continue
            out[key] = {
                "order": int(cmeta.get("order") or 25),
                "icon": str(cmeta.get("icon") or "fa-diagram-project"),
                "color": str(cmeta.get("color") or "#0ea5e9"),
                "label_en": str(cmeta.get("label_en") or key.title()),
                "label_it": str(cmeta.get("label_it") or cmeta.get("label_en") or key.title()),
                "label_es": str(cmeta.get("label_es") or cmeta.get("label_en") or key.title()),
                "source_pack_id": pack_id,
            }
    except Exception as exc:
        logger.warning(f"[FLOW_PACKS] Failed reading categories.json in '{pack_id}': {exc}")
    return out


def _scan_single_pack_dir(
    pack_id: str,
    pack_name: str,
    pack_ver: str,
    pack_type: str,
    pack_dir: str,
) -> Tuple[Dict[str, Tuple[Dict[str, Any], str, Dict[str, Any]]], Dict[str, Dict[str, Any]], Optional[Dict[str, Any]]]:
    flows_dir = os.path.join(pack_dir, "flows")
    if not os.path.isdir(flows_dir):
        return {}, {}, None

    flows_out: Dict[str, Tuple[Dict[str, Any], str, Dict[str, Any]]] = {}
    topics: List[str] = []
    companion_count = 0

    for fname in sorted(os.listdir(flows_dir)):
        if not fname.lower().endswith((".yaml", ".yml", ".heflow")):
            continue
        fpath = os.path.join(flows_dir, fname)
        if not os.path.isfile(fpath):
            continue
        try:
            with open(fpath, "r", encoding="utf-8") as fh:
                raw_yaml = fh.read()
            loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
            data = yaml.load(raw_yaml, Loader=loader)
            if not isinstance(data, dict):
                continue
            stem = os.path.splitext(fname)[0]
            flow_id = str(data.get("id") or stem).strip()
            if not flow_id:
                continue
            data.setdefault("id", flow_id)
            data.setdefault("name", flow_id)
            data.setdefault("group", pack_name)

            comp = data.get("companion") if isinstance(data.get("companion"), dict) else {}
            trig_type = str((data.get("trigger") or {}).get("type") or "manual").strip().lower()
            is_companion = bool(comp) or trig_type in ("event", "metric_watch")
            if is_companion:
                companion_count += 1
                topic = str(comp.get("topic") or f"custom.{flow_id}").strip()
                topics.append(topic)

            meta = {
                "pack_id": pack_id,
                "pack_name": pack_name,
                "pack_version": pack_ver,
                "pack_type": pack_type,
                "source_file": fpath,
                "is_companion": is_companion,
            }
            flows_out[flow_id] = (data, raw_yaml, meta)
        except Exception as exc:
            logger.warning(f"[FLOW_PACKS] Skipping invalid flow '{fpath}': {exc}")

    if not flows_out:
        return {}, {}, None

    cats_out = _load_categories_json(pack_dir, pack_id)
    summary = {
        "pack_id": pack_id,
        "name": pack_name,
        "version": pack_ver,
        "type": pack_type,
        "flows_count": len(flows_out),
        "events_count": companion_count,  # compat alias for Companion UI chips
        "companion_flows_count": companion_count,
        "flow_ids": list(flows_out.keys()),
        "topics": topics,
        "categories": list(cats_out.keys()),
    }
    return flows_out, cats_out, summary


def load_installed_flow_packs(
    *,
    packages_data_dir: Optional[str] = None,
    flow_packs_dir: Optional[str] = None,
    use_cache: bool = True,
) -> Tuple[Dict[str, Tuple[Dict[str, Any], str, Dict[str, Any]]], Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Scan all active HPM packages providing `flows/*.yaml` (plus optional `flow_packs_dir` override).
    Returns:
      - flows_map: `{flow_id: (flow_dict, raw_yaml, pack_meta)}`
      - categories_map: `{category_id: category_meta}`
      - summaries: `[pack_summary_dict, ...]`
    """
    cache_key = (packages_data_dir, flow_packs_dir)
    now_m = time.monotonic()
    if use_cache:
        with _CACHE_LOCK:
            cached = _FLOW_PACKS_CACHE.get(cache_key)
            if cached and (now_m - cached[0]) < _CACHE_TTL_SEC:
                return copy.deepcopy(cached[1])

    flows_merged: Dict[str, Tuple[Dict[str, Any], str, Dict[str, Any]]] = {}
    cats_merged: Dict[str, Dict[str, Any]] = {}
    summaries: List[Dict[str, Any]] = []
    seen_dirs: set[str] = set()

    # 1. Authoritative scan from HPM PackageRegistry (only active installed packages)
    try:
        from hecos.core.package_manager.registry import PackageRegistry

        reg = PackageRegistry(data_dir=packages_data_dir)
        for rec in reg.list_all():
            if rec.get("status") != "installed":
                continue
            install_path = str(rec.get("install_path") or "").strip()
            if not install_path or not os.path.isdir(install_path):
                continue
            norm = os.path.normcase(os.path.abspath(install_path))
            if norm in seen_dirs:
                continue
            seen_dirs.add(norm)

            pid = str(rec.get("id") or os.path.basename(install_path)).strip()
            pname = str(rec.get("name") or pid).strip()
            pver = str(rec.get("version") or "1.0.0").strip()
            ptype = str(rec.get("type") or "flow_pack").strip()

            fmap, cmap, summ = _scan_single_pack_dir(pid, pname, pver, ptype, install_path)
            if summ:
                flows_merged.update(fmap)
                cats_merged.update(cmap)
                summaries.append(summ)
    except Exception as exc:
        logger.debug(f"[FLOW_PACKS] PackageRegistry scan skipped: {exc}")

    # 2. Optional explicit directory scan (isolated tests or local dev)
    if flow_packs_dir and os.path.isdir(flow_packs_dir):
        for entry_name in sorted(os.listdir(flow_packs_dir)):
            sub = os.path.join(flow_packs_dir, entry_name)
            if not os.path.isdir(sub):
                continue
            norm = os.path.normcase(os.path.abspath(sub))
            if norm in seen_dirs:
                continue
            seen_dirs.add(norm)
            fmap, cmap, summ = _scan_single_pack_dir(entry_name, entry_name, "1.0.0", "flow_pack", sub)
            if summ:
                flows_merged.update(fmap)
                cats_merged.update(cmap)
                summaries.append(summ)

    result = (flows_merged, cats_merged, summaries)
    if use_cache:
        with _CACHE_LOCK:
            _FLOW_PACKS_CACHE[cache_key] = (now_m, copy.deepcopy(result))
    return result


def load_flow_pack_flows_map(
    *,
    packages_data_dir: Optional[str] = None,
    flow_packs_dir: Optional[str] = None,
    use_cache: bool = True,
) -> Dict[str, Tuple[Dict[str, Any], str, Dict[str, Any]]]:
    fmap, _, _ = load_installed_flow_packs(
        packages_data_dir=packages_data_dir,
        flow_packs_dir=flow_packs_dir,
        use_cache=use_cache,
    )
    return fmap


def load_flow_pack_categories(
    *,
    packages_data_dir: Optional[str] = None,
    flow_packs_dir: Optional[str] = None,
    use_cache: bool = True,
) -> Dict[str, Dict[str, Any]]:
    _, cmap, _ = load_installed_flow_packs(
        packages_data_dir=packages_data_dir,
        flow_packs_dir=flow_packs_dir,
        use_cache=use_cache,
    )
    return cmap

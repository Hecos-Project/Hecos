"""
hecos/core/proactive/events/emits_loader.py
Declarative Event Bus contract (`emits`) discovery across:
  1. Active installed HPM packages (`manifest.json` -> `emits`, or `hpkg_manifest.toml` -> `[[emits]]`)
  2. Built-in core modules (`hecos/modules/*/manifest.json` -> `emits`)

Allows any module/package to declare the Event Bus signals it emits without
hardcoding topics in Core. Discovered signals are automatically surfaced in:
  - Proactive Companion (`is_proactive_topic`, `sources_registry`)
  - Hecos Flows (`TRIGGER__event_bus` topic picker)
"""
from __future__ import annotations

import copy
import json
import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger

_CACHE_LOCK = threading.RLock()
_CACHE_TTL_SEC = 15.0
_EMITS_CACHE: Dict[Tuple[Optional[str], Optional[str]], Tuple[float, Dict[str, Dict[str, Any]]]] = {}


def invalidate_manifest_emits_cache() -> None:
    """Clear cached declarative `emits` manifests after HPM install/update/uninstall."""
    with _CACHE_LOCK:
        prev = len(_EMITS_CACHE)
        _EMITS_CACHE.clear()
    logger.debug("PROACTIVE:EMITS", f"Invalidated emits cache (cleared {prev} entries).")


def _normalize_emit_entry(
    raw: Any,
    *,
    pkg_id: str,
    pkg_name: str,
    origin: str,
) -> Optional[Dict[str, Any]]:
    if isinstance(raw, str):
        topic = raw.strip()
        if not topic:
            return None
        return {
            "topic": topic,
            "module": pkg_id.lower(),
            "module_label": pkg_name,
            "label": topic,
            "label_en": topic,
            "label_it": topic,
            "label_es": topic,
            "description": f"Event emitted by {pkg_name}.",
            "severity": "info",
            "payload_fields": [],
            "source_origin": origin,
            "package_id": pkg_id,
        }
    if not isinstance(raw, dict):
        return None
    topic = str(raw.get("topic") or raw.get("id") or "").strip()
    if not topic:
        return None
    mod = str(raw.get("module") or raw.get("category") or pkg_id).strip().lower()
    mod_lbl = str(raw.get("module_label") or pkg_name).strip()
    lbl_en = str(raw.get("label_en") or raw.get("label") or topic).strip()
    sev = str(raw.get("severity") or "info").strip().lower()
    if sev not in ("info", "important", "critical"):
        sev = "info"
    fields = raw.get("payload_fields")
    payload_fields = [str(f).strip() for f in fields if str(f).strip()] if isinstance(fields, list) else []
    return {
        "topic": topic,
        "module": mod,
        "module_label": mod_lbl,
        "label": lbl_en,
        "label_en": lbl_en,
        "label_it": str(raw.get("label_it") or lbl_en).strip(),
        "label_es": str(raw.get("label_es") or lbl_en).strip(),
        "description": str(raw.get("description") or f"Event emitted by {pkg_name}.").strip(),
        "severity": sev,
        "payload_fields": payload_fields,
        "source_origin": origin,
        "package_id": pkg_id,
    }


def _read_emits_from_dir(pkg_dir: str, pkg_id: str, pkg_name: str, origin: str) -> List[Dict[str, Any]]:
    collected: List[Dict[str, Any]] = []
    manifest_json = os.path.join(pkg_dir, "manifest.json")
    if os.path.isfile(manifest_json):
        try:
            with open(manifest_json, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and isinstance(data.get("emits"), list):
                name_eff = str(data.get("name") or pkg_name or pkg_id).strip()
                for item in data["emits"]:
                    norm = _normalize_emit_entry(item, pkg_id=pkg_id, pkg_name=name_eff, origin=origin)
                    if norm:
                        collected.append(norm)
        except Exception as exc:
            logger.debug(f"[PROACTIVE:EMITS] Failed reading '{manifest_json}': {exc}")

    if not collected:
        manifest_toml = os.path.join(pkg_dir, "hpkg_manifest.toml")
        if os.path.isfile(manifest_toml):
            try:
                import tomllib
                with open(manifest_toml, "rb") as fh:
                    tdata = tomllib.load(fh)
                emits_list = tdata.get("emits")
                if isinstance(emits_list, list):
                    name_eff = str(tdata.get("name") or pkg_name or pkg_id).strip()
                    for item in emits_list:
                        norm = _normalize_emit_entry(item, pkg_id=pkg_id, pkg_name=name_eff, origin=origin)
                        if norm:
                            collected.append(norm)
            except Exception as exc:
                logger.debug(f"[PROACTIVE:EMITS] Failed reading '{manifest_toml}': {exc}")
    return collected


def load_installed_manifest_emits(
    *,
    packages_data_dir: Optional[str] = None,
    modules_dir: Optional[str] = None,
    use_cache: bool = True,
) -> Dict[str, Dict[str, Any]]:
    """
    Return `{topic: emit_signal_dict}` discovered from all active HPM packages
    and built-in `hecos/modules/*` manifests declaring `emits`.
    """
    cache_key = (packages_data_dir, modules_dir)
    now_m = time.monotonic()
    if use_cache:
        with _CACHE_LOCK:
            cached = _EMITS_CACHE.get(cache_key)
            if cached and (now_m - cached[0]) < _CACHE_TTL_SEC:
                return copy.deepcopy(cached[1])

    out: Dict[str, Dict[str, Any]] = {}
    seen_dirs: set[str] = set()

    # 1. Active HPM packages from PackageRegistry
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
            for entry in _read_emits_from_dir(install_path, pid, pname, origin="manifest_emits"):
                out[entry["topic"]] = entry
            if any(v.get("package_id") == pid for v in out.values()):
                pkg_topics = [k for k, v in out.items() if v.get("package_id") == pid]
                logger.debug("PROACTIVE:EMITS", f"Package '{pid}' declares {len(pkg_topics)} emit(s): {pkg_topics}")
    except Exception as exc:
        logger.debug(f"[PROACTIVE:EMITS] PackageRegistry scan skipped: {exc}")

    # 2. Built-in core modules (`hecos/modules/*`)
    eff_modules_dir = modules_dir
    if eff_modules_dir is None:
        eff_modules_dir = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "..", "modules")
        )
    if eff_modules_dir and os.path.isdir(eff_modules_dir):
        for entry_name in sorted(os.listdir(eff_modules_dir)):
            sub = os.path.join(eff_modules_dir, entry_name)
            if not os.path.isdir(sub) or entry_name.startswith("_"):
                continue
            norm = os.path.normcase(os.path.abspath(sub))
            if norm in seen_dirs:
                continue
            seen_dirs.add(norm)
            found_mod = _read_emits_from_dir(sub, entry_name, entry_name.replace("_", " ").title(), origin="module_emits")
            if found_mod:
                logger.debug(
                    "PROACTIVE:EMITS",
                    f"Module '{entry_name}' declares {len(found_mod)} emit(s): {[e['topic'] for e in found_mod]}",
                )
            for entry in found_mod:
                out.setdefault(entry["topic"], entry)

    logger.debug("PROACTIVE:EMITS", f"Scan complete: {len(out)} declarative emit topic(s) discovered across {len(seen_dirs)} dir(s).")
    if use_cache:
        with _CACHE_LOCK:
            _EMITS_CACHE[cache_key] = (now_m, copy.deepcopy(out))
    return out

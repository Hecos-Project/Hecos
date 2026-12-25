"""
hecos/core/proactive/presets/dependencies.py
Inspects and resolves HPM dependencies (`required_event_packs`, `required_plugins`)
and regional Emergency Pack recommendations (`recommended_emergency_pack`) before or
when activating a Companion Preset Pack.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from hecos.core.logging import logger
from hecos.core.proactive.events.pack_loader import load_installed_event_packs
from hecos.core.proactive.events.registry import get_merged_event_catalog
from hecos.core.proactive.presets.schema import CompanionPresetPack


def _load_store_catalog_map(hecos_root: str) -> Dict[str, Dict[str, Any]]:
    """
    Locate available HPM packages from cached store JSON files or local Hecos-Packages
    store index so missing dependencies can be offered for 1-click install.
    """
    candidates = [
        os.path.join(hecos_root, "data", "store_cache.json"),
        os.path.abspath(os.path.join(hecos_root, "..", "..", "Hecos-Packages", "store", "index.json")),
        os.path.abspath(os.path.join(hecos_root, "..", "Hecos-Packages", "store", "index.json")),
    ]
    data_dir = os.path.join(hecos_root, "data")
    if os.path.isdir(data_dir):
        for fn in os.listdir(data_dir):
            if fn.startswith("store_cache_") and fn.endswith(".json"):
                candidates.append(os.path.join(data_dir, fn))

    catalog_map: Dict[str, Dict[str, Any]] = {}
    for path in candidates:
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            for pkg in raw.get("packages", []):
                if isinstance(pkg, dict) and pkg.get("id"):
                    pid = str(pkg["id"]).strip()
                    if pid not in catalog_map:
                        catalog_map[pid] = pkg
        except Exception:
            continue
    return catalog_map


def _default_hecos_root() -> str:
    import hecos
    return os.path.dirname(os.path.abspath(hecos.__file__))


def inspect_preset_dependencies(
    pack: CompanionPresetPack,
    *,
    lang: str = "en",
    packages_data_dir: Optional[str] = None,
    event_packs_dir: Optional[str] = None,
    hecos_root: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Check whether all HPM Event Packs, HPM Plugins, and event topics required
    by `pack` are currently installed & active, plus evaluate any regional
    Emergency Pack suggestion.
    """
    root = hecos_root or _default_hecos_root()
    data_dir = packages_data_dir or os.path.join(root, "data")

    installed_map: Dict[str, Dict[str, Any]] = {}
    try:
        from hecos.core.package_manager.registry import PackageRegistry
        reg = PackageRegistry(data_dir=data_dir)
        for rec in reg.list_all():
            if rec.get("status") == "installed":
                installed_map[str(rec.get("id") or "")] = rec
    except Exception as exc:
        logger.debug(f"[PROACTIVE:DEPS] PackageRegistry unavailable: {exc}")

    _, _, loaded_packs = load_installed_event_packs(
        packages_data_dir=data_dir,
        event_packs_dir=event_packs_dir,
    )
    loaded_pack_ids = {str(p.get("pack_id") or "") for p in loaded_packs}

    store_map = _load_store_catalog_map(root)

    missing_event_packs: List[Dict[str, Any]] = []
    req_packs = list(dict.fromkeys(list(getattr(pack, "required_flow_packs", None) or []) + list(pack.required_event_packs or [])))
    for req_fp in req_packs:
        pid = str(req_fp or "").strip()
        if not pid:
            continue
        if pid not in loaded_pack_ids and pid not in installed_map:
            s_entry = store_map.get(pid) or {}
            pkg_kind = str(s_entry.get("type") or "flow_pack")
            missing_event_packs.append({
                "id": pid,
                "kind": pkg_kind,
                "name": s_entry.get("name") or pid,
                "version": s_entry.get("version") or "",
                "description": s_entry.get("description") or "Hecos Flow Pack",
                "download_url": s_entry.get("download_url") or "",
                "installable_from_store": bool(s_entry.get("download_url")),
            })

    missing_plugins: List[Dict[str, Any]] = []
    for req_pl in (pack.required_plugins or []):
        pid = str(req_pl or "").strip()
        if not pid:
            continue
        if pid not in installed_map:
            s_entry = store_map.get(pid) or {}
            missing_plugins.append({
                "id": pid,
                "kind": "plugin",
                "name": s_entry.get("name") or pid,
                "version": s_entry.get("version") or "",
                "description": s_entry.get("description") or "Required Hecos Plugin",
                "download_url": s_entry.get("download_url") or "",
                "installable_from_store": bool(s_entry.get("download_url")),
            })

    # Detect any enabled rule whose event topic does not exist in merged catalog
    merged_cat = get_merged_event_catalog(
        pack.custom_events,
        packages_data_dir=data_dir,
        event_packs_dir=event_packs_dir,
    )
    missing_topics = [
        topic
        for topic, r_cfg in (pack.rules or {}).items()
        if r_cfg.enabled and topic not in merged_cat
    ]

    # Regional Emergency Pack suggestion (if declared and contacts plugin is active)
    emergency_suggestion = None
    rec_em = str(pack.recommended_emergency_pack or "").strip()
    if rec_em:
        try:
            from hecos.hpm.contacts import emergency_packs
            em_lib_id = str(getattr(pack, "recommended_emergency_library", "") or emergency_packs.DEFAULT_EMERGENCY_LIBRARY_ID).strip() or emergency_packs.DEFAULT_EMERGENCY_LIBRARY_ID
            lib_status = emergency_packs.get_emergency_library_status(
                library_id=em_lib_id,
                packages_data_dir=data_dir,
                hecos_root=root,
            )
            resolved_code = (
                emergency_packs.resolve_recommended_pack_for_language(lang, packages_data_dir=data_dir)
                if rec_em.lower() == "auto"
                else rec_em.upper()
            )
            packs = emergency_packs.load_all_emergency_packs(packages_data_dir=data_dir)
            active_info = emergency_packs.get_active_emergency_pack(packages_data_dir=data_dir)
            target_meta = packs.get(resolved_code) or {}
            emergency_suggestion = {
                "recommended_code": resolved_code,
                "flag": target_meta.get("flag", "🌐"),
                "label": target_meta.get("label") or resolved_code,
                "active_country": active_info.get("active_country") or "",
                "active_count": int(active_info.get("active_count") or 0),
                "already_active": active_info.get("active_country") == resolved_code,
                "needs_prompt": int(active_info.get("active_count") or 0) == 0,
                "library_id": lib_status.get("library_id", em_lib_id),
                "library_installed": bool(lib_status.get("library_installed")),
                "library_in_store": bool(lib_status.get("library_in_store")),
                "library_name": lib_status.get("library_name") or "Emergency Numbers Pack",
            }
        except Exception as exc:
            logger.debug(f"[PROACTIVE:DEPS] Emergency pack check skipped: {exc}")

    satisfied = not missing_event_packs and not missing_plugins and not missing_topics
    return {
        "preset_id": pack.id,
        "preset_name": pack.name,
        "satisfied": satisfied,
        "missing_flow_packs": missing_event_packs,
        "missing_event_packs": missing_event_packs,
        "missing_plugins": missing_plugins,
        "missing_topics": missing_topics,
        "emergency_suggestion": emergency_suggestion,
    }


def install_missing_preset_dependencies(
    pack: CompanionPresetPack,
    *,
    hecos_root: Optional[str] = None,
    packages_data_dir: Optional[str] = None,
    allow_unsigned: bool = False,
) -> Dict[str, Any]:
    """
    Install missing `required_event_packs` / `required_plugins` for `pack` from
    local Store `.hpkg` archives or HTTP(S) download URLs via HPM `PackageInstaller`.
    """
    from hecos.core.package_manager.installer import PackageInstaller
    from hecos.core.package_manager.registry import PackageRegistry
    import urllib.request

    root = hecos_root or _default_hecos_root()
    data_dir = packages_data_dir or os.path.join(root, "data")
    reg = PackageRegistry(data_dir=data_dir)
    installer = PackageInstaller(hecos_root=root, registry=reg)
    store_map = _load_store_catalog_map(root)

    report = inspect_preset_dependencies(
        pack,
        hecos_root=root,
        packages_data_dir=data_dir,
    )
    to_install = list(report["missing_plugins"]) + list(report["missing_event_packs"])

    installed_ids: List[str] = []
    failed: List[Dict[str, str]] = []

    for item in to_install:
        pid = item["id"]
        dl_url = str(item.get("download_url") or "").strip()
        s_entry = store_map.get(pid) or {}
        candidate_dirs = ("flow_packs", "event_packs") if item["kind"] in ("flow_pack", "event_pack") else ("plugins",)
        ver = str(s_entry.get("version") or "").strip()

        # Check nearby local Hecos-Packages build output first (offline-friendly & fast)
        local_candidates = []
        if ver:
            for pkg_type_dir in candidate_dirs:
                local_candidates.extend([
                    os.path.abspath(os.path.join(root, "..", "..", "Hecos-Packages", "packages", pkg_type_dir, f"{pid}-{ver}.hpkg")),
                    os.path.abspath(os.path.join(root, "..", "Hecos-Packages", "packages", pkg_type_dir, f"{pid}-{ver}.hpkg")),
                ])
        pkg_bytes = None
        for lc in local_candidates:
            if os.path.isfile(lc):
                with open(lc, "rb") as fh:
                    pkg_bytes = fh.read()
                break

        if pkg_bytes is None and dl_url:
            if os.path.isfile(dl_url):
                with open(dl_url, "rb") as fh:
                    pkg_bytes = fh.read()
            elif dl_url.startswith(("http://", "https://")):
                try:
                    req = urllib.request.Request(dl_url, headers={"User-Agent": "Hecos-HPM/1.5"})
                    with urllib.request.urlopen(req, timeout=30) as resp:
                        pkg_bytes = resp.read()
                except Exception as exc:
                    failed.append({"id": pid, "error": f"Download failed: {exc}"})
                    continue

        if pkg_bytes is None:
            failed.append({"id": pid, "error": f"Package '{pid}' not found in local or remote HPM Store."})
            continue

        res = installer.install_bytes(pkg_bytes, require_signature=not allow_unsigned)
        if res.success:
            installed_ids.append(pid)
        else:
            failed.append({"id": pid, "error": res.error or "Install error"})

    updated_report = inspect_preset_dependencies(
        pack,
        hecos_root=root,
        packages_data_dir=data_dir,
    )
    return {
        "ok": len(failed) == 0,
        "installed": installed_ids,
        "failed": failed,
        "dependency_report": updated_report,
    }

"""
tips_engine.py — Hecos Presenter
================================
Emits official Module Install Quick Guides and rotating Tip of the Day cards
sourced exclusively from currently installed & enabled modules (`[guide]` in
`hpkg_manifest.toml`).
"""
from __future__ import annotations

import json
import os
import random
import time
from typing import Any, Dict, List, Optional

from hecos.core.constants import DATA_DIR
from hecos.core.logging import logger

_STATE_FILE = os.path.join(DATA_DIR, "presenter_tips_state.json")


def _load_tip_state() -> Dict[str, Any]:
    if os.path.isfile(_STATE_FILE):
        try:
            with open(_STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {"seen_ids": [], "last_ts": 0.0, "last_tip_id": ""}


def _save_tip_state(state: Dict[str, Any]) -> None:
    try:
        os.makedirs(os.path.dirname(_STATE_FILE), exist_ok=True)
        tmp = _STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
        os.replace(tmp, _STATE_FILE)
    except Exception as exc:
        logger.debug(f"[Presenter:Tips] Failed to save tip state: {exc}")


def collect_installed_tips(hecos_src: str, cfg_mgr=None) -> List[Dict[str, str]]:
    """Gather official tips & shortcuts from all installed and enabled modules."""
    from hecos.modules.web_ui.routes_packages_helpers import _get_hpm_components
    from hecos.modules.web_ui.routes_packages_manage_info import _resolve_package_and_path

    registry, _, _ = _get_hpm_components(hecos_src)
    system_plugins = (
        cfg_mgr.config.get("plugins", {})
        if (cfg_mgr and hasattr(cfg_mgr, "config") and isinstance(cfg_mgr.config, dict))
        else {}
    ) or {}

    items: List[Dict[str, str]] = []
    for p in registry.list_all():
        pid = str(p.get("id") or "")
        if not pid or p.get("status") in ("disabled", "broken"):
            continue
        _, _, manifest = _resolve_package_and_path(hecos_src, pid)
        pkg_tag = str(manifest.get("tag") or pid.upper())
        if pkg_tag in system_plugins and system_plugins[pkg_tag].get("enabled") is False:
            continue

        guide_raw = manifest.get("guide") if isinstance(manifest.get("guide"), dict) else {}
        name = str(manifest.get("name") or p.get("name") or pid)
        for idx, tip in enumerate(guide_raw.get("tips") or []):
            t = str(tip or "").strip()
            if t:
                items.append({
                    "id": f"{pid}:tip:{idx}",
                    "package_id": pid,
                    "module_name": name,
                    "kind": "tip",
                    "text": t,
                })
        for idx, sc in enumerate(guide_raw.get("shortcuts") or []):
            s = str(sc or "").strip()
            if s:
                items.append({
                    "id": f"{pid}:shortcut:{idx}",
                    "package_id": pid,
                    "module_name": name,
                    "kind": "shortcut",
                    "text": f"Shortcut: {s}",
                })

    # Include official tips & shortcuts from enabled built-in Core System modules
    try:
        from hecos.core.system.builtin_core_guides import list_builtin_core_entries
        for c_entry in list_builtin_core_entries():
            cid = c_entry["id"]
            ctag = str(c_entry.get("tag") or cid.upper())
            if ctag in system_plugins and system_plugins[ctag].get("enabled") is False:
                continue
            g = c_entry.get("guide") or {}
            cname = c_entry["name"]
            for idx, tip in enumerate(g.get("tips") or []):
                t = str(tip or "").strip()
                if t:
                    items.append({
                        "id": f"core:{cid}:tip:{idx}",
                        "package_id": cid,
                        "module_name": cname,
                        "kind": "tip",
                        "text": t,
                    })
            for idx, sc in enumerate(g.get("shortcuts") or []):
                s = str(sc or "").strip()
                if s:
                    items.append({
                        "id": f"core:{cid}:shortcut:{idx}",
                        "package_id": cid,
                        "module_name": cname,
                        "kind": "shortcut",
                        "text": f"Shortcut: {s}",
                    })
    except Exception:
        pass

    return items


def emit_package_install_guide(
    pkg_id: str,
    manifest: Optional[Dict[str, Any]] = None,
    is_update: bool = False,
    hecos_src: Optional[str] = None,
) -> bool:
    """Broadcast an official Quick Guide summary into Presenter after package install/update."""
    try:
        from .config.store import load_presenter_config
        from .feed import add_feed_entry

        cfg = load_presenter_config()
        if not cfg.enabled or not getattr(cfg, "install_guide_announcements", True):
            return False

        mf = dict(manifest or {})
        if hecos_src and not mf.get("guide"):
            from hecos.modules.web_ui.routes_packages_manage_info import _resolve_package_and_path
            _, _, disk_mf = _resolve_package_and_path(hecos_src, pkg_id)
            if disk_mf:
                mf.update(disk_mf)

        name = str(mf.get("name") or pkg_id)
        version = str(mf.get("version") or "").strip()
        ver_str = f" v{version}" if version else ""
        verb = "updated" if is_update else "installed"

        guide = mf.get("guide") if isinstance(mf.get("guide"), dict) else {}
        shortcuts = [str(x).strip() for x in (guide.get("shortcuts") or []) if str(x).strip()]
        tips = [str(x).strip() for x in (guide.get("tips") or []) if str(x).strip()]
        voices = [str(x).strip() for x in (guide.get("voice_examples") or []) if str(x).strip()]

        parts = [f"📦 {name}{ver_str} {verb}."]
        if shortcuts:
            parts.append(f"Shortcut: {shortcuts[0]}.")
        if tips:
            parts.append(tips[0])
        elif voices:
            parts.append(f'Try saying: "{voices[0]}".')
        else:
            desc = str(mf.get("description") or "").strip()
            if desc:
                parts.append(desc)
        parts.append("Open Package Library → Read Docs for the full documentation.")

        msg = " ".join(parts)
        return bool(add_feed_entry("module_guide", msg, session_id=None, persist=cfg.feed.persist))
    except Exception as exc:
        logger.debug(f"[Presenter:Tips] emit_package_install_guide skipped: {exc}")
        return False


def emit_tip_of_day(
    hecos_src: str,
    cfg_mgr=None,
    session_id: Optional[str] = None,
    check_due: bool = False,
) -> Dict[str, Any]:
    """
    Pick the next unseen official tip from installed/enabled modules and emit it to Presenter.
    When `check_due=True`, respects `tip_of_day_enabled` and `tip_of_day_interval_hours`.
    """
    from .config.store import load_presenter_config
    from .feed import add_feed_entry

    cfg = load_presenter_config()
    if check_due:
        if not cfg.enabled or not getattr(cfg, "tip_of_day_enabled", True):
            return {"ok": True, "emitted": False, "reason": "disabled"}

    state = _load_tip_state()
    now = time.time()
    interval_sec = max(3600, int(getattr(cfg, "tip_of_day_interval_hours", 24) or 24) * 3600)
    if check_due and (now - float(state.get("last_ts", 0.0))) < interval_sec:
        return {"ok": True, "emitted": False, "reason": "not_due"}

    pool = collect_installed_tips(hecos_src, cfg_mgr=cfg_mgr)
    if not pool:
        return {"ok": True, "emitted": False, "reason": "no_tips"}

    seen = set(state.get("seen_ids") or [])
    unseen = [item for item in pool if item["id"] not in seen]
    if not unseen:
        seen.clear()
        last_id = state.get("last_tip_id", "")
        unseen = [item for item in pool if item["id"] != last_id] or pool

    chosen = random.choice(unseen)
    seen.add(chosen["id"])
    state["seen_ids"] = list(seen)
    state["last_ts"] = now
    state["last_tip_id"] = chosen["id"]
    _save_tip_state(state)

    msg = f"💡 Tip of the Day — {chosen['module_name']}: {chosen['text']}"
    emitted = bool(
        add_feed_entry(
            "tip_of_day",
            msg,
            session_id=session_id,
            persist=cfg.feed.persist,
            force=not check_due,
        )
    )
    return {"ok": True, "emitted": emitted, "tip": chosen}

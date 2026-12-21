"""Canonical paths, plugin activation guards, and shared prompt-config resolvers."""

from __future__ import annotations

import json
import os
from typing import Optional, Set, Tuple

HECOS_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
REGISTRY_PATH = os.path.join(HECOS_DIR, "core", "registry.json")
PERSONAS_DIR = os.path.join(HECOS_DIR, "personas")
CORE_DIR = os.path.join(HECOS_DIR, "core")


def resolve_personality_name(config: dict | None) -> str:
    """Resolve the active persona directory name without the `.yaml` suffix."""
    cfg = config or {}
    raw_pname = (
        (cfg.get("ai") or {}).get("active_personality")
        or (cfg.get("persona") or {}).get("soul_file")
        or "Hecos_System_Soul"
    )
    if not isinstance(raw_pname, str):
        raw_pname = "Hecos_System_Soul"
    return raw_pname.replace(".yaml", "").strip() or "Hecos_System_Soul"


def parse_custom_allowed_tags(config: dict | None) -> Tuple[str, Optional[Set[str]]]:
    """Parse payload_control granular tool filters into `(sel_mode, allowed_tags_or_None)`."""
    p_ctrl = (config.get("payload_control") or {}) if isinstance(config, dict) else {}
    sel_mode = str(p_ctrl.get("tool_selection_mode") or "all").strip().lower()
    if sel_mode != "custom":
        return sel_mode, None
    custom_allowed_tags: Set[str] = set()
    for item in (p_ctrl.get("selected_tools") or []):
        s = str(item).strip()
        if not s:
            continue
        custom_allowed_tags.add(s.split("__", 1)[0].upper() if "__" in s else s.upper())
    return sel_mode, custom_allowed_tags


def get_active_tags_safe() -> list:
    """Safely return the currently loaded module tags without raising on startup."""
    try:
        from hecos.core.system.module_loader import get_active_tags
        return get_active_tags() or []
    except Exception:
        return []


def is_image_gen_plugin_active() -> bool:
    """Return True if the IMAGE_GEN plugin is currently installed and active."""
    try:
        active_tags = [t.upper() for t in get_active_tags_safe()]
        if "IMAGE_GEN" in active_tags:
            return True
    except Exception:
        pass
    try:
        if os.path.exists(REGISTRY_PATH):
            with open(REGISTRY_PATH, "r", encoding="utf-8") as f:
                db = json.load(f) or {}
            return "IMAGE_GEN" in {k.upper() for k in db.keys()}
    except Exception:
        pass
    return False

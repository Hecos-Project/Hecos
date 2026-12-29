"""
hecos/core/ui_icons.py
Single source of truth reader for Hecos canonical icons & semantic colors.
Backed by `hecos/config/icon_map.json` (documented in `docs_ai/ICON_MAP.md`).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict

_ICON_MAP_PATH = Path(__file__).resolve().parent.parent / "config" / "icon_map.json"
_FA_TOKEN_RE = re.compile(r"((?:fa[srbl]|fa)\s+)?(fa-[a-z0-9-]+)", re.I)


@lru_cache(maxsize=1)
def load_icon_map() -> Dict[str, Any]:
    """Load the canonical icon map JSON once (cached)."""
    try:
        return json.loads(_ICON_MAP_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"reserved": {}, "concepts": {}, "colors": {}, "emoji_to_fa": {}}


def fa_color(fa_name: str, default: str = "#94a3b8") -> str:
    """Return canonical hex color for a FontAwesome icon token (e.g. 'fa-terminal')."""
    m = re.search(r"(fa-[a-z0-9-]+)", str(fa_name or ""), re.I)
    if not m:
        return default
    return str(load_icon_map().get("colors", {}).get(m.group(1).lower(), default))


def emoji_to_fa(raw: str, default: str = "fas fa-terminal") -> str:
    """Map a legacy emoji or FA string to canonical FontAwesome 6 class (never reuses fa-bolt)."""
    data = load_icon_map()
    e2f = data.get("emoji_to_fa", {})
    txt = str(raw or "").strip()
    if not txt:
        return default
    if "ðŸ" in txt:
        return "fas fa-image"
    if txt in e2f:
        return str(e2f[txt])
    stripped = txt.replace("\ufe0f", "")
    if stripped in e2f:
        return str(e2f[stripped])
    m = _FA_TOKEN_RE.search(txt)
    if m:
        style = (m.group(1) or "fas ").strip()
        name = m.group(2).lower()
        if name == "fa-bolt":
            name = "fa-terminal"
        return f"{style} {name}"
    return default


def format_icon_html(raw_icon: str, *, plain: bool = False, width: str = "16px") -> str:
    """Render any icon as colored FontAwesome 6 HTML (Web UI) or plain bullet (CLI)."""
    if plain:
        return "•"
    cls = emoji_to_fa(raw_icon)
    col = fa_color(cls, default="#00f3ff" if "fa-terminal" in cls else "#94a3b8")
    return f'<i class="{cls}" style="color:{col};width:{width};text-align:center;" aria-hidden="true"></i>'

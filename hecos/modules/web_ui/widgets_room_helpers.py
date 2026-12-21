"""
widgets_room_helpers.py
Control Room page normalization, manifest resolution, and persistence helpers.
"""
import re
import unicodedata
import uuid
from flask import jsonify, request, make_response, render_template
from flask_login import login_required

from .routes_widgets_api import invalidate_widgets_cache

_ICON_RE = re.compile(r"^fa-[a-z0-9-]+$")
_DEFAULT_PAGE_ICON = "fa-layer-group"
_DEFAULT_PAGE_ID = "main"
_DEFAULT_PAGE_NAME = "Main"
_MAX_PAGE_NAME_LEN = 32


def _as_dict(obj):
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return dict(obj)
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "__dict__"):
        return dict(obj.__dict__)
    return {}


def _sanitize_icon(icon) -> str:
    if isinstance(icon, str):
        cleaned = icon.strip()
        if cleaned.startswith("fas "):
            cleaned = cleaned[4:].strip()
        if _ICON_RE.match(cleaned):
            return cleaned
    return _DEFAULT_PAGE_ICON


def _sanitize_name(name) -> str:
    if not isinstance(name, str):
        return ""
    return " ".join(name.strip().split())[:_MAX_PAGE_NAME_LEN]


def _dedup_ids(items) -> list:
    if not isinstance(items, list):
        return []
    seen = set()
    out = []
    for item in items:
        if isinstance(item, str):
            val = item.strip()
            if val and val not in seen:
                seen.add(val)
                out.append(val)
    return out


def _make_page_id(name: str, existing_ids: set) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_name.lower()).strip("_")[:24]
    if not slug:
        slug = "page"
    candidate = slug
    idx = 2
    while candidate in existing_ids:
        candidate = f"{slug}_{idx}"
        idx += 1
        if idx > 999:
            candidate = f"page_{uuid.uuid4().hex[:6]}"
            break
    return candidate


from hecos.core.system.extension_loader import (
    resolve_widget_display_text,
    resolve_widget_icon,
    get_widget_slots,
)


def _resolve_widget_display_name(raw_name, ext_id: str) -> str:
    """Resolve raw manifest display_name (which may be an i18n key) into a clean human label."""
    return resolve_widget_display_text(raw_name, ext_id)


def _resolve_widget_icon(raw_icon, ext_id: str = "") -> str:
    return resolve_widget_icon(raw_icon)


def _extract_widget_prefs(cfg: dict, ext_id: str) -> dict:
    raw = cfg.get("widgets", {}).get("per_widget", {}).get(ext_id)
    return _as_dict(raw)


def _base_widget_id(ext_id: str) -> str:
    return str(ext_id or "").split("__", 1)[0]


def _find_base_manifest(base_id: str, active_map: dict):
    """Find manifest directly by base_id or by declared `legacy_aliases` in active manifests."""
    if not base_id or not active_map:
        return None, None
    if base_id in active_map:
        return base_id, active_map[base_id]
    for wid, manifest in active_map.items():
        aliases = manifest.get("legacy_aliases") or []
        if isinstance(aliases, (list, tuple)) and base_id in aliases:
            return wid, manifest
    return None, None


def _collect_slots_by_widget(active_map: dict) -> dict:
    """Ask registered slot providers for dynamic instances of multi-instance widgets."""
    slots_map = {}
    for wid, manifest in (active_map or {}).items():
        if manifest.get("multi_instance"):
            slots = get_widget_slots(wid)
            if slots:
                slots_map[wid] = slots
    return slots_map


def _extract_slot_number(ext_id: str, resolved_base: str, slot_prefix: str) -> int:
    if "__" not in str(ext_id or ""):
        return 1
    suffix = str(ext_id).split("__", 1)[1]
    escaped_prefix = re.escape(slot_prefix or "slot")
    m = re.match(rf"^{escaped_prefix}[_-]?(\d+)(?:$|[_-])", suffix, re.IGNORECASE)
    if m:
        try:
            return max(1, int(m.group(1)))
        except Exception:
            pass
    return 0


def _resolve_slot_identity(ext_id: str, manifest: dict, cfg: dict = None, slots_by_id: dict = None) -> dict:
    """Resolve auto-assigned slot number, badge code (e.g. CAM-01), and custom/default display name."""
    cfg = cfg or {}
    manifest = manifest or {}
    base_id = str(manifest.get("base_extension_id") or manifest.get("extension_id") or _base_widget_id(ext_id))
    slot_prefix = str(manifest.get("slot_prefix") or "slot").strip() or "slot"
    code_prefix = str(manifest.get("slot_code_prefix") or "SLOT").strip().upper() or "SLOT"
    slot_label = str(manifest.get("slot_label") or _resolve_widget_display_name(manifest.get("display_name"), base_id)).strip()
    widget_title = _resolve_widget_display_name(manifest.get("display_name"), base_id)

    prefs = _extract_widget_prefs(cfg, ext_id)
    custom_name = str(prefs.get("display_name") or "").strip()

    slot_num = 0
    raw_num = prefs.get("cam_number") if prefs.get("cam_number") is not None else prefs.get("slot_number")
    if isinstance(raw_num, int) and raw_num > 0:
        slot_num = raw_num
    elif isinstance(raw_num, str) and raw_num.isdigit() and int(raw_num) > 0:
        slot_num = int(raw_num)

    if not slot_num:
        slot_num = _extract_slot_number(ext_id, base_id, slot_prefix)

    slots = slots_by_id if slots_by_id is not None else get_widget_slots(base_id)
    suffix = str(ext_id).split("__", 1)[1] if "__" in str(ext_id or "") else ""
    slot_info = slots.get(suffix) if (suffix and isinstance(slots, dict)) else None

    if not slot_num:
        if suffix and isinstance(slots, dict) and suffix in slots:
            ordered_ids = sorted(slots.keys())
            slot_num = 2 + ordered_ids.index(suffix)
        else:
            per_widget = (cfg.get("widgets", {}) or {}).get("per_widget", {}) or {}
            extra_slots = sorted(
                wid for wid in per_widget.keys()
                if "__" in str(wid) and _base_widget_id(wid) in (base_id, *(manifest.get("legacy_aliases") or []))
            )
            slot_num = (2 + extra_slots.index(ext_id)) if ext_id in extra_slots else 2

    slot_code = f"{code_prefix}-{slot_num:02d}"
    if isinstance(slot_info, dict) and slot_info.get("name"):
        default_name = str(slot_info.get("name")).strip()
    elif "__" not in str(ext_id or ""):
        default_name = f"{slot_label} 1"
    elif suffix and not re.match(rf"^{re.escape(slot_prefix)}[_-]?\d+", suffix, re.IGNORECASE):
        default_name = suffix.replace("_", " ").title()
    else:
        default_name = f"{slot_label} {slot_num}"

    preselect = str(slot_info.get("preselect") or "") if isinstance(slot_info, dict) else ""
    return {
        "cam_number": slot_num,
        "cam_code": slot_code,
        "default_name": default_name,
        "display_name": custom_name or default_name,
        "widget_title": widget_title,
        "preselect": preselect,
        "is_custom_name": bool(custom_name),
    }


def _resolve_widget_manifest(ext_id: str, active_map: dict, slots_by_id: dict = None, cfg: dict = None) -> dict:
    base_id = _base_widget_id(ext_id)
    resolved_base, base_manifest = _find_base_manifest(base_id, active_map)

    if ext_id in active_map:
        manifest = dict(active_map[ext_id])
        if manifest.get("multi_instance"):
            eff_slots = slots_by_id
            if eff_slots is not None and resolved_base in eff_slots and isinstance(eff_slots[resolved_base], dict):
                first_v = next(iter(eff_slots[resolved_base].values()), None)
                if isinstance(first_v, dict) and ("name" in first_v or "id" in first_v):
                    eff_slots = eff_slots[resolved_base]
            ident = _resolve_slot_identity(ext_id, manifest, cfg=cfg, slots_by_id=eff_slots)
            manifest.update({
                "display_name": ident["widget_title"],
                "cam_display_name": ident["display_name"],
                "cam_number": ident["cam_number"],
                "cam_code": ident["cam_code"],
            })
        return manifest

    if resolved_base and base_manifest and base_manifest.get("multi_instance") and ("__" in str(ext_id)):
        eff_slots = slots_by_id
        if eff_slots is not None and resolved_base in eff_slots and isinstance(eff_slots[resolved_base], dict):
            first_v = next(iter(eff_slots[resolved_base].values()), None)
            if isinstance(first_v, dict) and ("name" in first_v or "id" in first_v):
                eff_slots = eff_slots[resolved_base]
        ident = _resolve_slot_identity(ext_id, base_manifest, cfg=cfg, slots_by_id=eff_slots)
        return {
            **base_manifest,
            "extension_id": ext_id,
            "base_extension_id": resolved_base,
            "display_name": ident["widget_title"],
            "cam_display_name": ident["display_name"],
            "cam_number": ident["cam_number"],
            "cam_code": ident["cam_code"],
            "description": f"{ident['widget_title']} ({ident['cam_code']} · {ident['display_name']})",
            "preselect_camera": ident["preselect"],
        }
    return None


def _enrich_room_widget(w: dict, cfg: dict) -> dict:
    ext_id = w.get("extension_id", "?")
    base_id = str(w.get("base_extension_id") or _base_widget_id(ext_id))
    prefs = _extract_widget_prefs(cfg, ext_id)
    room_span = prefs.get("room_span", prefs.get("sidebar_span", prefs.get("standalone_span", w.get("room_span", 1))))
    if room_span not in (1, 2):
        room_span = 1
    room_height = prefs.get("room_height", prefs.get("sidebar_height", prefs.get("standalone_height", w.get("room_height", None))))
    room_theme = prefs.get("theme", w.get("theme", "default"))
    if hasattr(room_theme, "value"):
        room_theme = room_theme.value
    bg_color = prefs.get("bg_color", w.get("bg_color", ""))
    bg_image = prefs.get("bg_image", w.get("bg_image", ""))
    custom_disp = str(prefs.get("display_name") or "").strip()
    is_multi = bool(w.get("multi_instance"))
    out = {
        **w,
        "display_name": (_resolve_widget_display_name(w.get("display_name"), base_id) if is_multi else (custom_disp or _resolve_widget_display_name(w.get("display_name"), base_id))),
        "icon": _resolve_widget_icon(w.get("icon"), base_id),
        "room_visible": True,
        "room_span": room_span,
        "room_height": room_height,
        "theme": room_theme or "default",
        "bg_color": bg_color or "",
        "bg_image": bg_image or "",
    }
    if is_multi:
        ident = _resolve_slot_identity(ext_id, w, cfg=cfg)
        out["cam_number"] = ident["cam_number"]
        out["cam_code"] = ident["cam_code"]
        out["cam_display_name"] = ident["display_name"]
        out["display_name"] = ident["widget_title"]
    return out


def _load_or_init_pages(cfg: dict, all_widgets: list, config_manager, _save_config, auto_persist: bool = True) -> list:
    """
    Loads unified Control Room pages from widgets.room_pages.
    Transparently auto-migrates existing single-page room_layout/visible widgets
    into Page 1 ("Main") on first access, and auto-places newly installed
    unconfigured widgets onto Page 1.
    """
    widgets_cfg = cfg.get("widgets", {}) or {}
    raw_pages = widgets_cfg.get("room_pages") or []
    per_widget = widgets_cfg.get("per_widget", {}) or {}

    pages = []
    seen_page_ids = set()
    for rp in raw_pages:
        pd = _as_dict(rp)
        pid = str(pd.get("id") or "").strip()
        pname = _sanitize_name(pd.get("name") or "")
        if not pid or pid in seen_page_ids:
            continue
        if not pname:
            pname = pid.capitalize()
        seen_page_ids.add(pid)
        pages.append({
            "id": pid,
            "name": pname,
            "icon": _sanitize_icon(pd.get("icon")),
            "widgets": _dedup_ids(pd.get("widgets") or []),
        })

    dirty = False

    if not pages:
        # First-time migration from legacy single-page Control Room
        legacy_layout = widgets_cfg.get("room_layout") or widgets_cfg.get("home_layout") or []
        order_map = {eid: i for i, eid in enumerate(legacy_layout)}

        visible_widgets = []
        for w in all_widgets:
            ext_id = w.get("extension_id")
            if not ext_id or not w.get("enabled", True) or not w.get("plugin_active", True):
                continue
            prefs = _extract_widget_prefs(cfg, ext_id)
            room_visible = prefs.get("room_visible", prefs.get("sidebar_visible", w.get("room_visible", False)))
            if room_visible:
                visible_widgets.append(ext_id)

        if order_map:
            visible_widgets.sort(key=lambda eid: order_map.get(eid, 9999))

        pages = [{
            "id": _DEFAULT_PAGE_ID,
            "name": _DEFAULT_PAGE_NAME,
            "icon": _DEFAULT_PAGE_ICON,
            "widgets": _dedup_ids(visible_widgets),
        }]
        dirty = True
    else:
        # Auto-place newly installed HPM widgets that have never been explicitly
        # configured in per_widget and are not yet assigned to any page.
        assigned_ids = {wid for p in pages for wid in p["widgets"]}
        for w in all_widgets:
            ext_id = w.get("extension_id")
            if not ext_id or ext_id in assigned_ids:
                continue
            if not w.get("enabled", True) or not w.get("plugin_active", True):
                continue
            if ext_id not in per_widget and w.get("room_visible", True) and not w.get("visible", False):
                pages[0]["widgets"].append(ext_id)
                assigned_ids.add(ext_id)
                dirty = True

    if dirty and auto_persist and config_manager:
        config_manager.set(pages, "widgets", "room_pages")
        if pages:
            config_manager.set(list(pages[0]["widgets"]), "widgets", "room_layout")
        _save_config()

    return pages


def _persist_pages(pages: list, config_manager, _save_config, affected_widget_ids=None) -> bool:
    """
    Saves room_pages, keeps legacy room_layout in sync with page 0, and
    reconciles per_widget[wid].room_visible (and Sidebar XOR when added).
    """
    res = config_manager.set(pages, "widgets", "room_pages")
    if not res:
        return False

    if pages:
        config_manager.set(list(pages[0]["widgets"]), "widgets", "room_layout")

    if affected_widget_ids:
        all_assigned = {wid for p in pages for wid in p["widgets"]}
        for wid in _dedup_ids(list(affected_widget_ids)):
            in_room = wid in all_assigned
            config_manager.set(in_room, "widgets", "per_widget", wid, "room_visible")
            if in_room:
                config_manager.set(False, "widgets", "per_widget", wid, "visible")

    ok = _save_config()
    invalidate_widgets_cache()
    return bool(ok)


def _serialize_pages(pages: list, active_map: dict, cams_by_id: dict = None) -> list:
    out = []
    for p in pages:
        active_wids = [
            wid for wid in p["widgets"]
            if (wid in active_map) or (_resolve_widget_manifest(wid, active_map, cams_by_id) is not None)
        ]
        out.append({
            "id": p["id"],
            "name": p["name"],
            "icon": p["icon"],
            "widgets": list(p["widgets"]),
            "active_widgets": active_wids,
            "count": len(active_wids),
        })
    return out

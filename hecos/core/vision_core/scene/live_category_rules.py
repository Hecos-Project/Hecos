"""
hecos/core/vision_core/scene/live_category_rules.py
Modular, user-configurable Live Vision category rules:
- Built-in defaults for all 10 standard categories (neutral, general-purpose).
- Supports custom user-defined categories with slug, label, priority (1..10),
  directive text injected directly into the VLM prompt, base cooldown,
  enabled toggle, and optional global-cooldown bypass.
- Backward compatible with legacy `category_cooldowns` and `custom_categories`.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

DEFAULT_CATEGORY_RULES: Dict[str, Dict[str, Any]] = {
    "alert": {
        "label": "Safety Alert",
        "enabled": True,
        "priority": 10,
        "cooldown_sec": 30,
        "bypass_global_cooldown": True,
        "tags": ["safety"],
        "directive": "Smoke, spills, hazards, falls, or unexpected safety issues in frame.",
    },
    "person_entered": {
        "label": "Person Entered",
        "enabled": True,
        "priority": 8,
        "cooldown_sec": 300,
        "bypass_global_cooldown": False,
        "tags": ["people", "safety"],
        "directive": "Someone new entering, approaching, or leaving the camera view.",
    },
    "object_shown": {
        "label": "Object Shown",
        "enabled": True,
        "priority": 7,
        "cooldown_sec": 60,
        "bypass_global_cooldown": False,
        "tags": ["objects"],
        "directive": "Objects intentionally picked up, held toward the camera, or placed prominently in view.",
    },
    "gesture": {
        "label": "Gesture",
        "enabled": True,
        "priority": 6,
        "cooldown_sec": 60,
        "bypass_global_cooldown": False,
        "tags": ["people", "gestures"],
        "directive": "Clear hand gestures (waving, thumbs up, peace sign, pointing, signaling).",
    },
    "appearance": {
        "label": "Appearance / Attire",
        "enabled": True,
        "priority": 6,
        "cooldown_sec": 180,
        "bypass_global_cooldown": False,
        "tags": ["people", "appearance"],
        "directive": "Visible clothing, outfit changes, accessories, posture, or state of dress stated directly and factually.",
    },
    "pet": {
        "label": "Pet",
        "enabled": True,
        "priority": 5,
        "cooldown_sec": 600,
        "bypass_global_cooldown": False,
        "tags": ["pets"],
        "directive": "Pets appearing, moving, sleeping, or interacting in the frame.",
    },
    "eating": {
        "label": "Eating",
        "enabled": True,
        "priority": 5,
        "cooldown_sec": 2700,
        "bypass_global_cooldown": False,
        "tags": ["activity"],
        "directive": "Starting or having a meal or snack.",
    },
    "drinking": {
        "label": "Drinking",
        "enabled": True,
        "priority": 4,
        "cooldown_sec": 1800,
        "bypass_global_cooldown": False,
        "tags": ["activity"],
        "directive": "Drinking water, coffee, tea, or another beverage.",
    },
    "activity_change": {
        "label": "Activity Change",
        "enabled": True,
        "priority": 4,
        "cooldown_sec": 420,
        "bypass_global_cooldown": False,
        "tags": ["activity"],
        "directive": "Noticeable shift in what the person is doing (working, stretching, standing up, resting).",
    },
    "environment": {
        "label": "Environment",
        "enabled": True,
        "priority": 2,
        "cooldown_sec": 900,
        "bypass_global_cooldown": False,
        "tags": ["environment"],
        "directive": "General lighting, room, or background changes when nothing more specific applies.",
    },
}


def sanitize_category_slug(raw: str) -> str:
    """Normalize a category name into a safe lowercase snake_case slug."""
    slug = re.sub(r"[^a-z0-9_]+", "_", str(raw or "").strip().lower()).strip("_")
    return slug[:40]


def sanitize_tag_slug(raw: str) -> str:
    """Normalize a tag/group name into a safe lowercase snake_case slug."""
    slug = re.sub(r"[^a-z0-9_-]+", "_", str(raw or "").strip().lower()).strip("_-")
    return slug[:32]


def normalize_tags_list(raw_tags: Any) -> List[str]:
    """Deduplicate and sanitize an iterable of tag strings while preserving order."""
    if not isinstance(raw_tags, (list, tuple, set)):
        return []
    out: List[str] = []
    seen = set()
    for raw in raw_tags:
        slug = sanitize_tag_slug(str(raw or ""))
        if slug and slug not in seen:
            seen.add(slug)
            out.append(slug)
    return out


def _humanize_slug(slug: str) -> str:
    return " ".join(part.capitalize() for part in slug.split("_") if part) or slug


def _rule_to_dict(rule: Any) -> Dict[str, Any]:
    if hasattr(rule, "model_dump"):
        return dict(rule.model_dump(mode="json"))
    if isinstance(rule, dict):
        return dict(rule)
    return {}


def resolve_effective_category_rules(live_cfg: Any) -> List[Dict[str, Any]]:
    """
    Merge built-in category defaults with legacy `category_cooldowns`,
    `custom_categories`, and structured `category_rules` from `live_cfg`.
    Returns list sorted by descending priority, then slug.
    """
    legacy_cds = dict(getattr(live_cfg, "category_cooldowns", None) or {})
    legacy_customs = list(getattr(live_cfg, "custom_categories", None) or [])
    raw_rules = dict(getattr(live_cfg, "category_rules", None) or {})

    merged: Dict[str, Dict[str, Any]] = {}

    for slug, base in DEFAULT_CATEGORY_RULES.items():
        cd_val = legacy_cds.get(slug, base["cooldown_sec"])
        try:
            cd_int = max(0, int(cd_val))
        except (TypeError, ValueError):
            cd_int = int(base["cooldown_sec"])
        merged[slug] = {
            "id": slug,
            "label": base["label"],
            "enabled": bool(base["enabled"]),
            "priority": int(base["priority"]),
            "cooldown_sec": cd_int,
            "bypass_global_cooldown": bool(base["bypass_global_cooldown"]),
            "directive": str(base["directive"]),
            "tags": list(base.get("tags") or []),
            "is_builtin": True,
        }

    for raw_slug in legacy_customs:
        slug = sanitize_category_slug(raw_slug)
        if not slug or slug == "none" or slug in merged:
            continue
        cd_val = legacy_cds.get(slug, 120)
        try:
            cd_int = max(0, int(cd_val))
        except (TypeError, ValueError):
            cd_int = 120
        merged[slug] = {
            "id": slug,
            "label": _humanize_slug(slug),
            "enabled": True,
            "priority": 5,
            "cooldown_sec": cd_int,
            "bypass_global_cooldown": False,
            "directive": "",
            "tags": [],
            "is_builtin": False,
        }

    for raw_key, raw_obj in raw_rules.items():
        slug = sanitize_category_slug(raw_key)
        if not slug or slug == "none":
            continue
        data = _rule_to_dict(raw_obj)
        base_entry = merged.get(slug)
        if base_entry is None:
            is_builtin = slug in DEFAULT_CATEGORY_RULES
            try:
                cd_int = max(0, int(data.get("cooldown_sec", legacy_cds.get(slug, 120))))
            except (TypeError, ValueError):
                cd_int = 120
            try:
                prio = max(1, min(10, int(data.get("priority", 5))))
            except (TypeError, ValueError):
                prio = 5
            merged[slug] = {
                "id": slug,
                "label": str(data.get("label") or "").strip()[:60] or _humanize_slug(slug),
                "enabled": bool(data.get("enabled", True)),
                "priority": prio,
                "cooldown_sec": cd_int,
                "bypass_global_cooldown": bool(data.get("bypass_global_cooldown", False)),
                "directive": str(data.get("directive") or "").strip()[:600],
                "tags": normalize_tags_list(data.get("tags")),
                "is_builtin": is_builtin,
            }
        else:
            if data.get("label"):
                base_entry["label"] = str(data["label"]).strip()[:60]
            if "enabled" in data and data["enabled"] is not None:
                base_entry["enabled"] = bool(data["enabled"])
            if "priority" in data and data["priority"] is not None:
                try:
                    base_entry["priority"] = max(1, min(10, int(data["priority"])))
                except (TypeError, ValueError):
                    pass
            if "cooldown_sec" in data and data["cooldown_sec"] is not None:
                try:
                    base_entry["cooldown_sec"] = max(0, int(data["cooldown_sec"]))
                except (TypeError, ValueError):
                    pass
            if "bypass_global_cooldown" in data and data["bypass_global_cooldown"] is not None:
                base_entry["bypass_global_cooldown"] = bool(data["bypass_global_cooldown"])
            if "directive" in data and data["directive"] is not None:
                base_entry["directive"] = str(data["directive"]).strip()[:600]
            if "tags" in data and data["tags"] is not None:
                base_entry["tags"] = normalize_tags_list(data.get("tags"))

    ordered = list(merged.values())
    ordered.sort(key=lambda r: (-int(r["priority"]), str(r["id"])))
    return ordered


def collect_effective_tags(live_cfg: Any) -> List[str]:
    """Return deduplicated sorted tags from `live_cfg.category_tags` plus all resolved category rules."""
    seen = set()
    tags: List[str] = []
    for raw in list(getattr(live_cfg, "category_tags", None) or []):
        slug = sanitize_tag_slug(raw)
        if slug and slug not in seen:
            seen.add(slug)
            tags.append(slug)
    for rule in resolve_effective_category_rules(live_cfg):
        for raw in rule.get("tags") or []:
            slug = sanitize_tag_slug(raw)
            if slug and slug not in seen:
                seen.add(slug)
                tags.append(slug)
    return sorted(tags)


def get_effective_category_map(live_cfg: Any) -> Dict[str, Dict[str, Any]]:
    return {r["id"]: r for r in resolve_effective_category_rules(live_cfg)}


def get_allowed_category_slugs(live_cfg: Any) -> List[str]:
    """Return enabled category slugs ordered by priority descending, plus `none`."""
    rules = resolve_effective_category_rules(live_cfg)
    slugs = [r["id"] for r in rules if r.get("enabled", True)]
    if "none" not in slugs:
        slugs.append("none")
    return slugs


def format_category_rules_prompt_block(live_cfg: Any) -> str:
    """
    Build a concise, priority-ordered category guidance block for the VLM prompt
    so custom directives, tags, and priorities drive classification and focus directly.
    When ALL categories are disabled, returns an explicit suppression notice with no fallback.
    """
    rules = [r for r in resolve_effective_category_rules(live_cfg) if r.get("enabled", True)]
    if not rules:
        return (
            "CATEGORY PRIORITIES & CUSTOM DIRECTIVES:\n"
            "- ALL observation categories are currently DISABLED by the user. "
            "Set `category` to \"none\" and `should_comment` to false.\n"
        )
    lines = [
        "CATEGORY PRIORITIES & CUSTOM DIRECTIVES (highest priority wins when multiple apply in the same frame):"
    ]
    for r in rules:
        tag_list = r.get("tags") or []
        tag_part = f" [tags: {', '.join(tag_list)}]" if tag_list else ""
        desc = f": {r['directive']}" if r.get("directive") else ""
        lines.append(f"- [P{r['priority']}] `{r['id']}` ({r['label']}){tag_part}{desc}")
    lines.append(
        "Rule: If TWO or more categories are visible simultaneously, ALWAYS choose the one with the HIGHEST `[P#]` score "
        "and focus your `scene_summary` and `comment_text` on it first."
    )
    return "\n".join(lines) + "\n"

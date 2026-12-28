"""
hecos/core/proactive/presets/diff.py
Computes real drift between the live `CompanionConfig` (`companion.yaml`) and
the active `CompanionPresetPack` on disk, plus concise channel summary stats
for preset dropdown labels and tooltips.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from hecos.core.logging import logger
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.presets.schema import CompanionPresetPack

_MAX_CHANNELS = 6
_CHANNEL_LABELS = {
    "voice_tts": "Voice",
    "webui_toast": "Toast",
    "webui_chat": "Chat",
    "presenter_feed": "Presenter",
    "os_tray": "Tray",
    "notifications_ext": "External",
}
_MAX_DETAIL_LINES = 15


def _ch_lbl(cid: str) -> str:
    return _CHANNEL_LABELS.get(cid, cid)


def _describe_rule_diff(topic: str, np: Dict[str, Any], nc: Dict[str, Any]) -> str:
    notes: List[str] = []
    if np["enabled"] != nc["enabled"]:
        notes.append("enabled" if nc["enabled"] else "disabled")
    if np["channels"] != nc["channels"]:
        ps, cs = set(np["channels"]), set(nc["channels"])
        removed = [_ch_lbl(x) for x in sorted(ps - cs)]
        added = [_ch_lbl(x) for x in sorted(cs - ps)]
        ch_parts = []
        if removed:
            ch_parts.append("-" + ", -".join(removed))
        if added:
            ch_parts.append("+" + ", +".join(added))
        notes.append(f"{' '.join(ch_parts)} ({len(cs)}/{len(ps)} ch)")
    if np["severity"] != nc["severity"]:
        notes.append(f"severity {np['severity']}->{nc['severity']}")
    if np["cooldown_sec"] != nc["cooldown_sec"]:
        notes.append(f"cooldown {np['cooldown_sec']}s->{nc['cooldown_sec']}s")
    if np["style_mode"] != nc["style_mode"]:
        notes.append("style")
    if np["precision_mode"] != nc["precision_mode"]:
        notes.append("precision")
    if np["match_filter"] != nc["match_filter"]:
        notes.append("filter")
    if np["execution_action"] != nc["execution_action"] or np["execution_params"] != nc["execution_params"]:
        notes.append("action")
    if np["fallback_template"] != nc["fallback_template"]:
        notes.append("template")
    if np["params"] != nc["params"]:
        notes.append("params")
    return "; ".join(notes) if notes else "modified"


def _resolve_topic_category(
    topic: str,
    catalog: Dict[str, Any],
    categories: Dict[str, Any],
    lang: str = "en",
) -> tuple[str, str, str]:
    ev = catalog.get(topic) if isinstance(catalog, dict) else None
    cat_id = str((ev or {}).get("category") or "other").strip()
    cat_meta = categories.get(cat_id) if isinstance(categories, dict) else None
    lk = "label_it" if str(lang or "").lower().startswith("it") else "label_en"
    cat_label = str(
        (cat_meta or {}).get(lk)
        or (cat_meta or {}).get("label_en")
        or (cat_meta or {}).get("label_it")
        or cat_id.replace("_", " ").title()
    ).strip()
    ev_label = str(
        (ev or {}).get(lk)
        or (ev or {}).get("label_en")
        or (ev or {}).get("label_it")
        or topic
    ).strip()
    return cat_id, cat_label, ev_label


def compute_channels_summary(rules: Dict[str, Any]) -> Dict[str, Any]:
    """Summarize delivery channel coverage across enabled rules."""
    counts: List[int] = []
    union_ch: set[str] = set()
    for r in (rules or {}).values():
        enabled = r.enabled if hasattr(r, "enabled") else bool((r or {}).get("enabled"))
        if not enabled:
            continue
        raw_ch = r.channels if hasattr(r, "channels") else (r or {}).get("channels")
        ch_set = {str(c).strip() for c in (raw_ch or []) if str(c).strip()}
        counts.append(len(ch_set))
        union_ch.update(ch_set)

    if not counts:
        return {"channels_min": 0, "channels_max": 0, "channels_unique": 0, "channels_label": "0 ch"}
    c_min, c_max, c_uni = min(counts), max(counts), len(union_ch)
    if c_min == c_max:
        lbl = f"{c_max} ch"
    else:
        lbl = f"{c_min}-{c_max} ch"
    return {
        "channels_min": c_min,
        "channels_max": c_max,
        "channels_unique": c_uni,
        "channels_label": lbl,
    }


def _norm_rule(r: Any) -> Dict[str, Any]:
    if r is None:
        return {}
    get = (lambda k, d=None: getattr(r, k, d)) if not isinstance(r, dict) else (lambda k, d=None: r.get(k, d))
    raw_ch = get("channels", []) or []
    return {
        "enabled": bool(get("enabled", False)),
        "severity": str(get("severity") or "info").lower(),
        "cooldown_sec": int(get("cooldown_sec", 60) or 0),
        "channels": sorted({str(c).strip() for c in raw_ch if str(c).strip()}),
        "style_mode": str(get("style_mode") or ""),
        "precision_mode": str(get("precision_mode") or ""),
        "match_filter": dict(get("match_filter") or {}),
        "execution_action": str(get("execution_action") or ""),
        "execution_mode": str(get("execution_mode") or ""),
        "suppress_if_empty": get("suppress_if_empty"),
        "execution_params": dict(get("execution_params") or {}),
        "params": dict(get("params") or {}),
        "fallback_template": str(get("fallback_template") or ""),
    }


def compare_config_to_preset(
    cfg: CompanionConfig,
    pack: Optional[CompanionPresetPack],
    *,
    catalog: Optional[Dict[str, Any]] = None,
    categories: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Compare live `CompanionConfig` against its referenced `CompanionPresetPack`."""
    live_ch = compute_channels_summary(cfg.rules or {})
    live_active = sum(1 for r in (cfg.rules or {}).values() if r.enabled)
    live_total = len(cfg.rules or {})
    base_out: Dict[str, Any] = {
        "preset_id": pack.id if pack else str(cfg.active_companion_preset or ""),
        "preset_name": pack.name if pack else "",
        "is_builtin": bool(pack.is_builtin) if pack else False,
        "is_modified": False,
        "changed_rules": 0,
        "toggled_rules": 0,
        "changed_channels_rules": 0,
        "changed_settings": [],
        "live_rules_active": live_active,
        "live_rules_total": live_total,
        "live_channels_label": live_ch["channels_label"],
        "live_channels_min": live_ch["channels_min"],
        "live_channels_max": live_ch["channels_max"],
        "live_channels_unique": live_ch["channels_unique"],
        "summary": "",
    }
    if pack is None:
        return base_out

    changed_settings: List[str] = []
    if str(cfg.min_severity or "info") != str(pack.min_severity or "info"):
        changed_settings.append("min_severity")
    if str(cfg.default_style_mode or "creative_live") != str(pack.default_style_mode or "creative_live"):
        changed_settings.append("default_style_mode")
    if {k: v for k, v in (cfg.category_styles or {}).items() if v} != {k: v for k, v in (pack.category_styles or {}).items() if v}:
        changed_settings.append("category_styles")
    if str(cfg.max_spoken_tokens) != str(pack.max_spoken_tokens):
        changed_settings.append("max_spoken_tokens")
    if str(cfg.custom_instructions or "") != str(pack.custom_instructions or ""):
        changed_settings.append("custom_instructions")
    if pack.quiet_hours_enabled is not None and bool(cfg.context_guards.quiet_hours_enabled) != bool(pack.quiet_hours_enabled):
        changed_settings.append("quiet_hours_enabled")
    if pack.quiet_hours_start and str(cfg.context_guards.quiet_hours_start) != str(pack.quiet_hours_start):
        changed_settings.append("quiet_hours_start")
    if pack.quiet_hours_end and str(cfg.context_guards.quiet_hours_end) != str(pack.quiet_hours_end):
        changed_settings.append("quiet_hours_end")

    changed_rules = 0
    toggled_rules = 0
    changed_ch_rules = 0
    changed_items: List[Dict[str, str]] = []
    raw_diffs: List[tuple[str, str]] = []
    for topic, p_rule in (pack.rules or {}).items():
        c_rule = (cfg.rules or {}).get(topic)
        if c_rule is None:
            changed_rules += 1
            toggled_rules += 1
            raw_diffs.append((topic, "missing/removed"))
            continue
        np = _norm_rule(p_rule)
        nc = _norm_rule(c_rule)
        if np != nc:
            changed_rules += 1
            if np["enabled"] != nc["enabled"]:
                toggled_rules += 1
            if np["channels"] != nc["channels"]:
                changed_ch_rules += 1
            raw_diffs.append((topic, _describe_rule_diff(topic, np, nc)))

    changed_details: List[str] = []
    if raw_diffs:
        eff_catalog = catalog
        eff_categories = categories
        if eff_catalog is None or eff_categories is None:
            try:
                from hecos.core.proactive import get_category_catalog, get_merged_event_catalog
                if eff_catalog is None:
                    eff_catalog = get_merged_event_catalog(cfg.custom_events)
                if eff_categories is None:
                    eff_categories = get_category_catalog()
            except Exception as exc:
                logger.debug("PROACTIVE:PRESET", f"Category lookup skipped: {exc}")
                eff_catalog = eff_catalog or {}
                eff_categories = eff_categories or {}
        lang = str(getattr(cfg, "language", "en") or "en")
        for topic, detail_txt in raw_diffs:
            cat_id, cat_label, ev_label = _resolve_topic_category(topic, eff_catalog, eff_categories, lang=lang)
            changed_details.append(f"[{cat_label}] {topic}: {detail_txt}")
            changed_items.append({
                "topic": topic,
                "label": ev_label,
                "category_id": cat_id,
                "category_label": cat_label,
                "detail": detail_txt,
            })

    is_modified = bool(changed_rules or changed_settings)
    parts: List[str] = []
    if toggled_rules:
        parts.append(f"{toggled_rules} toggled")
    if changed_ch_rules:
        parts.append(f"{changed_ch_rules} channel edit(s)")
    other_rule_edits = changed_rules - max(toggled_rules, changed_ch_rules)
    if other_rule_edits > 0:
        parts.append(f"{other_rule_edits} rule tweak(s)")
    if changed_settings:
        parts.append(f"settings: {', '.join(changed_settings[:3])}")

    detail_lines = list(changed_details[:_MAX_DETAIL_LINES])
    if len(changed_details) > _MAX_DETAIL_LINES:
        detail_lines.append(f"...and {len(changed_details) - _MAX_DETAIL_LINES} more rule(s)")
    if changed_settings:
        detail_lines.append("settings changed: " + ", ".join(changed_settings))

    head = (
        f"Modified vs '{pack.name}' [{live_active}/{live_total} rules · {live_ch['channels_label']}]: " + " · ".join(parts)
        if is_modified
        else f"Matches '{pack.name}' exactly ({live_active}/{live_total} rules · {live_ch['channels_label']})"
    )
    summary = head + ("\n• " + "\n• ".join(detail_lines) if (is_modified and detail_lines) else "")

    base_out.update({
        "is_modified": is_modified,
        "changed_rules": changed_rules,
        "toggled_rules": toggled_rules,
        "changed_channels_rules": changed_ch_rules,
        "changed_settings": changed_settings,
        "changed_details": detail_lines,
        "changed_items": changed_items[:_MAX_DETAIL_LINES],
        "summary": summary,
    })
    logger.debug("PROACTIVE:PRESET", f"Drift check '{pack.id}': modified={is_modified} ({summary})")
    return base_out

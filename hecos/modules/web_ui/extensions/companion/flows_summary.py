"""
hecos/modules/web_ui/extensions/companion/flows_summary.py
Lightweight summary of Flows Studio vs Proactive Companion exposure counts
for the Proactive Companion Central Hub status bar.
"""
from __future__ import annotations

from typing import Any, Dict, List


def compute_flows_summary(cfg: Any, loaded_epacks: List[Dict[str, Any]] | None = None) -> Dict[str, Any]:
    """Return flow pack, Companion-exposed, and Pure/Stealth flow counts."""
    packs = loaded_epacks if isinstance(loaded_epacks, list) else []
    packs_count = len(packs)
    pack_flows_total = sum(int(p.get("flows_count") or p.get("events_count") or 0) for p in packs)
    pack_flows_companion = sum(
        int(p.get("companion_flows_count") if p.get("companion_flows_count") is not None else (p.get("events_count") or 0))
        for p in packs
    )

    rules = getattr(cfg, "rules", None) or {}
    cmp_rules_total = len(rules)
    cmp_rules_enabled = sum(1 for r in rules.values() if getattr(r, "enabled", False))

    cmp_core_count = 0
    cmp_pack_count = 0
    cmp_custom_count = 0
    try:
        from hecos.core.proactive import get_merged_event_catalog

        catalog = get_merged_event_catalog(getattr(cfg, "custom_events", None) or {})
        for topic in rules:
            meta = catalog.get(topic) or {}
            if meta.get("source_pack_id"):
                cmp_pack_count += 1
            elif meta.get("is_builtin") is False:
                cmp_custom_count += 1
            else:
                cmp_core_count += 1
    except Exception:
        cmp_pack_count = pack_flows_companion
        cmp_core_count = max(0, cmp_rules_total - cmp_pack_count)
        cmp_custom_count = 0

    studio_total = 0
    studio_companion = 0
    studio_pure = 0
    try:
        from hecos.modules.flows.core_logic import storage

        all_flows = storage.list_flows() or []
        studio_total = len(all_flows)
        for item in all_flows:
            fid = item.get("id")
            full = storage.get_flow(fid) if fid else None
            full = full if isinstance(full, dict) else {}
            raw_cmp = full.get("companion")
            trig_type = str((full.get("trigger") or {}).get("type") or item.get("trigger_type") or "manual").lower()
            if item.get("is_core_builtin"):
                is_cmp = True
            elif raw_cmp is False or (isinstance(raw_cmp, dict) and raw_cmp.get("enabled") is False):
                is_cmp = False
            elif isinstance(raw_cmp, dict) and raw_cmp:
                is_cmp = True
            elif item.get("topic"):
                is_cmp = True
            else:
                is_cmp = trig_type in ("event", "metric_watch")
            if is_cmp:
                studio_companion += 1
            else:
                studio_pure += 1
    except Exception:
        studio_total = 0
        studio_companion = 0
        studio_pure = 0

    return {
        "packs_count": packs_count,
        "pack_flows_total": pack_flows_total,
        "pack_flows_companion": pack_flows_companion,
        "companion_rules_total": cmp_rules_total,
        "companion_rules_enabled": cmp_rules_enabled,
        "companion_core_count": cmp_core_count,
        "companion_pack_count": cmp_pack_count,
        "companion_custom_count": cmp_custom_count,
        "studio_flows_total": studio_total,
        "studio_companion_flows": studio_companion,
        "studio_pure_flows": studio_pure,
    }

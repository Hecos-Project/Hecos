"""
hecos/core/flows_packs/builtin_companion.py
Projects all built-in Proactive Companion events (`BUILTIN_EVENT_CATALOG`) as
immutable virtual Hecos Flow dicts/YAML (zero files written to `workspace/flows/`).

When a user opens any Core Companion rule inside Flows and saves edits, Flows
writes a clean local override into `workspace/flows/<flow_id>.yaml` (and deleting
that override immediately resets the flow back to its live Core built-in default).
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, Tuple

import yaml

from hecos.core.logging import logger

_CACHE_LOCK = threading.RLock()
_CACHE_TTL_SEC = 10.0
_CACHE: Tuple[float, Dict[str, Tuple[Dict[str, Any], str, Dict[str, Any]]]] | None = None

_CAT_GROUP_MAP = {
    "audio": "Companion · Audio",
    "vision": "Companion · Vision",
    "network": "Companion · Network",
    "security": "Companion · Security",
    "system": "Companion · System",
    "care": "Companion · Care",
    "routine": "Companion · Routine",
    "companion": "Companion · Assistant",
    "ecosystem": "Companion · Ecosystem",
}


def invalidate_core_companion_cache() -> None:
    global _CACHE
    with _CACHE_LOCK:
        _CACHE = None


def load_core_companion_flows_map(
    *,
    use_cache: bool = True,
) -> Dict[str, Tuple[Dict[str, Any], str, Dict[str, Any]]]:
    """
    Return `{flow_id: (flow_dict, raw_yaml, pack_meta)}` for every built-in
    Proactive Companion event (41 entries), respecting the user's current
    enabled/severity/channel state from `companion.yaml` when available.
    """
    global _CACHE
    now_m = time.monotonic()
    if use_cache:
        with _CACHE_LOCK:
            if _CACHE is not None and (now_m - _CACHE[0]) < _CACHE_TTL_SEC:
                return _CACHE[1]

    out: Dict[str, Tuple[Dict[str, Any], str, Dict[str, Any]]] = {}
    try:
        from hecos.core.proactive.config.store import load_companion_config
        from hecos.core.proactive.events.builtin_catalog import BUILTIN_EVENT_CATALOG
        from hecos.core.proactive.flows_bridge import event_to_flow_dict

        rules_map: Dict[str, Any] = {}
        try:
            from hecos.core.proactive.policy import resolve_effective_companion_config
            raw_cfg = load_companion_config()
            eff_cfg, _pid = resolve_effective_companion_config(raw_cfg)
            rules_map = {k: v.model_dump() for k, v in (eff_cfg.rules or {}).items()}
        except Exception:
            try:
                cfg = load_companion_config()
                rules_map = {k: v.model_dump() for k, v in (cfg.rules or {}).items()}
            except Exception:
                pass

        for topic, ev_meta in sorted(BUILTIN_EVENT_CATALOG.items()):
            try:
                rule = rules_map.get(topic) or {}
                fdict = event_to_flow_dict(ev_meta, rule)
                cat = str(ev_meta.get("category") or "other").strip().lower()
                group_label = _CAT_GROUP_MAP.get(cat, f"Companion · {cat.title()}")
                fdict["group"] = group_label
                tags = list(dict.fromkeys(["core_companion", "proactive", cat] + list(fdict.get("tags") or [])))
                fdict["tags"] = tags
                # Guarantee CompanionEngine remains sole dispatcher (prevent double-fire in bus_bridge)
                comp = dict(fdict.get("companion") or {})
                comp["managed_by"] = "companion"
                comp["is_core_builtin"] = True
                fdict["companion"] = comp

                raw_yaml = yaml.safe_dump(fdict, sort_keys=False, allow_unicode=True)
                fid = str(fdict["id"])
                pack_meta = {
                    "pack_id": "core_companion",
                    "pack_name": "Proactive Companion (Core)",
                    "pack_version": "builtin",
                    "pack_type": "core_builtin",
                    "is_core_builtin": True,
                    "is_companion": True,
                    "category": cat,
                    "topic": topic,
                }
                out[fid] = (fdict, raw_yaml, pack_meta)
            except Exception as exc:
                logger.debug(f"[FLOW_PACKS:CORE] Skipped built-in '{topic}': {exc}")
    except Exception as exc:
        logger.debug(f"[FLOW_PACKS:CORE] Core Companion projection skipped: {exc}")

    if use_cache:
        with _CACHE_LOCK:
            _CACHE = (now_m, out)
    return out

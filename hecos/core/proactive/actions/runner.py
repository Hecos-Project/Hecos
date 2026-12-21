"""
hecos/core/proactive/actions/runner.py
Safe, strictly-whitelisted Context Action dispatcher executed before announcement
composition so proactive events can deliver real useful data (useful contacts,
targeted web search, live system health, interactive check-ins).
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Callable, Dict, Optional

from hecos.core.logging import logger
from hecos.core.proactive.actions.contacts_card import (
    build_birthdays_context,
    build_useful_contacts_context,
)
from hecos.core.proactive.actions.vision_scene import collect_vision_scene_checkin
from hecos.core.proactive.actions.web_lookup import run_targeted_web_lookup
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.failover import is_network_offline


def _collect_system_health(lang: str = "en") -> Dict[str, Any]:
    lang_code = str(lang or "en").lower()[:2]
    try:
        import psutil
        cpu_pct = round(psutil.cpu_percent(interval=0.1), 1)
        ram_pct = round(psutil.virtual_memory().percent, 1)
        drive = os.path.splitdrive(os.getcwd())[0] or "C:"
        disk = psutil.disk_usage(drive + os.sep)
        free_gb = round(disk.free / (1024 ** 3), 1)
        net_state = "offline" if is_network_offline() else "online"

        if lang_code == "it":
            summary = f"CPU al {cpu_pct}%, RAM al {ram_pct}%, disco {drive} con {free_gb} GB liberi, rete {net_state}."
        elif lang_code == "es":
            summary = f"CPU al {cpu_pct}%, RAM al {ram_pct}%, disco {drive} con {free_gb} GB libres, red {net_state}."
        else:
            summary = f"CPU at {cpu_pct}%, RAM at {ram_pct}%, drive {drive} has {free_gb} GB free, network {net_state}."

        return {
            "cpu_percent": cpu_pct,
            "ram_percent": ram_pct,
            "drive": drive,
            "free_gb": free_gb,
            "network_state": net_state,
            "action_summary": summary,
        }
    except Exception as exc:
        logger.debug(f"[PROACTIVE:ACTION] system_health fallback: {exc}")
        return {"action_summary": "All core services running normally."}


def run_event_context_action(
    event_meta: Optional[Dict[str, Any]],
    cfg: CompanionConfig,
    *,
    lang: str = "en",
    user_label: str = "Admin",
    dry_run: bool = False,
    is_interactive_test: bool = False,
    force_offline: Optional[bool] = None,
    search_fn: Optional[Callable[[str, int], str]] = None,
    scene_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Execute the event definition's whitelisted `context_action` and return a
    dictionary of enriched payload facts for templates and LLM generation.
    """
    if not isinstance(event_meta, dict):
        return {}

    action = str(event_meta.get("context_action") or "none").strip().lower()
    params = dict(event_meta.get("action_params") or {})
    now_hhmm = datetime.now().strftime("%H:%M")

    if action == "none":
        return {"current_time": now_hhmm}

    if action == "useful_contacts":
        raw_tags = params.get("tags_filter")
        tags_list = None
        if isinstance(raw_tags, str) and raw_tags.strip():
            tags_list = [t.strip() for t in raw_tags.split(",") if t.strip()]
        elif isinstance(raw_tags, list):
            tags_list = [str(t).strip() for t in raw_tags if str(t).strip()]
        res = build_useful_contacts_context(
            cfg.useful_contacts or [],
            lang=lang,
            tags_filter=tags_list,
            include_public=bool(params.get("include_public", True)),
        )
        res["current_time"] = now_hhmm
        return res

    if action == "contacts_birthdays":
        res = build_birthdays_context(
            lang=lang,
            upcoming_days=int(params.get("upcoming_days", 3)),
        )
        res["current_time"] = now_hhmm
        return res

    if action == "targeted_web_search":
        if dry_run and search_fn is None:
            return {
                "current_time": now_hhmm,
                "web_query": str(params.get("query") or ""),
                "web_status": "dry_run",
                "action_summary": f"(Dry-run search preview for: {params.get('query', '')})",
            }
        res = run_targeted_web_lookup(
            str(params.get("query") or ""),
            user_label=user_label,
            lang=lang,
            max_results=int(params.get("max_results") or 3),
            summary_goal=str(params.get("summary_goal") or ""),
            force_offline=force_offline,
            search_fn=search_fn,
        )
        res["current_time"] = now_hhmm
        return res

    if action == "system_health":
        res = _collect_system_health(lang=lang)
        res["current_time"] = now_hhmm
        return res

    if action == "interactive_question":
        return {
            "current_time": now_hhmm,
            "question_hint": str(params.get("question_hint") or ""),
            "interactive_checkin": True,
        }

    if action == "vision_scene_checkin":
        res = collect_vision_scene_checkin(
            lang=lang,
            user_label=user_label,
            dry_run=dry_run,
            is_interactive_test=is_interactive_test,
            scene_fn=scene_fn,
        )
        res["current_time"] = now_hhmm
        return res

    logger.warning(f"[PROACTIVE:ACTION] Blocked unknown non-whitelisted context_action '{action}'.")
    return {"current_time": now_hhmm}

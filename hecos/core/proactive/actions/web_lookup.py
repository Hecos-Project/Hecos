"""
hecos/core/proactive/actions/web_lookup.py
Whitelisted targeted web search context provider for Proactive Companion events
(e.g., local weather alerts, open pharmacies, calm anti-scam tips, uplifting news).
Uses Hecos's native NetSearch SearchTools when online, with clean offline fallback.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Dict, Optional

from hecos.core.logging import logger
from hecos.core.proactive.failover import is_network_offline


def _resolve_user_city() -> str:
    try:
        from hecos.core.auth.auth_manager import auth_mgr
        prof = auth_mgr.get_profile("admin") or {}
        city = str(prof.get("city") or "").strip()
        if city:
            return city
    except Exception:
        pass
    return ""


def _render_query(raw_query: str, user_label: str, user_city: str) -> str:
    q = str(raw_query or "").strip()
    if not q:
        return ""
    replacements = {
        "{user_city}": user_city or "",
        "{city}": user_city or "",
        "{user}": user_label or "Admin",
        "{today}": datetime.now().strftime("%Y-%m-%d"),
    }
    for k, v in replacements.items():
        q = q.replace(k, v)
    return " ".join(q.split()).strip()


def run_targeted_web_lookup(
    raw_query: str,
    *,
    user_label: str = "Admin",
    lang: str = "en",
    max_results: int = 3,
    summary_goal: str = "",
    force_offline: Optional[bool] = None,
    search_fn: Optional[Callable[[str, int], str]] = None,
) -> Dict[str, Any]:
    """
    Execute a bounded, safe web lookup via Hecos NetSearch and return concise
    facts to enrich the proactive announcement. Never raises.
    """
    lang_code = str(lang or "en").lower()[:2]
    user_city = _resolve_user_city()
    query = _render_query(raw_query, user_label, user_city)
    if not query:
        return {"action_summary": "", "web_query": "", "web_status": "empty_query"}

    offline = is_network_offline() if force_offline is None else bool(force_offline)
    if offline:
        msg = {
            "it": "Ricerca online non disponibile in modalità offline.",
            "es": "Búsqueda web no disponible en modo sin conexión.",
        }.get(lang_code, "Live web lookup unavailable while offline.")
        return {
            "action_summary": msg,
            "web_query": query,
            "web_status": "offline",
            "user_city": user_city,
        }

    try:
        raw_out = ""
        if search_fn is not None:
            raw_out = str(search_fn(query, max_results) or "")
        else:
            from hecos.modules.net_search.search.tools import SearchTools
            tools = SearchTools()
            if hasattr(tools, "web_search"):
                raw_out = str(tools.web_search(query=query, max_results=max(1, min(5, int(max_results)))) or "")

        cleaned = " ".join(raw_out.split()).strip()
        if len(cleaned) > 900:
            cleaned = cleaned[:900].rstrip() + "..."

        if not cleaned:
            fallback = {
                "it": f"Nessun risultato immediato trovato per '{query}'.",
                "es": f"Sin resultados inmediatos para '{query}'.",
            }.get(lang_code, f"No immediate results found for '{query}'.")
            return {
                "action_summary": fallback,
                "web_query": query,
                "web_status": "no_results",
                "user_city": user_city,
            }

        logger.info(f"[PROACTIVE:ACTION] Targeted web search '{query}' returned {len(cleaned)} chars.")
        return {
            "action_summary": cleaned,
            "web_query": query,
            "web_goal": summary_goal,
            "web_status": "ok",
            "user_city": user_city,
        }
    except Exception as exc:
        logger.debug(f"[PROACTIVE:ACTION] Targeted web search skipped/failed for '{query}': {exc}")
        fallback = {
            "it": "Ricerca rapida in rete temporaneamente non disponibile.",
            "es": "Búsqueda web rápida temporalmente no disponible.",
        }.get(lang_code, "Quick web lookup temporarily unavailable.")
        return {
            "action_summary": fallback,
            "web_query": query,
            "web_status": "error",
            "user_city": user_city,
        }

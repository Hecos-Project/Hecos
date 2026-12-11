"""
hecos/core/agent/guards/plugin_guards.py
REMINDER, LISTS, WEATHER_PRO, and MERMAID_DIAGRAMS plain-text anti-hallucination guards.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from hecos.core.agent.trace_labeler import tr


_REMINDER_USER_RE = re.compile(
    r'\b(?:metti(?:mi)?|imposta(?:mi)?|crea(?:mi)?|setta(?:mi)?|aggiungi|fammi|ricorda(?:mi)?|'
    r'set|create|add|schedule)\b.{0,45}\b(?:reminder|promemoria|sveglia|timer|alarm)\b'
    r'|\b(?:metti|imposta|setta)\s+un\s+(?:reminder|promemoria)\b',
    re.IGNORECASE,
)

_LISTS_USER_RE = re.compile(
    r'\b(?:list\s*manager|gestore\s+liste|tutte\s+le\s+liste|all\s+lists|le\s+mie\s+liste|my\s+lists|'
    r'lista\s+(?:della\s+)?spesa|shopping\s+list|to-?do\s+list|altr[ao]\s+list[ae]?|nuov[ao]\s+list[ae]?)\b'
    r'|\b(?:fai|famm[ie]|fare|crea(?:mi)?|prepara(?:mi)?|imposta(?:mi)?|apri(?:mi)?|genera(?:mi)?|inizia|'
    r'nuov[ao]|altr[ao]|cancella(?:mi)?|elimina(?:mi)?|svuota|rimuovi|togli|mostra(?:mi)?|vedi|elenca|leggi|controlla|'
    r'aggiungi(?:mi)?|metti(?:mi)?|inserisci|segna|spunta|pulisci|archivia|'
    r'make|create|new|another|open|start|delete|clear|remove|add|put|insert|show|list|check|uncheck|archive)\b'
    r'.{0,55}\b(?:list[ae]?|lists|spesa)\b'
    r'|\b(?:chiamal[ao]|chiamandola|nominandola|col\s+nome|named|called|mettici|aggiungici|inseriscici|spuntaci|toglici|cancellal[ao]|eliminal[ao]|svuotal[ao]|puliscil[ao])\b',
    re.IGNORECASE,
)
_LISTS_TOPIC_RE = re.compile(r'\b(?:list[ae]?|lists|spesa|to-?do|list\s*manager|gestore\s+liste)\b', re.IGNORECASE)
_LISTS_CLAIM_RE = re.compile(
    r'\b(?:ho\s+(?:gi[aà]\s+)?(?:creato|sbloccato|aggiunto|messo|rimesso|inserito|eliminato|cancellato|rimosso|spuntato|svuotato|aperto|battezzato|preparato)|'
    r'(?:è|e\')\s+(?:stata\s+)?(?:creata|eliminata|cancellata|svuotata|pronta)|'
    r'(?:creato|sbloccato|aggiunto|eliminato)\s+[^\n.]{0,40}(?:contenitore|lista)|'
    r'c[\'’]è\s+(?:il\s+tuo|la\s+tua|già)|'
    r'i(?:\s+have|\'ve)?\s+(?:created|added|deleted|removed|cleared))\b',
    re.IGNORECASE,
)

_WEATHER_STORE_REQ_RE = re.compile(r'\b(?:installa|modulo|pacchetto|estensione|plugin|store|cerca\s+modulo)\b', re.IGNORECASE)
_WEATHER_USER_RE = re.compile(
    r'\b(?:meteo|che\s+tempo\s+fa|previsioni(?:\s+del\s+tempo)?|temperatura|piove(?:rà)?|piovera|pioggia|'
    r'weather|forecast|temperature|rain(?:ing)?|uv\s+index|alba\s+e\s+tramonto|sunrise|sunset)\b',
    re.IGNORECASE,
)

_MERMAID_FAKE_RE = re.compile(
    r'!\[[^\]]*(?:diagram|mermaid|flowchart|chart|schema|flusso|sequenza)[^\]]*\]\(|mermaid\.ink',
    re.IGNORECASE,
)
_MERMAID_ASKED_RE = re.compile(
    r'(?:\b(?:mermaid|diagramm[ai]?|flowchart|mindmap|gantt|er\s*diagram|class\s*diagram|sequence\s*diagram)\b|'
    r'\b(?:disegna\w*|fammi|fammene|crea\w*|genera\w*|mostra\w*|draw|create|make|generate|plot)\b.{0,40}\b(?:diagramm[ai]?|diagram|flowchart|grafico\s+di\s+flusso|mappa\s+mentale|sequenza)\b)',
    re.IGNORECASE,
)


def _is_plugin_enabled_in_cfg(cfg: Optional[dict], tag: str) -> bool:
    if not isinstance(cfg, dict):
        return True
    if cfg.get("disable_tools", False):
        return False
    return (cfg.get("plugins") or {}).get(tag, {}).get("enabled", True) is not False


def _is_plugin_active_tag(tag: str, *, default_if_empty: bool) -> bool:
    try:
        from hecos.core.system.module_loader import get_active_tags
        active_tags = {str(t).upper() for t in (get_active_tags() or [])}
        if not active_tags:
            return default_if_empty
        return tag in active_tags
    except Exception:
        return default_if_empty


def check_reminder_guard(
    user_text: str,
    extracted_text: Optional[str],
    accumulated_tool_results: List[Dict[str, Any]],
    current_cfg: Optional[dict],
    iteration: int,
    max_iterations: int,
    retries_state: Dict[str, int],
) -> Optional[Tuple[str, str]]:
    if iteration >= max_iterations or retries_state.get("reminder", 0) >= 1:
        return None
    u_clean = (user_text or "").strip()
    ans = (extracted_text or "").strip()
    ran_reminder = any(
        str(r.get("tag", "")).upper() in ("REMINDER", "SLASH_COMMAND")
        and any(k in str(r.get("output", "")) for k in ("ID:", "✅", "⏰", "Promemoria", "Reminder"))
        for r in (accumulated_tool_results or [])
    )
    if (
        _is_plugin_enabled_in_cfg(current_cfg, "REMINDER")
        and u_clean
        and not u_clean.startswith("/")
        and len(ans) >= 10
        and _REMINDER_USER_RE.search(u_clean)
        and not ran_reminder
        and _is_plugin_active_tag("REMINDER", default_if_empty=True)
    ):
        retries_state["reminder"] = retries_state.get("reminder", 0) + 1
        logger.warning("[AGENT] Caught unexecuted Reminder request — forcing REMINDER tool or /reminder retry.")
        return (
            "[SYSTEM GUARD — REMINDER]: The user asked you to set a reminder, "
            "but NO `REMINDER` tool or `/reminder` command was executed — so nothing appears in the Reminder widget! "
            "Do NOT use `EXECUTOR` or pretend you set it in plain text. "
            "Call `REMINDER__set_reminder(title='<concise title>', when='<time expression>')` "
            "(optionally passing `interactive=True` or `interactive=False`) OR emit `/reminder <title> <time>` "
            "(or `/reminder_simple` / `/reminder_interactive`) on its own line NOW.",
            tr("Promemoria non salvato — richiamo REMINDER", "Reminder skipped — invoking REMINDER"),
        )
    return None


def check_lists_guard(
    user_text: str,
    extracted_text: Optional[str],
    accumulated_tool_results: List[Dict[str, Any]],
    current_cfg: Optional[dict],
    iteration: int,
    max_iterations: int,
    retries_state: Dict[str, int],
) -> Optional[Tuple[str, str]]:
    if iteration >= max_iterations or retries_state.get("lists", 0) >= 1:
        return None
    u_clean = (user_text or "").strip()
    ans = (extracted_text or "").strip()
    is_lists_intent = bool(
        (_LISTS_TOPIC_RE.search(u_clean) and _LISTS_USER_RE.search(u_clean))
        or re.search(r'\b(?:list\s*manager|gestore\s+liste|tutte\s+le\s+liste|all\s+lists|le\s+mie\s+liste|lista\s+(?:della\s+)?spesa|shopping\s+list)\b', u_clean, re.IGNORECASE)
        or (_LISTS_TOPIC_RE.search(u_clean) and _LISTS_CLAIM_RE.search(ans))
    )
    ran_lists = any(
        (
            str(r.get("tag", "")).upper() == "LISTS"
            and not str(r.get("output", "")).strip().lower().startswith("error:")
        )
        or (
            str(r.get("tag", "")).upper() == "SLASH_COMMAND"
            and any(
                k in str(r.get("output", ""))
                for k in ("📋", "📭 Non ci sono liste", "🗑️ Eliminate", "🗑️ Lista", "🗑️ Rimosso", "✅ Lista", "✅ Aggiunti", "✅ Completato", "🧹 Rimossi", "🔄 Ripristinato")
            )
        )
        for r in (accumulated_tool_results or [])
    )
    if ran_lists and re.search(r'\b(?:aggiung\w*|metti(?:ci|mi)?|inserisc\w*|add)\b', u_clean, re.IGNORECASE):
        has_add_output = any(
            str(r.get("tag", "")).upper() in ("LISTS", "SLASH_COMMAND")
            and ("Aggiunt" in str(r.get("output", "")) or "Nessun elemento" in str(r.get("output", "")))
            for r in (accumulated_tool_results or [])
        )
        if not has_add_output:
            ran_lists = False
            logger.warning("[AGENT] User requested adding items, but only list creation ran — forcing add_to_list.")

    guard_enabled = True
    try:
        from hecos.hpm.lists.lists_config.config_manager import get_lists_config
        from hecos.hpm.lists.defaults import DEFAULT_LISTS_ANTI_HALLUCINATION_PROMPT
        lcfg = get_lists_config() or {}
        guard_enabled = bool(lcfg.get("anti_hallucination_guard_enabled", True))
        guard_prompt = str(lcfg.get("anti_hallucination_prompt") or DEFAULT_LISTS_ANTI_HALLUCINATION_PROMPT).strip()
    except Exception:
        guard_prompt = (
            "[SYSTEM GUARD — LISTS MANAGER]: Execute the requested Lists operation using "
            "`LISTS__*` native tools or `/list*` direct commands (`LISTS__delete_all_lists`, "
            "`LISTS__create_list`, `LISTS__add_to_list`, `LISTS__list_lists`, etc.). "
            "Do NOT use `EXECUTOR` or claim it was done in plain text."
        )

    if (
        _is_plugin_enabled_in_cfg(current_cfg, "LISTS")
        and guard_enabled
        and u_clean
        and not u_clean.startswith("/")
        and len(ans) >= 10
        and is_lists_intent
        and not ran_lists
        and _is_plugin_active_tag("LISTS", default_if_empty=True)
    ):
        retries_state["lists"] = retries_state.get("lists", 0) + 1
        logger.warning("[AGENT] Caught unexecuted Lists Manager request — forcing LISTS tool or /list* retry.")
        return (
            guard_prompt,
            tr("Operazione Liste non eseguita — richiamo LISTS", "Lists action skipped — invoking LISTS"),
        )
    return None


def check_weather_pro_guard(
    user_text: str,
    extracted_text: Optional[str],
    accumulated_tool_results: List[Dict[str, Any]],
    current_cfg: Optional[dict],
    iteration: int,
    max_iterations: int,
    retries_state: Dict[str, int],
) -> Optional[Tuple[str, str]]:
    if iteration >= max_iterations or retries_state.get("weather_pro", 0) >= 1:
        return None
    u_clean = (user_text or "").strip()
    ans = (extracted_text or "").strip()
    is_store_req = bool(_WEATHER_STORE_REQ_RE.search(u_clean))
    ran_weather = any(
        (
            str(r.get("tag", "")).upper() == "WEATHER_PRO"
            and not str(r.get("output", "")).strip().lower().startswith("error:")
        )
        or (
            str(r.get("tag", "")).upper() == "SLASH_COMMAND"
            and any(
                k in str(r.get("output", ""))
                for k in ("Current weather in", "-day forecast for", "🌡️ Temperature:")
            )
        )
        for r in (accumulated_tool_results or [])
    )
    wp_guard_enabled = True
    try:
        from hecos.hpm.weather_pro.weather_pro_config.config_manager import get_weather_pro_config
        from hecos.hpm.weather_pro.defaults import DEFAULT_WEATHER_PRO_ANTI_HALLUCINATION_PROMPT
        wcfg = get_weather_pro_config() or {}
        wp_guard_enabled = bool(wcfg.get("anti_hallucination_guard_enabled", True))
        wp_guard_prompt = str(wcfg.get("anti_hallucination_prompt") or DEFAULT_WEATHER_PRO_ANTI_HALLUCINATION_PROMPT).strip()
    except Exception:
        wp_guard_prompt = (
            "[SYSTEM GUARD — WEATHER PRO]: Call `WEATHER_PRO__get_current_weather` or "
            "`WEATHER_PRO__get_weather_forecast` (or `/weather` / `/forecast`) NOW. Do not guess weather data."
        )

    if (
        _is_plugin_enabled_in_cfg(current_cfg, "WEATHER_PRO")
        and wp_guard_enabled
        and not is_store_req
        and u_clean
        and not u_clean.startswith("/")
        and len(ans) >= 10
        and _WEATHER_USER_RE.search(u_clean)
        and not ran_weather
        and _is_plugin_active_tag("WEATHER_PRO", default_if_empty=False)
    ):
        retries_state["weather_pro"] = retries_state.get("weather_pro", 0) + 1
        logger.warning("[AGENT] Caught unexecuted Weather Pro request — forcing WEATHER_PRO tool or /weather retry.")
        return (
            wp_guard_prompt,
            tr("Meteo non interrogato — richiamo WEATHER_PRO", "Weather check skipped — invoking WEATHER_PRO"),
        )
    return None


def check_mermaid_guard(
    user_text: str,
    extracted_text: Optional[str],
    accumulated_tool_results: List[Dict[str, Any]],
    current_cfg: Optional[dict],
    iteration: int,
    max_iterations: int,
    retries_state: Dict[str, int],
) -> Optional[Tuple[str, str]]:
    if iteration >= max_iterations or retries_state.get("mermaid", 0) >= 1:
        return None
    u_clean = (user_text or "").strip()
    ans = (extracted_text or "").strip()
    try:
        from hecos.core.package_manager import is_mermaid_enabled
        mermaid_active = is_mermaid_enabled()
    except Exception:
        mermaid_active = False

    if mermaid_active and isinstance(current_cfg, dict):
        if (current_cfg.get("plugins") or {}).get("MERMAID_DIAGRAMS", {}).get("enabled", True) is False:
            mermaid_active = False

    if mermaid_active and u_clean and not u_clean.startswith("/") and len(ans) >= 8:
        has_fenced_mermaid = bool(re.search(r'```(?:mermaid|mmd)\b', ans, re.IGNORECASE))
        ran_mermaid_tool = any(
            str(r.get("tag", "")).upper() in ("MERMAID_DIAGRAMS", "SLASH_COMMAND")
            and "```mermaid" in str(r.get("output", "")).lower()
            for r in (accumulated_tool_results or [])
        )
        if not has_fenced_mermaid and not ran_mermaid_tool and (_MERMAID_FAKE_RE.search(ans) or _MERMAID_ASKED_RE.search(u_clean)):
            retries_state["mermaid"] = retries_state.get("mermaid", 0) + 1
            logger.warning("[AGENT] Caught missing/hallucinated Mermaid diagram — forcing fenced mermaid or MERMAID_DIAGRAMS tool retry.")
            return (
                "[SYSTEM GUARD — MERMAID_DIAGRAMS]: The user asked for a diagram (or your reply used a fake markdown image link instead of Mermaid), "
                "and NO valid ` ```mermaid ` code block or `MERMAID_DIAGRAMS` tool was executed! NEVER invent `![Diagram](...)` URLs or HTML `<img>`/`<svg>` tags. "
                "Either include a valid fenced ```mermaid code block directly OR call `MERMAID_DIAGRAMS__render_diagram(diagram_code=...)` NOW.",
                tr("Diagramma non valido — richiamo Mermaid", "Diagram missing — retrying with Mermaid"),
            )
    return None

"""
hecos/core/action_plans/config.py
Configuration loader, validator, and saver for the shared Action Plans Core module.
Reads and persists under `plugins.ACTION_PLANS` cleanly without schema conflicts.
"""

from __future__ import annotations

import copy
import time
from datetime import datetime
from typing import Any, Dict, Optional

from hecos.core.action_plans.models import PLAN_MODES

VALID_LIST_RETENTIONS = frozenset({
    "today_only",
    "7_days",
    "14_days",
    "1_month",
    "3_months",
    "6_months",
    "forever",
})


def days_to_retention_mode(days: Any) -> str:
    """Map legacy integer `retention_days` to a discrete list-retention mode."""
    try:
        d = int(days)
    except Exception:
        return "14_days"
    if d <= 0:
        return "forever"
    if d <= 1:
        return "today_only"
    if d <= 7:
        return "7_days"
    if d <= 14:
        return "14_days"
    if d <= 31:
        return "1_month"
    if d <= 92:
        return "3_months"
    return "6_months"


def retention_mode_to_cutoff_ts(mode: Optional[str]) -> Optional[float]:
    """Return UNIX timestamp cutoff for *mode* (items older than cutoff are pruned), or None for forever."""
    m = str(mode or "14_days").strip().lower()
    if m == "forever":
        return None
    if m == "today_only":
        now_dt = datetime.now()
        return now_dt.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    days_map = {
        "7_days": 7,
        "14_days": 14,
        "1_month": 30,
        "3_months": 90,
        "6_months": 180,
    }
    days = days_map.get(m, 14)
    return time.time() - (days * 86400)


DEFAULT_ACTION_PLANS_CONFIG: Dict[str, Any] = {
    "enabled": True,
    "lazy_load": False,
    "llm_callable": True,
    "plan_mode": "manual",  # "manual" | "auto" | "confirm" | "plan_only" | "off"
    "auto_plan_min_steps_hint": 3,
    "planning_directive": "",
    "expose_tools_in_custom_presets": True,
    "checkpoint_enabled": True,
    "resume_banner_enabled": True,
    "resume_extra_steps": 10,
    "retention_days": 14,
    "plans_retention": "14_days",
    "agent_retention": "14_days",
    "flows_retention": "14_days",
    "flows_checkpoint_enabled": True,
    "approval_timeout_seconds": 300,
}


def normalize_action_plans_config(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Merge partial settings onto safe typed defaults with bounded numeric clamps."""
    merged = copy.deepcopy(DEFAULT_ACTION_PLANS_CONFIG)
    if not isinstance(raw, dict):
        return merged

    for bool_key in (
        "enabled",
        "lazy_load",
        "llm_callable",
        "expose_tools_in_custom_presets",
        "checkpoint_enabled",
        "resume_banner_enabled",
        "flows_checkpoint_enabled",
    ):
        if bool_key in raw and raw[bool_key] is not None:
            merged[bool_key] = bool(raw[bool_key])

    mode = str(raw.get("plan_mode") or merged["plan_mode"]).strip().lower()
    merged["plan_mode"] = mode if mode in PLAN_MODES else "manual"

    raw_directive = raw.get("planning_directive")
    if raw_directive is not None:
        merged["planning_directive"] = str(raw_directive).strip()[:4000]

    def _clamp_int(key: str, low: int, high: int, fallback: int) -> int:
        try:
            return max(low, min(high, int(raw.get(key, fallback))))
        except Exception:
            return fallback

    merged["auto_plan_min_steps_hint"] = _clamp_int("auto_plan_min_steps_hint", 2, 20, 3)
    merged["resume_extra_steps"] = _clamp_int("resume_extra_steps", 1, 50, 10)
    merged["retention_days"] = _clamp_int("retention_days", 0, 365, 14)
    merged["approval_timeout_seconds"] = _clamp_int("approval_timeout_seconds", 30, 1800, 300)

    inferred_mode = days_to_retention_mode(merged["retention_days"])
    for ret_key in ("plans_retention", "agent_retention", "flows_retention"):
        raw_ret = raw.get(ret_key)
        if raw_ret is not None:
            cand = str(raw_ret).strip().lower()
            merged[ret_key] = cand if cand in VALID_LIST_RETENTIONS else inferred_mode
        else:
            merged[ret_key] = inferred_mode

    return merged


def _resolve_cfg_mgr(explicit_cfg_mgr: Any = None) -> Any:
    if explicit_cfg_mgr is not None:
        return explicit_cfg_mgr
    import sys
    sys_mgr = getattr(sys, "hecos_config_manager", None)
    if sys_mgr is not None:
        return sys_mgr
    try:
        from hecos.app.config import ConfigManager
        return ConfigManager()
    except Exception:
        return None


def get_action_plans_config(cfg_mgr: Any = None, raw_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Return normalized runtime config for `plugins.ACTION_PLANS`."""
    raw_block: Optional[Dict[str, Any]] = None
    if isinstance(raw_config, dict):
        candidate = (raw_config.get("plugins") or {}).get("ACTION_PLANS")
        if isinstance(candidate, dict):
            raw_block = candidate

    if raw_block is None:
        mgr = _resolve_cfg_mgr(cfg_mgr)
        if mgr is not None:
            try:
                cfg_dict = getattr(mgr, "config", None) or {}
                candidate = (cfg_dict.get("plugins") or {}).get("ACTION_PLANS")
                if isinstance(candidate, dict):
                    raw_block = candidate
            except Exception:
                raw_block = None

    return normalize_action_plans_config(raw_block)


def save_action_plans_config(updates: Dict[str, Any], cfg_mgr: Any = None) -> Dict[str, Any]:
    """Validate, merge, and persist `plugins.ACTION_PLANS` settings via ConfigManager."""
    current = get_action_plans_config(cfg_mgr=cfg_mgr)
    combined = {**current, **(updates or {})}
    clean = normalize_action_plans_config(combined)

    mgr = _resolve_cfg_mgr(cfg_mgr)
    if mgr is not None and hasattr(mgr, "config"):
        mgr.config.setdefault("plugins", {})
        existing = mgr.config["plugins"].get("ACTION_PLANS")
        if isinstance(existing, dict):
            existing.update(clean)
        else:
            mgr.config["plugins"]["ACTION_PLANS"] = dict(clean)
        if hasattr(mgr, "save_config"):
            mgr.save_config()
    return clean


# ── Explicit Natural-Language Plan Intent Detection ──────────────────────────
# Camera framing ("in primo piano", "piano americano", "piano sequenza"),
# architecture ("piano terra"), and music ("suona il piano") are neutralized
# first so photography/chat prompts NEVER accidentally trigger an Action Plan.

import re as _re

_NON_PLAN_IDIOMS_RE = _re.compile(
    r"\b(?:"
    r"(?:in\s+)?(?:primo|secondo|terzo|ultimo)\s+piano|"
    r"pian[oi]\s+(?:american[oi]|sequenza|medi[oi]|lungh[oi]|terra|rialzat[oi]|superiore|inferiore)|"
    r"suon\w*\s+il\s+piano"
    r")\b",
    _re.IGNORECASE,
)

_EXPLICIT_CREATE_PLAN_RE = _re.compile(
    r"(?:"
    r"\b(?:fai|fammi|fate|crea|creami|prepara|prepararmi|progetta|scrivi|genera|elabora|definisci|imposta|costruisci|abbozza)\s+"
    r"(?:prima\s+|subito\s+)?(?:un|il)\s+piano\b|"
    r"\bpiano\s+(?:d['’]?\s*azione|di\s+azione|di\s+implementazione|operativo|di\s+lavoro|di\s+sviluppo|dettagliato|strutturato)\b|"
    r"\b(?:pianifica|organizza|suddividi|dividi|struttura)\s+(?:prima\s+)?(?:gli\s+step|i\s+passaggi|le\s+fasi|il\s+piano)\b|"
    r"\b(?:make|create|build|write|prepare|design|draft|generate)\s+(?:me\s+)?(?:first\s+)?"
    r"(?:an?\s+|the\s+)?(?:action\s+|implementation\s+|execution\s+|project\s+|step[- ]by[- ]step\s+)?plan\b|"
    r"\b(?:action|implementation)\s+plan\b|"
    r"\b(?:haz|hazme|crea|prepara|diseña)\s+(?:primero\s+)?un\s+plan\b|"
    r"\bplan\s+de\s+(?:acci[oó]n|implementaci[oó]n)\b"
    r")",
    _re.IGNORECASE,
)

_EXPLICIT_PLAN_IMMEDIATE_EXEC_RE = _re.compile(
    r"\b(?:"
    r"(?:e\s+poi\s+|ed?\s+)?(?:eseguil[oa]|avvial[oa]|esegui\s+subito|procedi\s+subito)|"
    r"(?:and\s+(?:then\s+)?)?(?:execute\s+it|run\s+it\s+immediately)"
    r")\b",
    _re.IGNORECASE,
)

_EXPLICIT_REVISE_PLAN_RE = _re.compile(
    r"\b(?:"
    r"(?:modifica|aggiorna|revisiona|cambia|correggi|riscrivi|adatta)\s+(?:il\s+piano|lo\s+step|gli\s+step|i\s+passaggi)|"
    r"(?:aggiungi|rimuovi|togli|inserisci)\s+(?:uno\s+step|un\s+passaggio|al\s+piano)|"
    r"(?:revise|update|modify|edit|change)\s+(?:the\s+)?(?:action\s+|implementation\s+)?(?:plan|steps?\b)|"
    r"(?:add|remove)\s+(?:a\s+)?step\s+(?:to|from)\s+(?:the\s+)?plan"
    r")\b",
    _re.IGNORECASE,
)


def is_explicit_plan_request_text(user_text: str) -> bool:
    """
    Return True ONLY when the user explicitly asks in natural language to create/design a plan
    (e.g. 'fai un piano per...', 'crea un piano d'azione', 'make an action plan'),
    ignoring photography/floor/music idioms such as 'foto in primo piano'.
    """
    raw = str(user_text or "").strip()
    if not raw or raw.startswith("/"):
        return False
    scrubbed = _NON_PLAN_IDIOMS_RE.sub(" ", raw)
    return bool(_EXPLICIT_CREATE_PLAN_RE.search(scrubbed))


def wants_immediate_plan_execution(user_text: str) -> bool:
    """Return True if an explicit plan request also asks to execute immediately in the same turn."""
    raw = str(user_text or "").strip()
    if not raw:
        return False
    return bool(_EXPLICIT_PLAN_IMMEDIATE_EXEC_RE.search(raw))


def is_explicit_plan_revision_text(user_text: str) -> bool:
    """Return True when the user explicitly asks to modify/revise an existing pending plan."""
    raw = str(user_text or "").strip()
    if not raw or raw.startswith("/"):
        return False
    scrubbed = _NON_PLAN_IDIOMS_RE.sub(" ", raw)
    return bool(_EXPLICIT_REVISE_PLAN_RE.search(scrubbed))

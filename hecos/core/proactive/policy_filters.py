"""
hecos/core/proactive/policy_filters.py
Pure payload condition filter (`match_filter`), Precision / Register resolver,
and unified Execution Action spec resolver for Proactive Companion rules.
"""
from __future__ import annotations

from typing import Any, Dict

ALLOWED_PRECISION_MODES = ("auto", "operational", "balanced", "conversational")
ALLOWED_EXECUTION_ACTIONS = ("none", "run_slash_command", "run_module_tool", "run_shell_command", "trigger_flow")
ALLOWED_EXECUTION_MODES = ("after_append", "before_context", "silent_only")
TECH_CATEGORIES = ("system", "security", "network", "ecosystem", "vision")


def _evaluate_single_condition(cond: Any, payload: Dict[str, Any]) -> bool:
    if not isinstance(cond, dict):
        return True
    field_name = str(cond.get("field") or "").strip()
    raw_val = cond.get("value")
    if not field_name or raw_val is None or str(raw_val).strip() == "":
        return True
    op = str(cond.get("operator") or "contains").strip().lower()
    actual_raw = payload.get(field_name)
    if actual_raw is None:
        return op == "not_contains"

    if op in ("gte", "lte", "gt", "lt"):
        try:
            a = float(actual_raw)
            b = float(raw_val)
            if op == "gte":
                return a >= b
            if op == "lte":
                return a <= b
            if op == "gt":
                return a > b
            return a < b
        except (TypeError, ValueError):
            return False

    actual_txt = str(actual_raw).strip().lower()
    terms = [t.strip().lower() for t in str(raw_val).split(",") if t.strip()]
    if not terms:
        return True
    if op == "equals":
        return any(actual_txt == t for t in terms)
    if op == "not_contains":
        return all(t not in actual_txt for t in terms)
    return any(t in actual_txt for t in terms)


def evaluate_match_filter(match_filter: Any, payload: Any) -> bool:
    """
    Evaluate optional rule condition against an event payload.
    Supports both:
      - Legacy single condition: `{field, operator, value}`
      - Multi-condition group:   `{logic: "AND"|"OR", conditions: [{field, operator, value}, ...]}`
    Supports CSV alternatives for string checks (e.g. 'cat, gatto' or 'montagne, mountain').
    Returns True if no active filter is configured.
    """
    if not isinstance(match_filter, dict):
        return True
    pl = payload if isinstance(payload, dict) else {}

    conditions = match_filter.get("conditions")
    if isinstance(conditions, list):
        active = [
            c for c in conditions
            if isinstance(c, dict)
            and str(c.get("field") or "").strip()
            and c.get("value") is not None
            and str(c.get("value")).strip() != ""
        ]
        if not active:
            return True
        logic = str(match_filter.get("logic") or "AND").strip().upper()
        results = [_evaluate_single_condition(c, pl) for c in active]
        return any(results) if logic == "OR" else all(results)

    return _evaluate_single_condition(match_filter, pl)


def resolve_precision_mode(rule: Any, eff_cfg: Any, cat_id: str, rule_sev: str) -> str:
    """Resolve effective Precision / Register (`operational` | `balanced` | `conversational`)."""
    raw_prec = str(
        getattr(rule, "precision_mode", None)
        or getattr(eff_cfg, "default_precision_mode", "auto")
        or "auto"
    ).strip().lower()
    if raw_prec not in ALLOWED_PRECISION_MODES:
        raw_prec = "auto"
    if raw_prec == "auto":
        return "operational" if (cat_id in TECH_CATEGORIES or rule_sev in ("important", "critical")) else "conversational"
    return raw_prec


def _get_field(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def resolve_execution_spec(rule: Any, ev_def: Any) -> tuple[str, Dict[str, Any], str, bool]:
    """Resolve `(action, params, mode, suppress_if_empty)` with rule overriding event def."""
    act = str(
        _get_field(rule, "execution_action", "")
        or _get_field(ev_def, "execution_action", "")
        or "none"
    ).strip().lower()
    # Transparent fallback for any unmigrated dict carrying generate_image
    params = dict(_get_field(rule, "execution_params", None) or {})
    if not params and ev_def is not None:
        params = dict(_get_field(ev_def, "execution_params", None) or {})
    if act == "generate_image":
        prompt = str(params.get("prompt") or "{text}").strip() or "{text}"
        act = "run_slash_command"
        params = {"command": f"/img {prompt}"}
    if act not in ALLOWED_EXECUTION_ACTIONS:
        act = "none"

    mode = str(
        _get_field(rule, "execution_mode", "")
        or _get_field(ev_def, "execution_mode", "")
        or "after_append"
    ).strip().lower()
    if mode not in ALLOWED_EXECUTION_MODES:
        mode = "after_append"

    r_sup = _get_field(rule, "suppress_if_empty", None)
    sup_empty = bool(r_sup) if r_sup is not None else bool(_get_field(ev_def, "suppress_if_empty", False))
    return act, params, mode, sup_empty


def resolve_execution_action(rule: Any, ev_def: Any) -> tuple[str, Dict[str, Any]]:
    """Backward-compatible wrapper returning `(action, params)`."""
    act, params, _, _ = resolve_execution_spec(rule, ev_def)
    return act, params

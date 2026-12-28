"""
hecos/core/proactive/flows_tree/condition_expr.py
Bidirectional translator between visual condition rows ({field, operator, value})
and Jinja2 boolean expressions evaluated by Hecos Flows `eval_condition()`.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

SUPPORTED_OPS = (
    "contains",
    "not_contains",
    "equals",
    "not_equals",
    "starts_with",
    "ends_with",
    "gte",
    "lte",
    "gt",
    "lt",
    "is_empty",
    "not_empty",
)

_NUM_OP_MAP = {"gte": ">=", "lte": "<=", "gt": ">", "lt": "<"}
_REV_NUM_OP_MAP = {">=": "gte", "<=": "lte", ">": "gt", "<": "lt"}


def _py_str_literal(val: str) -> str:
    return "'" + str(val).replace("\\", "\\\\").replace("'", "\\'") + "'"


def _is_ident(name: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(name or "").strip()))


def _single_row_to_jinja(row: Dict[str, Any]) -> str:
    field = str(row.get("field") or "").strip()
    op = str(row.get("operator") or "contains").strip().lower()
    raw_val = row.get("value")
    if not field or not _is_ident(field):
        return ""

    if op == "is_empty":
        return f"({field} is none or ({field}|string|trim) == '')"
    if op == "not_empty":
        return f"({field} is not none and ({field}|string|trim) != '')"

    if raw_val is None or str(raw_val).strip() == "":
        return ""

    if op in _NUM_OP_MAP:
        num_txt = str(raw_val).strip().replace(",", ".")
        try:
            float(num_txt)
        except ValueError:
            num_txt = _py_str_literal(num_txt)
        return f"{field} {_NUM_OP_MAP[op]} {num_txt}"

    terms = [t.strip() for t in str(raw_val).split(",") if t.strip()]
    if not terms:
        return ""

    if op == "equals":
        parts = [f"({field}|string|trim|lower == {_py_str_literal(t.lower())})" for t in terms]
        return parts[0] if len(parts) == 1 else "(" + " or ".join(parts) + ")"
    if op == "not_equals":
        parts = [f"({field}|string|trim|lower != {_py_str_literal(t.lower())})" for t in terms]
        return parts[0] if len(parts) == 1 else "(" + " and ".join(parts) + ")"
    if op == "starts_with":
        parts = [f"({field}|string|trim|lower).startswith({_py_str_literal(t.lower())})" for t in terms]
        return parts[0] if len(parts) == 1 else "(" + " or ".join(parts) + ")"
    if op == "ends_with":
        parts = [f"({field}|string|trim|lower).endswith({_py_str_literal(t.lower())})" for t in terms]
        return parts[0] if len(parts) == 1 else "(" + " or ".join(parts) + ")"
    if op == "not_contains":
        parts = [f"({_py_str_literal(t.lower())} not in ({field}|string|lower))" for t in terms]
        return parts[0] if len(parts) == 1 else "(" + " and ".join(parts) + ")"
    # Default: contains
    parts = [f"({_py_str_literal(t.lower())} in ({field}|string|lower))" for t in terms]
    return parts[0] if len(parts) == 1 else "(" + " or ".join(parts) + ")"


def condition_to_jinja(cond: Any) -> str:
    """Convert visual condition object or raw expression string to Jinja2 boolean expression."""
    if isinstance(cond, str):
        return cond.strip()
    if not isinstance(cond, dict):
        return ""
    if cond.get("mode") == "raw" or (cond.get("expr") and not cond.get("conditions") and not cond.get("field")):
        return str(cond.get("expr") or "").strip()

    rows = cond.get("conditions")
    if isinstance(rows, list):
        parts = [p for p in (_single_row_to_jinja(r) for r in rows if isinstance(r, dict)) if p]
        if not parts:
            return ""
        logic = "or" if str(cond.get("logic") or "AND").strip().upper() == "OR" else "and"
        if len(parts) == 1:
            return parts[0]
        return f" {logic} ".join(parts)

    return _single_row_to_jinja(cond)


def match_filter_to_jinja(match_filter: Any) -> str:
    """Convert a legacy Companion `match_filter` dict into a Flows Jinja2 expression."""
    return condition_to_jinja(match_filter)


def _split_top_level(expr: str, kw: str) -> List[str]:
    """Split expression by top-level ` and ` / ` or ` outside quotes and parentheses."""
    parts: List[str] = []
    depth = 0
    quote: str | None = None
    buf_start = 0
    i = 0
    n = len(expr)
    token = f" {kw} "
    tlen = len(token)
    while i < n:
        ch = expr[i]
        if quote:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == quote:
                quote = None
        else:
            if ch in ("'", '"'):
                quote = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif depth == 0 and expr[i:i + tlen].lower() == token:
                parts.append(expr[buf_start:i].strip())
                i += tlen
                buf_start = i
                continue
        i += 1
    parts.append(expr[buf_start:].strip())
    return [p for p in parts if p]


def _unwrap_outer_parens(s: str) -> str:
    t = s.strip()
    while t.startswith("(") and t.endswith(")"):
        depth = 0
        quote: str | None = None
        wraps = True
        for i, ch in enumerate(t):
            if quote:
                if ch == "\\" and i + 1 < len(t):
                    continue
                if ch == quote:
                    quote = None
            else:
                if ch in ("'", '"'):
                    quote = ch
                elif ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                    if depth == 0 and i < len(t) - 1:
                        wraps = False
                        break
        if wraps and depth == 0:
            t = t[1:-1].strip()
        else:
            break
    return t


def _parse_single_atom(atom: str) -> Dict[str, Any] | None:
    s = _unwrap_outer_parens(atom)
    if not s:
        return None

    m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\s+is\s+none\s+or\s+\(\1\|string\|trim\)\s*==\s*''", s)
    if m:
        return {"field": m.group(1), "operator": "is_empty", "value": ""}
    m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\s+is\s+not\s+none\s+and\s+\(\1\|string\|trim\)\s*!=\s*''", s)
    if m:
        return {"field": m.group(1), "operator": "not_empty", "value": ""}

    # Numeric or simple equality comparison: `cpu >= 85`
    m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\s*(>=|<=|>|<)\s*(-?\d+(?:\.\d+)?)", s)
    if m:
        return {"field": m.group(1), "operator": _REV_NUM_OP_MAP[m.group(2)], "value": m.group(3)}

    # Simple equality: `status == 'ok'`
    m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\s*(==|!=)\s*'([^']*)'", s)
    if m:
        return {"field": m.group(1), "operator": "equals" if m.group(2) == "==" else "not_equals", "value": m.group(3)}

    # String filter equality / inequality
    m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\|string\|trim\|lower\s*(==|!=)\s*'([^']*)'", s)
    if m:
        return {"field": m.group(1), "operator": "equals" if m.group(2) == "==" else "not_equals", "value": m.group(3)}

    # starts_with / ends_with
    m = re.fullmatch(r"\(([A-Za-z_][A-Za-z0-9_]*)\|string\|trim\|lower\)\.(startswith|endswith)\('([^']*)'\)", s)
    if m:
        op = "starts_with" if m.group(2) == "startswith" else "ends_with"
        return {"field": m.group(1), "operator": op, "value": m.group(3)}

    # contains / not_contains
    m = re.fullmatch(r"'([^']*)'\s+(not\s+in|in)\s+\(([A-Za-z_][A-Za-z0-9_]*)\|string\|lower\)", s)
    if m:
        op = "not_contains" if "not" in m.group(2) else "contains"
        return {"field": m.group(3), "operator": op, "value": m.group(1)}

    # Check CSV group (e.g. `('a' in (text|string|lower)) or ('b' in (text|string|lower))`)
    for kw, allowed_op in (("or", ("contains", "equals", "starts_with", "ends_with")), ("and", ("not_contains", "not_equals"))):
        sub = _split_top_level(s, kw)
        if len(sub) > 1:
            parsed_sub = [_parse_single_atom(p) for p in sub]
            if all(parsed_sub):
                f0 = parsed_sub[0]["field"]
                o0 = parsed_sub[0]["operator"]
                if o0 in allowed_op and all(p["field"] == f0 and p["operator"] == o0 for p in parsed_sub):
                    return {"field": f0, "operator": o0, "value": ", ".join(p["value"] for p in parsed_sub)}

    return None


def jinja_to_condition(expr: str) -> Dict[str, Any]:
    """Parse a Jinja2 boolean expression into visual mode if lossless, else raw mode."""
    clean = str(expr or "").strip()
    if clean.startswith("{{") and clean.endswith("}}"):
        clean = clean[2:-2].strip()
    if not clean:
        return {"mode": "visual", "logic": "AND", "conditions": []}

    # Try single atom first (also collapses CSV groups)
    single = _parse_single_atom(clean)
    if single:
        return {"mode": "visual", "logic": "AND", "conditions": [single]}

    # Try top-level AND / OR
    and_parts = _split_top_level(clean, "and")
    if len(and_parts) > 1:
        rows = [_parse_single_atom(p) for p in and_parts]
        if all(rows):
            return {"mode": "visual", "logic": "AND", "conditions": rows}

    or_parts = _split_top_level(clean, "or")
    if len(or_parts) > 1:
        rows = [_parse_single_atom(p) for p in or_parts]
        if all(rows):
            return {"mode": "visual", "logic": "OR", "conditions": rows}

    return {"mode": "raw", "expr": clean, "logic": "AND", "conditions": []}

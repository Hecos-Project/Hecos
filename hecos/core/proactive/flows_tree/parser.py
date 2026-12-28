"""
hecos/core/proactive/flows_tree/parser.py
Converts a Hecos Flows YAML `pipeline` array (DAG or inline branches) into a
nested JSON block tree for Proactive Companion's layered Logic & Blocks editor.
Unrecognized or multi-parent DAG nodes are preserved verbatim as `raw_node` blocks.
"""
from __future__ import annotations

from typing import Any, Dict, List, Set, Tuple

from hecos.core.logging import logger
from hecos.core.proactive.flows_tree.condition_expr import jinja_to_condition


def _dep_pairs(step: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Return list of `(parent_step_id, branch_name)` for a pipeline step."""
    out: List[Tuple[str, str]] = []
    for dep in (step.get("depends_on") or []):
        if isinstance(dep, str):
            out.append((dep.strip(), ""))
        elif isinstance(dep, dict) and (dep.get("node") or dep.get("step")):
            parent_ref = str(dep.get("node") or dep.get("step") or "").strip()
            b = str(dep.get("branch") or "").strip()
            if b in ("else", "else_branch", "false"):
                b = "false_branch"
            elif b == "true":
                b = "true_branch"
            out.append((parent_ref, b))
    return out


def _as_list(val: Any) -> List[Dict[str, Any]]:
    if isinstance(val, list):
        return [x for x in val if isinstance(x, dict)]
    if isinstance(val, dict):
        return [val]
    return []


def _parse_inline_steps(raw_steps: Any) -> List[Dict[str, Any]]:
    items = _as_list(raw_steps)
    return [_parse_single_step(s, {}, set(), inline=True) for s in items]


def _make_branch_obj(label: str, expr: str, steps: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "label": label,
        "expr": str(expr or ""),
        "condition": jinja_to_condition(expr),
        "steps": steps,
    }


def _parse_leaf_action(step: Dict[str, Any]) -> Dict[str, Any]:
    sid = str(step.get("id") or "").strip()
    act = str(step.get("action") or "").strip()
    p = dict(step.get("params") or {})
    out_as = str(step.get("output_as") or "").strip()

    if act == "COMPANION__announce":
        raw_ch = p.get("channels")
        if isinstance(raw_ch, list):
            ch_list = [str(c).strip() for c in raw_ch if str(c).strip()]
        elif isinstance(raw_ch, str) and raw_ch.strip():
            ch_list = [c.strip() for c in raw_ch.split(",") if c.strip()]
        else:
            ch_list = ["voice_tts", "webui_chat"]
        return {
            "type": "notify",
            "id": sid,
            "message": str(p.get("message") or ""),
            "channels": ch_list,
            "severity": str(p.get("severity") or "info"),
            "precision_mode": str(p.get("precision_mode") or ""),
            "topic": str(p.get("topic") or ""),
        }
    if act == "EXECUTOR__execute_slash_command":
        return {"type": "slash_cmd", "id": sid, "command": str(p.get("command") or ""), "output_as": out_as}
    if act == "EXECUTOR__execute_shell_command":
        return {
            "type": "shell_cmd",
            "id": sid,
            "command": str(p.get("command") or ""),
            "cwd": str(p.get("cwd") or ""),
            "timeout_sec": int(p.get("timeout_sec") or 30),
            "show_output_in_chat": p.get("show_output_in_chat", True) is not False,
            "output_as": out_as,
        }
    if act == "FLOWS__run_flow":
        return {
            "type": "run_flow",
            "id": sid,
            "flow_id": str(p.get("flow_id") or ""),
            "wait": bool(p.get("wait", True)),
            "pass_context": bool(p.get("pass_context", True)),
            "output_as": out_as,
        }
    if act == "LOGIC__delay":
        return {"type": "delay", "id": sid, "seconds": p.get("seconds", 5)}
    if act == "LOGIC__set_variable":
        return {"type": "set_variable", "id": sid, "name": str(p.get("name") or ""), "value": p.get("value", "")}
    if act == "LOGIC__template":
        return {"type": "template", "id": sid, "template": str(p.get("template") or ""), "output_as": str(p.get("output_as") or out_as or "template_result")}
    if act == "AI__prompt":
        return {
            "type": "ai_prompt",
            "id": sid,
            "prompt": str(p.get("prompt") or ""),
            "global_preset": str(p.get("global_preset") or ""),
            "save_to_chat": bool(p.get("save_to_chat", True)),
            "timeout_seconds": int(p.get("timeout_seconds") or 0),
            "on_timeout_continue": bool(p.get("on_timeout_continue", False)),
            "output_as": out_as or "ai_response",
        }
    if act == "LOGIC__http_request":
        return {
            "type": "http_request",
            "id": sid,
            "method": str(p.get("method") or "GET").upper(),
            "url": str(p.get("url") or ""),
            "headers": p.get("headers") if isinstance(p.get("headers"), dict) else {},
            "body": p.get("body") if p.get("body") is not None else "",
            "output_as": str(p.get("output_as") or out_as or "http_response"),
        }
    if act == "LOGIC__abort":
        return {"type": "abort", "id": sid, "reason": str(p.get("reason") or "")}

    # Generic module tool call (e.g. WEATHER_PRO__get_forecast)
    if "__" in act and not act.startswith(("LOGIC__", "CONTROL__", "TRIGGER__")):
        return {
            "type": "module_tool",
            "id": sid,
            "action": act,
            "params": p,
            "output_as": out_as,
        }

    return {
        "type": "raw_node",
        "id": sid,
        "action": act,
        "params": p,
        "output_as": out_as,
        "raw": dict(step),
    }


def _parse_single_step(
    step: Dict[str, Any],
    children_map: Dict[str, List[Tuple[str, Dict[str, Any]]]],
    visited: Set[str],
    *,
    inline: bool = False,
) -> Dict[str, Any]:
    sid = str(step.get("id") or "").strip()
    act = str(step.get("action") or "").strip()
    p = dict(step.get("params") or {})
    if sid:
        visited.add(sid)

    if act == "LOGIC__if_else":
        # Legacy inline single-condition schema
        if "condition" in p and "branches" not in p:
            t_steps = _parse_inline_steps(p.get("true_branch"))
            f_steps = _parse_inline_steps(p.get("false_branch"))
            return {
                "type": "if_else",
                "id": sid,
                "branches": [_make_branch_obj("IF", str(p.get("condition") or ""), t_steps)],
                "else_steps": f_steps,
            }
        # Multi-branch schema (either inline `branch_steps` or DAG `depends_on`)
        raw_branches = p.get("branches") if isinstance(p.get("branches"), list) else []
        inline_bsteps = p.get("branch_steps") if isinstance(p.get("branch_steps"), list) else None
        branches_out: List[Dict[str, Any]] = []
        for idx, cond in enumerate(raw_branches):
            lbl = "IF" if idx == 0 else "ELSE IF"
            if inline or inline_bsteps is not None:
                raw_s = inline_bsteps[idx] if (inline_bsteps and idx < len(inline_bsteps)) else []
                steps_out = _parse_inline_steps(raw_s)
            else:
                bkey = f"branch_{idx}"
                bkey_alt = "true_branch" if idx == 0 else ""
                kids = [
                    child for br, child in children_map.get(sid, [])
                    if br == bkey or (bkey_alt and br == bkey_alt)
                ]
                steps_out = _walk_chain_list(kids, children_map, visited)
            branches_out.append(_make_branch_obj(lbl, str(cond or ""), steps_out))

        if inline or "else_steps" in p or "false_branch" in p:
            else_out = _parse_inline_steps(p.get("else_steps") if "else_steps" in p else p.get("false_branch"))
        else:
            else_kids = [child for br, child in children_map.get(sid, []) if br == "false_branch"]
            else_out = _walk_chain_list(else_kids, children_map, visited)

        return {"type": "if_else", "id": sid, "branches": branches_out, "else_steps": else_out}

    if act == "LOGIC__switch":
        raw_br = p.get("branches") if isinstance(p.get("branches"), dict) else {}
        cases: List[Dict[str, Any]] = []
        for k, v in raw_br.items():
            cases.append({"key": str(k), "steps": _parse_inline_steps(v)})
        def_steps = _parse_inline_steps(p.get("default"))
        # Also pick up DAG children if a visual graph wired branch_<key> / false_branch
        if not inline and sid in children_map:
            for br, child in children_map[sid]:
                if br == "false_branch":
                    def_steps.extend(_walk_chain(child, children_map, visited))
                elif br.startswith("branch_"):
                    k = br[7:]
                    existing = next((c for c in cases if c["key"] == k), None)
                    more = _walk_chain(child, children_map, visited)
                    if existing:
                        existing["steps"].extend(more)
                    else:
                        cases.append({"key": k, "steps": more})
        return {
            "type": "switch",
            "id": sid,
            "expression": str(p.get("expression") or ""),
            "cases": cases,
            "default_steps": def_steps,
        }

    if act == "LOGIC__loop":
        return {
            "type": "loop",
            "id": sid,
            "over": str(p.get("over") or ""),
            "as_var": str(p.get("as_var") or "item"),
            "steps": _parse_inline_steps(p.get("body")),
        }

    if act in ("LOGIC__and_gate", "LOGIC__or_gate"):
        node_type = "and_gate" if act == "LOGIC__and_gate" else "or_gate"
        raw_conds = p.get("conditions") if isinstance(p.get("conditions"), list) else []
        true_steps = _parse_inline_steps(p.get("on_success"))
        false_steps = _parse_inline_steps(p.get("on_fail"))
        if not inline and sid in children_map:
            for br, child in children_map[sid]:
                if br == "false_branch":
                    false_steps.extend(_walk_chain(child, children_map, visited))
                else:
                    true_steps.extend(_walk_chain(child, children_map, visited))
        return {
            "type": node_type,
            "id": sid,
            "conditions": [{"expr": str(c), "condition": jinja_to_condition(str(c))} for c in raw_conds],
            "true_steps": true_steps,
            "false_steps": false_steps,
        }

    return _parse_leaf_action(step)


def _walk_chain(
    start_step: Dict[str, Any],
    children_map: Dict[str, List[Tuple[str, Dict[str, Any]]]],
    visited: Set[str],
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    cur: Dict[str, Any] | None = start_step
    while cur is not None:
        sid = str(cur.get("id") or "").strip()
        if sid and sid in visited:
            break
        block = _parse_single_step(cur, children_map, visited, inline=False)
        out.append(block)
        # Branching nodes consume their own branch children
        if block["type"] in ("if_else", "switch", "and_gate", "or_gate"):
            break
        next_kids = [c for br, c in children_map.get(sid, []) if not br]
        if len(next_kids) == 1:
            cur = next_kids[0]
        else:
            for extra in next_kids:
                out.extend(_walk_chain(extra, children_map, visited))
            cur = None
    return out


def _walk_chain_list(
    starts: List[Dict[str, Any]],
    children_map: Dict[str, List[Tuple[str, Dict[str, Any]]]],
    visited: Set[str],
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for st in starts:
        out.extend(_walk_chain(st, children_map, visited))
    return out


def pipeline_to_tree(pipeline: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], bool]:
    """
    Convert a Flows YAML `pipeline` list into `(tree_blocks, has_unsupported_nodes)`.
    """
    if not isinstance(pipeline, list) or not pipeline:
        return [], False

    steps = [s for s in pipeline if isinstance(s, dict)]
    by_id: Dict[str, Dict[str, Any]] = {str(s.get("id") or ""): s for s in steps if s.get("id")}
    children_map: Dict[str, List[Tuple[str, Dict[str, Any]]]] = {}
    multi_parent_ids: Set[str] = set()
    roots: List[Dict[str, Any]] = []

    for s in steps:
        sid = str(s.get("id") or "")
        if s.get("action") == "CONTROL__start":
            continue
        deps = _dep_pairs(s)
        if len({d[0] for d in deps}) > 1:
            multi_parent_ids.add(sid)
            roots.append(s)
            continue
        if not deps:
            roots.append(s)
            continue
        pid, br = deps[0]
        if pid in by_id and by_id[pid].get("action") == "CONTROL__start":
            roots.append(s)
        elif pid in by_id:
            children_map.setdefault(pid, []).append((br, s))
        else:
            roots.append(s)

    visited: Set[str] = set()
    tree: List[Dict[str, Any]] = []
    for r in roots:
        rid = str(r.get("id") or "")
        if rid in multi_parent_ids:
            visited.add(rid)
            tree.append({
                "type": "raw_node",
                "id": rid,
                "action": str(r.get("action") or ""),
                "params": dict(r.get("params") or {}),
                "depends_on": list(r.get("depends_on") or []),
                "raw": dict(r),
                "reason": "multi_parent_dag",
            })
        else:
            tree.extend(_walk_chain(r, children_map, visited))

    # Safety net: append any unvisited step as raw_node so nothing is ever lost
    for s in steps:
        sid = str(s.get("id") or "")
        if s.get("action") == "CONTROL__start" or sid in visited:
            continue
        tree.append({
            "type": "raw_node",
            "id": sid,
            "action": str(s.get("action") or ""),
            "params": dict(s.get("params") or {}),
            "depends_on": list(s.get("depends_on") or []),
            "raw": dict(s),
            "reason": "unlinked",
        })

    def _has_raw(blocks: List[Dict[str, Any]]) -> bool:
        for b in blocks:
            if b.get("type") == "raw_node":
                return True
            for k in ("steps", "else_steps", "default_steps", "true_steps", "false_steps"):
                if isinstance(b.get(k), list) and _has_raw(b[k]):
                    return True
            for br in (b.get("branches") or []):
                if isinstance(br, dict) and _has_raw(br.get("steps") or []):
                    return True
            for cs in (b.get("cases") or []):
                if isinstance(cs, dict) and _has_raw(cs.get("steps") or []):
                    return True
        return False

    has_raw = _has_raw(tree)
    logger.debug(
        "PROACTIVE:TREE",
        f"Parsed pipeline ({len(steps)} steps) -> {len(tree)} root block(s), has_unsupported={has_raw}.",
    )
    return tree, has_raw

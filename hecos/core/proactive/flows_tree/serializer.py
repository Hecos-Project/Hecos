"""
hecos/core/proactive/flows_tree/serializer.py
Converts Proactive Companion's nested block-tree JSON back into a valid,
auto-positioned Hecos Flows YAML `pipeline` array.
Top-level `if_else` emits DAG nodes (`branches` + `depends_on` branch keys) so
Flows' React canvas renders cleanly; nested blocks inside `switch`/`loop`/`and_gate`/`or_gate`
emit inline step lists executed recursively by `_execute_branch()`.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from hecos.core.logging import logger
from hecos.core.proactive.flows_tree.condition_expr import condition_to_jinja


class _IdGen:
    def __init__(self) -> None:
        self._counts: Dict[str, int] = {}
        self._used: set[str] = set()

    def alloc(self, prefix: str, preferred: str = "") -> str:
        clean_pref = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(preferred or "")).strip("_")
        if clean_pref and clean_pref not in self._used:
            self._used.add(clean_pref)
            return clean_pref
        base = re.sub(r"[^a-z0-9_]+", "_", prefix.lower()).strip("_") or "step"
        while True:
            n = self._counts.get(base, 0) + 1
            self._counts[base] = n
            cand = f"{base}_{n}"
            if cand not in self._used:
                self._used.add(cand)
                return cand


def _resolve_expr(obj: Dict[str, Any]) -> str:
    if isinstance(obj.get("condition"), dict):
        ex = condition_to_jinja(obj["condition"])
        if ex:
            return ex
    return str(obj.get("expr") or "").strip()


def _serialize_leaf_dict(block: Dict[str, Any], ids: _IdGen) -> Dict[str, Any]:
    btype = str(block.get("type") or "").strip().lower()
    sid = ids.alloc(btype or "step", str(block.get("id") or ""))
    out_as = str(block.get("output_as") or "").strip()

    if btype == "notify":
        ch = block.get("channels") or ["voice_tts", "webui_chat"]
        ch_str = ",".join(str(c).strip() for c in ch if str(c).strip()) if isinstance(ch, list) else str(ch)
        node: Dict[str, Any] = {
            "id": sid,
            "action": "COMPANION__announce",
            "params": {
                "message": str(block.get("message") or ""),
                "channels": ch_str,
                "severity": str(block.get("severity") or "info"),
                "precision_mode": str(block.get("precision_mode") or ""),
                "topic": str(block.get("topic") or ""),
            },
        }
        return node
    if btype == "slash_cmd":
        node = {
            "id": sid,
            "action": "EXECUTOR__execute_slash_command",
            "params": {"command": str(block.get("command") or "")},
        }
        if out_as:
            node["output_as"] = out_as
        return node
    if btype == "shell_cmd":
        p: Dict[str, Any] = {
            "command": str(block.get("command") or ""),
            "timeout_sec": int(block.get("timeout_sec") or 30),
            "show_output_in_chat": bool(block.get("show_output_in_chat", True)),
        }
        if block.get("cwd"):
            p["cwd"] = str(block["cwd"])
        node = {"id": sid, "action": "EXECUTOR__execute_shell_command", "params": p}
        if out_as:
            node["output_as"] = out_as
        return node
    if btype == "run_flow":
        node = {
            "id": sid,
            "action": "FLOWS__run_flow",
            "params": {
                "flow_id": str(block.get("flow_id") or ""),
                "wait": bool(block.get("wait", True)),
                "pass_context": bool(block.get("pass_context", True)),
            },
        }
        if out_as:
            node["output_as"] = out_as
        return node
    if btype == "delay":
        return {"id": sid, "action": "LOGIC__delay", "params": {"seconds": float(block.get("seconds") or 1)}}
    if btype == "set_variable":
        return {
            "id": sid,
            "action": "LOGIC__set_variable",
            "params": {"name": str(block.get("name") or ""), "value": block.get("value", "")},
        }
    if btype == "template":
        return {
            "id": sid,
            "action": "LOGIC__template",
            "params": {
                "template": str(block.get("template") or ""),
                "output_as": str(block.get("output_as") or "template_result"),
            },
        }
    if btype == "ai_prompt":
        p = {
            "prompt": str(block.get("prompt") or ""),
            "global_preset": str(block.get("global_preset") or ""),
            "save_to_chat": bool(block.get("save_to_chat", True)),
            "timeout_seconds": int(block.get("timeout_seconds") or 0),
            "on_timeout_continue": bool(block.get("on_timeout_continue", False)),
        }
        node = {"id": sid, "action": "AI__prompt", "params": p, "output_as": out_as or "ai_response"}
        return node
    if btype == "http_request":
        p = {
            "method": str(block.get("method") or "GET").upper(),
            "url": str(block.get("url") or ""),
            "headers": block.get("headers") if isinstance(block.get("headers"), dict) else {},
            "output_as": str(block.get("output_as") or out_as or "http_response"),
        }
        if block.get("body") not in (None, ""):
            p["body"] = block["body"]
        return {"id": sid, "action": "LOGIC__http_request", "params": p, "output_as": p["output_as"]}
    if btype == "abort":
        return {"id": sid, "action": "LOGIC__abort", "params": {"reason": str(block.get("reason") or "")}}
    if btype == "module_tool":
        node = {
            "id": sid,
            "action": str(block.get("action") or ""),
            "params": dict(block.get("params") or {}),
        }
        if out_as:
            node["output_as"] = out_as
        return node
    # raw_node — preserve verbatim
    raw = dict(block.get("raw") or {})
    if raw:
        raw["id"] = sid if not raw.get("id") else str(raw["id"])
        ids._used.add(raw["id"])
        return raw
    return {
        "id": sid,
        "action": str(block.get("action") or "LOGIC__abort"),
        "params": dict(block.get("params") or {}),
    }


def _serialize_inline_list(blocks: List[Dict[str, Any]], ids: _IdGen) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for b in (blocks or []):
        if not isinstance(b, dict):
            continue
        btype = str(b.get("type") or "").lower()
        sid = ids.alloc(btype or "step", str(b.get("id") or ""))
        if btype == "if_else":
            branches = b.get("branches") or []
            exprs = [_resolve_expr(br) or "false" for br in branches]
            bsteps = [_serialize_inline_list(br.get("steps") or [], ids) for br in branches]
            esteps = _serialize_inline_list(b.get("else_steps") or [], ids)
            out.append({
                "id": sid,
                "action": "LOGIC__if_else",
                "params": {"branches": exprs, "branch_steps": bsteps, "else_steps": esteps},
            })
        elif btype == "switch":
            cases = b.get("cases") or []
            br_dict = {str(c.get("key") or ""): _serialize_inline_list(c.get("steps") or [], ids) for c in cases}
            out.append({
                "id": sid,
                "action": "LOGIC__switch",
                "params": {
                    "expression": str(b.get("expression") or ""),
                    "branches": br_dict,
                    "default": _serialize_inline_list(b.get("default_steps") or [], ids),
                },
            })
        elif btype == "loop":
            out.append({
                "id": sid,
                "action": "LOGIC__loop",
                "params": {
                    "over": str(b.get("over") or ""),
                    "as_var": str(b.get("as_var") or "item"),
                    "body": _serialize_inline_list(b.get("steps") or [], ids),
                },
            })
        elif btype in ("and_gate", "or_gate"):
            conds = [_resolve_expr(c) for c in (b.get("conditions") or []) if isinstance(c, dict)]
            out.append({
                "id": sid,
                "action": "LOGIC__and_gate" if btype == "and_gate" else "LOGIC__or_gate",
                "params": {
                    "conditions": [c for c in conds if c],
                    "on_success": _serialize_inline_list(b.get("true_steps") or [], ids),
                    "on_fail": _serialize_inline_list(b.get("false_steps") or [], ids),
                },
            })
        else:
            node = _serialize_leaf_dict({**b, "id": sid}, ids)
            out.append(node)
    return out


def _emit_dag_list(
    blocks: List[Dict[str, Any]],
    pipeline: List[Dict[str, Any]],
    ids: _IdGen,
    *,
    dep: Optional[Any],
    x: int,
    y: int,
) -> Optional[str]:
    """Emit a sequence of blocks into the top-level DAG pipeline; returns last step id."""
    prev_dep = dep
    cur_x = x
    last_id: Optional[str] = None
    for b in (blocks or []):
        if not isinstance(b, dict):
            continue
        btype = str(b.get("type") or "").lower()
        if btype == "if_else":
            sid = ids.alloc("logic__if_else", str(b.get("id") or ""))
            branches = b.get("branches") or []
            exprs = [_resolve_expr(br) or "false" for br in branches]
            node: Dict[str, Any] = {
                "id": sid,
                "action": "LOGIC__if_else",
                "position": {"x": cur_x, "y": y},
                "params": {"branches": exprs},
            }
            if prev_dep is not None:
                node["depends_on"] = [prev_dep]
            pipeline.append(node)
            last_id = sid

            lane_y = y
            for idx, br in enumerate(branches):
                bsteps = br.get("steps") or []
                if bsteps:
                    _emit_dag_list(
                        bsteps,
                        pipeline,
                        ids,
                        dep={"node": sid, "branch": f"branch_{idx}"},
                        x=cur_x + 320,
                        y=lane_y,
                    )
                lane_y += 170
            esteps = b.get("else_steps") or []
            if esteps:
                _emit_dag_list(
                    esteps,
                    pipeline,
                    ids,
                    dep={"node": sid, "branch": "false_branch"},
                    x=cur_x + 320,
                    y=lane_y,
                )
            # In visual DAG, an if/else ends this linear chain (branches continue independently)
            return sid

        if btype in ("switch", "loop", "and_gate", "or_gate"):
            inline_node = _serialize_inline_list([b], ids)[0]
            inline_node["position"] = {"x": cur_x, "y": y}
            if prev_dep is not None:
                inline_node["depends_on"] = [prev_dep]
            pipeline.append(inline_node)
            prev_dep = inline_node["id"]
            last_id = inline_node["id"]
            cur_x += 300
            continue

        if btype == "raw_node" and isinstance(b.get("raw"), dict) and b.get("reason") == "multi_parent_dag":
            node = dict(b["raw"])
            node.setdefault("position", {"x": cur_x, "y": y})
            pipeline.append(node)
            last_id = str(node.get("id") or "")
            prev_dep = last_id or prev_dep
            cur_x += 300
            continue

        node = _serialize_leaf_dict(b, ids)
        node["position"] = {"x": cur_x, "y": y}
        if prev_dep is not None:
            node["depends_on"] = [prev_dep]
        pipeline.append(node)
        prev_dep = node["id"]
        last_id = node["id"]
        cur_x += 300
    return last_id


def tree_to_pipeline(tree: List[Dict[str, Any]], *, include_start: bool = True) -> List[Dict[str, Any]]:
    """Serialize a nested block-tree list into a complete Flows YAML `pipeline`."""
    ids = _IdGen()
    pipeline: List[Dict[str, Any]] = []
    start_dep: Optional[str] = None
    if include_start:
        ids._used.add("control__start_1")
        pipeline.append({
            "id": "control__start_1",
            "action": "CONTROL__start",
            "position": {"x": 80, "y": 180},
            "params": {"priority": 0},
        })
        start_dep = "control__start_1"

    _emit_dag_list(tree or [], pipeline, ids, dep=start_dep, x=360, y=180)
    logger.debug("PROACTIVE:TREE", f"Serialized {len(tree or [])} root block(s) -> {len(pipeline)} pipeline step(s).")
    return pipeline

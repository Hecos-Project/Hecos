"""
hecos/core/proactive/flows_bridge.py
Bidirectional SwarmUI <-> ComfyUI YAML bridge between Proactive Companion
(simple 3-step WHEN -> DO -> NOTIFY rules) and Hecos Flows (visual node graphs).

Every Proactive Event serializes cleanly to a valid Hecos Flow `.yaml`, and any
Flow with `companion:` metadata or `event`/`metric_watch` triggers syncs back
into Proactive Companion without ever flattening complex multi-node graphs.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

import yaml

from hecos.core.logging import logger

_COMPLEX_FLOW_ACTIONS = {
    "LOGIC__if_else", "LOGIC__switch", "LOGIC__loop", "LOGIC__delay",
    "LOGIC__and_gate", "LOGIC__or_gate", "LOGIC__http_request", "AI__prompt",
}


def topic_to_flow_id(topic: str) -> str:
    """Map a proactive topic (e.g. `custom.cat_alert`) to a valid Flows slug."""
    raw = re.sub(r"[^a-z0-9_-]+", "_", str(topic or "event").strip().lower()).strip("_-")
    if not raw:
        raw = "event"
    if not raw.startswith("cmp_"):
        raw = f"cmp_{raw}"
    return raw[:60]


def _translate_to_jinja(val: Any) -> Any:
    """Convert Companion `{var}` placeholders to Flows Jinja2 `{{ var }}`."""
    if isinstance(val, str):
        return re.sub(r"(?<!\{)\{([a-zA-Z0-9_]+)\}(?!\})", r"{{ \1 }}", val)
    if isinstance(val, list):
        return [_translate_to_jinja(v) for v in val]
    if isinstance(val, dict):
        return {str(k): _translate_to_jinja(v) for k, v in val.items()}
    return val


def _translate_from_jinja(val: Any) -> Any:
    """Convert Flows Jinja2 `{{ var }}` back to Companion `{var}`."""
    if isinstance(val, str):
        return re.sub(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}", r"{\1}", val)
    if isinstance(val, list):
        return [_translate_from_jinja(v) for v in val]
    if isinstance(val, dict):
        return {str(k): _translate_from_jinja(v) for k, v in val.items()}
    return val


def _build_flow_trigger(ev_meta: Dict[str, Any], rule: Dict[str, Any]) -> Dict[str, Any]:
    t_type = str(ev_meta.get("trigger_type") or "manual").strip().lower()
    tc = dict(ev_meta.get("trigger_config") or {})
    mf = dict((rule or {}).get("match_filter") or ev_meta.get("match_filter") or {})

    if t_type == "daily_time":
        hh, mm = "09", "00"
        t_str = str(tc.get("time") or "09:00").strip()
        if ":" in t_str:
            parts = t_str.split(":", 1)
            hh, mm = parts[0].zfill(2), parts[1].zfill(2)
        days = tc.get("days")
        dow = ",".join(str(d)[:3].lower() for d in days) if isinstance(days, list) and days else "*"
        return {"type": "cron", "expression": f"{int(mm)} {int(hh)} * * {dow}"}

    if t_type == "interval":
        mins = max(1, int(tc.get("every_minutes") or 60))
        return {"type": "interval", "every": mins, "unit": "minutes"}

    if t_type == "bus_event":
        src = str(tc.get("source_topic") or ev_meta.get("id") or "").strip()
        out: Dict[str, Any] = {"type": "event", "topic": src}
        if mf:
            out["match_filter"] = mf
        return out

    if t_type == "metric_watch":
        return {"type": "metric_watch", **tc}

    return {"type": "manual"}


def _build_action_node(
    exec_action: str,
    exec_params: Dict[str, Any],
    *,
    x: int,
    y: int,
    dep_id: str,
) -> Optional[Dict[str, Any]]:
    act = str(exec_action or "none").strip().lower()
    p = dict(exec_params or {})
    if act in ("", "none"):
        return None

    if act == "run_slash_command":
        return {
            "id": "action_slash_1",
            "action": "EXECUTOR__execute_slash_command",
            "position": {"x": x, "y": y},
            "params": {"command": _translate_to_jinja(str(p.get("command") or ""))},
            "output_as": "action_output",
            "depends_on": [dep_id],
        }
    if act == "run_module_tool":
        mod = str(p.get("module") or "").strip().upper()
        mth = str(p.get("method") or "").strip()
        if not mod or not mth:
            return None
        args = _translate_to_jinja(dict(p.get("args") or {}))
        return {
            "id": "action_tool_1",
            "action": f"{mod}__{mth}",
            "position": {"x": x, "y": y},
            "params": args,
            "output_as": "action_output",
            "depends_on": [dep_id],
        }
    if act == "run_shell_command":
        node_params: Dict[str, Any] = {"command": _translate_to_jinja(str(p.get("command") or ""))}
        if p.get("cwd"):
            node_params["cwd"] = _translate_to_jinja(str(p["cwd"]))
        return {
            "id": "action_shell_1",
            "action": "EXECUTOR__execute_shell_command",
            "position": {"x": x, "y": y},
            "params": node_params,
            "output_as": "action_output",
            "depends_on": [dep_id],
        }
    if act == "trigger_flow":
        fid = str(p.get("flow_id") or "").strip()
        if not fid:
            return None
        return {
            "id": "action_subflow_1",
            "action": "FLOWS__run_flow",
            "position": {"x": x, "y": y},
            "params": {"flow_id": fid, "wait": True, "pass_context": True},
            "output_as": "action_output",
            "depends_on": [dep_id],
        }
    return None


def event_to_flow_dict(
    ev_meta: Dict[str, Any],
    rule: Optional[Dict[str, Any]] = None,
    *,
    flow_id_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Compile a Proactive Event + Rule into a clean, positioned Hecos Flow dict."""
    r = dict(rule or {})
    topic = str(ev_meta.get("id") or "custom.event").strip()
    existing_link = str((ev_meta.get("trigger_config") or {}).get("linked_flow_id") or "").strip()
    flow_id = str(flow_id_override or existing_link or topic_to_flow_id(topic))

    name = str(ev_meta.get("label_en") or ev_meta.get("label_it") or topic).strip()
    desc = str(ev_meta.get("description") or "").strip()
    cat = str(ev_meta.get("category") or "other").strip()
    sev = str(r.get("severity") or ev_meta.get("severity") or "info").strip()
    channels = list(r.get("channels") or ev_meta.get("default_channels") or ["voice_tts", "webui_chat"])
    enabled = bool(r.get("enabled", ev_meta.get("default_enabled", True)))

    exec_act = str(r.get("execution_action") or ev_meta.get("execution_action") or "none").strip().lower()
    exec_mode = str(r.get("execution_mode") or ev_meta.get("execution_mode") or "after_append").strip().lower()
    sup_empty = bool(r.get("suppress_if_empty") if r.get("suppress_if_empty") is not None else ev_meta.get("suppress_if_empty", False))
    exec_params = dict(r.get("execution_params") or ev_meta.get("execution_params") or {})
    mf = dict(r.get("match_filter") or ev_meta.get("match_filter") or {})

    tpls = dict(ev_meta.get("templates") or {})
    tpl_msg = str(r.get("fallback_template") or tpls.get("en") or tpls.get("it") or f"Event {name}: {{action_output}}").strip()

    start_node = {
        "id": "control__start_1",
        "action": "CONTROL__start",
        "position": {"x": 80, "y": 180},
        "params": {"priority": 0},
    }
    pipeline: List[Dict[str, Any]] = [start_node]
    prev_id = "control__start_1"
    cur_x = 360

    announce_node_base = {
        "id": "companion__announce_1",
        "action": "COMPANION__announce",
        "params": {
            "message": _translate_to_jinja(tpl_msg),
            "channels": ",".join(channels),
            "severity": sev,
            "precision_mode": str(r.get("precision_mode") or ""),
            "topic": topic,
        },
    }

    if exec_mode == "silent_only":
        act_node = _build_action_node(exec_act, exec_params, x=cur_x, y=180, dep_id=prev_id)
        if act_node:
            pipeline.append(act_node)
    elif exec_mode == "before_context":
        act_node = _build_action_node(exec_act, exec_params, x=cur_x, y=180, dep_id=prev_id)
        if act_node:
            pipeline.append(act_node)
            prev_id = act_node["id"]
            cur_x += 300
        ann = {**announce_node_base, "position": {"x": cur_x, "y": 180}, "depends_on": [prev_id]}
        pipeline.append(ann)
    else:  # after_append
        ann = {**announce_node_base, "position": {"x": cur_x, "y": 180}, "depends_on": [prev_id]}
        pipeline.append(ann)
        prev_id = ann["id"]
        cur_x += 300
        act_node = _build_action_node(exec_act, exec_params, x=cur_x, y=180, dep_id=prev_id)
        if act_node:
            pipeline.append(act_node)

    return {
        "id": flow_id,
        "_type": "hecos_flow",
        "name": name,
        "description": desc,
        "group": "Proactive Companion",
        "tags": ["proactive", cat],
        "version": 1,
        "enabled": enabled,
        "trigger": _build_flow_trigger(ev_meta, r),
        "pipeline": pipeline,
        "companion": {
            "managed_by": "companion",
            "topic": topic,
            "category": cat,
            "severity": sev,
            "cooldown_sec": int(r.get("cooldown_sec", ev_meta.get("default_cooldown_sec", 300))),
            "channels": channels,
            "precision_mode": r.get("precision_mode"),
            "style_mode": r.get("style_mode"),
            "trigger_type": str(ev_meta.get("trigger_type") or "manual"),
            "trigger_config": {**dict(ev_meta.get("trigger_config") or {}), "linked_flow_id": flow_id},
            "match_filter": mf,
            "execution_action": exec_act,
            "execution_mode": exec_mode,
            "suppress_if_empty": sup_empty,
            "execution_params": exec_params,
            "llm_directive": str(ev_meta.get("llm_directive") or ""),
            "templates": tpls,
            "fallback_template": str(r.get("fallback_template") or ""),
            "params": dict(r.get("params") or {}),
        },
    }


def event_to_flow_yaml(ev_meta: Dict[str, Any], rule: Optional[Dict[str, Any]] = None) -> str:
    """Serialize a Proactive Event into a Flows-compatible YAML string."""
    flow_dict = event_to_flow_dict(ev_meta, rule)
    return yaml.safe_dump(flow_dict, sort_keys=False, allow_unicode=True)


def export_events_bundle_yaml(items: List[Tuple[Dict[str, Any], Dict[str, Any]]]) -> str:
    """Export 1 event as a direct Flow YAML, or N events as a YAML bundle."""
    if len(items) == 1:
        return event_to_flow_yaml(items[0][0], items[0][1])
    bundle = {
        "_type": "hecos_flow_bundle",
        "schema_version": "1.0",
        "flows": [event_to_flow_dict(ev, rule) for ev, rule in items],
    }
    return yaml.safe_dump(bundle, sort_keys=False, allow_unicode=True)


def is_complex_flow_pipeline(pipeline: List[Dict[str, Any]]) -> bool:
    """Return True if a Flow pipeline uses advanced graph nodes (branches, loops, multi-step)."""
    if not isinstance(pipeline, list):
        return False
    non_start = [s for s in pipeline if isinstance(s, dict) and s.get("action") != "CONTROL__start"]
    if len(non_start) > 2:
        return True
    for s in non_start:
        if str(s.get("action") or "") in _COMPLEX_FLOW_ACTIONS:
            return True
    return False


def _extract_linear_action_from_pipeline(pipeline: List[Dict[str, Any]]) -> Tuple[str, Dict[str, Any], str, Optional[Dict[str, Any]]]:
    """Inspect a simple 1-2 node pipeline to infer (exec_action, exec_params, exec_mode, announce_params)."""
    non_start = [s for s in (pipeline or []) if isinstance(s, dict) and s.get("action") != "CONTROL__start"]
    ann_step = next((s for s in non_start if s.get("action") == "COMPANION__announce"), None)
    act_steps = [s for s in non_start if s.get("action") != "COMPANION__announce"]
    if not act_steps:
        return "none", {}, "after_append", (ann_step.get("params") if ann_step else None)

    step = act_steps[0]
    action = str(step.get("action") or "")
    params = _translate_from_jinja(dict(step.get("params") or {}))

    if action == "EXECUTOR__execute_slash_command":
        exec_act, exec_params = "run_slash_command", {"command": str(params.get("command") or "")}
    elif action == "EXECUTOR__execute_shell_command":
        exec_act, exec_params = "run_shell_command", {"command": str(params.get("command") or ""), **({"cwd": params["cwd"]} if params.get("cwd") else {})}
    elif action == "FLOWS__run_flow":
        exec_act, exec_params = "trigger_flow", {"flow_id": str(params.get("flow_id") or "")}
    elif "__" in action:
        mod, mth = action.split("__", 1)
        exec_act, exec_params = "run_module_tool", {"module": mod.upper(), "method": mth, "args": params}
    else:
        exec_act, exec_params = "none", {}

    if ann_step is None:
        exec_mode = "silent_only"
    else:
        ann_deps = [d if isinstance(d, str) else d.get("node") for d in (ann_step.get("depends_on") or [])]
        exec_mode = "before_context" if step.get("id") in ann_deps else "after_append"

    return exec_act, exec_params, exec_mode, (ann_step.get("params") if ann_step else None)


def flow_dict_to_event_and_rule(flow_dict: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any], bool]:
    """Convert a Flow YAML dict into `(event_dict, rule_dict, is_complex_graph)`."""
    comp = dict(flow_dict.get("companion") or {})
    flow_id = str(flow_dict.get("id") or "custom_flow").strip()
    topic = str(comp.get("topic") or f"custom.{flow_id}").strip()
    pipeline = list(flow_dict.get("pipeline") or [])
    complex_graph = is_complex_flow_pipeline(pipeline)

    trig = dict(flow_dict.get("trigger") or {})
    t_type = str(comp.get("trigger_type") or "").strip()
    t_cfg = dict(comp.get("trigger_config") or {})
    if not t_type:
        ft = str(trig.get("type") or "manual").lower()
        if ft == "event":
            t_type = "bus_event"
            if trig.get("topic"):
                t_cfg["source_topic"] = str(trig["topic"])
        elif ft == "metric_watch":
            t_type = "metric_watch"
            t_cfg = {k: v for k, v in trig.items() if k != "type"}
        elif ft == "interval":
            t_type = "interval"
            every = int(trig.get("every") or 60)
            unit = str(trig.get("unit") or "minutes").lower()
            t_cfg["every_minutes"] = max(5, every * 60 if unit == "hours" else (max(1, every // 60) if unit == "seconds" else every))
        elif ft == "cron":
            t_type = "daily_time"
            parts = str(trig.get("expression") or "0 9 * * *").split()
            if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
                t_cfg["time"] = f"{int(parts[1]):02d}:{int(parts[0]):02d}"
        else:
            t_type = "manual"
    t_cfg["linked_flow_id"] = flow_id

    mf = dict(comp.get("match_filter") or trig.get("match_filter") or {})
    if not mf and trig.get("match_field") and trig.get("match_value") not in (None, ""):
        mf = {
            "field": str(trig["match_field"]).strip(),
            "operator": str(trig.get("match_operator") or "contains").strip().lower(),
            "value": str(trig["match_value"]).strip(),
        }
    if complex_graph:
        exec_act = "trigger_flow"
        exec_mode = "silent_only"
        exec_params = {"flow_id": flow_id}
        ann_params = None
        t_cfg["flow_graph_mode"] = "advanced"
    else:
        exec_act, exec_params, exec_mode, ann_params = _extract_linear_action_from_pipeline(pipeline)
        if exec_act == "none" and comp.get("execution_action") and comp.get("execution_action") != "none":
            exec_act = str(comp["execution_action"])
            exec_params = dict(comp.get("execution_params") or {})
            exec_mode = str(comp.get("execution_mode") or exec_mode)
        t_cfg.pop("flow_graph_mode", None)

    channels = list(comp.get("channels") or ["voice_tts", "webui_chat"])
    if ann_params and ann_params.get("channels"):
        raw_ch = ann_params["channels"]
        channels = [c.strip() for c in raw_ch.split(",") if c.strip()] if isinstance(raw_ch, str) else list(raw_ch)

    sev = str((ann_params or {}).get("severity") or comp.get("severity") or "info").lower()
    if sev not in ("info", "important", "critical"):
        sev = "info"
    tpl_txt = _translate_from_jinja(str((ann_params or {}).get("message") or comp.get("fallback_template") or ""))
    tpls = dict(comp.get("templates") or {})
    if tpl_txt and not tpls:
        tpls = {"en": tpl_txt, "it": tpl_txt, "es": tpl_txt}

    _trig_obj = flow_dict.get("trigger") if isinstance(flow_dict.get("trigger"), dict) else {}
    _eff_cd = int(
        comp["cooldown_sec"] if comp.get("cooldown_sec") is not None
        else (_trig_obj.get("cooldown_sec") if _trig_obj.get("cooldown_sec") is not None else 15)
    )
    raw_desc = str(flow_dict.get("description") or "").strip()
    if len(raw_desc) > 320:
        raw_desc = raw_desc[:319].rstrip() + "…"
    ev_dict = {
        "id": topic,
        "category": str(comp.get("category") or "other"),
        "severity": sev,
        "label_en": str(flow_dict.get("name") or topic)[:120],
        "label_it": str(flow_dict.get("name") or topic)[:120],
        "description": raw_desc,
        "trigger_type": t_type,
        "trigger_config": t_cfg,
        "match_filter": mf,
        "execution_action": exec_act,
        "execution_mode": exec_mode,
        "suppress_if_empty": bool(comp.get("suppress_if_empty", False)),
        "execution_params": exec_params,
        "llm_directive": str(comp.get("llm_directive") or ""),
        "templates": tpls,
        "default_enabled": bool(flow_dict.get("enabled", True)),
        "default_cooldown_sec": _eff_cd,
        "default_channels": channels,
    }
    rule_dict = {
        "enabled": bool(flow_dict.get("enabled", True)),
        "severity": sev,
        "cooldown_sec": _eff_cd,
        "channels": channels,
        "precision_mode": (ann_params or {}).get("precision_mode") or comp.get("precision_mode"),
        "style_mode": comp.get("style_mode"),
        "match_filter": mf,
        "execution_action": exec_act,
        "execution_mode": exec_mode,
        "suppress_if_empty": bool(comp.get("suppress_if_empty", False)),
        "execution_params": exec_params,
        "params": dict(comp.get("params") or {}),
        "fallback_template": tpl_txt,
    }
    return ev_dict, rule_dict, complex_graph


def sync_event_to_flows(
    ev_meta: Dict[str, Any],
    rule: Optional[Dict[str, Any]] = None,
    *,
    force_overwrite: bool = False,
) -> Optional[str]:
    """Write/update a Companion event as a Flow YAML in `workspace/flows/`."""
    try:
        from hecos.modules.flows.core_logic import storage, engine
    except Exception:
        return None

    flow_dict = event_to_flow_dict(ev_meta, rule)
    fid = flow_dict["id"]

    # Protect existing complex user graphs edited inside Flows canvas!
    existing = storage.get_flow(fid)
    if existing and not force_overwrite and is_complex_flow_pipeline(existing.get("pipeline") or []):
        existing["enabled"] = flow_dict["enabled"]
        existing["name"] = flow_dict["name"]
        existing["description"] = flow_dict["description"]
        existing["companion"] = {**(existing.get("companion") or {}), **(flow_dict.get("companion") or {}), "graph_mode": "advanced"}
        flow_dict = existing

    raw_yaml = yaml.safe_dump(flow_dict, sort_keys=False, allow_unicode=True)
    saved_id = storage.save_flow(flow_dict, raw_yaml=raw_yaml)
    try:
        engine.schedule_flow(flow_dict)
    except Exception:
        pass
    logger.info(f"[PROACTIVE:FLOWS_BRIDGE] Synced event '{ev_meta.get('id')}' -> Flow '{saved_id}'.")
    return saved_id


def unsync_flow_from_companion(flow_id: str, topic: str = "") -> bool:
    """
    Detach a custom/user Flow from Proactive Companion (making it a pure/stealth Flow).
    Never deletes built-in Core Companion events from BUILTIN_EVENT_CATALOG.
    """
    fid = str(flow_id or "").strip()
    explicit_topic = str(topic or "").strip()
    if not fid and not explicit_topic:
        return False
    try:
        from hecos.core.proactive import (
            get_proactive_engine,
            load_companion_config,
            save_companion_config,
        )
        from hecos.core.proactive.events.builtin_catalog import BUILTIN_EVENT_CATALOG

        cfg = load_companion_config()
        to_remove = set()
        if explicit_topic and explicit_topic not in BUILTIN_EVENT_CATALOG:
            if explicit_topic in cfg.custom_events or explicit_topic in cfg.rules:
                to_remove.add(explicit_topic)

        if fid:
            cand_default = f"custom.{fid}"
            if cand_default not in BUILTIN_EVENT_CATALOG and (cand_default in cfg.custom_events or cand_default in cfg.rules):
                to_remove.add(cand_default)
            for ev_topic, ev_def in list(cfg.custom_events.items()):
                if ev_topic in BUILTIN_EVENT_CATALOG:
                    continue
                tc = getattr(ev_def, "trigger_config", None) or {}
                if str(tc.get("linked_flow_id") or "").strip() == fid:
                    to_remove.add(ev_topic)

        if not to_remove:
            return False

        for t in to_remove:
            cfg.custom_events.pop(t, None)
            cfg.rules.pop(t, None)

        save_companion_config(cfg)
        get_proactive_engine().sync_sensors_with_config(cfg)
        logger.info(f"[PROACTIVE:FLOWS_BRIDGE] Detached Flow '{fid}' from Proactive Companion (removed={sorted(to_remove)}).")
        return True
    except Exception as exc:
        logger.warning(f"[PROACTIVE:FLOWS_BRIDGE] unsync_flow_from_companion skipped: {exc}")
        return False


def sync_flow_to_companion(flow_dict: Dict[str, Any]) -> Optional[str]:
    """Reflect a Flows save back into Proactive Companion when linked or event-driven."""
    if not isinstance(flow_dict, dict):
        return None
    raw_comp = flow_dict.get("companion")
    fid = str(flow_dict.get("id") or "").strip()

    # Explicit opt-out (`companion: false` or `companion: { enabled: false }`) -> stealth/pure Flow
    if raw_comp is False or (isinstance(raw_comp, dict) and raw_comp.get("enabled") is False):
        old_topic = str(raw_comp.get("topic") or "").strip() if isinstance(raw_comp, dict) else ""
        unsync_flow_from_companion(fid, old_topic)
        return None

    comp = raw_comp if isinstance(raw_comp, dict) else {}
    trig_type = str((flow_dict.get("trigger") or {}).get("type") or "manual").lower()
    if not comp and trig_type not in ("event", "metric_watch"):
        return None

    try:
        from hecos.core.proactive import (
            ProactiveEventDefinition,
            RuleConfig,
            get_proactive_engine,
            load_companion_config,
            save_companion_config,
        )
        from hecos.core.proactive.events.builtin_catalog import BUILTIN_EVENT_CATALOG

        ev_dict, rule_dict, is_complex = flow_dict_to_event_and_rule(flow_dict)
        ev_def = ProactiveEventDefinition.model_validate(ev_dict)
        ev_def.is_builtin = ev_def.id in BUILTIN_EVENT_CATALOG

        cfg = load_companion_config()
        cfg.custom_events[ev_def.id] = ev_def
        existing_r = cfg.rules.get(ev_def.id)
        base_r = existing_r.model_dump() if existing_r else {}
        cfg.rules[ev_def.id] = RuleConfig.model_validate({**base_r, **rule_dict})
        save_companion_config(cfg)
        get_proactive_engine().sync_sensors_with_config(cfg)
        logger.info(f"[PROACTIVE:FLOWS_BRIDGE] Synced Flow '{flow_dict.get('id')}' -> Event '{ev_def.id}' (complex={is_complex}).")
        return ev_def.id
    except Exception as exc:
        logger.warning(f"[PROACTIVE:FLOWS_BRIDGE] sync_flow_to_companion skipped: {exc}")
        return None


def get_event_pipeline_tree(topic: str, ev_meta: Optional[Dict[str, Any]] = None, rule: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Load the linked Flow's pipeline as a lossless nested block tree (or compile from simple event)."""
    from hecos.core.proactive.flows_tree import pipeline_to_tree

    ev = dict(ev_meta or {})
    r = dict(rule or {})
    t_cfg = dict(ev.get("trigger_config") or {})
    flow_id = str(t_cfg.get("linked_flow_id") or "").strip() or topic_to_flow_id(topic)
    flow_dict: Optional[Dict[str, Any]] = None
    exists_on_disk = False
    try:
        from hecos.modules.flows.core_logic import storage
        flow_dict = storage.get_flow(flow_id)
        exists_on_disk = flow_dict is not None
    except Exception as exc:
        logger.debug("PROACTIVE:TREE", f"Flows storage lookup skipped for '{flow_id}': {exc}")

    if flow_dict is None:
        ev_with_id = {**ev, "id": topic}
        flow_dict = event_to_flow_dict(ev_with_id, r, flow_id_override=flow_id)

    pipeline = flow_dict.get("pipeline") if isinstance(flow_dict.get("pipeline"), list) else []
    tree, has_unsupported = pipeline_to_tree(pipeline)
    is_complex = is_complex_flow_pipeline(pipeline)
    try:
        raw_yaml = yaml.safe_dump(flow_dict, sort_keys=False, allow_unicode=True)
    except Exception:
        raw_yaml = ""

    return {
        "flow_id": flow_id,
        "exists_on_disk": exists_on_disk,
        "is_complex": is_complex,
        "has_unsupported_nodes": has_unsupported,
        "tree": tree,
        "raw_yaml": raw_yaml,
    }


def save_event_pipeline_tree(
    topic: str,
    tree: List[Dict[str, Any]],
    *,
    ev_meta: Dict[str, Any],
    rule: Dict[str, Any],
) -> Dict[str, Any]:
    """Serialize a nested block tree to Flows YAML, save, schedule, and reflect back into Companion."""
    from hecos.core.proactive.flows_tree import pipeline_to_tree, tree_to_pipeline
    from hecos.modules.flows.core_logic import engine, storage

    ev = dict(ev_meta or {})
    ev["id"] = topic
    r = dict(rule or {})
    flow_id = str((ev.get("trigger_config") or {}).get("linked_flow_id") or "").strip() or topic_to_flow_id(topic)

    existing = storage.get_flow(flow_id)
    base_flow = event_to_flow_dict(ev, r, flow_id_override=flow_id)
    if existing and isinstance(existing, dict):
        flow_dict = dict(existing)
        flow_dict["name"] = base_flow["name"]
        flow_dict["description"] = base_flow["description"]
        flow_dict["enabled"] = base_flow["enabled"]
        flow_dict["trigger"] = base_flow["trigger"]
        flow_dict["companion"] = {**(existing.get("companion") or {}), **(base_flow.get("companion") or {})}
    else:
        flow_dict = base_flow

    pipeline = tree_to_pipeline(tree, include_start=True)
    flow_dict["pipeline"] = pipeline
    is_complex = is_complex_flow_pipeline(pipeline)
    flow_dict.setdefault("companion", {})["graph_mode"] = "advanced" if is_complex else "simple"

    raw_yaml = yaml.safe_dump(flow_dict, sort_keys=False, allow_unicode=True)
    saved_id = storage.save_flow(flow_dict, raw_yaml=raw_yaml)
    try:
        engine.schedule_flow(flow_dict)
    except Exception as exc:
        logger.debug("PROACTIVE:TREE", f"schedule_flow skipped for '{saved_id}': {exc}")

    # Reflect back into Companion rule/event (`trigger_flow` when complex)
    sync_flow_to_companion(flow_dict)
    round_tree, has_unsupported = pipeline_to_tree(pipeline)
    logger.debug(
        "PROACTIVE:TREE",
        f"Saved tree for topic='{topic}' -> flow='{saved_id}' (steps={len(pipeline)}, complex={is_complex}).",
    )
    return {
        "flow_id": saved_id,
        "is_complex": is_complex,
        "has_unsupported_nodes": has_unsupported,
        "tree": round_tree,
        "raw_yaml": raw_yaml,
    }

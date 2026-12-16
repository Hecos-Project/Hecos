"""
hecos/core/processing/tool_guards.py
Runtime abortion checks, Plan-Only / Manual-Mode Action Plan guards, and trace step helpers
extracted from tool_dispatcher.py.
"""

from typing import Any, Dict, List, Optional

from hecos.core.logging import logger

_PLAN_ONLY_BLOCKED_ACTIONS = {
    "write_file",
    "patch_file",
    "run_aider_task",
    "delete_file",
    "move_path",
    "create_dir",
    "start_app",
    "stop_app",
    "git_restore",
    "execute_shell_command",
    "run_python_code",
}


def is_execution_aborted(sm: Any = None) -> bool:
    """Return True if the user stopped generation or a newer turn superseded the active one."""
    if sm and getattr(sm, "webui_stop_requested", False):
        return True
    try:
        from hecos.core.agent.trace_session import get_active_session
        _ts = get_active_session()
        _ev = getattr(_ts, "cancel_event", None) if _ts is not None else None
        if _ev is not None and _ev.is_set():
            return True
    except Exception:
        pass
    return False


def check_runtime_plan_guards(
    module_to_call: str,
    method_name: Optional[str],
    call_id: str,
    current_config: dict,
) -> Optional[Dict[str, Any]]:
    """Enforce Architect/Plan-Only and Manual Action-Plan boundaries at dispatch time."""
    try:
        from hecos.core.agent.trace_session import get_active_session as _gas

        _sess = _gas()
        _scfg = getattr(_sess, "config", None) if _sess is not None else None
        _is_plan_only_runtime = bool(
            (isinstance(_scfg, dict) and _scfg.get("_turn_plan_only"))
            or (isinstance(current_config, dict) and current_config.get("_turn_plan_only"))
        ) and not bool(
            (isinstance(_scfg, dict) and (_scfg.get("_turn_execute_plan") or _scfg.get("_turn_fast_code")))
            or (isinstance(current_config, dict) and (current_config.get("_turn_execute_plan") or current_config.get("_turn_fast_code")))
        )
        _mod_low = str(module_to_call or "").lower()
        _act_low = str(method_name or "").lower()
        if _is_plan_only_runtime and (
            (_mod_low == "executor" and _act_low in _PLAN_ONLY_BLOCKED_ACTIONS)
            or (_mod_low == "action_plans" and _act_low in {"update_step", "complete_plan"})
        ):
            _mod_tag = str(module_to_call or "").upper()
            logger.warning(f"[PROCESSOR] Blocked mutating tool {_mod_tag}__{method_name} during Plan-Only turn.")
            return {
                "id": call_id,
                "tag": _mod_tag,
                "action": method_name,
                "output": (
                    f"[PLAN-ONLY GUARD]: Blocked `{_mod_tag}__{method_name}` because Plan-First (Architect) mode is active. "
                    "Only read-only inspection, `ACTION_PLANS__create_plan`, and `ACTION_PLANS__revise_plan` are permitted until the user clicks Execute Plan."
                ),
            }

        if _mod_low == "action_plans" and _act_low != "get_plan":
            from hecos.core.action_plans import get_action_plans_config
            _ap_rt_cfg = get_action_plans_config(raw_config=_scfg if isinstance(_scfg, dict) else current_config)
            _ap_rt_mode = str(_ap_rt_cfg.get("plan_mode") or "manual").strip().lower()
            _ap_explicit_ok = any(
                isinstance(_c, dict)
                and (
                    _c.get("_turn_plan_only")
                    or _c.get("_turn_revise_plan_id")
                    or _c.get("_turn_execute_plan")
                    or _c.get("_turn_fast_code")
                    or _c.get("_turn_allow_action_plan")
                )
                for _c in (_scfg, current_config)
            )
            if _ap_rt_mode in ("manual", "off") and not _ap_explicit_ok:
                logger.warning(
                    f"[PROCESSOR] Blocked unsolicited ACTION_PLANS__{method_name} (plan_mode={_ap_rt_mode}, no explicit plan request)."
                )
                return {
                    "id": call_id,
                    "tag": "ACTION_PLANS",
                    "action": method_name,
                    "output": (
                        "[ACTION_PLANS GUARD]: Action Plans are in manual mode and the user did NOT ask for a plan in this turn. "
                        "Do NOT create or update an Action Plan — fulfill the user's request directly using the appropriate tool (e.g. `IMAGE_GEN__generate_image`) or a direct response."
                    ),
                }
    except Exception:
        pass
    return None


def start_tool_trace(original_tag: str, module_to_call: str, method_name: Optional[str], action_or_args: Any):
    """Create and start an AgentTracer step for a dispatched tool invocation."""
    try:
        from hecos.core.agent.traces import AgentTracer
        from hecos.core.agent.trace_labeler import describe_tool_call

        t_desc = describe_tool_call(module_to_call, method_name, action_or_args)
        return AgentTracer.start_step(
            kind="command" if original_tag == "direct_command" else "tool",
            label=t_desc["full_label"],
            args_preview=t_desc["args_preview"],
            icon=t_desc["icon"],
            level="tool",
            module_name=t_desc["module_name"],
        )
    except Exception as _tr_err:
        logger.debug(f"[PROCESSOR] Trace start_step error: {_tr_err}")
        return None


def update_tool_trace_method(tool_step, module_to_call: str, resolved_method: str, action_or_args: Any) -> None:
    """Update trace step metadata when the plugin resolved a sub-method dynamically."""
    if not tool_step:
        return
    try:
        from hecos.core.agent.traces import AgentTracer
        from hecos.core.agent.trace_labeler import describe_tool_call

        r_desc = describe_tool_call(module_to_call, resolved_method, action_or_args)
        tool_step["args_preview"] = r_desc["args_preview"]
        tool_step["icon"] = r_desc["icon"]
        AgentTracer.update_step(tool_step, label=r_desc["full_label"])
    except Exception:
        pass


def finish_tool_trace(
    tool_step,
    module_to_call: str,
    resolved_method_for_trace: Optional[str],
    tool_results: List[Dict[str, Any]],
    prev_results_count: int,
) -> None:
    """Close trace step with output summary once execution finishes."""
    if tool_step is None:
        return
    try:
        from hecos.core.agent.traces import AgentTracer
        from hecos.core.agent.trace_labeler import summarize_tool_output

        if len(tool_results) > prev_results_count:
            last_out = tool_results[-1].get("output", "")
            st, summary = summarize_tool_output(module_to_call, resolved_method_for_trace, last_out)
            AgentTracer.finish_step(tool_step, status=st, result_preview=summary)
        else:
            AgentTracer.finish_step(tool_step, status="ok")
    except Exception as _fin_err:
        logger.debug(f"[PROCESSOR] Trace finish_step error: {_fin_err}")

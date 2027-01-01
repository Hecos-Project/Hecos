"""Action Plan intent resolution, turn-limit initialization, and checkpoint persistence."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from hecos.core.agent.checkpointing import mark_checkpoint_status, save_turn_checkpoint
from hecos.core.agent.loop_guards import is_llm_error_response, resolve_short_model_label
from hecos.core.logging import logger


def detect_manual_plan_intent(
    *,
    user_text: str,
    boot_cfg: Any,
    config_manager: Any,
    session_id: Optional[str],
    tracer_session: Any,
) -> None:
    """Enable Architect/Action Plan flags in 'manual' mode on explicit natural-language requests."""
    try:
        from hecos.core.action_plans import (
            get_action_plan_manager,
            get_action_plans_config,
            is_explicit_plan_request_text,
            is_explicit_plan_revision_text,
            wants_immediate_plan_execution,
        )

        if not isinstance(boot_cfg, dict):
            return

        ap_cfg_turn = get_action_plans_config(cfg_mgr=config_manager, raw_config=boot_cfg)
        ap_mode_turn = str(ap_cfg_turn.get("plan_mode") or "manual").strip().lower()
        has_explicit_flag = bool(
            boot_cfg.get("_turn_plan_only")
            or boot_cfg.get("_turn_execute_plan")
            or boot_cfg.get("_turn_revise_plan_id")
            or boot_cfg.get("_turn_fast_code")
        )
        if ap_mode_turn == "manual" and not has_explicit_flag:
            if is_explicit_plan_request_text(user_text):
                boot_cfg["_turn_allow_action_plan"] = True
                if not wants_immediate_plan_execution(user_text):
                    boot_cfg["_turn_plan_only"] = True
                from hecos.core.action_plans.events import activate_scoped_tools_for_turn
                activate_scoped_tools_for_turn(boot_cfg, reason="plan_first", session_id=session_id)
                logger.info("[AGENT] Explicit natural-language plan request detected — enabling Action Plans for this turn.")
            elif is_explicit_plan_revision_text(user_text):
                pend = get_action_plan_manager().resolve_plan(source_id=session_id or "")
                if pend and str(pend.get("status") or "").lower() in ("awaiting_approval", "draft"):
                    boot_cfg["_turn_allow_action_plan"] = True
                    boot_cfg["_turn_plan_only"] = True
                    boot_cfg["_turn_revise_plan_id"] = str(pend.get("plan_id") or "")
                    from hecos.core.action_plans.events import activate_scoped_tools_for_turn
                    activate_scoped_tools_for_turn(boot_cfg, reason="revise_plan", session_id=session_id, plan=pend)
                    logger.info(f"[AGENT] Explicit natural-language plan revision detected for {pend.get('plan_id')}.")

        if tracer_session is not None and isinstance(getattr(tracer_session, "config", None), dict):
            for k in ("_turn_plan_only", "_turn_revise_plan_id", "_turn_execute_plan", "_turn_fast_code", "_turn_allow_action_plan"):
                if boot_cfg.get(k):
                    tracer_session.config[k] = boot_cfg[k]
    except Exception as err:
        logger.debug(f"[AGENT] Natural-language plan detection skipped: {err}")


def resolve_turn_execution_plan(
    *,
    boot_cfg: Any,
    session_id: Optional[str],
    user_text: str,
    state_manager: Any,
) -> Tuple[str, int, Optional[Dict[str, Any]]]:
    """Resolve active execution plan and apply per-turn requested image limits onto StateManager."""
    exec_plan_id = str(boot_cfg.get("_turn_execute_plan") or "").strip() if isinstance(boot_cfg, dict) else ""
    try:
        single_step_idx = int(boot_cfg.get("_turn_single_step_index") or 0) if isinstance(boot_cfg, dict) else 0
    except (TypeError, ValueError):
        single_step_idx = 0

    exec_plan = None
    if exec_plan_id:
        try:
            from hecos.core.action_plans import get_action_plan_manager

            exec_plan = get_action_plan_manager().resolve_plan(
                plan_id=exec_plan_id,
                source_id=session_id or "",
            )
        except Exception:
            exec_plan = None

    try:
        from hecos.core.processing.tool_dispatcher import get_requested_image_limit

        if state_manager:
            state_manager.requested_image_limit = get_requested_image_limit(
                user_text,
                active_plan=exec_plan,
                single_step_index=single_step_idx,
            )
            state_manager.total_images_in_turn = 0
            state_manager.image_gen_failed = False
            state_manager.active_execute_plan_id = str((exec_plan or {}).get("plan_id") or exec_plan_id or "")
            state_manager.active_execute_single_step = single_step_idx
    except Exception as e:
        logger.debug(f"[AGENT] Failed to set image limit: {e}")

    return exec_plan_id, single_step_idx, exec_plan


def persist_turn_checkpoint(
    *,
    session_id: Optional[str],
    is_cancelled: bool,
    config_manager: Any,
    root_config: Any,
    current_user_id: str,
    max_iterations: int,
    user_text: str,
    iteration: int,
    agent_context: List[Dict[str, Any]],
    accumulated_tool_results: List[Dict[str, Any]],
    retries_state: Dict[str, int],
    current_cfg: Optional[Dict[str, Any]] = None,
    status: str = "running",
    reason: str = "",
) -> None:
    """Persist turn progress safely so crashes/timeouts can resume from the last step."""
    if not session_id or is_cancelled:
        return
    try:
        from hecos.core.action_plans import get_action_plan_manager, get_action_plans_config

        ap_cfg = get_action_plans_config(cfg_mgr=config_manager, raw_config=current_cfg or root_config)
        if not ap_cfg.get("checkpoint_enabled", True):
            return
        linked = get_action_plan_manager().resolve_plan(source_id=session_id)
        plan_id = str((linked or {}).get("plan_id") or "")
    except Exception:
        plan_id = ""

    try:
        save_turn_checkpoint(
            session_id=session_id,
            user_text=user_text,
            user_id=current_user_id,
            iteration=iteration,
            max_iterations=max_iterations,
            agent_context=agent_context,
            accumulated_tool_results=accumulated_tool_results,
            retries_state=retries_state,
            status=status,
            reason=reason,
            model_label=resolve_short_model_label(current_cfg) if current_cfg else "",
            plan_id=plan_id,
        )
    except Exception as ce:
        logger.debug(f"[AGENT] Checkpoint save skipped: {ce}")


def finalize_turn_checkpoint(
    *,
    session_id: Optional[str],
    is_superseded: bool,
    is_cancelled: bool,
    resolve_cfg_fn: Callable[[], Dict[str, Any]],
    trace_status: str,
    trace_message: Optional[str],
    extracted_text: Optional[str],
) -> None:
    """Mark session checkpoint completed or interrupted/resumable based on outcome."""
    if not session_id or is_superseded:
        return
    try:
        raw_txt = str(extracted_text or "")
        raw_low = raw_txt.lower()
        timed_out = raw_txt.lstrip().startswith("⚠️ Timeout:") or ("timed out" in raw_low and raw_txt.lstrip().startswith(("⚠️", "❌")))
        loop_broken = "Loop Breaker: Stopped after" in raw_txt
        iter_limit = bool(trace_message and ("Limite iterazioni" in trace_message or "Iteration limit" in trace_message))
        is_llm_err = is_llm_error_response(raw_txt)

        if is_cancelled or timed_out or loop_broken or iter_limit or is_llm_err or trace_status == "error" or trace_message is None:
            reason = (
                "timeout" if timed_out
                else (
                    "aborted" if is_cancelled
                    else (
                        "loop_breaker" if loop_broken
                        else (
                            "iteration_limit" if iter_limit
                            else ("llm_error" if is_llm_err else "interrupted")
                        )
                    )
                )
            )
            mark_checkpoint_status(session_id, "interrupted", reason=reason, final_preview=raw_txt[:200])
            try:
                from hecos.core.action_plans import get_action_plan_manager

                mgr = get_action_plan_manager()
                active_plan = mgr.resolve_plan(source_id=session_id)
                if active_plan and active_plan.get("status") in ("running", "paused"):
                    mgr.complete_plan(plan_id=active_plan["plan_id"], status="interrupted", summary="")
            except Exception:
                pass
        else:
            mark_checkpoint_status(session_id, "completed", reason="ok", final_preview=raw_txt[:200])
            try:
                cur_cfg = resolve_cfg_fn()
                if isinstance(cur_cfg, dict) and cur_cfg.get("_turn_execute_plan"):
                    from hecos.core.action_plans import get_action_plan_manager

                    mgr = get_action_plan_manager()
                    active_plan = mgr.resolve_plan(source_id=session_id)
                    if active_plan and active_plan.get("status") == "running":
                        steps = active_plan.get("steps") or []
                        all_done = bool(steps) and all(st.get("status") in ("done", "skipped") for st in steps)
                        mgr.complete_plan(
                            plan_id=active_plan["plan_id"],
                            status="completed" if all_done else "paused",
                            summary=(raw_txt[:200] or "Plan executed in chat.") if all_done else "",
                            source_id=session_id,
                        )
            except Exception:
                pass
    except Exception as ce:
        logger.debug(f"[AGENT] Checkpoint finalize skipped: {ce}")

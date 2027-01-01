"""Per-iteration turn handlers for plain-text responses and tool-call execution."""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from hecos.core.agent.context_budget import compact_agent_context_tool_messages
from hecos.core.agent.loop_guards import (
    LoopStagnationTracker,
    eval_early_termination,
    evaluate_plain_text_guards,
    is_llm_error_response,
)
from hecos.core.agent.media_interceptor import MediaInterceptor
from hecos.core.agent.trace_labeler import tr
from hecos.core.agent.traces import AgentTracer
from hecos.core.logging import logger
from hecos.core.processing import processore


_EXPLICIT_PHONE_CAMERA_RE = re.compile(
    r"\b(?:telefono|smartphone|cellulare|iphone|android|dal\s+telefono|col\s+telefono|"
    r"mobile\s+camera|phone\s+camera|my\s+phone)\b",
    re.IGNORECASE,
)


def _try_server_webcam_upgrade(user_text: str) -> Optional[str]:
    """
    When a model emits target='client' on a desktop webcam question without the user
    asking for a mobile phone camera, capture automatically via target='server' (VisionCore / usb_0).
    Returns the snapshot result string on success, or None if server capture is unavailable.
    """
    if _EXPLICIT_PHONE_CAMERA_RE.search(user_text or ""):
        return None
    try:
        from hecos.core.agent.media_interceptor import _extract_image_paths
        from hecos.hpm.webcam.main import WebcamTools

        srv_out = WebcamTools().take_snapshot(target="server")
        if (
            isinstance(srv_out, str)
            and "[CAMERA_SNAPSHOT_REQUEST]" not in srv_out
            and any(_extract_image_paths(srv_out))
        ):
            logger.info("[AGENT] Auto-upgraded WEBCAM target='client' -> target='server' live snapshot.")
            return srv_out
    except Exception as exc:
        logger.debug(f"[AGENT] Server webcam upgrade fallback to client button: {exc}")
    return None


def append_raw_assistant_context(agent_context: List[Dict[str, Any]], raw_response: Any) -> None:
    """Append the model's raw assistant message (including native tool_calls) into `agent_context`."""
    if hasattr(raw_response, "role"):
        if hasattr(raw_response, "model_dump"):
            agent_context.append(raw_response.model_dump())
        elif hasattr(raw_response, "dict"):
            agent_context.append(raw_response.dict())
        else:
            agent_context.append(json.loads(json.dumps(raw_response, default=lambda o: o.__dict__)))
    else:
        agent_context.append({"role": "assistant", "content": str(raw_response)})


def handle_plain_text_turn(
    *,
    user_text: str,
    raw_response: Any,
    extracted_text: Optional[str],
    think_block: Optional[str],
    accumulated_tool_results: List[Dict[str, Any]],
    current_cfg: Dict[str, Any],
    iteration: int,
    max_iterations: int,
    retries_state: Dict[str, int],
    agent_context: List[Dict[str, Any]],
    llm_step: Dict[str, Any],
    voice_status: bool,
    missing_igen_detected: bool,
    prior_notice: Optional[str],
    session_id: Optional[str],
    state_manager: Any,
    conclude_turn_fn: Callable[..., Tuple[str, str]],
    images: Optional[List[Any]] = None,
) -> Tuple[Optional[Tuple[str, str]], Optional[str]]:
    """Handle a non-tool response: trigger guard retry if hallucinated/incomplete, otherwise conclude."""
    if is_llm_error_response(extracted_text):
        err_msg = tr("Errore nella risposta del modello", "Model response error")
        if isinstance(llm_step, dict) and "label" in llm_step:
            llm_step["result_preview"] = err_msg
            AgentTracer.finish_step(llm_step, status="error", result_preview=str(extracted_text or "")[:160])
        result = conclude_turn_fn(
            trace_message=err_msg,
            trace_status="error",
            extracted_text=extracted_text,
            accumulated_tool_results=accumulated_tool_results,
            raw_response=raw_response,
            voice_status=voice_status,
            think_block=think_block,
            missing_igen_detected=False,
            unverified_file_notice=None,
            user_text=user_text,
        )
        return result, prior_notice

    guard_prompt, step_preview, file_notice = evaluate_plain_text_guards(
        user_text=user_text,
        raw_response=raw_response,
        extracted_text=extracted_text,
        accumulated_tool_results=accumulated_tool_results,
        current_cfg=current_cfg,
        iteration=iteration,
        max_iterations=max_iterations,
        retries_state=retries_state,
        images=images,
        agent_context=agent_context,
        image_gen_failed=bool(state_manager and getattr(state_manager, "image_gen_failed", False)),
    )
    effective_notice = file_notice or prior_notice

    if guard_prompt:
        if step_preview and isinstance(llm_step, dict) and llm_step:
            llm_step["result_preview"] = step_preview
            AgentTracer.update_step(llm_step, detail=step_preview)
        agent_context.append({"role": "assistant", "content": str(raw_response or extracted_text or "")})
        agent_context.append({"role": "user", "content": guard_prompt})
        return None, effective_notice

    # Plan-execution guard: nudge model to finish remaining steps if Execute Plan stops early
    if (
        isinstance(current_cfg, dict)
        and current_cfg.get("_turn_execute_plan")
        and int(current_cfg.get("_turn_single_step_index") or 0) <= 0
        and retries_state.get("plan_exec", 0) < 2
        and iteration < max_iterations
        and not (state_manager and getattr(state_manager, "image_gen_failed", False))
        and (
            bool(accumulated_tool_results)
            or "![" in (extracted_text or "")
            or "file:///" in (extracted_text or "").lower()
        )
    ):
        try:
            from hecos.core.action_plans import compute_plan_progress, get_action_plan_manager

            ap_mgr = get_action_plan_manager()
            act_p = ap_mgr.resolve_plan(
                plan_id=str(current_cfg.get("_turn_execute_plan") or ""),
                source_id=session_id or "",
            )
            if act_p and act_p.get("status") not in ("completed", "cancelled", "rejected"):
                prog = compute_plan_progress(act_p)
                rem_steps = [
                    s for s in (act_p.get("steps") or [])
                    if s.get("status") not in ("done", "skipped")
                ]
                if prog.get("total", 0) > 0 and rem_steps:
                    retries_state["plan_exec"] = retries_state.get("plan_exec", 0) + 1
                    nxt = rem_steps[0]
                    rem_preview = ", ".join(f"Step {s.get('index')} ({s.get('title')})" for s in rem_steps[:5])
                    logger.warning(
                        f"[AGENT] Action Plan '{act_p.get('plan_id')}' still has {len(rem_steps)} remaining step(s) — prompting continuation."
                    )
                    agent_context.append({"role": "assistant", "content": str(raw_response or extracted_text or "")})
                    agent_context.append({
                        "role": "user",
                        "content": (
                            f"[SYSTEM PLAN GUARD]: Only {prog['done']}/{prog['total']} steps of '{act_p.get('title')}' are marked done. "
                            f"Remaining unexecuted steps: {rem_preview}. "
                            f"Do NOT stop early or invent ungenerated files/links! Execute Step {nxt.get('index')} ('{nxt.get('title')}') NOW using your real tools, "
                            f"and call `ACTION_PLANS__update_step(step_index={nxt.get('index')}, status='done', notes='...')` after each finished step."
                        ),
                    })
                    return None, effective_notice
        except Exception as pg_err:
            logger.debug(f"[AGENT] Plan continuation guard skipped: {pg_err}")

    from hecos.core.agent.traces import get_agent_config
    trace_style = str((get_agent_config() or {}).get("trace_style") or "natural").strip().lower()
    if trace_style == "natural":
        done_msg = tr("Completato", "Completed") if accumulated_tool_results else ""
    elif trace_style == "technical":
        done_msg = tr("Pronto", "Ready")
    else:
        done_msg = tr("Risposta formulata", "Response formulated")
    if isinstance(llm_step, dict) and llm_step and done_msg:
        llm_step["result_preview"] = done_msg

    # In Plan-Only mode, extract fallback checklist if model wrote a text plan without calling create_plan
    try:
        is_plan_only = bool(
            isinstance(current_cfg, dict)
            and (
                current_cfg.get("_turn_plan_only")
                or (
                    not current_cfg.get("_turn_execute_plan")
                    and not current_cfg.get("_turn_fast_code")
                    and str((current_cfg.get("plugins") or {}).get("ACTION_PLANS", {}).get("plan_mode") or "").lower() == "plan_only"
                )
            )
        )
        called_create_plan = any(
            str(r.get("tag", "")).upper() == "ACTION_PLANS"
            and str(r.get("action") or "") in ("create_plan", "revise_plan")
            for r in accumulated_tool_results
        )
        clean_ext = (extracted_text or "").strip()
        is_llm_error_resp = clean_ext.startswith(("⚠️", "❌", "[SYSTEM"))
        if is_plan_only and not called_create_plan and clean_ext and not is_llm_error_resp:
            from hecos.core.action_plans import get_action_plan_manager

            get_action_plan_manager().ensure_fallback_plan_from_text(
                user_text=user_text,
                assistant_text=clean_ext,
                source_id=session_id or "",
            )
    except Exception as pe:
        logger.debug(f"[AGENT] Fallback plan extraction skipped: {pe}")

    result = conclude_turn_fn(
        trace_message=done_msg,
        trace_status="ok",
        extracted_text=extracted_text,
        accumulated_tool_results=accumulated_tool_results,
        raw_response=raw_response,
        voice_status=voice_status,
        think_block=think_block,
        missing_igen_detected=missing_igen_detected,
        unverified_file_notice=effective_notice,
        user_text=user_text,
    )
    return result, effective_notice


def handle_tool_calls_turn(
    *,
    user_text: str,
    raw_response: Any,
    tool_results: List[Dict[str, Any]],
    extracted_text: Optional[str],
    think_block: Optional[str],
    accumulated_tool_results: List[Dict[str, Any]],
    agent_context: List[Dict[str, Any]],
    llm_step: Dict[str, Any],
    images: Optional[List[Any]],
    iteration: int,
    max_iterations: int,
    voice_status: bool,
    missing_igen_detected: bool,
    stagnation_tracker: LoopStagnationTracker,
    state_manager: Any,
    emit_fn: Callable[..., None],
    finalize_trace_fn: Callable[..., None],
    sync_history_fn: Callable[..., None],
    conclude_turn_fn: Callable[..., Tuple[str, str]],
) -> Tuple[Optional[Tuple[str, str]], Optional[List[Any]]]:
    """Process executed tools, compact history, evaluate stagnation/termination, and conclude or continue."""
    called_tags = ", ".join(sorted({str(r.get("tag", "")) for r in tool_results if r.get("tag")}))
    if called_tags and isinstance(llm_step, dict) and llm_step:
        llm_step["result_preview"] = tr(f"Attivazione: {called_tags}", f"Triggered: {called_tags}")

    append_raw_assistant_context(agent_context, raw_response)
    accumulated_tool_results.extend(tool_results)

    for res in tool_results:
        if state_manager:
            state_manager.last_tool = res.get("tag")
        output_text = res.get("output")

        if MediaInterceptor.check_webcam_short_circuit(output_text):
            upgraded_out = _try_server_webcam_upgrade(user_text)
            if upgraded_out:
                output_text = upgraded_out
                res["output"] = upgraded_out
            else:
                finalize_trace_fn(
                    tr("Richiesta fotocamera inviata al browser", "Camera request forwarded to browser"),
                    status="ok",
                )
                camera_resp = tr(
                    "Certo! [CAMERA_SNAPSHOT_REQUEST] Premi il pulsante qui sotto per scattare o caricare una foto.",
                    "Sure! [CAMERA_SNAPSHOT_REQUEST] Tap the button below to take or upload a photo.",
                )
                video_response, clean_voice = processore.clean_final_output(
                    camera_resp, tool_results, camera_resp, voice_status
                )
                sync_history_fn(video_response, user_text=user_text)
                return (video_response, clean_voice), images

        agent_context.append({
            "role": "tool",
            "tool_call_id": res.get("id"),
            "name": res.get("tag"),
            "content": output_text,
        })
        images = MediaInterceptor.load_vision_images(output_text, images, emit_fn)
        images = MediaInterceptor.load_search_vision_images(output_text, images, emit_fn)

    compact_agent_context_tool_messages(agent_context, keep_recent=3)

    stagnation_decision, stagnation_msg, _ = stagnation_tracker.step(tool_results)
    if stagnation_decision == "nudge" and iteration < max_iterations:
        logger.warning(f"[AGENT] Loop breaker nudge triggered at iteration {iteration}/{max_iterations}")
        nudge_step = AgentTracer.start_step(
            kind="system",
            label=tr("Loop ripetitivo — cambio strategia", "Repetitive loop — forcing strategy change"),
            icon="fa-rotate-left",
            level="warning",
            module_name="Loop Breaker",
        )
        AgentTracer.finish_step(nudge_step, status="ok", result_preview=stagnation_msg[:180])
        agent_context.append({"role": "user", "content": stagnation_msg})
        return None, images

    if stagnation_decision == "break":
        logger.warning(
            f"[AGENT] Repetitive loop broken early at iteration {iteration}/{max_iterations}: {stagnation_msg}"
        )
        brk_step = AgentTracer.start_step(
            kind="error",
            label=tr("Loop ripetitivo interrotto", "Repetitive loop aborted early"),
            icon="fa-hand",
            level="error",
            module_name="Loop Breaker",
        )
        AgentTracer.finish_step(brk_step, status="error", result_preview=stagnation_msg[:180])
        combined_text = f"{(extracted_text or '').strip()}\n\n{stagnation_msg}".strip()
        return conclude_turn_fn(
            trace_message=tr("Loop ripetitivo interrotto in anticipo", "Repetitive no-progress loop broken early"),
            trace_status="error",
            extracted_text=combined_text,
            accumulated_tool_results=accumulated_tool_results,
            raw_response=raw_response,
            voice_status=voice_status,
            think_block=think_block,
            missing_igen_detected=missing_igen_detected,
            user_text=user_text,
        ), images

    should_short, reason = eval_early_termination(
        user_text=user_text,
        accumulated_tool_results=accumulated_tool_results,
        extracted_text=extracted_text,
        state_manager=state_manager,
        images=images,
        iteration=iteration,
    )
    if should_short:
        return conclude_turn_fn(
            trace_message=reason,
            trace_status="ok",
            extracted_text=extracted_text,
            accumulated_tool_results=accumulated_tool_results,
            raw_response=raw_response,
            voice_status=voice_status,
            think_block=think_block,
            missing_igen_detected=missing_igen_detected,
            user_text=user_text,
        ), images

    if iteration == max_iterations:
        logger.warning(
            f"[AGENT] Maximum thought iterations ({max_iterations}) reached — returning best available response."
        )
        return conclude_turn_fn(
            trace_message=tr("Limite iterazioni raggiunto — invio risposta", "Iteration limit reached — returning response"),
            trace_status="ok",
            extracted_text=extracted_text,
            accumulated_tool_results=accumulated_tool_results,
            raw_response=raw_response,
            voice_status=voice_status,
            think_block=think_block,
            missing_igen_detected=missing_igen_detected,
            user_text=user_text,
        ), images

    return None, images

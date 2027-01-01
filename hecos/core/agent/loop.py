"""
hecos/core/agent/loop.py
Hecos Phase 2 - Agentic Loop Orchestrator.
Orchestrates the multi-turn connection between Brain and Tools, delegating
mode badges, plan/checkpoint persistence, and per-iteration turn handling to
`hecos.core.agent.execution`.
"""

from typing import Any, Dict, List, Optional, Tuple

import hecos.core.agent.loop_guards as loop_guards
from hecos.core.agent.checkpointing import build_resume_state
from hecos.core.agent.context_budget import (  # noqa: F401 (re-exported for callers & tests)
    _is_coding_loop_active,
    _resolve_effective_num_ctx,
    compact_agent_context_tool_messages,
    enforce_agent_context_budget,
)
from hecos.core.agent.direct_commands import CommandInterceptor
from hecos.core.agent.execution import (
    append_raw_assistant_context as _append_raw_assistant_context,
    detect_manual_plan_intent,
    emit_mode_step,
    finalize_turn_checkpoint,
    handle_plain_text_turn,
    handle_tool_calls_turn,
    persist_turn_checkpoint,
    resolve_turn_execution_plan,
    sync_telemetry,
)
from hecos.core.agent.loop_guards import (
    LoopStagnationTracker,
    LoopWatchdog,
    emit_missing_image_gen_warning,
    eval_early_termination,  # noqa: F401
    evaluate_plain_text_guards,  # noqa: F401
    finalize_response,
    is_llm_error_response,  # noqa: F401
    is_uninstalled_image_gen_request,
    process_initial_vision,
    resolve_short_model_label,
    sync_assistant_history,
)
from hecos.core.agent.trace_labeler import tr
from hecos.core.agent.traces import AgentTracer, get_agent_config
from hecos.core.llm import brain
from hecos.core.logging import logger
from hecos.core.processing import processore

_ORIG_SYNC_ASSISTANT_HISTORY = sync_assistant_history


class AgentExecutor:
    """
    Hecos Phase 2 - Agentic Loop.
    Executes autonomous multi-turn reasoning, tool calling, and response synthesis.
    """

    def __init__(
        self,
        config=None,
        config_manager=None,
        state_manager=None,
        max_iterations=None,
        trace_callback=None,
        current_user_id: str = "admin",
        current_user_role: str = "admin",
        session_id: Optional[str] = None,
        sender_tab_id: Optional[str] = None,
        cancel_event=None,
        turn_id: Optional[str] = None,
        persist_history: bool = True,
    ):
        self.config = config
        self.config_manager = config_manager
        self.state_manager = state_manager
        self.current_user_id = current_user_id
        self.current_user_role = current_user_role
        self.session_id = session_id
        self.sender_tab_id = sender_tab_id
        self.trace_callback = trace_callback
        self.cancel_event = cancel_event
        self.turn_id = turn_id
        self.persist_history = bool(persist_history)
        self.last_trace_summary: Optional[dict] = None

        self.agent_config = get_agent_config()
        self._explicit_max_iterations = max_iterations is not None
        self.max_iterations = (
            max_iterations
            if max_iterations is not None
            else self.agent_config.get("max_iterations", 15)
        )
        self.is_enabled = self.agent_config.get("enabled", True)

    def _is_superseded(self) -> bool:
        try:
            from hecos.core.agent.turn_control import is_turn_superseded

            return is_turn_superseded(self.session_id, self.turn_id)
        except Exception:
            return False

    def _is_cancelled(self) -> bool:
        if self.cancel_event is not None and self.cancel_event.is_set():
            return True
        if self._is_superseded():
            return True
        if self.cancel_event is None and self.state_manager and getattr(self.state_manager, "webui_stop_requested", False):
            return True
        return False

    def _emit(self, msg: Any, level: str = "info") -> None:
        AgentTracer.emit(self.state_manager, msg, level=level)

    def _finalize_and_store_trace(self, final_msg: Optional[str] = None, status: str = "ok") -> None:
        try:
            self.last_trace_summary = AgentTracer.finalize_turn(final_msg, status=status)
            from hecos.core.llm.client import LAST_PAYLOAD_INFO

            LAST_PAYLOAD_INFO["agent_trace"] = self.last_trace_summary
        except Exception as e:
            logger.debug(f"[AGENT] finalize_turn error: {e}")

    def _sync_assistant_history(
        self,
        video_response: str,
        think_block: Optional[str] = None,
        user_text: Optional[str] = None,
    ) -> None:
        if not self.persist_history:
            return
        sync_fn = (
            sync_assistant_history
            if sync_assistant_history is not _ORIG_SYNC_ASSISTANT_HISTORY
            else loop_guards.sync_assistant_history
        )
        sync_fn(
            config=self.config,
            current_user_id=self.current_user_id,
            session_id=self.session_id,
            sender_tab_id=self.sender_tab_id,
            agent_config=self.agent_config,
            last_trace_summary=self.last_trace_summary,
            video_response=video_response,
            think_block=think_block,
            user_text=user_text,
        )

    def _sync_telemetry(self) -> None:
        sync_telemetry(self.state_manager)

    def _resolve_current_cfg(self) -> Dict[str, Any]:
        if getattr(self, "config", None):
            return self.config
        if getattr(self, "config_manager", None):
            return self.config_manager.config
        return processore.current_config

    def _emit_mode_step(self, current_cfg: Dict[str, Any]) -> None:
        emit_mode_step(self, current_cfg)

    def _conclude_turn(
        self,
        *,
        trace_message: Optional[str],
        trace_status: str = "ok",
        extracted_text: Optional[str],
        accumulated_tool_results: List[Dict[str, Any]],
        raw_response: Any,
        voice_status: bool,
        think_block: Optional[str] = None,
        missing_igen_detected: bool = False,
        unverified_file_notice: Optional[str] = None,
        user_text: Optional[str] = None,
    ) -> Tuple[str, str]:
        if trace_message is not None:
            self._finalize_and_store_trace(trace_message, status=trace_status)
        video_response, clean_voice = finalize_response(
            extracted_text=extracted_text,
            accumulated_tool_results=accumulated_tool_results,
            raw_response=raw_response,
            voice_status=voice_status,
            think_block=think_block,
            missing_igen_detected=missing_igen_detected,
            unverified_file_notice=unverified_file_notice,
        )
        self._sync_assistant_history(video_response, think_block, user_text=user_text)
        self._finalize_checkpoint(trace_status=trace_status, trace_message=trace_message, extracted_text=extracted_text)
        return video_response, clean_voice

    def _persist_checkpoint(
        self,
        *,
        user_text: str,
        iteration: int,
        agent_context: List[Dict[str, Any]],
        accumulated_tool_results: List[Dict[str, Any]],
        retries_state: Dict[str, int],
        current_cfg: Optional[Dict[str, Any]] = None,
        status: str = "running",
        reason: str = "",
    ) -> None:
        persist_turn_checkpoint(
            session_id=self.session_id,
            is_cancelled=self._is_cancelled(),
            config_manager=self.config_manager,
            root_config=self.config,
            current_user_id=self.current_user_id,
            max_iterations=self.max_iterations,
            user_text=user_text,
            iteration=iteration,
            agent_context=agent_context,
            accumulated_tool_results=accumulated_tool_results,
            retries_state=retries_state,
            current_cfg=current_cfg,
            status=status,
            reason=reason,
        )

    def _finalize_checkpoint(
        self,
        *,
        trace_status: str,
        trace_message: Optional[str],
        extracted_text: Optional[str],
    ) -> None:
        finalize_turn_checkpoint(
            session_id=self.session_id,
            is_superseded=self._is_superseded(),
            is_cancelled=self._is_cancelled(),
            resolve_cfg_fn=self._resolve_current_cfg,
            trace_status=trace_status,
            trace_message=trace_message,
            extracted_text=extracted_text,
        )

    def _handle_plain_text_turn(self, **kwargs) -> Tuple[Optional[Tuple[str, str]], Optional[str]]:
        return handle_plain_text_turn(
            max_iterations=self.max_iterations,
            session_id=self.session_id,
            state_manager=self.state_manager,
            conclude_turn_fn=self._conclude_turn,
            **kwargs,
        )

    def _handle_tool_calls_turn(self, **kwargs) -> Tuple[Optional[Tuple[str, str]], Optional[List[Any]]]:
        return handle_tool_calls_turn(
            max_iterations=self.max_iterations,
            state_manager=self.state_manager,
            emit_fn=self._emit,
            finalize_trace_fn=self._finalize_and_store_trace,
            sync_history_fn=self._sync_assistant_history,
            conclude_turn_fn=self._conclude_turn,
            **kwargs,
        )

    def run_agentic_loop(
        self,
        user_text: str,
        voice_status: bool = False,
        images: Optional[List[Any]] = None,
        resume_checkpoint: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, str]:
        """Run full multi-turn autonomous loop and clean turn-scoped config flags on exit."""
        try:
            return self._run_agentic_loop_impl(
                user_text=user_text,
                voice_status=voice_status,
                images=images,
                resume_checkpoint=resume_checkpoint,
            )
        finally:
            try:
                clean_cfg = self._resolve_current_cfg()
                if isinstance(clean_cfg, dict):
                    if clean_cfg.get("_turn_scoped_tools_meta") and self.trace_callback is not None:
                        try:
                            self.trace_callback({"type": "tools_override_state", "active": False}, "info")
                        except Exception:
                            pass
                    for tk in (
                        "_turn_plan_only",
                        "_turn_revise_plan_id",
                        "_turn_execute_plan",
                        "_turn_single_step_index",
                        "_turn_fast_code",
                        "_turn_allow_action_plan",
                        "_turn_scoped_tools",
                        "_turn_scoped_tools_meta",
                    ):
                        clean_cfg.pop(tk, None)
            except Exception:
                pass
            try:
                AgentTracer.unbind()
            except Exception:
                pass

    def _run_agentic_loop_impl(
        self,
        user_text: str,
        voice_status: bool = False,
        images: Optional[List[Any]] = None,
        resume_checkpoint: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, str]:
        sess = AgentTracer.bind(
            state_manager=self.state_manager,
            trace_callback=self.trace_callback,
            session_id=self.session_id,
            turn_id=self.turn_id,
            cancel_event=self.cancel_event,
        )
        try:
            init_cfg = self._resolve_current_cfg()
            if sess is not None and isinstance(getattr(sess, "config", None), dict) and isinstance(init_cfg, dict):
                if init_cfg.get("_turn_plan_only"):
                    sess.config["_turn_plan_only"] = True
                if init_cfg.get("_turn_revise_plan_id"):
                    sess.config["_turn_revise_plan_id"] = str(init_cfg["_turn_revise_plan_id"])
        except Exception:
            pass

        intercepted, response_output = CommandInterceptor.intercept(user_text, self)
        if intercepted:
            self._finalize_and_store_trace(tr("Comando diretto completato", "Direct command completed"))
            return processore.clean_final_output(response_output, [], response_output, voice_status)
        if response_output:
            user_text = response_output

        if not self.is_enabled:
            logger.info("[AGENT] Agentic Loop is disabled in config. Running single iteration.")
            self.max_iterations = 1

        boot_cfg = self._resolve_current_cfg()
        detect_manual_plan_intent(
            user_text=user_text,
            boot_cfg=boot_cfg,
            config_manager=self.config_manager,
            session_id=self.session_id,
            tracer_session=sess,
        )
        exec_plan_id, single_step_idx, exec_plan = resolve_turn_execution_plan(
            boot_cfg=boot_cfg,
            session_id=self.session_id,
            user_text=user_text,
            state_manager=self.state_manager,
        )

        missing_igen_detected = is_uninstalled_image_gen_request(user_text)
        if missing_igen_detected:
            emit_missing_image_gen_warning()

        iteration = 0
        retries_state: Dict[str, int] = {"stream": 0, "file": 0, "netsearch": 0, "vision": 0}
        unverified_file_notice: Optional[str] = None
        stagnation_tracker = LoopStagnationTracker()
        agent_context: List[Dict[str, Any]] = []
        accumulated_tool_results: List[Dict[str, Any]] = []
        emitted_mode_badge = False

        if isinstance(resume_checkpoint, dict):
            resumed = build_resume_state(resume_checkpoint, default_max_iterations=self.max_iterations)
            user_text = resumed["user_text"] or user_text
            iteration = resumed["start_iteration"]
            self.max_iterations = resumed["max_iterations"]
            agent_context = resumed["agent_context"]
            accumulated_tool_results = resumed["accumulated_tool_results"]
            retries_state = resumed["retries_state"]
            logger.info(f"[AGENT] Resuming session from checkpoint at step {iteration}/{self.max_iterations}")

        boot_cfg = self._resolve_current_cfg()
        if not self._explicit_max_iterations:
            if _is_coding_loop_active(boot_cfg):
                self.max_iterations = max(self.max_iterations, 25)
            if exec_plan_id and single_step_idx == 0:
                step_count = len((exec_plan or {}).get("steps") or [])
                self.max_iterations = max(self.max_iterations, min(45, max(25, step_count * 2 + 6)))

        self._persist_checkpoint(
            user_text=user_text,
            iteration=iteration,
            agent_context=agent_context,
            accumulated_tool_results=accumulated_tool_results,
            retries_state=retries_state,
            current_cfg=boot_cfg,
            status="running",
            reason="resumed" if resume_checkpoint else "started",
        )

        with LoopWatchdog(self.trace_callback):
            while iteration < self.max_iterations:
                if self._is_cancelled():
                    if not self._is_superseded():
                        self._finalize_and_store_trace(
                            tr("Operazione interrotta dall'utente", "Operation aborted by user"),
                            status="error",
                        )
                    break

                iteration += 1
                logger.info(f"[AGENT] --- Iteration {iteration}/{self.max_iterations} ---")
                current_cfg = self._resolve_current_cfg()

                if not emitted_mode_badge:
                    emitted_mode_badge = True
                    self._emit_mode_step(current_cfg)

                if images and any(isinstance(im, dict) and not im.get("_vision_routed") for im in images):
                    user_text, images = process_initial_vision(
                        user_text,
                        images,
                        current_cfg,
                        emit_callback=self._emit,
                        agent_context=agent_context,
                    )

                enforce_agent_context_budget(agent_context, current_cfg, user_text=user_text)

                trace_style = str((getattr(self, "agent_config", None) or {}).get("trace_style") or "natural").strip().lower()
                if trace_style == "natural":
                    llm_step = {}
                else:
                    if trace_style == "technical":
                        llm_label = (
                            tr("Elaborazione...", "Thinking...")
                            if iteration == 1
                            else tr(f"Integrazione risultati (Fase {iteration})", f"Integrating results (Step {iteration})")
                        )
                        llm_detail = ""
                        llm_icon = "fa-circle-notch"
                    else:
                        llm_label = (
                            tr("Elaborazione richiesta", "Analyzing request & generating response")
                            if iteration == 1
                            else tr(f"Sintesi risultati ed elaborazione (Step {iteration})", f"Synthesizing tool results (Step {iteration})")
                        )
                        llm_detail = resolve_short_model_label(current_cfg)
                        llm_icon = "fa-brain"

                    llm_step = AgentTracer.start_step(
                        kind="llm",
                        label=llm_label,
                        detail=llm_detail,
                        icon=llm_icon,
                        level="info",
                        module_name="AI Brain",
                    )

                try:
                    raw_response = brain.generate_response(
                        user_text,
                        external_config=current_cfg,
                        agent_context=agent_context,
                        save_history=False,
                        images=images,
                        user_id=self.current_user_id,
                        session_id=self.session_id,
                        sender_tab_id=self.sender_tab_id,
                    )
                except Exception as llm_exc:
                    if llm_step:
                        AgentTracer.finish_step(llm_step, status="error", result_preview=str(llm_exc))
                    else:
                        err_step = AgentTracer.start_step(
                            kind="error",
                            label=tr("Errore generazione", "Generation error"),
                            detail=str(llm_exc),
                            icon="fa-circle-exclamation",
                            level="error",
                            module_name="AI Brain",
                        )
                        AgentTracer.finish_step(err_step, status="error", result_preview=str(llm_exc))
                    raise

                if llm_step:
                    AgentTracer.finish_step(llm_step, status="ok")

                if self._is_cancelled():
                    logger.info(f"[AGENT] Turn '{self.turn_id or 'legacy'}' aborted immediately after LLM return.")
                    if not self._is_superseded():
                        self._finalize_and_store_trace(
                            tr("Operazione interrotta dall'utente", "Operation aborted by user"),
                            status="error",
                        )
                    break

                tools_called, tool_results, extracted_text, think_block = processore.extract_and_execute_tools(
                    raw_response, self.config, sm=self.state_manager
                )
                if self._is_cancelled():
                    logger.info(f"[AGENT] Turn '{self.turn_id or 'legacy'}' aborted during/after tool dispatch.")
                    break
                if think_block:
                    self._emit({"type": "think", "text": think_block}, level="think")
                self._sync_telemetry()

                if not tools_called:
                    result, unverified_file_notice = self._handle_plain_text_turn(
                        user_text=user_text,
                        raw_response=raw_response,
                        extracted_text=extracted_text,
                        think_block=think_block,
                        accumulated_tool_results=accumulated_tool_results,
                        current_cfg=current_cfg,
                        iteration=iteration,
                        retries_state=retries_state,
                        agent_context=agent_context,
                        llm_step=llm_step,
                        voice_status=voice_status,
                        missing_igen_detected=missing_igen_detected,
                        prior_notice=unverified_file_notice,
                        images=images,
                    )
                    if result is not None:
                        return result
                    self._persist_checkpoint(
                        user_text=user_text,
                        iteration=iteration,
                        agent_context=agent_context,
                        accumulated_tool_results=accumulated_tool_results,
                        retries_state=retries_state,
                        current_cfg=current_cfg,
                    )
                    continue

                result, images = self._handle_tool_calls_turn(
                    user_text=user_text,
                    raw_response=raw_response,
                    tool_results=tool_results,
                    extracted_text=extracted_text,
                    think_block=think_block,
                    accumulated_tool_results=accumulated_tool_results,
                    agent_context=agent_context,
                    llm_step=llm_step,
                    images=images,
                    iteration=iteration,
                    voice_status=voice_status,
                    missing_igen_detected=missing_igen_detected,
                    stagnation_tracker=stagnation_tracker,
                )
                if result is not None:
                    return result
                self._persist_checkpoint(
                    user_text=user_text,
                    iteration=iteration,
                    agent_context=agent_context,
                    accumulated_tool_results=accumulated_tool_results,
                    retries_state=retries_state,
                    current_cfg=current_cfg,
                )

        if self._is_superseded():
            logger.info(f"[AGENT] Superseded turn '{self.turn_id or ''}' exiting silently without mutating history/plan.")
            return "", ""

        if self._is_cancelled():
            self._finalize_checkpoint(
                trace_status="error",
                trace_message=tr("Operazione interrotta dall'utente", "Operation aborted by user"),
                extracted_text="⛔ Generation aborted.",
            )
            return "⛔ Generation aborted.", ""

        return self._conclude_turn(
            trace_message=None,
            extracted_text=None,
            accumulated_tool_results=accumulated_tool_results,
            raw_response="",
            voice_status=voice_status,
            user_text=user_text,
        )

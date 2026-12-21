"""Execution-mode timeline badges, Gemma4 text-mode detection, and telemetry sync."""

from __future__ import annotations

from typing import Any, Dict

from hecos.core.agent.context_budget import _is_coding_loop_active
from hecos.core.agent.trace_labeler import tr
from hecos.core.agent.traces import AgentTracer, get_agent_config
from hecos.core.logging import logger


def sync_telemetry(state_manager: Any) -> None:
    """Sync token counts and active model metadata into StateManager."""
    if not state_manager:
        return
    try:
        from hecos.core.llm.client import LAST_PAYLOAD_INFO

        state_manager.last_model = LAST_PAYLOAD_INFO.get("model")
        state_manager.last_tokens_prompt = LAST_PAYLOAD_INFO.get("prompt_tokens", 0)
        state_manager.last_tokens_completion = LAST_PAYLOAD_INFO.get("completion_tokens", 0)
    except Exception as e:
        logger.debug(f"[AGENT] Telemetry sync error: {e}")


def emit_mode_step(executor: Any, current_cfg: Dict[str, Any]) -> None:
    """Apply turn-1 coding budget extension and emit Payload & Architect Mode timeline badges."""
    if not executor._explicit_max_iterations and _is_coding_loop_active(current_cfg):
        executor.max_iterations = max(executor.max_iterations, 25)

    pctrl = current_cfg.get("payload_control", {})
    send_tools = pctrl.get("send_tools", True)
    disable_tools = current_cfg.get("disable_tools", False)

    if disable_tools:
        m_label = tr("Modalità: Solo Chat", "Mode: Chat Only")
        m_detail = tr("Esecuzione tool disabilitata a livello di sistema", "Tool execution disabled by system")
        m_icon = "fa-comments"
    elif send_tools:
        is_gemma4_text_mode = False
        try:
            from hecos.core.llm.params_builder import _is_gemma4_model, resolve_backend_and_model

            btype, mname, spec_cfg = resolve_backend_and_model(current_cfg)
            if btype == "ollama" and mname:
                api_url = spec_cfg.get("url", "http://127.0.0.1:11434")
                is_gemma4_text_mode = bool(_is_gemma4_model(mname, api_url))
        except Exception:
            is_gemma4_text_mode = False

        if is_gemma4_text_mode:
            m_label = tr("Modalità: Tool Calling Testuale (Gemma 4)", "Mode: Text-Mode Tool Calling (Gemma 4)")
            m_detail = tr(
                "Chiamate testuali & comandi rapidi attivi (API tool nativa disabilitata per Gemma 4)",
                "Text-mode module calls & slash commands active (native tool API disabled for Gemma 4)",
            )
            m_icon = "fa-terminal"
        else:
            tool_mode = str(pctrl.get("tool_selection_mode") or "all").strip().lower()
            m_label = (
                tr("Modalità: Tool Selezionati", "Mode: Selected Tools")
                if tool_mode == "custom"
                else tr("Modalità: Tool Calling Nativo", "Mode: Native Tool Calling")
            )
            try:
                from hecos.core.system.module_docs import get_tools_schema as gts

                schema_count = len(gts(payload_control=pctrl, config=current_cfg) or [])
            except Exception:
                schema_count = 0
            m_detail = (
                tr(f"{schema_count} funzioni selezionate nel modello", f"{schema_count} selected schemas loaded in model")
                if tool_mode == "custom"
                else tr(f"{schema_count} funzioni caricate nel modello", f"{schema_count} function schemas loaded in model")
            )
            m_icon = "fa-toolbox"
    else:
        m_label = tr("Modalità: Comandi Rapidi (Fast Chat)", "Mode: Direct Commands (Fast Chat)")
        m_detail = tr(
            "Schemi JSON disattivati (~8k token risparmiati) · /img e /search attivi",
            "Tool schemas disabled (~8k tokens saved) · /img & /search active",
        )
        m_icon = "fa-bolt"

    trace_style = str((getattr(executor, "agent_config", None) or get_agent_config() or {}).get("trace_style") or "natural").strip().lower()

    if trace_style == "debug":
        mode_step = AgentTracer.start_step(
            kind="system",
            label=m_label,
            detail=m_detail,
            icon=m_icon,
            level="info",
            module_name=tr("Configurazione Payload", "Payload Control"),
            close_previous=False,
            print_cli=False,
        )
        AgentTracer.finish_step(mode_step, status="ok", result_preview=m_detail)

    try:
        is_exec_turn = bool(current_cfg.get("_turn_execute_plan") or current_cfg.get("_turn_fast_code"))
        rev_pid = str(current_cfg.get("_turn_revise_plan_id") or "").strip()
        ap_cfg_mode = str((current_cfg.get("plugins") or {}).get("ACTION_PLANS", {}).get("plan_mode") or "").lower()
        is_plan_first = bool(current_cfg.get("_turn_plan_only")) or (not is_exec_turn and ap_cfg_mode == "plan_only")
        if rev_pid:
            arch_detail = tr(
                "Aggiornamento Piano di Implementazione (sola lettura · tool mutanti bloccati)",
                "Revising Implementation Plan (read-only · mutating tools blocked)",
            )
            arch_step = AgentTracer.start_step(
                kind="system",
                label=tr("Modalità Architetto · Revisione Piano", "Architect Mode · Plan Revision"),
                detail=arch_detail,
                icon="fa-pen-to-square",
                level="info",
                module_name=tr("Action Plan", "Action Plan"),
                close_previous=False,
            )
            AgentTracer.finish_step(arch_step, status="ok", result_preview=arch_detail)
        elif is_plan_first:
            arch_detail = tr(
                "Generazione Piano di Implementazione senza modifica file (tool mutanti bloccati)",
                "Generating Implementation Plan without file edits (mutating tools blocked)",
            )
            arch_step = AgentTracer.start_step(
                kind="system",
                label=tr("Modalità Architetto · Plan First", "Architect Mode · Plan First"),
                detail=arch_detail,
                icon="fa-list-check",
                level="info",
                module_name=tr("Action Plan", "Action Plan"),
                close_previous=False,
            )
            AgentTracer.finish_step(arch_step, status="ok", result_preview=arch_detail)
    except Exception:
        pass

"""
Regression tests for:
1. AgentConfig.trace_style ('natural' | 'technical' | 'debug')
2. PluginWebUI.chatui_cursor_style ('console' | 'cli_squares' | 'dots')
3. AgentExecutor + emit_mode_step behavior across natural, technical, and debug modes
4. Jinja2 parsing of updated Settings & Chat UI templates and CSS cursor variants
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import jinja2

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.config.schemas.agent_schema import AgentConfig
from hecos.config.schemas.plugins_schema import PluginWebUI
from hecos.core.agent.execution.mode_tracer import emit_mode_step
from hecos.core.agent.traces import AgentTracer


def test_agent_config_and_webui_cursor_schema_defaults_and_validation():
    a_def = AgentConfig()
    assert a_def.trace_style == "natural"
    assert AgentConfig(trace_style="technical").trace_style == "technical"
    assert AgentConfig(trace_style="debug").trace_style == "debug"

    w_def = PluginWebUI()
    assert w_def.chatui_cursor_style == "console"
    assert PluginWebUI(chatui_cursor_style="cli_squares").chatui_cursor_style == "cli_squares"
    assert PluginWebUI(chatui_cursor_style="dots").chatui_cursor_style == "dots"
    assert PluginWebUI(chatui_cursor_style="invalid_style").chatui_cursor_style == "console"


def test_emit_mode_step_respects_trace_style():
    class _DummyExec:
        def __init__(self, style: str):
            self.agent_config = {"trace_style": style}
            self._explicit_max_iterations = True
            self.max_iterations = 15

    # Natural & Technical MUST suppress "Mode: Native Tool Calling / function schemas loaded"
    for style in ("natural", "technical"):
        emitted = []
        sess = AgentTracer.bind(trace_callback=lambda p, l: emitted.append(p))
        sess.config = {"trace_style": style, "cli_traces_enabled": False}
        try:
            emit_mode_step(_DummyExec(style), {"payload_control": {"send_tools": True}})
        finally:
            AgentTracer.finalize_turn()
        assert all((e.get("step") or {}).get("module_name") not in ("Payload Control", "Configurazione Payload") for e in emitted)

    # Debug MUST emit the Payload Control mode step
    emitted_dbg = []
    sess_dbg = AgentTracer.bind(trace_callback=lambda p, l: emitted_dbg.append(p))
    sess_dbg.config = {"trace_style": "debug", "cli_traces_enabled": False}
    try:
        emit_mode_step(_DummyExec("debug"), {"payload_control": {"send_tools": True}})
    finally:
        AgentTracer.finalize_turn()
    assert any((e.get("step") or {}).get("module_name") in ("Payload Control", "Configurazione Payload") for e in emitted_dbg)


def test_agent_executor_trace_styles_natural_technical_debug():
    from hecos.core.agent.loop import AgentExecutor

    base_cfg = {
        "ai": {"active_personality": "Urania_9800"},
        "cognition": {"memory_enabled": False},
        "payload_control": {"send_tools": True},
        "plugins": {},
    }

    # 1. Natural mode, plain conversational reply -> 0 steps emitted
    ev_nat = []
    cfg_nat = AgentConfig(trace_style="natural", cli_traces_enabled=False).model_dump()
    with patch("hecos.core.agent.loop.get_agent_config", return_value=cfg_nat), \
         patch("hecos.core.agent.traces.get_agent_config", return_value=cfg_nat), \
         patch("hecos.core.agent.execution.mode_tracer.get_agent_config", return_value=cfg_nat), \
         patch("hecos.core.agent.loop.brain.generate_response", return_value="Ciao tesoro! Come va?"), \
         patch("hecos.core.agent.loop.processore.extract_and_execute_tools", return_value=(False, [], "Ciao tesoro! Come va?", "")), \
         patch("hecos.core.agent.loop.processore.clean_final_output", return_value=("Ciao tesoro! Come va?", "Ciao tesoro! Come va?")), \
         patch("hecos.core.agent.response_finalizer.processore.clean_final_output", return_value=("Ciao tesoro! Come va?", "Ciao tesoro! Come va?")), \
         patch("hecos.core.agent.loop.sync_assistant_history"):
        ex = AgentExecutor(config=base_cfg, trace_callback=lambda p, l: ev_nat.append(p))
        ex.run_agentic_loop("Ciao!")
        assert ex.last_trace_summary is not None
        assert ex.last_trace_summary.get("steps") == []
        assert len(ev_nat) == 0

    # 2. Technical mode -> concise "Thinking..."/"Elaborazione...", NEVER "Analyzing request"
    ev_tech = []
    cfg_tech = AgentConfig(trace_style="technical", cli_traces_enabled=False).model_dump()
    with patch("hecos.core.agent.loop.get_agent_config", return_value=cfg_tech), \
         patch("hecos.core.agent.traces.get_agent_config", return_value=cfg_tech), \
         patch("hecos.core.agent.execution.mode_tracer.get_agent_config", return_value=cfg_tech), \
         patch("hecos.core.agent.loop.brain.generate_response", return_value="Ok"), \
         patch("hecos.core.agent.loop.processore.extract_and_execute_tools", return_value=(False, [], "Ok", "")), \
         patch("hecos.core.agent.loop.processore.clean_final_output", return_value=("Ok", "Ok")), \
         patch("hecos.core.agent.response_finalizer.processore.clean_final_output", return_value=("Ok", "Ok")), \
         patch("hecos.core.agent.loop.sync_assistant_history"):
        ex = AgentExecutor(config=base_cfg, trace_callback=lambda p, l: ev_tech.append(p))
        ex.run_agentic_loop("Ciao!")
        labels = [(s.get("label") or "") for s in (ex.last_trace_summary or {}).get("steps", [])]
        assert any(lbl in ("Thinking...", "Elaborazione...") for lbl in labels)
        assert not any("Analyzing request" in lbl for lbl in labels)
        assert not any("Native Tool Calling" in lbl for lbl in labels)

    # 3. Debug mode -> full telemetry including Native Tool Calling & Analyzing request
    ev_dbg = []
    cfg_dbg = AgentConfig(trace_style="debug", cli_traces_enabled=False).model_dump()
    with patch("hecos.core.agent.loop.get_agent_config", return_value=cfg_dbg), \
         patch("hecos.core.agent.traces.get_agent_config", return_value=cfg_dbg), \
         patch("hecos.core.agent.execution.mode_tracer.get_agent_config", return_value=cfg_dbg), \
         patch("hecos.core.agent.loop.brain.generate_response", return_value="Ok"), \
         patch("hecos.core.agent.loop.processore.extract_and_execute_tools", return_value=(False, [], "Ok", "")), \
         patch("hecos.core.agent.loop.processore.clean_final_output", return_value=("Ok", "Ok")), \
         patch("hecos.core.agent.response_finalizer.processore.clean_final_output", return_value=("Ok", "Ok")), \
         patch("hecos.core.agent.loop.sync_assistant_history"):
        ex = AgentExecutor(config=base_cfg, trace_callback=lambda p, l: ev_dbg.append(p))
        ex.run_agentic_loop("Ciao!")
        labels = [(s.get("label") or "") for s in (ex.last_trace_summary or {}).get("steps", [])]
        assert any(("Analyzing request" in lbl or "Elaborazione richiesta" in lbl) for lbl in labels)


def test_templates_and_css_contain_trace_style_and_cursor_variants():
    env = jinja2.Environment()
    agent_tpl = (Path(_REPO_ROOT) / "hecos" / "modules" / "web_ui" / "templates" / "modules" / "config_agent.html").read_text(encoding="utf-8")
    chatui_tpl = (Path(_REPO_ROOT) / "hecos" / "modules" / "web_ui" / "templates" / "modules" / "config_chat_ui.html").read_text(encoding="utf-8")
    env.parse(agent_tpl)
    env.parse(chatui_tpl)

    assert "agent-trace-style" in agent_tpl
    assert "agent-cursor-style" in agent_tpl
    for v in ("natural", "technical", "debug"):
        assert f'value="{v}"' in agent_tpl
    for v in ("console", "cli_squares", "dots"):
        assert f'value="{v}"' in agent_tpl

    assert "chatui-cursor-style" in chatui_tpl
    for v in ("console", "cli_squares", "dots"):
        assert f'value="{v}"' in chatui_tpl

    chat_css = (Path(_REPO_ROOT) / "hecos" / "assets" / "css" / "chat.css").read_text(encoding="utf-8")
    assert ".cursor.cursor-cli_squares" in chat_css
    assert ".cursor.cursor-dots" in chat_css


def test_natural_trace_style_llm_error_does_not_raise_keyerror_label():
    from hecos.core.agent.execution.turn_handlers import handle_plain_text_turn
    from hecos.core.agent.traces import AgentTracer

    AgentTracer.bind(None)
    try:
        # Simulate natural-mode empty stub llm_step passed to finish_step / update_step
        stub = {}
        AgentTracer.update_step(stub, detail="preview")
        AgentTracer.finish_step({"result_preview": "err"}, status="error", result_preview="err")

        # Simulate LLM ConnectionError string returned in natural mode (no 'label' in llm_step)
        llm_step = {}
        conclude_calls = []

        def _conclude(**kw):
            conclude_calls.append(kw)
            return kw["extracted_text"], ""

        res, _notice = handle_plain_text_turn(
            user_text="Cerca su YouTube",
            raw_response="⚠️ ConnectionError: Connection refused",
            extracted_text="⚠️ ConnectionError: Connection refused",
            think_block="",
            accumulated_tool_results=[],
            current_cfg={},
            iteration=1,
            max_iterations=5,
            retries_state={},
            agent_context=[],
            llm_step=llm_step,
            voice_status=False,
            missing_igen_detected=False,
            prior_notice=None,
            session_id="sess-1",
            state_manager=None,
            conclude_turn_fn=_conclude,
        )
        assert res is not None and "ConnectionError" in res[0]
        assert len(conclude_calls) == 1
        assert conclude_calls[0]["trace_status"] == "error"
    finally:
        AgentTracer.unbind()


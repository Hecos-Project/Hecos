"""
hecos.core.agent.execution
Modular execution helpers for `AgentExecutor` (`hecos.core.agent.loop`):
- mode_tracer: execution-mode timeline badges and telemetry sync
- plan_checkpoint: manual-mode natural-language plan intent, checkpoint save & finalize
- turn_handlers: plain-text guard retries and tool-call round processing
"""

from .mode_tracer import emit_mode_step, sync_telemetry
from .plan_checkpoint import (
    detect_manual_plan_intent,
    finalize_turn_checkpoint,
    persist_turn_checkpoint,
    resolve_turn_execution_plan,
)
from .turn_handlers import (
    append_raw_assistant_context,
    handle_plain_text_turn,
    handle_tool_calls_turn,
)

__all__ = [
    "emit_mode_step",
    "sync_telemetry",
    "detect_manual_plan_intent",
    "resolve_turn_execution_plan",
    "persist_turn_checkpoint",
    "finalize_turn_checkpoint",
    "append_raw_assistant_context",
    "handle_plain_text_turn",
    "handle_tool_calls_turn",
]

"""
hecos/core/agent/__init__.py
Re-exports core agent components (AgentTracer, AgentExecutor, etc.).
AgentExecutor is loaded lazily (PEP 562) so lightweight trace imports during boot
do not pull in the full LLM/agent loop stack upfront.
"""

from hecos.core.agent.traces import AgentTracer, get_agent_config, invalidate_agent_config_cache

__all__ = [
    "AgentTracer",
    "AgentExecutor",
    "get_agent_config",
    "invalidate_agent_config_cache",
]


def __getattr__(name: str):
    if name == "AgentExecutor":
        from hecos.core.agent.loop import AgentExecutor
        return AgentExecutor
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

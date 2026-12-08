"""
Main package for the Hecos application.
Exposes the HecosApplication class lazily (PEP 562) so lightweight submodule imports
(e.g. hecos.app.config, hecos.app.state_manager) do not pull in the full CLI stack.
"""

__all__ = ["HecosApplication"]


def __getattr__(name: str):
    if name == "HecosApplication":
        from .application import HecosApplication
        return HecosApplication
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

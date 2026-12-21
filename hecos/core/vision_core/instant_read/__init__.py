"""
hecos/core/vision_core/instant_read/__init__.py
Modular on-demand optical reading & rapid readout subsystem for Hecos Vision Core.
"""
from hecos.core.vision_core.instant_read.prompt_builder import (
    build_instant_chat_instruction,
    build_instant_read_prompt,
)
from hecos.core.vision_core.instant_read.service import (
    InstantOpticalReadService,
    interrupt_active_outputs,
)

__all__ = [
    "InstantOpticalReadService",
    "build_instant_chat_instruction",
    "build_instant_read_prompt",
    "interrupt_active_outputs",
]

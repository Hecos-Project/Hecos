"""
hecos.core.llm.prompting
Modular subsystem for assembling LLM system prompts:
- paths: canonical paths, plugin checks, personality/tool-filter resolution
- vision_context: avatar injection and vision prompt notes
- persona_context: persona YAML loading, playbook context, closing character mandate
- memory_context: episodic history, RAG retrieval, structural & ecosystem self-awareness
- capabilities: active core & HPM capability enumeration from registry.json
- action_plan_rules: Architect / Action Plan prompt directives
- rules_builder: operative rules, media formatting, user profile, safety & local model rules
"""

from .paths import (
    CORE_DIR,
    HECOS_DIR,
    PERSONAS_DIR,
    REGISTRY_PATH,
    get_active_tags_safe,
    is_image_gen_plugin_active,
    parse_custom_allowed_tags,
    resolve_personality_name,
)
from .vision_context import build_vision_note, inject_vision_avatars
from .persona_context import (
    build_closing_identity_block,
    load_personality,
    load_playbook_chat_context,
)
from .memory_context import load_memory_context
from .capabilities import load_capabilities, load_slash_commands_catalog
from .rules_builder import build_rules

__all__ = [
    "HECOS_DIR",
    "REGISTRY_PATH",
    "PERSONAS_DIR",
    "CORE_DIR",
    "is_image_gen_plugin_active",
    "resolve_personality_name",
    "parse_custom_allowed_tags",
    "get_active_tags_safe",
    "inject_vision_avatars",
    "build_vision_note",
    "load_personality",
    "load_playbook_chat_context",
    "build_closing_identity_block",
    "load_memory_context",
    "load_capabilities",
    "load_slash_commands_catalog",
    "build_rules",
]

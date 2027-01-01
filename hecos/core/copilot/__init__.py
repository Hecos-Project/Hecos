"""
hecos/core/copilot/__init__.py
Pure-Python, Flask-free Copilot engine shared by Hecos WebUI, Pop-out Dock, and CLI.
"""
from .presets import (
    build_preset_instructions,
    format_soul_name,
    get_soul_display_name,
    list_copilot_presets_payload,
    resolve_preset_voice_summary,
    resolve_soul,
)
from .config_store import (
    get_all_context_configs,
    get_context_config,
    save_context_config,
)
from .history_store import (
    create_session,
    delete_session,
    get_session,
    list_sessions,
    save_session_messages,
)
from .service import (
    CopilotContextSpec,
    CopilotService,
    get_copilot_service,
)

__all__ = [
    "CopilotContextSpec",
    "CopilotService",
    "build_preset_instructions",
    "create_session",
    "delete_session",
    "format_soul_name",
    "get_all_context_configs",
    "get_context_config",
    "get_copilot_service",
    "get_session",
    "get_soul_display_name",
    "list_copilot_presets_payload",
    "list_sessions",
    "resolve_preset_voice_summary",
    "resolve_soul",
    "save_context_config",
    "save_session_messages",
]

"""
hecos/core/agent/module_awareness/__init__.py
Public facade for Hecos Ecosystem & Multi-Repository Self-Awareness.
"""

from .config import (
    AwarenessConfig,
    load_awareness_config,
    save_awareness_config,
    resolve_effective_awareness_config,
)
from .repo_aggregator import (
    get_configured_repositories,
    get_ecosystem_snapshot,
    invalidate_awareness_cache,
    is_newer_version,
)
from .capability_matcher import (
    find_package_by_id_or_tag,
    search_ecosystem_packages,
)
from .hot_installer import (
    acquire_or_install_package,
    enable_installed_package,
    hot_reload_capabilities_and_commands,
)
from .prompt_injector import (
    build_ecosystem_awareness_prompt_block,
    build_smart_missing_module_hint,
)
from .defaults import get_awareness_ui_defaults
from .guards import evaluate_ecosystem_and_live_action_guards
from .slash_commands import AWARENESS_SLASH_COMMANDS
from .tools import ModuleAwarenessTools

__all__ = [
    "AWARENESS_SLASH_COMMANDS",
    "AwarenessConfig",
    "ModuleAwarenessTools",
    "acquire_or_install_package",
    "build_ecosystem_awareness_prompt_block",
    "build_smart_missing_module_hint",
    "enable_installed_package",
    "evaluate_ecosystem_and_live_action_guards",
    "get_awareness_ui_defaults",
    "find_package_by_id_or_tag",
    "get_configured_repositories",
    "get_ecosystem_snapshot",
    "hot_reload_capabilities_and_commands",
    "invalidate_awareness_cache",
    "is_newer_version",
    "load_awareness_config",
    "resolve_effective_awareness_config",
    "save_awareness_config",
    "search_ecosystem_packages",
]

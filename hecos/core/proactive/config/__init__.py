"""Configuration package for Hecos Proactive Companion."""
from hecos.core.proactive.config.schema import (
    CompanionConfig,
    ContextGuardsConfig,
    ExternalNotificationsConfig,
    FailoverPrivacyConfig,
    RuleConfig,
    WatchdogNetConfig,
    build_default_rules,
)
from hecos.core.proactive.config.store import (
    get_companion_config_path,
    get_companion_ui_defaults,
    is_builtin_companion_enabled,
    load_companion_config,
    reset_companion_config,
    save_companion_config,
    set_builtin_companion_enabled,
)

__all__ = [
    "CompanionConfig",
    "ContextGuardsConfig",
    "ExternalNotificationsConfig",
    "FailoverPrivacyConfig",
    "RuleConfig",
    "WatchdogNetConfig",
    "build_default_rules",
    "get_companion_config_path",
    "get_companion_ui_defaults",
    "is_builtin_companion_enabled",
    "load_companion_config",
    "reset_companion_config",
    "save_companion_config",
    "set_builtin_companion_enabled",
]

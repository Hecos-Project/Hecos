"""
hecos/core/agent/module_awareness/defaults.py
Transparent, user-editable default AI routing instructions, prompt directives,
and Ecosystem-specific anti-hallucination guard prompts.

Scoped strictly to Ecosystem & Multi-Repository Self-Awareness (Store catalog,
missing capability discovery, package install/enable policy). Domain-specific
guards (e.g. Messenger, Sys Net, Weather Pro) belong inside their own packages.
"""

from __future__ import annotations

from typing import Any, Dict

DEFAULT_AWARENESS_ROUTING_OVERRIDE = (
    "- ECOSYSTEM DISCOVERY: Before telling the user that a tool or feature does not exist in Hecos, "
    "check disabled or uninstalled repository packages via `AWARENESS__search_capability` (or direct command `/find_pkg <query>`).\n"
    "- For Store / repository catalog questions, invoke `AWARENESS__list_ecosystem` (or emit `/store available`, "
    "`/store installed`, `/store disabled`, `/store updates` on its own line) and present the real packages and descriptions.\n"
    "- For package details use `AWARENESS__inspect_package` (or `/pkg_info <id>`), and for policy-checked install/enable "
    "use `AWARENESS__acquire_package` (or `/pkg_install <id>`).\n"
    "- NEVER claim in roleplay or plain text that you installed or enabled a package unless `acquire_package` / `/pkg_install` "
    "actually returned `INSTALLED` or `ENABLED`."
)

DEFAULT_PROMPT_RULES_DIRECTIVE = (
    "- Direct Commands (emit on its own line OR call `AWARENESS__*` tools):\n"
    "  * `/store available` (or `/store installed`, `/store disabled`, `/store updates`, `/store all`)\n"
    "  * `/find_pkg <capability>` (search Store & disabled packages) | `/pkg_info <id>` | `/pkg_install <id>` | `/store_sync`\n"
    "- RULES:\n"
    "  1. For Store/package questions, run `/store available` (or `AWARENESS__list_ecosystem`) and list the real packages & descriptions.\n"
    "  2. When a requested capability is missing locally, run `/find_pkg <topic>` (or follow the Store Spotlight match above) before claiming it is unavailable.\n"
    "  3. Even when staying strictly in character/roleplay, NEVER pretend in plain text that you inspected Store catalogs or installed/enabled a package without executing the real tool or `/slash` command first!"
)

DEFAULT_GUARD_FAKE_INSTALL_PROMPT = (
    "[SYSTEM GUARD — FALSE INSTALLATION CLAIM]: You claimed in your response that you installed or ordered "
    "the installation of a package, but NO package was actually installed in this turn! "
    "If the user only asked to LIST or INSPECT Store packages, answer their question accurately using the "
    "real package list already retrieved and NEVER claim you installed anything. "
    "If the user explicitly asked to install a package, emit `/pkg_install <package_id>` on its own line."
)

DEFAULT_GUARD_STORE_QUERY_PROMPT = (
    "[SYSTEM GUARD]: The user asked about packages in the Hecos Store/repositories, "
    "but you did not query the real catalog! Emit `{cmd_hint}` on its own line NOW "
    "(or call `AWARENESS__list_ecosystem`) and wait for the real catalog output."
)


def get_awareness_ui_defaults() -> Dict[str, Any]:
    """Return default Awareness directive & guard strings/booleans for UI 'Reset to Default' actions."""
    return {
        "routing_override_enabled": True,
        "routing_override_prompt": DEFAULT_AWARENESS_ROUTING_OVERRIDE,
        "inject_prompt_hint": True,
        "enable_store_spotlight": True,
        "prompt_rules_directive_enabled": True,
        "prompt_rules_directive": DEFAULT_PROMPT_RULES_DIRECTIVE,
        "anti_hallucination_guards_enabled": True,
        "guard_fake_install_enabled": True,
        "guard_fake_install_prompt": DEFAULT_GUARD_FAKE_INSTALL_PROMPT,
        "guard_store_query_enabled": True,
        "guard_store_query_prompt": DEFAULT_GUARD_STORE_QUERY_PROMPT,
    }

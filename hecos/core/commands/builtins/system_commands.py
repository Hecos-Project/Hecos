"""
HDCS — Builtin System Commands
Core commands that don't require plugins: /help, /status, /clear, /config, /info, /diagnostics, /speak.
Delegates file viewing to doc_commands.py, persona management to persona_commands.py,
and token/payload controls to payload_commands.py.
"""

import logging
from typing import Any, Dict, List

from hecos.core.commands.builtins.doc_commands import (
    DOC_COMMANDS,
    _cmd_show,
    _cmd_docs_list,
)
from hecos.core.commands.builtins.persona_commands import (
    PERSONA_COMMANDS,
    _cmd_souls,
    _cmd_soul,
    _cmd_nosoul,
)
from hecos.core.commands.builtins.payload_commands import (
    PAYLOAD_COMMANDS,
    _cmd_tools,
    _cmd_notools,
    _cmd_sendtools,
    _cmd_memory,
    _cmd_nomemory,
    _cmd_payload,
)
from hecos.core.commands.builtins.plan_commands import (
    PLAN_COMMANDS,
    _cmd_plan,
    _cmd_code,
)

_log = logging.getLogger("HecosSystemCommands")


# ── Core Handlers ─────────────────────────────────────────────────────────────

def _cmd_help(raw_args_str="", config=None, config_manager=None, **kwargs) -> str:
    """Return a formatted list of all available commands."""
    from hecos.core.commands.registry import get_registry
    registry = get_registry(config=config)
    cmds = sorted(registry.get_all(), key=lambda c: (c["category"], c["id"]))

    lines = ["## ⚡ Hecos Direct Commands\n"]
    current_cat = None
    for cmd in cmds:
        cat = cmd["category"]
        if cat != current_cat:
            current_cat = cat
            lines.append(f"\n### {cat}")
        icon = cmd.get("icon", "•")
        alias = cmd["aliases"][0]
        desc = cmd["description"]
        lines.append(f"- {icon} `{alias}` — {desc}")

    lines.append("\n---")
    lines.append("*Digita `/` nella chat e usa la palette per cercare e autocomplete.*")
    return "\n".join(lines)


def _cmd_author(raw_args_str="", **kwargs) -> str:
    """Return the authorship and copyright card."""
    try:
        from hecos.core.identity import get_author_card
        return get_author_card(include_address=False)
    except ImportError:
        return "⚠️ Hecos identity module missing or tampered with."
    except Exception as e:
        return f"❌ Error retrieving authorship info: {e}"


def _cmd_status(raw_args_str="", config=None, config_manager=None, **kwargs) -> str:
    """Return a system status summary."""
    cfg = config or (config_manager.config if config_manager else {})
    lines = ["## 🖥️ Hecos System Status\n"]

    # Model info
    try:
        model = cfg.get("ai", {}).get("model", "Unknown")
        provider = cfg.get("ai", {}).get("provider", "Unknown")
        lines.append(f"**Modello:** `{model}` via `{provider}`")
    except Exception:
        lines.append("**Modello:** N/A")

    # Plugin count
    try:
        from hecos.core.system.module_state import _loaded_plugins, _lazy_plugins_paths
        total = len(_loaded_plugins) + len(_lazy_plugins_paths)
        lines.append(f"**Plugin attivi:** {total} ({len(_loaded_plugins)} eager + {len(_lazy_plugins_paths)} lazy)")
    except Exception:
        lines.append("**Plugin:** N/A")

    # Command count
    try:
        from hecos.core.commands.registry import get_registry
        n = len(get_registry(config=cfg).get_all())
        lines.append(f"**Comandi slash:** {n}")
    except Exception:
        pass

    # Memory
    try:
        import psutil
        mem = psutil.virtual_memory()
        lines.append(f"**RAM:** {mem.percent:.1f}% usata ({mem.available // 1024 // 1024} MB liberi)")
    except Exception:
        pass

    # Version
    try:
        from hecos.core.system.version import VERSION
        lines.append(f"**Versione Hecos:** `{VERSION}`")
    except Exception:
        pass

    return "\n".join(lines)


def _cmd_clear(raw_args_str="", config=None, current_user_id="admin", session_id=None, **kwargs) -> str:
    """Clear conversation history for the current session."""
    try:
        from hecos.memory import brain_interface
        brain_interface.clear_history(user_id=current_user_id, session_id=session_id)
        return "✅ Cronologia conversazione cancellata."
    except Exception as e:
        return f"❌ Errore durante la cancellazione: {e}"


def _cmd_config_get(raw_args_str="", config=None, config_manager=None, **kwargs) -> str:
    """Read a configuration value by dot-notation key."""
    if not raw_args_str.strip():
        return "**Uso:** `/config get <chiave>` — es. `/config get ai.model`"
    cfg = config or (config_manager.config if config_manager else {})
    key_path = raw_args_str.strip().split(".")
    val = cfg
    try:
        for k in key_path:
            val = val[k]
        return f"**`{raw_args_str}`** = `{val}`"
    except (KeyError, TypeError):
        return f"❌ Chiave non trovata: `{raw_args_str}`"


def _cmd_config_set(raw_args_str="", config=None, config_manager=None, **kwargs) -> str:
    """Set a configuration value (runtime only unless saved)."""
    parts = raw_args_str.strip().split(" ", 1)
    if len(parts) < 2:
        return "**Uso:** `/config set <chiave> <valore>` — es. `/config set ai.model gemini/gemini-2.0-flash`"
    key_dotted, value = parts[0], parts[1]
    if not config_manager:
        return "❌ ConfigManager non disponibile in questo contesto."
    try:
        key_parts = key_dotted.split(".")
        config_manager.set(value, *key_parts)
        return f"✅ Impostato `{key_dotted}` = `{value}` *(solo RAM — usa Central Hub per salvare)*"
    except Exception as e:
        return f"❌ Impossibile impostare `{key_dotted}`: {e}"


def _cmd_reload_commands(raw_args_str="", config=None, **kwargs) -> str:
    """Force a reload of the command registry (useful after loading new plugins)."""
    try:
        from hecos.core.commands.registry import get_registry
        registry = get_registry(config=config, reload=True)
        return f"✅ Registry ricaricato: {len(registry.get_all())} comandi disponibili."
    except Exception as e:
        return f"❌ Errore reload registry: {e}"


def _cmd_diagnostics(raw_args_str="", config=None, config_manager=None, **kwargs) -> str:
    """Run a full system diagnostic report and return it as markdown."""
    try:
        cfg = config or (config_manager.config if config_manager else {})
        from hecos.core.system.diagnostica import run_diagnostics_report
        return run_diagnostics_report(cfg)
    except Exception as e:
        return f"❌ Error during diagnostics: {e}"


def _cmd_speak(raw_args_str="", config=None, config_manager=None, **kwargs) -> str:
    """Direct TTS speech synthesis bypassing the LLM."""
    text = raw_args_str.strip()
    if not text:
        return (
            "🗣️ **Direct TTS Command (LLM Bypass):**\n"
            "`/speak <text to pronounce>` (aliases: `/tts`, `/say`, `/parla`, `/voce`)\n"
            "*Example:* `/speak Hello Tony, I am Urania!`"
        )
    try:
        from hecos.modules.web_ui.routes_chat_tts import _maybe_generate_tts
        out, audio_id = _maybe_generate_tts(text, config_manager)
        if audio_id:
            return f"🗣️ **Direct Voice Test (LLM Bypass):**\n\n> {text}\n\n✅ Audio generated (`{audio_id}`)"
        else:
            return f"⚠️ Unable to generate audio for: '{text}'. Check TTS server logs."
    except Exception as e:
        return f"❌ Error during voice synthesis: {e}"

_cmd_parla = _cmd_speak


def _cmd_info(raw_args_str: str = "", config=None, config_manager=None, **kwargs) -> str:
    """Show the capability card for a named Hecos module/package."""
    plugin_id = raw_args_str.strip().lower()
    if not plugin_id:
        return (
            "**Usage:** `/info <module_id>`\n"
            "**Example:** `/info webcam`\n\n"
            "Shows the capability profile of an installed Hecos module."
        )

    try:
        from hecos.core.system.capability_inspector import build_card
        cfg = config or (config_manager.config if config_manager else {})
        introspect = (
            cfg.get("hpm", {}).get("auto_introspect", False)
            if isinstance(cfg, dict) else False
        )
        card = build_card(plugin_id, introspect=introspect)
        if card is None:
            return (
                f"❌ Module **{plugin_id}** not found or not installed.\n"
                f"Use `/modules` to list all installed modules."
            )
        return "```\n" + card.format_card() + "\n```"
    except Exception as e:
        _log.error(f"[/info] Error building card for '{plugin_id}': {e}")
        return f"❌ Error retrieving info for **{plugin_id}**: {e}"


def _cmd_nightmode(raw_args_str: str = "", **kwargs) -> str:
    """Temporarily toggle or inspect Proactive Companion Night Mode (Quiet Hours)."""
    parts = [p for p in str(raw_args_str or "").strip().split() if p]
    if parts and parts[0].lower() in ("mode", "notte"):
        parts = parts[1:]
    action = "status"
    duration_minutes = None
    if parts:
        first = parts[0].lower()
        if first.isdigit():
            action = "off"
            duration_minutes = int(first)
        else:
            action = first
            if len(parts) > 1 and parts[1].isdigit():
                duration_minutes = int(parts[1])
    try:
        from hecos.core.proactive.engine import apply_night_mode_action
        return apply_night_mode_action(action, duration_minutes=duration_minutes)
    except Exception as e:
        _log.error(f"[/nightmode] Error: {e}")
        return f"❌ Error managing Night Mode: {e}"


# ── Command Descriptors ───────────────────────────────────────────────────────

CORE_COMMANDS: List[Dict[str, Any]] = [
    {
        "id": "help",
        "aliases": ["/help", "/?", "/comandi"],
        "description": "Mostra tutti i comandi slash disponibili",
        "usage": "/help",
        "example": "/help",
        "icon": "📋",
        "category": "CORE",
        "requires_auth": "any",
        "requires_args": False,
        "save_to_memory": False,
        "_handler": _cmd_help,
    },
    {
        "id": "zz_author",
        "aliases": ["/copyright", "/author", "/credits"],
        "description": "Mostra le informazioni sull'autore e licenza di Hecos",
        "usage": "/copyright",
        "example": "/copyright",
        "icon": "🔏",
        "category": "CORE",
        "requires_auth": "any",
        "requires_args": False,
        "save_to_memory": False,
        "_handler": _cmd_author,
    },
    {
        "id": "status",
        "aliases": ["/status", "/info"],
        "description": "Mostra lo stato del sistema (modello, plugin, RAM)",
        "usage": "/status",
        "example": "/status",
        "icon": "🖥️",
        "category": "CORE",
        "requires_auth": "any",
        "requires_args": False,
        "save_to_memory": False,
        "_handler": _cmd_status,
    },
    {
        "id": "clear",
        "aliases": ["/clear", "/pulisci", "/reset"],
        "description": "Cancella la cronologia della conversazione corrente",
        "usage": "/clear",
        "example": "/clear",
        "icon": "🗑️",
        "category": "CORE",
        "requires_auth": "any",
        "requires_args": False,
        "save_to_memory": False,
        "_handler": _cmd_clear,
    },
    {
        "id": "config_get",
        "aliases": ["/config get"],
        "description": "Legge un valore di configurazione (dot-notation)",
        "usage": "/config get <chiave>",
        "example": "/config get ai.model",
        "icon": "🔍",
        "category": "CORE",
        "requires_auth": "admin",
        "requires_args": True,
        "_handler": _cmd_config_get,
    },
    {
        "id": "config_set",
        "aliases": ["/config set"],
        "description": "Imposta un valore di configurazione (solo RAM)",
        "usage": "/config set <chiave> <valore>",
        "example": "/config set ai.model gemini/gemini-2.0-flash",
        "icon": "⚙️",
        "category": "CORE",
        "requires_auth": "admin",
        "requires_args": True,
        "_handler": _cmd_config_set,
    },
    {
        "id": "reload",
        "aliases": ["/reload", "/reload_commands"],
        "description": "Ricarica il registro dei comandi slash",
        "usage": "/reload",
        "example": "/reload",
        "icon": "🔄",
        "category": "CORE",
        "requires_auth": "admin",
        "requires_args": False,
        "save_to_memory": False,
        "_handler": _cmd_reload_commands,
    },
    {
        "id": "info",
        "aliases": ["/info", "/module info", "/pkg info"],
        "description": "Shows the capability card for a Hecos module or package",
        "usage": "/info <module_id>",
        "example": "/info webcam",
        "icon": "🧩",
        "category": "CORE",
        "requires_auth": "any",
        "requires_args": True,
        "save_to_memory": False,
        "_handler": _cmd_info,
    },
    {
        "id": "diagnostics",
        "aliases": ["/diagnostics", "/diag", "/diagnosi"],
        "description": "Runs full system diagnostics (CPU, RAM, plugins, backend)",
        "usage": "/diagnostics",
        "example": "/diagnostics",
        "icon": "🔍",
        "category": "CORE",
        "requires_auth": "admin",
        "requires_args": False,
        "save_to_memory": False,
        "_handler": _cmd_diagnostics,
    },
    {
        "id": "speak",
        "aliases": ["/speak", "/tts", "/say", "/parla", "/voce"],
        "description": "Direct TTS speech synthesis bypassing the LLM",
        "usage": "/speak <text to pronounce>",
        "example": "/speak Hello Tony, I am Urania!",
        "icon": "🗣️",
        "category": "AUDIO",
        "requires_auth": "any",
        "requires_args": True,
        "save_to_memory": True,
        "_handler": _cmd_speak,
    },
    {
        "id": "nightmode",
        "aliases": ["/nightmode", "/night mode", "/night_mode", "/night", "/notte"],
        "description": "Temporarily disable, enable, reset, or inspect Night Mode (Quiet Hours) without changing saved config",
        "usage": "/nightmode [off|on|reset|status] [minutes]",
        "example": "/nightmode off",
        "icon": "🌙",
        "category": "CORE",
        "requires_auth": "any",
        "requires_args": False,
        "save_to_memory": False,
        "_handler": _cmd_nightmode,
    },
]

# Complete set of built-in system commands registered in CommandRegistry
SYSTEM_COMMANDS: List[Dict[str, Any]] = [
    *CORE_COMMANDS,
    *DOC_COMMANDS,
    *PERSONA_COMMANDS,
    *PAYLOAD_COMMANDS,
    *PLAN_COMMANDS,
]

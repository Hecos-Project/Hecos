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

_HELP_EMOJI_TO_FA = {
    "⚡": ("fas fa-terminal", "#00f3ff"),
    "🔌": ("fas fa-plug", "#94a3b8"),
    "🌐": ("fas fa-globe", "#38bdf8"),
    "📹": ("fas fa-video", "#f472b6"),
    "📋": ("fas fa-file-lines", "#cbd5e1"),
    "📊": ("fas fa-chart-column", "#34d399"),
    "🗑️": ("fas fa-trash", "#f87171"),
    "🗑": ("fas fa-trash", "#f87171"),
    "🔍": ("fas fa-magnifying-glass", "#38bdf8"),
    "🔎": ("fas fa-magnifying-glass", "#38bdf8"),
    "🔄": ("fas fa-rotate", "#60a5fa"),
    "📦": ("fas fa-box-open", "#fbbf24"),
    "⚙️": ("fas fa-gear", "#94a3b8"),
    "⚙": ("fas fa-gear", "#94a3b8"),
    "🔊": ("fas fa-volume-up", "#34d399"),
    "📄": ("fas fa-file-alt", "#cbd5e1"),
    "📁": ("fas fa-folder", "#fbbf24"),
    "🎭": ("fas fa-masks-theater", "#c084fc"),
    "🔧": ("fas fa-wrench", "#94a3b8"),
    "🧠": ("fas fa-brain", "#a78bfa"),
    "🧹": ("fas fa-broom", "#fb923c"),
    "🖱️": ("fas fa-computer-mouse", "#38bdf8"),
    "🖱": ("fas fa-computer-mouse", "#38bdf8"),
    "⌨️": ("fas fa-keyboard", "#94a3b8"),
    "⌨": ("fas fa-keyboard", "#94a3b8"),
    "📸": ("fas fa-camera", "#f472b6"),
    "📷": ("fas fa-camera", "#f472b6"),
    "➕": ("fas fa-plus", "#34d399"),
    "🧅": ("fas fa-shield-halved", "#a78bfa"),
    "🎬": ("fas fa-clapperboard", "#f472b6"),
    "📡": ("fas fa-satellite-dish", "#38bdf8"),
    "📅": ("fas fa-calendar", "#fbbf24"),
    "⏹️": ("fas fa-stop", "#f87171"),
    "⏹": ("fas fa-stop", "#f87171"),
    "🔏": ("fas fa-lock", "#fbbf24"),
    "🖥️": ("fas fa-desktop", "#38bdf8"),
    "🖥": ("fas fa-desktop", "#38bdf8"),
    "🧩": ("fas fa-puzzle-piece", "#a78bfa"),
    "🗣️": ("fas fa-comment-dots", "#34d399"),
    "🗣": ("fas fa-comment-dots", "#34d399"),
    "🔇": ("fas fa-volume-xmark", "#f87171"),
    "🌙": ("fas fa-moon", "#818cf8"),
    "💾": ("fas fa-floppy-disk", "#60a5fa"),
    "✏️": ("fas fa-pen", "#fbbf24"),
    "✏": ("fas fa-pen", "#fbbf24"),
    "🎚️": ("fas fa-sliders", "#94a3b8"),
    "🎛️": ("fas fa-sliders", "#94a3b8"),
    "💻": ("fas fa-laptop-code", "#38bdf8"),
    "⬅️": ("fas fa-arrow-left", "#94a3b8"),
    "↕️": ("fas fa-arrows-up-down", "#94a3b8"),
    "❌": ("fas fa-xmark", "#f87171"),
    "🧭": ("fas fa-compass", "#38bdf8"),
    "🖼️": ("fas fa-image", "#f472b6"),
    "🖼": ("fas fa-image", "#f472b6"),
    "🕵️": ("fas fa-user-secret", "#a78bfa"),
    "🛰️": ("fas fa-satellite", "#38bdf8"),
    "📺": ("fas fa-tv", "#60a5fa"),
    "📻": ("fas fa-radio", "#fb923c"),
    "🪟": ("fas fa-window-maximize", "#60a5fa"),
    "📖": ("fas fa-book-open", "#60a5fa"),
    "🎧": ("fas fa-headphones", "#34d399"),
    "📑": ("fas fa-layer-group", "#a78bfa"),
    "📝": ("fas fa-note-sticky", "#fbbf24"),
    "✅": ("fas fa-circle-check", "#34d399"),
    "💥": ("fas fa-burst", "#fb923c"),
    "🛡️": ("fas fa-shield-halved", "#34d399"),
    "🛡": ("fas fa-shield-halved", "#34d399"),
    "🚀": ("fas fa-rocket", "#fb923c"),
    "🖧": ("fas fa-network-wired", "#38bdf8"),
    "⏱️": ("fas fa-clock", "#fbbf24"),
    "⏱": ("fas fa-clock", "#fbbf24"),
    "🤖": ("fas fa-robot", "#a78bfa"),
    "💡": ("fas fa-lightbulb", "#fbbf24"),
    "🔗": ("fas fa-link", "#38bdf8"),
    "🔒": ("fas fa-lock", "#fbbf24"),
    "🔓": ("fas fa-lock-open", "#34d399"),
    "💬": ("fas fa-comments", "#38bdf8"),
    "✉️": ("fas fa-envelope", "#a78bfa"),
    "✉": ("fas fa-envelope", "#a78bfa"),
    "📧": ("fas fa-envelope", "#a78bfa"),
    "📞": ("fas fa-phone", "#34d399"),
    "❓": ("fas fa-circle-question", "#94a3b8"),
    "ℹ️": ("fas fa-circle-info", "#38bdf8"),
    "ℹ": ("fas fa-circle-info", "#38bdf8"),
    "⚠️": ("fas fa-triangle-exclamation", "#fbbf24"),
    "⚠": ("fas fa-triangle-exclamation", "#fbbf24"),
    "🏠": ("fas fa-house", "#60a5fa"),
    "⭐": ("fas fa-star", "#fbbf24"),
    "🎯": ("fas fa-bullseye", "#f87171"),
    "🔬": ("fas fa-microscope", "#a78bfa"),
    "🧰": ("fas fa-toolbox", "#fb923c"),
}

_HELP_FA_COLORS = {
    "fa-terminal": "#00f3ff",
    "fa-plug": "#94a3b8",
    "fa-globe": "#38bdf8",
    "fa-network-wired": "#38bdf8",
    "fa-satellite-dish": "#38bdf8",
    "fa-satellite": "#38bdf8",
    "fa-compass": "#38bdf8",
    "fa-magnifying-glass": "#38bdf8",
    "fa-video": "#f472b6",
    "fa-camera": "#f472b6",
    "fa-image": "#f472b6",
    "fa-clapperboard": "#f472b6",
    "fa-magic": "#c084fc",
    "fa-masks-theater": "#c084fc",
    "fa-brain": "#a78bfa",
    "fa-robot": "#a78bfa",
    "fa-puzzle-piece": "#a78bfa",
    "fa-envelope": "#a78bfa",
    "fa-calendar": "#fbbf24",
    "fa-calendar-alt": "#fbbf24",
    "fa-clock": "#fbbf24",
    "fa-clock-rotate-left": "#fbbf24",
    "fa-box-open": "#fbbf24",
    "fa-folder": "#fbbf24",
    "fa-tag": "#fbbf24",
    "fa-note-sticky": "#fbbf24",
    "fa-lock": "#fbbf24",
    "fa-volume-up": "#34d399",
    "fa-headphones": "#34d399",
    "fa-shield-halved": "#34d399",
    "fa-shield": "#34d399",
    "fa-circle-check": "#34d399",
    "fa-chart-column": "#34d399",
    "fa-phone": "#34d399",
    "fa-trash": "#f87171",
    "fa-stop": "#f87171",
    "fa-xmark": "#f87171",
    "fa-ban": "#f87171",
    "fa-volume-xmark": "#f87171",
    "fa-gauge-high": "#fb923c",
    "fa-rocket": "#fb923c",
    "fa-broom": "#fb923c",
    "fa-book-reader": "#60a5fa",
    "fa-book-open": "#60a5fa",
    "fa-rotate": "#60a5fa",
    "fa-floppy-disk": "#60a5fa",
    "fa-window-maximize": "#60a5fa",
}


def _format_help_icon(raw_icon: str, plain: bool = False) -> str:
    """Render a command icon as colored FontAwesome 6 (Web UI) or clean marker (CLI)."""
    import re as _re
    if plain:
        return "•"
    raw = str(raw_icon or "").strip()
    if not raw:
        return '<i class="fas fa-terminal" style="color:#00f3ff;width:16px;text-align:center;" aria-hidden="true"></i>'
    if "ðŸ" in raw:
        return '<i class="fas fa-image" style="color:#f472b6;width:16px;text-align:center;" aria-hidden="true"></i>'
    if raw in _HELP_EMOJI_TO_FA:
        cls, col = _HELP_EMOJI_TO_FA[raw]
        return f'<i class="{cls}" style="color:{col};width:16px;text-align:center;" aria-hidden="true"></i>'
    stripped = raw.replace("\ufe0f", "")
    if stripped in _HELP_EMOJI_TO_FA:
        cls, col = _HELP_EMOJI_TO_FA[stripped]
        return f'<i class="{cls}" style="color:{col};width:16px;text-align:center;" aria-hidden="true"></i>'
    m = _re.search(r"((?:fa[srbl]|fa)\s+)?(fa-[a-z0-9-]+)", raw, _re.I)
    if m:
        style = (m.group(1) or "fas ").strip()
        name = m.group(2).lower()
        if name == "fa-bolt":
            name = "fa-terminal"
        col = _HELP_FA_COLORS.get(name, "#94a3b8")
        return f'<i class="{style} {name}" style="color:{col};width:16px;text-align:center;" aria-hidden="true"></i>'
    return '<i class="fas fa-terminal" style="color:#00f3ff;width:16px;text-align:center;" aria-hidden="true"></i>'


def _cmd_help(raw_args_str="", config=None, config_manager=None, **kwargs) -> str:
    """Return a formatted list of all available commands (with counts and optional filter)."""
    from collections import Counter
    from hecos.core.commands.registry import get_registry

    registry = get_registry(config=config)
    all_cmds = sorted(registry.get_all(), key=lambda c: (c["category"], c["id"]))
    query = str(raw_args_str or "").strip().lower().lstrip("/")
    is_cli = str(kwargs.get("context") or "").lower() in ("cli", "terminal", "console")

    if query:
        cmds = [
            c for c in all_cmds
            if query in " ".join([
                str(c.get("id") or ""),
                str(c.get("category") or ""),
                str(c.get("plugin_tag") or ""),
                str(c.get("description") or ""),
                " ".join(c.get("aliases") or []),
            ]).lower()
        ]
    else:
        cmds = all_cmds

    total_aliases = sum(len(c.get("aliases") or []) for c in cmds)
    cat_counts = Counter(c["category"] for c in cmds)
    plugin_tags = {c["plugin_tag"] for c in cmds if c.get("plugin_tag")}
    title_icon = "" if is_cli else '<i class="fas fa-terminal" style="color:#00f3ff;"></i> '

    if query:
        lines = [
            f"## {title_icon}Hecos Direct Commands — Filter: `{query}`",
            f"**{len(cmds)}** matching (of **{len(all_cmds)}** total) · **{total_aliases}** aliases · **{len(cat_counts)}** categories",
            "",
        ]
    else:
        lines = [
            f"## {title_icon}Hecos Direct Commands",
            f"**{len(all_cmds)}** commands · **{total_aliases}** aliases · **{len(cat_counts)}** categories · **{len(plugin_tags)}** modules",
            "",
        ]

    if not cmds:
        lines.append(f"No direct commands match `{query}`.")
        return "\n".join(lines)

    current_cat = None
    for cmd in cmds:
        cat = cmd["category"]
        if cat != current_cat:
            current_cat = cat
            lines.append(f"\n### {cat} ({cat_counts[cat]})")
        icon = _format_help_icon(cmd.get("icon", ""), plain=is_cli)
        alias = cmd["aliases"][0]
        desc = cmd["description"]
        lines.append(f"- {icon} `{alias}` — {desc}")

    lines.append("\n---")
    lines.append("*Type `/` in chat or press `Ctrl+Space` for the Command Palette (search, autocomplete, recents). Filter with `/help <category|keyword>`.*")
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
    """Return a localized system status summary (EN / IT / ES via i18n, English default)."""
    from hecos.core.i18n.translator import t as _t

    cfg = config or (config_manager.config if config_manager else {})
    lines = [_t("cmd_status_title", default="## 🖥️ Hecos System Status") + "\n"]

    # Model info
    try:
        model = cfg.get("ai", {}).get("model", "Unknown")
        provider = cfg.get("ai", {}).get("provider", "Unknown")
        lines.append(_t("cmd_status_model", model=model, provider=provider, default=f"**Model:** `{model}` via `{provider}`"))
    except Exception:
        lines.append(_t("cmd_status_model_na", default="**Model:** N/A"))

    # Plugin count
    try:
        from hecos.core.system.module_state import _loaded_plugins, _lazy_plugins_paths
        eager = len(_loaded_plugins)
        lazy = len(_lazy_plugins_paths)
        total = eager + lazy
        lines.append(_t("cmd_status_plugins", total=total, eager=eager, lazy=lazy, default=f"**Active plugins:** {total} ({eager} eager + {lazy} lazy)"))
    except Exception:
        lines.append(_t("cmd_status_plugins_na", default="**Plugins:** N/A"))

    # Command count
    try:
        from hecos.core.commands.registry import get_registry
        n = len(get_registry(config=cfg).get_all())
        lines.append(_t("cmd_status_commands", count=n, default=f"**Slash commands:** {n}"))
    except Exception:
        pass

    # Memory
    try:
        import psutil
        mem = psutil.virtual_memory()
        pct = f"{mem.percent:.1f}"
        avail = mem.available // 1024 // 1024
        lines.append(_t("cmd_status_ram", percent=pct, avail_mb=avail, default=f"**RAM:** {pct}% used ({avail} MB free)"))
    except Exception:
        pass

    # Version
    try:
        from hecos.core.system.version import VERSION
        lines.append(_t("cmd_status_version", version=VERSION, default=f"**Hecos version:** `{VERSION}`"))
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


def _apply_voice_status_action(action: str, config_manager=None) -> str:
    """Toggle/set global Hecos voice output (`voice_status`, mirrors F6) and sync runtime + UI."""
    act = str(action or "status").strip().lower()
    from hecos.core.audio.device_manager import get_audio_config, _save_audio_config

    acfg = dict(get_audio_config() or {})
    cur = bool(acfg.get("voice_status", True))
    if act in ("status", ""):
        return f"🔊 **Voice Output (F6):** `{'ON' if cur else 'OFF'}` *(use `/voice on`, `/voice off`, `/mute`, or `/unmute`)*"

    if act in ("on", "enable", "unmute", "true", "1"):
        new_val = True
    elif act in ("off", "disable", "mute", "false", "0"):
        new_val = False
    elif act in ("toggle", "switch"):
        new_val = not cur
    else:
        return "**Usage:** `/voice [on|off|toggle|status]` (aliases: `/mute`, `/unmute`)"

    acfg["voice_status"] = new_val
    _save_audio_config(acfg)

    try:
        from hecos.modules.web_ui.server import get_state_manager
        sm = get_state_manager()
        if sm is not None:
            sm.voice_status = new_val
            sm.add_event("stt_notice", {
                "message": f"🔊 Voice Output (F6): {'ON' if new_val else 'OFF'}",
                "offline": False,
            })
    except Exception:
        pass

    if not new_val:
        try:
            from hecos.core.audio.tts_manager import TTSManager
            TTSManager.stop()
        except Exception:
            pass
        try:
            from hecos.core.proactive.voice_dispatcher import ProactiveVoiceDispatcher
            ProactiveVoiceDispatcher.stop_active_playback()
        except Exception:
            pass

    if config_manager is not None:
        try:
            from hecos.core.processing import processore
            processore.configure(config_manager.config)
        except Exception:
            pass

    return f"🔊 **Voice Output (F6):** `{'ON' if new_val else 'OFF'}`"


def _cmd_voice(raw_args_str: str = "", config_manager=None, **kwargs) -> str:
    """Control or inspect global Hecos Voice Output (F6)."""
    return _apply_voice_status_action(raw_args_str or "status", config_manager=config_manager)


def _cmd_mute(raw_args_str: str = "", config_manager=None, **kwargs) -> str:
    """Immediately mute global Hecos Voice Output (F6)."""
    return _apply_voice_status_action("off", config_manager=config_manager)


def _cmd_unmute(raw_args_str: str = "", config_manager=None, **kwargs) -> str:
    """Immediately unmute/enable global Hecos Voice Output (F6)."""
    return _apply_voice_status_action("on", config_manager=config_manager)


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
        "description": "Show all available slash commands",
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
        "description": "Show Hecos author and license information",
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
        "description": "Show system status (model, plugins, RAM)",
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
        "description": "Clear the current conversation history",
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
        "description": "Read a configuration value (dot-notation)",
        "usage": "/config get <key>",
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
        "description": "Set a configuration value (RAM only)",
        "usage": "/config set <key> <value>",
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
        "description": "Reload the slash command registry",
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
        "id": "voice",
        "aliases": ["/voice", "/audio"],
        "description": "Enable, disable, toggle, or inspect global Voice Output (F6)",
        "usage": "/voice [on|off|toggle|status]",
        "example": "/voice on",
        "icon": "🔊",
        "category": "AUDIO",
        "requires_auth": "any",
        "requires_args": False,
        "save_to_memory": False,
        "_handler": _cmd_voice,
    },
    {
        "id": "mute",
        "aliases": ["/mute", "/silenzio"],
        "description": "Mute global Voice Output (F6) immediately",
        "usage": "/mute",
        "example": "/mute",
        "icon": "🔇",
        "category": "AUDIO",
        "requires_auth": "any",
        "requires_args": False,
        "save_to_memory": False,
        "_handler": _cmd_mute,
    },
    {
        "id": "unmute",
        "aliases": ["/unmute", "/smuta"],
        "description": "Enable/unmute global Voice Output (F6) immediately",
        "usage": "/unmute",
        "example": "/unmute",
        "icon": "🔊",
        "category": "AUDIO",
        "requires_auth": "any",
        "requires_args": False,
        "save_to_memory": False,
        "_handler": _cmd_unmute,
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

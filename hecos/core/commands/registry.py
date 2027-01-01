"""
HDCS — Command Registry
Singleton that collects and exposes all available slash commands from:
  1. Builtins (system_commands, flow_commands)
  2. Plugin auto-discovery (slash_commands attribute on tools class)
"""

import logging
from typing import Optional

_log = logging.getLogger("HecosCommandRegistry")

# ── Command descriptor schema ─────────────────────────────────────────────────
# Each entry in the registry is a dict with these keys:
#
#   id          : str    — unique identifier (no leading slash), e.g. "img"
#   aliases     : list   — all slash forms, e.g. ["/img", "/image", "/foto"]
#   description : str    — short one-line description
#   usage       : str    — syntax hint, e.g. "/img <descrizione>"
#   example     : str    — concrete example
#   icon        : str    — emoji icon
#   category    : str    — "CORE" | "PLUGINS" | "FLOWS"
#   plugin_tag  : str|None — e.g. "IMAGE_GEN" (None for builtins)
#   method      : str|None — method name on the tools object
#   args_schema : dict   — {param: "str"|"str?"|"int"|"int?"}
#   requires_auth: str   — "admin" | "user" | "any"  (default "any")
#   requires_args: bool  — if True, palette shows arg input field


def get_hdcs_config(config=None) -> dict:
    """Normalize HDCS settings from Hecos config dict."""
    raw = (config.get("hdcs") if isinstance(config, dict) else None) or {}
    if not isinstance(raw, dict):
        raw = {}
    disabled_raw = raw.get("disabled_commands") or []
    disabled = sorted({str(x).strip() for x in disabled_raw if str(x).strip()})
    aliases_raw = raw.get("custom_aliases") or {}
    custom_aliases: dict[str, str] = {}
    if isinstance(aliases_raw, dict):
        for k, v in aliases_raw.items():
            alias_key = str(k or "").strip().lower()
            target_val = str(v or "").strip()
            if not alias_key or not target_val:
                continue
            if not alias_key.startswith("/"):
                alias_key = "/" + alias_key
            custom_aliases[alias_key] = target_val
    return {
        "save_to_memory": bool(raw.get("save_to_memory", True)),
        "disabled_commands": disabled,
        "custom_aliases": custom_aliases,
    }


class CommandRegistry:
    """Singleton registry for all HDCS slash commands."""

    def __init__(self):
        self._commands: dict[str, dict] = {}   # keyed by command id
        self._alias_map: dict[str, str] = {}   # alias → command id
        self._disabled_commands: set[str] = set()
        self._custom_aliases_by_cmd: dict[str, list[str]] = {}
        self._custom_alias_map: dict[str, str] = {}  # normalized alias -> command id
        self._loaded = False

    # ── Load ─────────────────────────────────────────────────────────────────

    def load(self, config=None):
        """
        Populate the registry. Safe to call multiple times — clears and reloads.
        Loads builtins first, then plugin-discovered commands, then applies
        user HDCS settings (disabled commands and custom aliases).
        """
        self._commands.clear()
        self._alias_map.clear()
        self._disabled_commands.clear()
        self._custom_aliases_by_cmd.clear()
        self._custom_alias_map.clear()

        # 1. Builtins
        try:
            from .builtins.system_commands import SYSTEM_COMMANDS
            for cmd in SYSTEM_COMMANDS:
                self._register(cmd)
        except Exception as e:
            _log.error(f"[HDCS Registry] Error loading system builtins: {e}")

        try:
            from .builtins.hpm_commands import HPM_COMMANDS
            for cmd in HPM_COMMANDS:
                self._register(cmd)
        except Exception as e:
            _log.error(f"[HDCS Registry] Error loading HPM commands: {e}")

        try:
            from .builtins.companion_commands import COMPANION_COMMANDS
            for cmd in COMPANION_COMMANDS:
                self._register(cmd)
        except Exception as e:
            _log.error(f"[HDCS Registry] Error loading Companion commands: {e}")

        try:
            from .builtins.session_commands import SESSION_COMMANDS
            for cmd in SESSION_COMMANDS:
                self._register(cmd)
        except Exception as e:
            _log.error(f"[HDCS Registry] Error loading Session commands: {e}")

        # 2. Plugin auto-discovery
        try:
            from .discovery import discover_plugin_commands
            plugin_cmds = discover_plugin_commands(config=config)
            for cmd in plugin_cmds:
                self._register(cmd)
        except Exception as e:
            _log.error(f"[HDCS Registry] Plugin discovery error: {e}")

        # 3. Apply user HDCS configuration (disabled commands & custom aliases)
        self.apply_hdcs_config(config)

        self._loaded = True
        _log.info(
            f"[HDCS Registry] Loaded {len(self._commands)} commands, "
            f"{len(self._alias_map)} aliases "
            f"({len(self._disabled_commands)} disabled, {len(self._custom_alias_map)} custom aliases)."
        )

    def apply_hdcs_config(self, config=None):
        """Apply disabled_commands and custom_aliases without re-running plugin discovery."""
        # Remove previous custom aliases from alias map cleanly
        for norm_alias in list(self._custom_alias_map.keys()):
            if norm_alias.startswith("/"):
                self._alias_map.pop(norm_alias, None)
            else:
                self._alias_map.pop(norm_alias, None)
        self._custom_alias_map.clear()
        self._custom_aliases_by_cmd.clear()

        hdcs_cfg = get_hdcs_config(config)
        self._disabled_commands = {cid for cid in hdcs_cfg["disabled_commands"] if cid in self._commands}

        # Re-register built-in aliases first so removing a custom alias never leaves holes
        for cmd_id, cmd in self._commands.items():
            for alias in cmd.get("aliases", []):
                normalized = alias.lower().lstrip("/")
                self._alias_map[normalized] = cmd_id
                self._alias_map[alias.lower()] = cmd_id

        for alias_slash, target in hdcs_cfg["custom_aliases"].items():
            t_norm = target.lower().lstrip("/")
            target_id = (
                target if target in self._commands
                else self._alias_map.get(t_norm) or self._alias_map.get(target.lower())
            )
            if not target_id or target_id not in self._commands:
                continue
            a_norm = alias_slash.lower().lstrip("/")
            self._alias_map[a_norm] = target_id
            self._alias_map[alias_slash.lower()] = target_id
            self._custom_alias_map[a_norm] = target_id
            self._custom_alias_map[alias_slash.lower()] = target_id
            self._custom_aliases_by_cmd.setdefault(target_id, []).append(alias_slash)

    def _register(self, cmd: dict):
        """Register a single command descriptor. Silently skips duplicates."""
        cmd_id = cmd.get("id", "").strip()
        if not cmd_id:
            _log.warning(f"[HDCS Registry] Skipping command with no id: {cmd}")
            return

        # Set defaults
        cmd.setdefault("aliases", [f"/{cmd_id}"])
        cmd.setdefault("description", "")
        cmd.setdefault("usage", f"/{cmd_id}")
        cmd.setdefault("example", "")
        cmd.setdefault("icon", "fas fa-terminal")
        cmd.setdefault("category", "CORE")
        cmd.setdefault("plugin_tag", None)
        cmd.setdefault("method", None)
        cmd.setdefault("args_schema", {})
        cmd.setdefault("requires_auth", "any")   # "any" | "user" | "admin"
        cmd.setdefault("requires_args", False)
        cmd.setdefault("output_target", "chat")  # "chat" | "contextual"

        if cmd_id in self._commands:
            _log.debug(f"[HDCS Registry] Overwriting command id '{cmd_id}'")

        self._commands[cmd_id] = cmd
        for alias in cmd["aliases"]:
            normalized = alias.lower().lstrip("/")
            self._alias_map[normalized] = cmd_id
            # Also map without leading slash just in case
            self._alias_map[alias.lower()] = cmd_id

    # ── Lookup ────────────────────────────────────────────────────────────────

    def _translate_cmd(self, cmd: dict) -> dict:
        """Returns a copy of the command with a translated description and HDCS runtime metadata."""
        from hecos.core.i18n.translator import t
        cmd_copy = cmd.copy()
        # Translate description
        desc_key = f"cmd_desc_{cmd['id'].replace('.', '_')}"
        translated = t(desc_key)
        if translated != desc_key:
            cmd_copy["description"] = translated
        # Translate category if needed
        cat_key = f"cmd_cat_{cmd['category'].lower()}"
        translated_cat = t(cat_key)
        if translated_cat != cat_key:
            cmd_copy["category_translated"] = translated_cat
        else:
            cmd_copy["category_translated"] = cmd["category"]
        cmd_id = cmd.get("id", "")
        cmd_copy["disabled"] = cmd_id in self._disabled_commands
        extra_aliases = self._custom_aliases_by_cmd.get(cmd_id, [])
        cmd_copy["custom_aliases"] = list(extra_aliases)
        if extra_aliases:
            merged = list(cmd.get("aliases", []))
            for ea in extra_aliases:
                if ea not in merged:
                    merged.append(ea)
            cmd_copy["aliases"] = merged
        return cmd_copy

    def resolve(self, raw_input: str) -> Optional[dict]:
        """
        Given a raw string starting with '/' (e.g. "/img foto di un gatto"),
        return the matching command descriptor or None.
        """
        if not raw_input.startswith("/"):
            return None
        parts = raw_input.strip().split(None, 1)
        slash_cmd = parts[0].lower()                 # e.g. "/img"
        normalized = slash_cmd.lstrip("/")           # e.g. "img"

        cmd_id = self._alias_map.get(normalized) or self._alias_map.get(slash_cmd)
        if cmd_id:
            cmd = self._commands.get(cmd_id)
            return self._translate_cmd(cmd) if cmd else None
        return None

    def get_all(self, include_disabled: bool = False) -> list[dict]:
        """Return registered command descriptors as a list (active only by default)."""
        out = []
        for cid, c in self._commands.items():
            if not include_disabled and cid in self._disabled_commands:
                continue
            out.append(self._translate_cmd(c))
        return out

    def get_by_category(self, category: str, include_disabled: bool = False) -> list[dict]:
        return [
            self._translate_cmd(c)
            for cid, c in self._commands.items()
            if c["category"] == category and (include_disabled or cid not in self._disabled_commands)
        ]

    def search(self, query: str, include_disabled: bool = False) -> list[dict]:
        """Full-text search across id, aliases, description, and plugin tag."""
        q = query.lower().lstrip("/")
        results = []
        for cid, cmd in self._commands.items():
            if not include_disabled and cid in self._disabled_commands:
                continue
            translated_cmd = self._translate_cmd(cmd)
            haystack = (
                translated_cmd["id"] + " " +
                " ".join(translated_cmd["aliases"]) + " " +
                translated_cmd["description"] + " " +
                translated_cmd.get("example", "") + " " +
                (translated_cmd.get("plugin_tag") or "")
            ).lower()
            if q in haystack:
                results.append(translated_cmd)
        return results

    def stats(self) -> dict:
        """Summary counts for the HDCS Control Panel."""
        categories: dict[str, int] = {}
        for c in self._commands.values():
            cat = c.get("category") or "CORE"
            categories[cat] = categories.get(cat, 0) + 1
        total = len(self._commands)
        disabled = len(self._disabled_commands)
        return {
            "total": total,
            "enabled": max(0, total - disabled),
            "disabled": disabled,
            "aliases": len({k.lstrip("/") for k in self._alias_map}),
            "custom_aliases": len({k.lstrip("/") for k in self._custom_alias_map}),
            "categories": categories,
        }

    def is_loaded(self) -> bool:
        return self._loaded


# ── Module-level singleton ────────────────────────────────────────────────────
_registry_instance: Optional[CommandRegistry] = None


def get_registry(config=None, reload: bool = False) -> CommandRegistry:
    """
    Return the global CommandRegistry singleton.
    Lazily initializes on first call.
    Pass reload=True to force a fresh scan (e.g. after new plugins are loaded).
    """
    global _registry_instance
    if _registry_instance is None:
        _registry_instance = CommandRegistry()
    if not _registry_instance.is_loaded() or reload:
        _registry_instance.load(config=config)
    return _registry_instance

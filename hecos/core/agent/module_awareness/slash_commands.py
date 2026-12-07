"""
hecos/core/agent/module_awareness/slash_commands.py
Direct Slash Command (`/store`, `/find_pkg`, `/pkg_info`, `/pkg_install`, `/store_sync`)
definitions and natural argument parsers mirroring 1:1 all `AWARENESS__*` tools.

Works identically whether:
  1. Typed directly by the user in Chat / Command Palette (`page_context == 'chat'`), or
  2. Emitted on its own line by small local LLMs (`page_context == 'agent_internal'`),
     just like `/img <prompt>` and `/search <query>`.
"""

from __future__ import annotations

import re
import shlex
from typing import Any, Dict, List, Tuple

_STATUS_ALIASES: Dict[str, str] = {
    "all": "all",
    "tutti": "all",
    "todo": "all",
    "todos": "all",
    "available": "available",
    "uninstalled": "available",
    "not_installed": "available",
    "non_installati": "available",
    "disponibili": "available",
    "disponibles": "available",
    "store": "available",
    "installed": "installed",
    "installati": "installed",
    "instalados": "installed",
    "active": "active",
    "attivi": "active",
    "activos": "active",
    "disabled": "disabled",
    "disattivati": "disabled",
    "disabilitati": "disabled",
    "desactivados": "disabled",
    "updates": "updates",
    "update": "updates",
    "aggiornamenti": "updates",
    "actualizaciones": "updates",
}

_KNOWN_PACKAGE_TYPES = frozenset({
    "plugin",
    "core_module",
    "app",
    "system_app",
    "widget",
    "persona",
    "playbook",
    "library",
    "theme",
})

_ACTION_ALIASES: Dict[str, str] = {
    "auto": "auto",
    "install": "install",
    "installa": "install",
    "instalar": "install",
    "enable": "enable",
    "attiva": "enable",
    "abilita": "enable",
    "activar": "enable",
    "update": "update",
    "aggiorna": "update",
    "actualizar": "update",
}

_CONFIRM_TOKENS = frozenset({
    "confirm",
    "confirmed",
    "--yes",
    "-y",
    "yes",
    "conferma",
})

AWARENESS_SLASH_COMMANDS: List[Dict[str, Any]] = [
    {
        "id": "store_list",
        "aliases": ["/store", "/ecosystem", "/pacchetti", "/packages"],
        "description": "List HPM packages across all configured repositories (available, installed, disabled, updates).",
        "usage": "/store [available|installed|disabled|updates|all] [repo]",
        "example": "/store available",
        "icon": "🧭",
        "category": "CORE",
        "plugin_tag": "AWARENESS",
        "method": "slash_list_ecosystem",
        "args_schema": {"raw_args": "str?"},
        "requires_auth": "any",
        "requires_args": False,
        "output_target": "chat",
    },
    {
        "id": "find_pkg",
        "aliases": ["/find_pkg", "/store_search", "/cerca_pacchetto", "/capability"],
        "description": "Search all configured HPM repositories and disabled local packages for a capability or feature.",
        "usage": "/find_pkg <capability or keyword>",
        "example": "/find_pkg email",
        "icon": "🔍",
        "category": "CORE",
        "plugin_tag": "AWARENESS",
        "method": "slash_search_capability",
        "args_schema": {"raw_args": "str?"},
        "requires_auth": "any",
        "requires_args": True,
        "output_target": "chat",
    },
    {
        "id": "pkg_info",
        "aliases": ["/pkg_info", "/store_info", "/info_pacchetto"],
        "description": "Inspect full details, tools, dependencies, and repository of any installed or store package.",
        "usage": "/pkg_info <package_id>",
        "example": "/pkg_info mail",
        "icon": "📦",
        "category": "CORE",
        "plugin_tag": "AWARENESS",
        "method": "slash_inspect_package",
        "args_schema": {"raw_args": "str?"},
        "requires_auth": "any",
        "requires_args": True,
        "output_target": "chat",
    },
    {
        "id": "pkg_install",
        "aliases": ["/pkg_install", "/acquire_pkg", "/installa_pacchetto", "/pkg_enable"],
        "description": "Install a package from configured HPM repositories or enable a disabled package with hot-reload.",
        "usage": "/pkg_install <package_id> [auto|install|enable|update]",
        "example": "/pkg_install mail",
        "icon": "⚡",
        "category": "CORE",
        "plugin_tag": "AWARENESS",
        "method": "slash_acquire_package",
        "args_schema": {"raw_args": "str?"},
        "requires_auth": "admin",
        "requires_args": True,
        "output_target": "chat",
    },
    {
        "id": "store_sync",
        "aliases": ["/store_sync", "/repo_sync", "/aggiorna_store"],
        "description": "Force-refresh package catalogs across all configured HPM repositories.",
        "usage": "/store_sync",
        "example": "/store_sync",
        "icon": "🔄",
        "category": "CORE",
        "plugin_tag": "AWARENESS",
        "method": "slash_refresh_repositories",
        "args_schema": {"raw_args": "str?"},
        "requires_auth": "any",
        "requires_args": False,
        "output_target": "chat",
    },
]


def _safe_split(raw_args: str) -> List[str]:
    text = (raw_args or "").strip()
    if not text:
        return []
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def parse_store_list_args(raw_args: str) -> Tuple[str, str, str]:
    """
    Parse `/store [status] [repo_or_type]` into `(status_filter, repo_filter, type_filter)`.
    Supports natural tokens like `/store available`, `/store disponibili`, `/store available Hecos Official`.
    """
    tokens = _safe_split(raw_args)
    if not tokens:
        return "all", "all", ""

    status_filter = "all"
    repo_filter = "all"
    type_filter = ""

    remaining: List[str] = []
    for tok in tokens:
        clean = tok.strip().lower().lstrip("-")
        if "=" in clean:
            k, v = tok.split("=", 1)
            kl = k.strip().lower().lstrip("-")
            vv = v.strip().strip("\"'")
            if kl in ("status", "status_filter", "stato"):
                status_filter = _STATUS_ALIASES.get(vv.lower(), vv.lower())
                continue
            if kl in ("repo", "repo_filter", "repository"):
                repo_filter = vv or "all"
                continue
            if kl in ("type", "type_filter", "tipo"):
                type_filter = vv.lower()
                continue
        if status_filter == "all" and clean in _STATUS_ALIASES:
            status_filter = _STATUS_ALIASES[clean]
        elif not type_filter and clean in _KNOWN_PACKAGE_TYPES:
            type_filter = clean
        else:
            remaining.append(tok.strip().strip("\"'"))

    if remaining and repo_filter == "all":
        joined_repo = " ".join(remaining).strip()
        if joined_repo:
            repo_filter = joined_repo

    return status_filter, repo_filter, type_filter


def is_called_from_ai_agent() -> bool:
    """Return True when the current slash command was emitted by the LLM inside `execute_slash_command`."""
    try:
        from hecos.core.commands.executor import get_active_command_page_context
        return get_active_command_page_context() == "agent_internal"
    except Exception:
        return False


def parse_acquire_args(raw_args: str) -> Tuple[str, str, str, bool]:
    """
    Parse `/pkg_install <package_id> [action] [repo=...]` into
    `(package_id, action, repo_name, user_confirmed)`.
    - Direct user invocation (`page_context != 'agent_internal'`) -> `user_confirmed = True`.
    - AI-emitted invocation (`page_context == 'agent_internal'`) -> `user_confirmed` is False
      unless `confirm` was passed AND verified against the active user prompt in `hot_installer`.
    """
    tokens = _safe_split(raw_args)
    pkg_id = ""
    action = "auto"
    repo_name = ""
    explicit_confirm = False

    for tok in tokens:
        low = tok.strip().lower()
        if low in _CONFIRM_TOKENS:
            explicit_confirm = True
            continue
        if "=" in low:
            k, v = tok.split("=", 1)
            kl = k.strip().lower().lstrip("-")
            vv = v.strip().strip("\"'")
            if kl in ("package_id", "id", "pkg", "package"):
                pkg_id = vv
                continue
            if kl == "action" and vv.lower() in _ACTION_ALIASES:
                action = _ACTION_ALIASES[vv.lower()]
                continue
            if kl in ("repo", "repo_name", "repository"):
                repo_name = vv
                continue
        if low in _ACTION_ALIASES and pkg_id:
            action = _ACTION_ALIASES[low]
            continue
        if not pkg_id:
            pkg_id = re.sub(r"^[`'\"\[]+|[`'\"\]]+$", "", tok.strip())
        elif not repo_name:
            repo_name = tok.strip().strip("\"'")

    if not is_called_from_ai_agent():
        return pkg_id, action, repo_name, True

    return pkg_id, action, repo_name, explicit_confirm

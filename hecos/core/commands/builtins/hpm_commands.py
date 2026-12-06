"""
hpm_commands.py
─────────────────────────────────────────────────────────────────────────────
HDCS — HPM Direct Commands (Multi-Repository Edition)
Slash commands for the Hecos Package Manager, powered by the unified
multi-repository aggregator & hot-installer in `hecos.core.agent.module_awareness`.

Registered commands:
  /hpm list              List all installed & disabled packages
  /hpm repos             List all configured HPM repositories and sync status
  /hpm info <id>         Show details of an installed or store-available package
  /hpm search <query>    Search across ALL configured repositories
  /hpm install <id>      Download, verify, install & hot-load a package from store
  /hpm enable <id>       Enable a disabled local package and hot-load its tools
  /hpm uninstall <id>    Uninstall an installed package
  /hpm update [id|all]   Check or apply updates across all configured repositories
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import logging
import os

_log = logging.getLogger("HecosHpmCommands")


def _get_registry():
    """Return the canonical HPM PackageRegistry."""
    from hecos.core.agent.module_awareness.repo_aggregator import get_hecos_pkg_dir
    from hecos.core.package_manager.registry import PackageRegistry
    return PackageRegistry(data_dir=os.path.join(get_hecos_pkg_dir(), "data"))


def _fmt_size(n: int) -> str:
    if not n or n <= 0:
        return ""
    if n >= 1048576:
        return f"{n / 1048576:.1f} MB"
    return f"{n / 1024:.1f} KB"


def _cmd_hpm_repos(raw_args_str="", **kwargs) -> str:
    """List all configured HPM repositories and optionally refresh them (`/hpm repos refresh`)."""
    from hecos.core.agent.module_awareness.repo_aggregator import get_ecosystem_snapshot
    force = "refresh" in (raw_args_str or "").lower() or "sync" in (raw_args_str or "").lower()
    snap = get_ecosystem_snapshot(config=kwargs.get("config"), force_refresh=force)
    repos = snap.get("repositories") or []
    counts = snap.get("counts") or {}

    lines = [f"## 📡 Configured HPM Repositories ({len(repos)} total)\n"]
    for r in repos:
        state = "⚠️ Offline Cache" if r.get("offline_cached") else "✅ Online"
        trust = " · Trusted 🛡️" if r.get("trusted") else ""
        err = f" *(Note: {r['error']})*" if r.get("error") else ""
        lines.append(f"- **{r['name']}** — `{r['url']}`\n  {state}{trust} · **{r.get('package_count', 0)}** packages{err}")

    lines.append(
        f"\n**Ecosystem Totals:** {counts.get('installed_active', 0)} active · "
        f"{counts.get('installed_disabled', 0)} disabled · "
        f"{counts.get('available_uninstalled', 0)} available to install · "
        f"{counts.get('updates_available', 0)} updates.\n"
        f"*Tip: Run `/hpm repos refresh` to force a live sync across all repositories.*"
    )
    return "\n".join(lines)


def _cmd_hpm_list(raw_args_str="", **kwargs) -> str:
    """List all installed HPM packages (active & disabled), grouped by type."""
    try:
        from hecos.core.agent.module_awareness.repo_aggregator import get_ecosystem_snapshot
        snap = get_ecosystem_snapshot(config=kwargs.get("config"), allow_network=False)
        pkgs = [p for p in (snap.get("packages") or []) if p.get("installed")]
    except Exception as exc:
        return f"❌ Could not read package registry: {exc}"

    if not pkgs:
        return "📦 No HPM packages installed yet. Try `/hpm search <term>` or `/hpm repos` to browse the store."

    by_type: dict[str, list] = {}
    for p in pkgs:
        t = p.get("type", "plugin")
        by_type.setdefault(t, []).append(p)

    lines = [f"## 📦 Installed HPM Packages ({len(pkgs)} total)\n"]
    type_emoji = {
        "plugin": "🔌", "extension": "🧩", "app": "🖥️", "system_app": "🛠️",
        "widget": "📊", "persona": "🎭", "theme": "🎨", "playbook": "📘",
        "library": "📚", "core_module": "⚙️",
    }
    for ptype, items in sorted(by_type.items()):
        icon = type_emoji.get(ptype, "📦")
        lines.append(f"### {icon} {ptype.replace('_', ' ').title()} ({len(items)})")
        for p in items:
            status = "✅" if p.get("status") == "active" else "⏸️ *(disabled)*"
            upd = f" ⬆️ *v{p.get('store_version')} available*" if p.get("update_available") else ""
            lines.append(f"- {status} **{p['name']}** (`{p['id']}`) `v{p['installed_version']}`{upd} — by {p.get('author', '?')}")
    lines.append("\n*Use `/hpm info <id>`, `/hpm repos`, or `/hpm update all` to check for updates.*")
    return "\n".join(lines)


def _cmd_hpm_info(raw_args_str="", **kwargs) -> str:
    """Show full details of an installed, disabled, or store-available package across all repos."""
    pkg_id = raw_args_str.strip()
    if not pkg_id:
        return "**Usage:** `/hpm info <package_id>` — e.g. `/hpm info sys_net` or `/hpm info weather_pro`"
    from hecos.core.agent.module_awareness.tools import ModuleAwarenessTools
    return ModuleAwarenessTools().inspect_package(pkg_id)


def _cmd_hpm_search(raw_args_str="", **kwargs) -> str:
    """Search across ALL configured HPM repositories and local packages."""
    query = raw_args_str.strip()
    if not query:
        return "**Usage:** `/hpm search <term>` — e.g. `/hpm search network` or `/hpm search voice`"

    from hecos.core.agent.module_awareness.repo_aggregator import get_ecosystem_snapshot
    from hecos.core.agent.module_awareness.capability_matcher import search_ecosystem_packages

    snap = get_ecosystem_snapshot(config=kwargs.get("config"))
    results = search_ecosystem_packages(snap, query=query, include_core_builtins=False, limit=20)
    if not results:
        repos_str = ", ".join(r["name"] for r in (snap.get("repositories") or []))
        return f"🔍 No packages found for **\"{query}\"** across repositories ({repos_str})."

    lines = [f"## 🔍 Multi-Repo Search Results for \"{query}\" ({len(results)} found)\n"]
    for p in results:
        st = p.get("status")
        badge = "✅ Installed" if st == "active" else ("⏸️ Disabled" if st == "installed_disabled" else f"📥 Store ({p.get('repo_name')})")
        ver = p.get("store_version") or p.get("installed_version") or "?"
        lines.append(f"- **{p['name']}** (`{p['id']}`) `{p.get('type', '')}` v{ver} [{badge}] — {(p.get('description') or '')[:95]}")
        if not p.get("installed"):
            lines.append(f"  *Install:* `/hpm install {p['id']}`")
        elif st == "installed_disabled":
            lines.append(f"  *Enable:* `/hpm enable {p['id']}`")
    return "\n".join(lines)


def _cmd_hpm_install(raw_args_str="", **kwargs) -> str:
    """Download, verify, install, and hot-load a package from any configured repository."""
    pkg_id = raw_args_str.strip().lower()
    if not pkg_id:
        return "**Usage:** `/hpm install <package_id>` — e.g. `/hpm install weather_pro`"

    from hecos.core.agent.module_awareness.hot_installer import acquire_or_install_package
    res = acquire_or_install_package(
        package_id=pkg_id,
        action="install_or_enable",
        user_confirmed=True,
        runtime_config=kwargs.get("config"),
    )
    return str(res.get("message") or res)


def _cmd_hpm_enable(raw_args_str="", **kwargs) -> str:
    """Enable a disabled installed package and hot-load its tools."""
    pkg_id = raw_args_str.strip().lower()
    if not pkg_id:
        return "**Usage:** `/hpm enable <package_id>`"
    from hecos.core.agent.module_awareness.hot_installer import acquire_or_install_package
    res = acquire_or_install_package(
        package_id=pkg_id,
        action="install_or_enable",
        user_confirmed=True,
        runtime_config=kwargs.get("config"),
    )
    return str(res.get("message") or res)


def _cmd_hpm_uninstall(raw_args_str="", **kwargs) -> str:
    """Uninstall an installed HPM package and refresh capability registry."""
    pkg_id = raw_args_str.strip().lower()
    if not pkg_id:
        return "**Usage:** `/hpm uninstall <package_id>` — e.g. `/hpm uninstall weather_pro`"

    from hecos.core.agent.module_awareness.repo_aggregator import get_hecos_pkg_dir
    from hecos.core.agent.module_awareness.hot_installer import hot_reload_capabilities_and_commands
    hecos_src = get_hecos_pkg_dir()
    try:
        from hecos.core.package_manager.uninstaller import PackageUninstaller
        reg = _get_registry()
        pkg = reg.get(pkg_id)
        if not pkg:
            return f"❌ Package `{pkg_id}` is not installed."
        if pkg.get("removable") is False:
            return f"🔒 `{pkg_id}` is a built-in module and cannot be removed."

        uninstaller = PackageUninstaller(hecos_root=hecos_src, registry=reg)
        result = uninstaller.uninstall(pkg_id)
        if not result.get("ok"):
            return f"❌ Uninstall failed: {result.get('error', 'Unknown error')}"
        hot_reload_capabilities_and_commands()
    except Exception as exc:
        return f"❌ Could not uninstall `{pkg_id}`: {exc}"

    return f"✅ **{pkg_id}** has been uninstalled and unloaded cleanly."


def _cmd_hpm_update(raw_args_str="", **kwargs) -> str:
    """Check for or apply updates across all configured HPM repositories."""
    target = raw_args_str.strip().lower()
    from hecos.core.agent.module_awareness.repo_aggregator import get_ecosystem_snapshot
    from hecos.core.agent.module_awareness.hot_installer import acquire_or_install_package

    snap = get_ecosystem_snapshot(config=kwargs.get("config"), force_refresh=True)
    updates = [p for p in (snap.get("packages") or []) if p.get("update_available")]

    if not target or target in ("check", "list"):
        if not updates:
            return "✅ All installed packages are up to date across all configured repositories!"
        lines = [f"## ⬆️ Updates Available ({len(updates)} package(s))\n"]
        for p in updates:
            lines.append(
                f"- **{p['name']}** (`{p['id']}`): `v{p.get('installed_version')}` → **`v{p.get('store_version')}`** "
                f"*(Repo: {p.get('repo_name')})* — run `/hpm update {p['id']}`"
            )
        lines.append("\n*Run `/hpm update all` to apply all updates automatically.*")
        return "\n".join(lines)

    if target == "all":
        if not updates:
            return "✅ All installed packages are already at the latest version!"
        results_lines = [f"## 🔄 Updating {len(updates)} package(s)...\n"]
        for p in updates:
            r = acquire_or_install_package(
                package_id=p["id"],
                action="update",
                user_confirmed=True,
                runtime_config=kwargs.get("config"),
            )
            icon = "✅" if r.get("ok") else "❌"
            results_lines.append(f"- {icon} **{p['name']}** (`{p['id']}`): {r.get('status')}")
        return "\n".join(results_lines)

    res = acquire_or_install_package(
        package_id=target,
        action="update",
        user_confirmed=True,
        runtime_config=kwargs.get("config"),
    )
    return str(res.get("message") or res)


def _cmd_hpm(raw_args_str="", **kwargs) -> str:
    """Main router for /hpm commands."""
    args = raw_args_str.strip()
    if not args:
        return (
            "**Hecos Package Manager CLI (Multi-Repository)**\n"
            "Available commands:\n"
            "- `/hpm list` — list installed & disabled packages\n"
            "- `/hpm repos [refresh]` — list all configured repositories & sync status\n"
            "- `/hpm search <query>` — search across all configured repositories\n"
            "- `/hpm info <id>` — inspect any installed or store package\n"
            "- `/hpm install <id>` — install & hot-load a package from store\n"
            "- `/hpm enable <id>` — enable a disabled local package\n"
            "- `/hpm uninstall <id>` — remove a package\n"
            "- `/hpm update [check|<id>|all]` — check or apply updates"
        )

    parts = args.split(" ", 1)
    subcmd = parts[0].lower()
    subargs = parts[1] if len(parts) > 1 else ""

    if subcmd in ("list", "ls"):
        return _cmd_hpm_list(subargs, **kwargs)
    if subcmd in ("repos", "repo", "repositories"):
        return _cmd_hpm_repos(subargs, **kwargs)
    if subcmd == "info":
        return _cmd_hpm_info(subargs, **kwargs)
    if subcmd in ("search", "find"):
        return _cmd_hpm_search(subargs, **kwargs)
    if subcmd == "install":
        return _cmd_hpm_install(subargs, **kwargs)
    if subcmd == "enable":
        return _cmd_hpm_enable(subargs, **kwargs)
    if subcmd in ("uninstall", "remove"):
        return _cmd_hpm_uninstall(subargs, **kwargs)
    if subcmd in ("update", "upgrade"):
        return _cmd_hpm_update(subargs, **kwargs)
    return f"❌ Unknown subcommand: `{subcmd}`. Type `/hpm` for help."


HPM_COMMANDS = [
    {
        "id": "hpm",
        "aliases": ["/hpm"],
        "description": "Hecos Package Manager (multi-repo search, install, enable, update, list)",
        "usage": "/hpm <command> [args]",
        "example": "/hpm search network",
        "icon": "📦",
        "category": "HPM",
        "requires_auth": "admin",
        "requires_args": False,
        "save_to_memory": False,
        "_handler": _cmd_hpm,
    }
]

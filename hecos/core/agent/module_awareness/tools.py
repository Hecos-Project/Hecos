"""
hecos/core/agent/module_awareness/tools.py
AI-callable Ecosystem & Multi-Repository Self-Awareness Tools (`AWARENESS__*`).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .config import resolve_effective_awareness_config
from .capability_matcher import find_package_by_id_or_tag, search_ecosystem_packages
from .hot_installer import acquire_or_install_package
from .repo_aggregator import get_ecosystem_snapshot
from .slash_commands import (
    AWARENESS_SLASH_COMMANDS,
    parse_acquire_args,
    parse_store_list_args,
)


def _fmt_size(size_bytes: int) -> str:
    if not size_bytes or size_bytes <= 0:
        return ""
    if size_bytes >= 1048576:
        return f"{size_bytes / 1048576:.1f} MB"
    return f"{size_bytes / 1024:.0f} KB"


def _status_badge(pkg: Dict[str, Any]) -> str:
    st = str(pkg.get("status") or "")
    if st == "active":
        upd = f" [⬆️ UPDATE v{pkg.get('store_version')} in {pkg.get('repo_name')}]" if pkg.get("update_available") else ""
        return f"✅ INSTALLED & ACTIVE (v{pkg.get('installed_version')}){upd}"
    if st == "installed_disabled":
        return f"⏸️ INSTALLED BUT DISABLED (v{pkg.get('installed_version')})"
    if st == "available":
        return f"📥 AVAILABLE IN STORE — Repo: {pkg.get('repo_name')} (v{pkg.get('store_version')})"
    return f"⚠️ {st.upper()}"


class ModuleAwarenessTools:
    """
    Hecos Ecosystem & Multi-Repository Self-Awareness Tools.
    Gives the AI visibility across all installed, disabled, and store-available packages
    across every configured HPM repository, plus safe autonomous acquisition & hot-loading.
    """

    def __init__(self) -> None:
        self.tag = "AWARENESS"
        self.desc = (
            "Ecosystem & Multi-Repository Self-Awareness: inspect installed, disabled, and "
            "available HPM packages across all configured repositories, search capabilities, "
            "and install or hot-enable missing modules."
        )
        self.status = "ONLINE (Core Ecosystem Awareness)"
        self.icon = "fas fa-compass"
        self.category = "INTELLIGENCE"
        self.slash_commands = AWARENESS_SLASH_COMMANDS

    def list_ecosystem(
        self,
        status_filter: str = "all",
        repo_filter: str = "all",
        type_filter: str = "",
    ) -> str:
        """
        Lists Hecos packages and configured repositories across the entire ecosystem.
        :param status_filter: 'all' (default), 'installed', 'active', 'disabled', 'available' (not installed), or 'updates'.
        :param repo_filter: 'all' (default) or a specific repository name (e.g. 'Hecos Official', 'Hecos Elite').
        :param type_filter: Optional package type ('plugin', 'core_module', 'app', 'system_app', 'widget', 'persona', 'playbook', 'library', 'theme').
        """
        snap = get_ecosystem_snapshot()
        repos = snap.get("repositories") or []
        counts = snap.get("counts") or {}

        lines: List[str] = ["## 🧭 Hecos Ecosystem & Multi-Repository Overview"]
        lines.append(
            f"**Summary:** {counts.get('installed_active', 0)} active HPM · "
            f"{counts.get('installed_disabled', 0)} disabled · "
            f"{counts.get('available_uninstalled', 0)} available to install · "
            f"{counts.get('updates_available', 0)} updates · "
            f"{counts.get('core_builtin', 0)} core built-ins."
        )

        lines.append("\n### 📡 Configured Repositories")
        for r in repos:
            trust = "Trusted ✅" if r.get("trusted") else "Standard"
            state = "Offline Cache 📦" if r.get("offline_cached") else "Online 🟢"
            err_note = f" — Note: {r['error']}" if r.get("error") else ""
            lines.append(
                f"- **{r['name']}** (`{r['url']}`) — {r.get('package_count', 0)} pkgs · {trust} · {state}{err_note}"
            )

        matches = search_ecosystem_packages(
            snap,
            query="",
            include_core_builtins=(status_filter in ("all", "active", "installed") and not type_filter),
            repo_filter=repo_filter,
            type_filter=type_filter,
            status_filter=status_filter,
            limit=100,
        )

        if not matches:
            lines.append(
                f"\nNo packages matched filters (`status={status_filter}`, `repo={repo_filter}`, `type={type_filter or 'any'}`)."
            )
            return "\n".join(lines)

        groups: Dict[str, List[Dict[str, Any]]] = {
            "installed_active": [],
            "installed_disabled": [],
            "available": [],
            "other": [],
        }
        for p in matches:
            st = str(p.get("status") or "")
            if st == "active":
                groups["installed_active"].append(p)
            elif st == "installed_disabled":
                groups["installed_disabled"].append(p)
            elif st == "available":
                groups["available"].append(p)
            else:
                groups["other"].append(p)

        if status_filter == "updates":
            lines.append(f"\n### ⬆️ Packages with Updates Available ({len(matches)})")
            for p in matches:
                lines.append(
                    f"- **{p['name']}** (`{p['id']}`) `{p.get('type')}`: "
                    f"v{p.get('installed_version')} → **v{p.get('store_version')}** (from *{p.get('repo_name')}*) — "
                    f"{(p.get('description') or '')[:110]}"
                )
            return "\n".join(lines)

        if groups["installed_disabled"]:
            lines.append(f"\n### ⏸️ Installed Locally — Currently Disabled ({len(groups['installed_disabled'])})")
            for p in groups["installed_disabled"]:
                lines.append(
                    f"- **{p['name']}** (`{p['id']}` v{p.get('installed_version')}, `{p.get('type')}`) — "
                    f"{(p.get('description') or '')[:110]}"
                )

        if groups["available"]:
            lines.append(f"\n### 📥 Available in Repositories — Not Installed ({len(groups['available'])})")
            for p in groups["available"]:
                tools_list = (p.get("capabilities") or {}).get("llm_tools") or []
                tools_hint = f" | Tools: `{', '.join(tools_list[:4])}`" if tools_list else ""
                lines.append(
                    f"- **{p['name']}** (`{p['id']}` v{p.get('store_version')}, `{p.get('type')}`, "
                    f"Repo: *{p.get('repo_name')}*) — {(p.get('description') or '')[:120]}{tools_hint}"
                )

        if groups["installed_active"]:
            lines.append(f"\n### ✅ Installed & Active ({len(groups['installed_active'])})")
            for p in groups["installed_active"]:
                upd = f" **[⬆️ v{p.get('store_version')} available]**" if p.get("update_available") else ""
                lines.append(
                    f"- **{p['name']}** (`{p['id']}` v{p.get('installed_version')}, `{p.get('type')}`){upd} — "
                    f"{(p.get('description') or '')[:100]}"
                )

        lines.append(
            "\n[SYSTEM NOTE: Present the relevant packages and their descriptions from the list above directly to the user. "
            "Do NOT call uninstalled package tags and NEVER claim you installed or enabled a package unless `acquire_package` / `/pkg_install` returned INSTALLED or ENABLED.]"
        )
        return "\n".join(lines)

    def search_capability(self, query: str, repo_filter: str = "all") -> str:
        """
        Searches across ALL configured repositories, disabled modules, and installed packages
        to find which package provides a specific capability, tool, or feature (e.g. 'check IP DNS', 'read PDF', 'weather').
        Always call this BEFORE telling the user a capability is unavailable!
        :param query: Capability, feature, keyword, or package name to search for.
        :param repo_filter: Optional repository name filter (default 'all').
        """
        if not query or not str(query).strip():
            return "Please provide a non-empty capability or keyword query (or use `list_ecosystem`)."

        snap = get_ecosystem_snapshot()
        aw_cfg = resolve_effective_awareness_config()
        results = search_ecosystem_packages(
            snap,
            query=str(query),
            include_core_builtins=True,
            repo_filter=repo_filter,
            limit=8,
        )

        if not results:
            repos_str = ", ".join(r["name"] for r in (snap.get("repositories") or []))
            return (
                f"🔍 No installed, disabled, or store packages matched '{query}' "
                f"across configured repositories ({repos_str})."
            )

        lines = [
            f"## 🔍 Ecosystem Capability Matches for \"{query}\" (Policy: `{aw_cfg.acquisition_mode}`)\n"
        ]
        for p in results:
            cap = p.get("capabilities") or {}
            llm_tools = cap.get("llm_tools") or []
            slash_cmds = cap.get("slash_commands") or []
            lines.append(f"### 📦 {p['name']} (`{p['id']}`) — {_status_badge(p)}")
            lines.append(f"- **Type:** `{p.get('type')}` | **Author:** {p.get('author')}")
            if p.get("available_in_repos"):
                lines.append(f"- **Repositories:** {', '.join(p['available_in_repos'])}")
            lines.append(f"- **Description:** {(p.get('description') or 'No description.').strip()}")
            if llm_tools:
                lines.append(f"- **LLM Tools:** `{', '.join(llm_tools)}`")
            if slash_cmds:
                lines.append(f"- **Slash Commands:** `{', '.join(str(c) for c in slash_cmds if c)}`")
            if cap.get("notes"):
                lines.append(f"- **Notes:** {cap['notes']}")
            if p.get("status") in ("available", "installed_disabled"):
                lines.append(
                    f"- **Action:** Call `AWARENESS__acquire_package(package_id='{p['id']}')` "
                    f"to install/enable according to active policy (`{aw_cfg.acquisition_mode}`)."
                )
            lines.append("")

        return "\n".join(lines).strip()

    def inspect_package(self, package_id: str, repo_filter: str = "") -> str:
        """
        Returns full details, description, unlocked tools, dependencies, signature status,
        and repository source for any installed, disabled, or uninstalled package.
        :param package_id: Package ID or tag (e.g. 'sys_net', 'weather_pro', 'voice_forge').
        :param repo_filter: Optional repository name to inspect from.
        """
        snap = get_ecosystem_snapshot()
        pkg = find_package_by_id_or_tag(snap, package_id, repo_filter=repo_filter)
        if not pkg:
            return f"❌ Package '{package_id}' not found locally or in any configured repository."

        cap = pkg.get("capabilities") or {}
        sz = _fmt_size(int(pkg.get("size_bytes") or 0))
        lines = [
            f"## 📦 {pkg['name']} (`{pkg['id']}`)",
            f"- **Status:** {_status_badge(pkg)}",
            f"- **Type:** `{pkg.get('type')}` | **Tag:** `{pkg.get('tag')}` | **Author:** {pkg.get('author')}",
            f"- **Primary Source / Repo:** {pkg.get('repo_name')}{' (Trusted ✅)' if pkg.get('is_trusted_repo') else ''}",
        ]
        if pkg.get("available_in_repos"):
            lines.append(f"- **Seen in Repositories:** {', '.join(pkg['available_in_repos'])}")
        if sz:
            lines.append(f"- **Archive Size:** {sz}")
        if pkg.get("dependencies"):
            lines.append(f"- **HPM Dependencies:** {', '.join(pkg['dependencies'])}")
        if pkg.get("pip_requirements"):
            lines.append(f"- **Python (pip) Requirements:** {', '.join(pkg['pip_requirements'])}")
        lines.append(f"\n**Description:**\n{pkg.get('description') or 'No description provided.'}")

        if cap.get("llm_tools"):
            lines.append(f"\n**LLM Tools ({len(cap['llm_tools'])}):** `{', '.join(cap['llm_tools'])}`")
        if cap.get("slash_commands"):
            lines.append(f"**Slash Commands:** `{', '.join(str(x) for x in cap['slash_commands'] if x)}`")
        lines.append(
            f"**Components:** Widget={'Yes' if cap.get('has_widget') else 'No'} · "
            f"Config Panel={'Yes' if cap.get('has_config_panel') else 'No'} · "
            f"Web Routes={'Yes (panel needs restart)' if cap.get('has_api_routes') else 'No (100% hot-loadable)'}"
        )
        if cap.get("notes"):
            lines.append(f"**Technical Notes:** {cap['notes']}")
        return "\n".join(lines)

    def acquire_package(
        self,
        package_id: str,
        action: str = "install_or_enable",
        repo_filter: str = "",
        user_confirmed: bool = False,
    ) -> str:
        """
        Installs an available package from configured HPM repositories (or re-enables a disabled local package)
        and hot-loads its LLM tools immediately into the current turn!
        Respects user's `acquisition_mode` ('suggest_only' | 'ask_approval' | 'auto_trusted_signed').
        IMPORTANT: Set `user_confirmed=True` ONLY when the user has explicitly asked or confirmed in chat
        to install/enable this package!
        :param package_id: Package ID to install, enable, or update (e.g. 'sys_net', 'weather_pro').
        :param action: 'install_or_enable' (default) or 'update'.
        :param repo_filter: Optional repository name if choosing a specific repo.
        :param user_confirmed: True ONLY if the user explicitly requested or approved installing/enabling this package.
        """
        res = acquire_or_install_package(
            package_id=package_id,
            repo_filter=repo_filter,
            action=action,
            user_confirmed=bool(user_confirmed),
        )
        return str(res.get("message") or res)

    def refresh_repositories(self) -> str:
        """
        Forces an immediate live refresh of package catalogs across ALL configured HPM repositories
        and reports total packages and available updates.
        """
        snap = get_ecosystem_snapshot(force_refresh=True, allow_network=True)
        counts = snap.get("counts") or {}
        repos = snap.get("repositories") or []
        repo_lines = [
            f"  - **{r['name']}**: {r.get('package_count', 0)} packages "
            f"({'offline fallback ⚠️: ' + str(r['error']) if r.get('offline_cached') else 'synced OK ✅'})"
            for r in repos
        ]
        return (
            f"🔄 **Repositories Synchronized ({len(repos)} total)**\n"
            + "\n".join(repo_lines)
            + f"\n\n**Totals:** {counts.get('installed_active', 0)} active · "
            f"{counts.get('installed_disabled', 0)} disabled · "
            f"{counts.get('available_uninstalled', 0)} available to install · "
            f"{counts.get('updates_available', 0)} updates available."
        )

    # ── Direct Slash Command Handlers (1:1 parity with native tools) ─────────

    def slash_list_ecosystem(self, raw_args: str = "") -> str:
        """Direct command `/store [available|installed|disabled|updates|all] [repo]`."""
        status_filter, repo_filter, type_filter = parse_store_list_args(raw_args)
        return self.list_ecosystem(
            status_filter=status_filter,
            repo_filter=repo_filter,
            type_filter=type_filter,
        )

    def slash_search_capability(self, raw_args: str = "") -> str:
        """Direct command `/find_pkg <capability or keyword>`."""
        q = (raw_args or "").strip().strip("\"'")
        if not q:
            return self.list_ecosystem(status_filter="available")
        return self.search_capability(query=q)

    def slash_inspect_package(self, raw_args: str = "") -> str:
        """Direct command `/pkg_info <package_id>`."""
        parts = (raw_args or "").strip().split(None, 1)
        if not parts:
            return "Usage: `/pkg_info <package_id>` (e.g. `/pkg_info mail`)."
        pkg_id = parts[0].strip().strip("`'\"[]")
        repo_filter = parts[1].strip().strip("\"'") if len(parts) > 1 else ""
        return self.inspect_package(package_id=pkg_id, repo_filter=repo_filter)

    def slash_acquire_package(self, raw_args: str = "") -> str:
        """Direct command `/pkg_install <package_id> [auto|install|enable|update]`."""
        pkg_id, act, repo_name, confirmed = parse_acquire_args(raw_args)
        if not pkg_id:
            return "Usage: `/pkg_install <package_id>` (e.g. `/pkg_install mail`)."
        mapped_action = "update" if act == "update" else "install_or_enable"
        return self.acquire_package(
            package_id=pkg_id,
            action=mapped_action,
            repo_filter=repo_name,
            user_confirmed=confirmed,
        )

    def slash_refresh_repositories(self, raw_args: str = "") -> str:
        """Direct command `/store_sync`."""
        return self.refresh_repositories()

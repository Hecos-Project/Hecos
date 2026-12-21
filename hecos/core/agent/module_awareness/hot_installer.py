"""
hecos/core/agent/module_awareness/hot_installer.py
Safe Autonomous Package Enabler, Store Downloader & Hot-Reload Engine.

Capabilities:
  - Enables already-installed disabled packages on the fly
  - Downloads .hpkg from any configured repository (remote HTTP/GitHub or local path)
  - Enforces user consent policies: suggest_only | ask_approval | auto_trusted_signed
  - Enforces Ed25519 cryptographic signature checks via PackageInstaller
  - Hot-reloads module_loader capability registry & command registry immediately so newly
    installed or enabled LLM tools become callable in the VERY NEXT iteration of the same turn!
"""

from __future__ import annotations

import json
import os
import shutil
import ssl
import tempfile
import urllib.request
import uuid
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from .config import resolve_effective_awareness_config
from .capability_matcher import find_package_by_id_or_tag
from .repo_aggregator import (
    get_ecosystem_snapshot,
    get_hecos_pkg_dir,
    invalidate_awareness_cache,
    read_local_github_token,
)


def _get_live_config_manager():
    """Retrieve the active ConfigManager instance if running inside Hecos."""
    import sys
    cfg_mgr = getattr(sys, "hecos_config_manager", None) or getattr(sys, "_hecos_cfg_mgr", None)
    if cfg_mgr is not None:
        return cfg_mgr
    try:
        from hecos.app.config import ConfigManager
        return ConfigManager()
    except Exception:
        return None


def hot_reload_capabilities_and_commands() -> None:
    """Refresh Hecos capability registry, slash commands, and WebUI package caches immediately."""
    invalidate_awareness_cache()
    cfg_mgr = _get_live_config_manager()
    cfg_dict = getattr(cfg_mgr, "config", None) if cfg_mgr else None

    try:
        from hecos.core.system import module_loader
        module_loader.update_capability_registry(cfg_dict, debug_log=False)
        logger.info("[Awareness:HotReload] Capability registry refreshed in-memory.")
    except Exception as exc:
        logger.warning(f"[Awareness:HotReload] update_capability_registry warning: {exc}")

    try:
        from hecos.core.commands.registry import get_registry
        get_registry(reload=True)
    except Exception:
        pass

    for mod_path, fn_name in (
        ("hecos.modules.web_ui.routes_packages_list", "invalidate_packages_cache"),
        ("hecos.modules.web_ui.routes_widgets_api", "invalidate_widgets_cache"),
        ("hecos.modules.web_ui.routes_config_ui", "clear_hpm_panel_cache"),
    ):
        try:
            mod = __import__(mod_path, fromlist=[fn_name])
            getattr(mod, fn_name)()
        except Exception:
            pass


def _collect_unlocked_tools(pkg_id: str, expected_tag: str = "") -> List[str]:
    """Inspect core/registry.json after hot-reload to list exact `TAG__method` tools unlocked."""
    hecos_dir = get_hecos_pkg_dir()
    reg_json = os.path.join(hecos_dir, "core", "registry.json")
    unlocked: List[str] = []
    try:
        if not os.path.isfile(reg_json):
            return []
        with open(reg_json, "r", encoding="utf-8") as fh:
            db = json.load(fh) or {}
        candidates = {
            (expected_tag or "").upper(),
            pkg_id.upper(),
            f"HPM_{pkg_id.upper()}",
        }
        for r_tag, r_info in db.items():
            t_up = str(r_tag).upper()
            if t_up in candidates and isinstance(r_info, dict):
                cmds = r_info.get("commands") or {}
                if isinstance(cmds, dict):
                    for m_name in cmds.keys():
                        unlocked.append(f"{t_up}__{m_name}")
    except Exception:
        pass
    return unlocked


def _download_hpkg_to_temp(download_url: str, dest_dir: str, pkg_id: str) -> str:
    """Download or copy a .hpkg archive into `dest_dir` with unified progress reporting."""
    raw_url = (download_url or "").strip()
    if not raw_url:
        raise ValueError(f"No download_url available for package '{pkg_id}'.")

    filename = raw_url.split("/")[-1].split("\\")[-1].split("?")[0] or f"{pkg_id}.hpkg"
    if not filename.lower().endswith(".hpkg"):
        filename = f"{pkg_id}.hpkg"
    dest_path = os.path.join(dest_dir, filename)

    if not raw_url.startswith(("http://", "https://")):
        local_src = raw_url
        if local_src.lower().startswith("file:///"):
            local_src = local_src[8:]
        elif local_src.lower().startswith("file://"):
            local_src = local_src[7:]
        if len(local_src) > 2 and local_src[0] == "/" and local_src[2] == ":":
            local_src = local_src[1:]
        local_src = os.path.normpath(local_src)
        if not os.path.isfile(local_src):
            raise FileNotFoundError(f"Local .hpkg file not found: {local_src}")
        shutil.copy2(local_src, dest_path)
        return dest_path

    try:
        ctx = ssl.create_default_context()
    except Exception:
        ctx = ssl._create_unverified_context()

    from hecos.core.package_manager.repo_auth import build_auth_header
    headers = {"User-Agent": "Hecos-Awareness-Installer/2.0"}
    gh_tok = read_local_github_token(raw_url)
    if gh_tok:
        headers.update(build_auth_header(raw_url, gh_tok))

    req = urllib.request.Request(raw_url, headers=headers)
    with urllib.request.urlopen(req, timeout=90, context=ctx) as resp:
        with open(dest_path, "wb") as out_fh:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out_fh.write(chunk)
    return dest_path


def _resolve_active_session_config() -> Optional[Dict[str, Any]]:
    """Inspect active TraceSession turn config if running inside an Agentic Loop turn."""
    try:
        from hecos.core.agent.trace_session import get_active_session
        sess = get_active_session()
        if sess is not None and isinstance(getattr(sess, "config", None), dict):
            return sess.config
    except Exception:
        pass
    return None


def enable_installed_package(
    pkg: Dict[str, Any],
    *,
    user_confirmed: bool = False,
    runtime_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Enable an already-installed but disabled HPM package and hot-reload its tools."""
    eff_cfg = resolve_effective_awareness_config(runtime_config or _resolve_active_session_config())
    mode = eff_cfg.auto_enable_disabled_packages
    pkg_id = str(pkg["id"])
    pkg_name = str(pkg.get("name") or pkg_id)
    pkg_tag = str(pkg.get("tag") or pkg_id.upper()).upper()

    if mode == "never" and not user_confirmed:
        return {
            "ok": False,
            "status": "policy_blocked",
            "message": (
                f"Package '{pkg_name}' (`{pkg_id}`) is installed locally but currently DISABLED. "
                f"Auto-enabling disabled packages is set to 'never'. Ask the user to enable it in the Module Manager "
                f"or explicitly instruct you to enable it."
            ),
        }

    if mode == "ask_approval" and not user_confirmed:
        return {
            "ok": False,
            "status": "confirmation_required",
            "package_id": pkg_id,
            "message": (
                f"[CONFIRMATION REQUIRED] Package '{pkg_name}' (`{pkg_id}`) is already installed on disk "
                f"but currently DISABLED. Do NOT execute workarounds: ask the user if they want you to re-enable "
                f"`{pkg_name}`, and once they confirm ('yes'/'sì'/'attivalo'), call "
                f"`AWARENESS__acquire_package(package_id='{pkg_id}', user_confirmed=True)`."
            ),
        }

    hecos_dir = get_hecos_pkg_dir()
    try:
        from hecos.core.package_manager.registry import PackageRegistry
        reg = PackageRegistry(os.path.join(hecos_dir, "data"))
        if not reg.set_status(pkg_id, "installed"):
            return {"ok": False, "status": "error", "message": f"Failed updating registry status for '{pkg_id}'."}

        cfg_mgr = _get_live_config_manager()
        if cfg_mgr and hasattr(cfg_mgr, "set"):
            cfg_mgr.set(True, "plugins", pkg_tag, "enabled")
            if pkg_id == "coder":
                cfg_mgr.set(True, "plugins", "EXECUTOR", "coding_enabled")

        hot_reload_capabilities_and_commands()
        try:
            from hecos.core.system import module_loader
            module_loader.get_plugin_module(pkg_tag)
        except Exception:
            pass
        unlocked = _collect_unlocked_tools(pkg_id, pkg_tag)
        return {
            "ok": True,
            "status": "enabled_hot",
            "package_id": pkg_id,
            "tag": pkg_tag,
            "unlocked_tools": unlocked,
            "requires_restart_for_webui": bool((pkg.get("capabilities") or {}).get("has_api_routes")),
            "message": (
                f"✅ Package '{pkg_name}' (`{pkg_id}`) has been ENABLED and hot-loaded! "
                f"Unlocked tools available RIGHT NOW in this turn: {', '.join(unlocked) or pkg_tag}. "
                f"Proceed immediately to fulfill the user's request using these tools."
            ),
        }
    except Exception as exc:
        logger.error(f"[Awareness:HotInstaller] Failed enabling '{pkg_id}': {exc}")
        return {"ok": False, "status": "error", "message": f"Error enabling '{pkg_id}': {exc}"}


def acquire_or_install_package(
    package_id: str,
    *,
    repo_filter: str = "",
    action: str = "install_or_enable",
    user_confirmed: bool = False,
    runtime_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Main orchestrator to enable a disabled local package or download, verify, install,
    and hot-activate a package from any configured HPM repository.
    """
    clean_id = (package_id or "").strip().lower()
    if not clean_id:
        return {"ok": False, "status": "invalid_input", "message": "package_id is required."}

    active_cfg = runtime_config or _resolve_active_session_config()
    eff_cfg = resolve_effective_awareness_config(active_cfg)

    snap = get_ecosystem_snapshot(config=active_cfg)
    pkg = find_package_by_id_or_tag(snap, clean_id, repo_filter=repo_filter)
    if not pkg:
        # Force a fresh network catalog sync once in case the package was recently published
        snap = get_ecosystem_snapshot(config=active_cfg, force_refresh=True)
        pkg = find_package_by_id_or_tag(snap, clean_id, repo_filter=repo_filter)

    if not pkg:
        return {
            "ok": False,
            "status": "not_found",
            "message": (
                f"Package '{package_id}' was not found locally or in any configured repository "
                f"({', '.join(r['name'] for r in snap.get('repositories', []))}). "
                f"Use `AWARENESS__search_capability` to search by feature description."
            ),
        }

    real_id = str(pkg["id"])
    pkg_name = str(pkg.get("name") or real_id)
    status = str(pkg.get("status") or "")
    act = (action or "install_or_enable").strip().lower()

    # Case 1: Already active (unless explicitly updating)
    if status == "active" and act != "update":
        if pkg.get("update_available") and act in ("update", "upgrade"):
            pass
        else:
            unlocked = _collect_unlocked_tools(real_id, str(pkg.get("tag") or ""))
            return {
                "ok": True,
                "status": "already_active",
                "package_id": real_id,
                "unlocked_tools": unlocked,
                "message": (
                    f"✅ Package '{pkg_name}' (`{real_id}` v{pkg.get('installed_version')}) is ALREADY installed and active! "
                    f"Available tools: {', '.join(unlocked) or pkg.get('tag')}."
                ),
            }

    # Case 2: Installed locally, currently disabled
    if status == "installed_disabled" and act != "update":
        return enable_installed_package(pkg, user_confirmed=user_confirmed, runtime_config=active_cfg)

    # Case 3: Available in Store (or update requested)
    dl_url = str(pkg.get("download_url") or "").strip()
    repo_name = str(pkg.get("repo_name") or "Store")
    is_trusted = bool(pkg.get("is_trusted_repo", False))
    acq_mode = eff_cfg.acquisition_mode

    if not dl_url:
        return {
            "ok": False,
            "status": "missing_download_url",
            "message": f"Package '{pkg_name}' (`{real_id}`) in '{repo_name}' has no download_url.",
        }

    # Enforce user acquisition policy
    if acq_mode == "suggest_only" and not user_confirmed:
        return {
            "ok": False,
            "status": "suggest_only",
            "package_id": real_id,
            "repo_name": repo_name,
            "message": (
                f"[SUGGESTION MODE] Package '{pkg_name}' (`{real_id}` v{pkg.get('store_version')}) is available "
                f"in repository '{repo_name}'. Autonomous installation is set to 'suggest_only'. "
                f"Tell the user clearly that `{pkg_name}` provides this capability and they can install it via "
                f"`/hpm install {real_id}` or from the Module Manager Store (or ask you explicitly to install it)."
            ),
        }

    can_auto_install = (acq_mode == "auto_trusted_signed" and is_trusted)
    if not can_auto_install and not user_confirmed:
        trust_badge = "Trusted Official/Configured Repo ✅" if is_trusted else "External Repo ⚠️"
        tools_preview = ", ".join((pkg.get("capabilities") or {}).get("llm_tools") or []) or "module capabilities"
        return {
            "ok": False,
            "status": "confirmation_required",
            "package_id": real_id,
            "repo_name": repo_name,
            "message": (
                f"[CONFIRMATION REQUIRED] To perform this task, Hecos can install **{pkg_name}** (`{real_id}` "
                f"v{pkg.get('store_version')}) from repository **{repo_name}** ({trust_badge}), which unlocks: "
                f"`{tools_preview}`.\n"
                f"Ask the user concisely if they want you to install `{pkg_name}` now. "
                f"ONLY when the user explicitly confirms ('sì', 'procedi', 'installalo', 'yes'), call "
                f"`AWARENESS__acquire_package(package_id='{real_id}', user_confirmed=True)`."
            ),
        }

    # Execute Download + Signature Verification + Install + Hot-Reload
    hecos_dir = get_hecos_pkg_dir()
    cfg_mgr = _get_live_config_manager()

    try:
        from hecos.core.package_manager.installer import PackageInstaller
        from hecos.core.package_manager.registry import PackageRegistry
        from hecos.core.system.version import VERSION

        data_dir = os.path.join(hecos_dir, "data")
        reg = PackageRegistry(data_dir=data_dir)

        try:
            from hecos.core.progress import progress
            has_progress = True
        except Exception:
            has_progress = False

        task_id = f"awareness_hpm_{uuid.uuid4().hex[:8]}"
        with tempfile.TemporaryDirectory(prefix="hecos_awareness_dl_", ignore_cleanup_errors=True) as tmpdir:
            if has_progress:
                with progress.task(
                    task_id,
                    title=f"Installing HPM package: {pkg_name} ({repo_name})",
                    source="AWARENESS",
                ) as pt:
                    pt.advance(percent=15.0, message=f"Downloading {real_id} from {repo_name}...")
                    progress.notify(pt)
                    hpkg_path = _download_hpkg_to_temp(dl_url, tmpdir, real_id)
                    pt.advance(percent=55.0, message="Verifying signature & installing dependencies...")
                    progress.notify(pt)
                    installer = PackageInstaller(
                        hecos_root=hecos_dir,
                        registry=reg,
                        hecos_version=VERSION,
                        cfg_mgr=cfg_mgr,
                    )
                    # Always enforce signature when auto-installing in auto_trusted_signed mode
                    require_sig = True if (can_auto_install and not user_confirmed) else not bool(
                        (getattr(cfg_mgr, "config", {}) or {}).get("hpm", {}).get("allow_unsigned_packages", False)
                    )
                    install_res = installer.install_file(hpkg_path=hpkg_path, require_signature=require_sig)
                    if not install_res.success:
                        pt.fail(install_res.error or "Installation failed")
                    else:
                        pt.advance(percent=95.0, message="Hot-reloading capabilities...")
                    progress.notify(pt)
            else:
                hpkg_path = _download_hpkg_to_temp(dl_url, tmpdir, real_id)
                installer = PackageInstaller(
                    hecos_root=hecos_dir,
                    registry=reg,
                    hecos_version=VERSION,
                    cfg_mgr=cfg_mgr,
                )
                install_res = installer.install_file(hpkg_path=hpkg_path, require_signature=True)

        if not install_res.success:
            return {
                "ok": False,
                "status": "install_failed",
                "package_id": real_id,
                "message": (
                    f"❌ Failed installing '{pkg_name}' (`{real_id}`): {install_res.error}\n"
                    "[SYSTEM NOTE: Do NOT use EXECUTOR (`write_file`/`run_aider_task`/`execute_shell_command`) to code a replacement script! Report the Store installation failure honestly.]"
                ),
            }

        # Hot-reload capabilities so the LLM can invoke the new module's tools in THIS turn!
        hot_reload_capabilities_and_commands()

        installed_rec = reg.get(real_id) or {}
        raw_snap = installed_rec.get("manifest_snapshot") or {}
        if isinstance(raw_snap, str):
            try:
                raw_snap = json.loads(raw_snap)
            except Exception:
                raw_snap = {}
        real_tag = str(raw_snap.get("tag") or pkg.get("tag") or real_id.upper()).upper()
        # Eagerly wake the newly installed module into _loaded_plugins so native tool schemas
        # are immediately exposed to the LLM in Iteration N+1 even if lazy_load=true!
        try:
            from hecos.core.system import module_loader
            module_loader.get_plugin_module(real_tag)
        except Exception:
            pass
        unlocked = _collect_unlocked_tools(real_id, real_tag)

        has_routes = bool((raw_snap.get("config_panel") or {}).get("api_routes_file")) or bool(
            (pkg.get("capabilities") or {}).get("has_api_routes")
        )
        if has_routes:
            try:
                from hecos.modules.web_ui.routes_packages_helpers import add_to_pending_restart
                add_to_pending_restart(real_id)
            except Exception:
                pass

        # Emit system bus event so Presenter / Notifications / Companion know a package was installed
        try:
            from hecos.core.events import bus
            bus.emit("hpm.package.installed", {
                "id": real_id,
                "name": pkg_name,
                "version": str(pkg.get("store_version") or ""),
                "repo": repo_name,
                "autonomous": bool(can_auto_install and not user_confirmed),
                "unlocked_tools": unlocked,
            })
        except Exception:
            pass

        restart_note = (
            " (Note: Python LLM tools are active immediately; its WebUI Settings panel will appear after the next Hecos restart.)"
            if has_routes
            else ""
        )
        return {
            "ok": True,
            "status": "installed_hot",
            "package_id": real_id,
            "tag": real_tag,
            "repo_name": repo_name,
            "unlocked_tools": unlocked,
            "requires_restart_for_webui": has_routes,
            "message": (
                f"✅ Successfully downloaded, verified, installed, and hot-loaded **{pkg_name}** "
                f"(`{real_id}` v{pkg.get('store_version')}) from **{repo_name}**!{restart_note}\n"
                f"Unlocked tools READY TO CALL NOW: {', '.join(unlocked) or real_tag}.\n"
                f"Call the appropriate `{real_tag}__*` tool immediately in your next step to answer the user's request!"
            ),
        }

    except Exception as exc:
        logger.error(f"[Awareness:HotInstaller] Unexpected install error for '{real_id}': {exc}")
        return {
            "ok": False,
            "status": "error",
            "package_id": real_id,
            "message": (
                f"❌ Unexpected error installing '{pkg_name}' (`{real_id}`): {exc}\n"
                "[SYSTEM NOTE: Do NOT use EXECUTOR (`write_file`/`run_aider_task`/`execute_shell_command`) to code a replacement script! Report the error honestly.]"
            ),
        }

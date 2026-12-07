"""
hecos/core/agent/module_awareness/prompt_injector.py
Zero-bloat Ecosystem & Repository Self-Awareness prompt builder
reading all user-configurable flags and directive texts transparently from `AwarenessConfig`.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from hecos.core.logging import logger
from .config import resolve_effective_awareness_config
from .capability_matcher import find_package_by_id_or_tag, search_ecosystem_packages
from .repo_aggregator import get_ecosystem_snapshot

_NON_TOOL_PKG_TYPES = frozenset({"persona", "theme", "library", "sounds", "playbook"})


def _build_missing_capability_spotlight(
    snap: Dict[str, Any],
    user_text: Optional[str],
    acquisition_mode: str,
) -> str:
    """
    Zero-latency (<1ms) check against the RAM/disk cached repository catalog:
    surfaces a 2-line spotlight when the user's prompt strongly matches an uninstalled
    or disabled HPM package (controlled by `aw_cfg.enable_store_spotlight`).
    """
    q = (user_text or "").strip()
    if not q or len(q) < 4 or q.startswith("/"):
        return ""

    matches = search_ecosystem_packages(
        snap,
        query=q,
        include_core_builtins=True,
        limit=5,
    )
    if not matches:
        return ""

    best_active_score = 0.0
    candidates: List[Dict[str, Any]] = []
    for p in matches:
        sc = float(p.get("_match_score") or 0.0)
        ptype = str(p.get("type") or "").lower()
        st = str(p.get("status") or "")
        if ptype in _NON_TOOL_PKG_TYPES:
            continue
        if st == "active":
            if sc > best_active_score:
                best_active_score = sc
        elif st in ("available", "installed_disabled") and sc >= 42.0:
            candidates.append(p)

    if not candidates:
        return ""

    top = candidates[0]
    top_score = float(top.get("_match_score") or 0.0)
    if best_active_score >= top_score:
        return ""

    pid = top["id"]
    pname = top["name"]
    st = top.get("status")
    repo_name = top.get("repo_name") or "Store"
    ver = top.get("store_version") or top.get("installed_version") or ""
    desc = (top.get("description") or "").strip()[:130]
    state_lbl = "INSTALLED BUT DISABLED" if st == "installed_disabled" else f"AVAILABLE IN STORE ({repo_name})"

    if acquisition_mode == "auto_trusted_signed" and top.get("is_trusted_repo"):
        policy_hint = (
            f"Policy is `auto_trusted_signed`: emit `/pkg_install {pid}` on its own line NOW "
            f"(or call `AWARENESS__acquire_package(package_id='{pid}')`) to install/enable & hot-load `{pname}` "
            f"immediately, then use its unlocked tools to fulfill the request!"
        )
    elif acquisition_mode == "suggest_only":
        policy_hint = (
            f"Policy is `suggest_only`: mention clearly to the user that package **{pname}** (`{pid}`) is "
            f"{state_lbl.lower()} for this task (do NOT claim you installed it); you may still use `/search` if helpful."
        )
    else:
        policy_hint = (
            f"Policy is `ask_approval`: explicitly inform the user that dedicated package **{pname}** (`{pid}`) is "
            f"{state_lbl.lower()} and ask if they want you to install/enable it (NEVER claim it is already installed!); "
            f"for live info you may also run `/search` in the meantime."
        )

    return (
        f"- 🎯 MATCHING STORE PACKAGE FOR THIS REQUEST: **{pname}** (`{pid}` v{ver}, {state_lbl}) — {desc}\n"
        f"  -> {policy_hint}\n"
    )


def build_ecosystem_awareness_prompt_block(
    config: Optional[Dict[str, Any]] = None,
    user_text: Optional[str] = None,
) -> str:
    """
    Build the Ecosystem Self-Awareness block using cached disk data only (`allow_network=False`),
    honoring all user toggles and editable directives from `AwarenessConfig`.
    """
    try:
        aw_cfg = resolve_effective_awareness_config(config)
        if not aw_cfg.enabled or not aw_cfg.inject_prompt_hint:
            return ""

        snap = get_ecosystem_snapshot(config=config, allow_network=False)
        counts = snap.get("counts") or {}
        repos = snap.get("repositories") or []
        repo_names = ", ".join(r["name"] for r in repos) if repos else "Hecos Official"

        policy_desc = {
            "suggest_only": "suggest installing matching packages (do NOT install unless explicitly asked)",
            "ask_approval": "propose the matching package and ask user confirmation BEFORE installing",
            "auto_trusted_signed": "autonomously install & hot-load signed packages from trusted repos when needed",
        }.get(aw_cfg.acquisition_mode, "ask user confirmation before installing")

        upd_count = int(counts.get("updates_available") or 0)
        upd_suffix = f", {upd_count} update(s) ready" if upd_count else ""
        spotlight = (
            _build_missing_capability_spotlight(snap, user_text, aw_cfg.acquisition_mode)
            if aw_cfg.enable_store_spotlight
            else ""
        )
        rules_block = ""
        if aw_cfg.prompt_rules_directive_enabled:
            custom_rules = (aw_cfg.prompt_rules_directive or "").strip()
            if custom_rules:
                rules_block = f"{custom_rules}\n"

        return (
            "\n### ECOSYSTEM & MULTI-REPOSITORY SELF-AWARENESS ###\n"
            f"- Configured HPM Repositories ({counts.get('repositories', 1)}): {repo_names}\n"
            f"- Package State: {counts.get('installed_active', 0)} active HPM, "
            f"{counts.get('installed_disabled', 0)} installed-disabled, "
            f"{counts.get('available_uninstalled', 0)} available in Store"
            f"{upd_suffix}.\n"
            f"- Acquisition Policy (`{aw_cfg.acquisition_mode}`): {policy_desc}.\n"
            f"{spotlight}"
            f"{rules_block}"
        )
    except Exception as exc:
        logger.debug(f"[Awareness:Prompt] Skipped ecosystem hint: {exc}")
        return ""


def build_smart_missing_module_hint(module_tag_or_id: str, config: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """
    Called by `tool_invoker.build_missing_plugin_result` when the LLM attempts to invoke
    a non-active module tag directly. Returns a truthful, policy-aware diagnostic.
    """
    try:
        aw_cfg = resolve_effective_awareness_config(config)
        if not aw_cfg.enabled:
            return None

        snap = get_ecosystem_snapshot(config=config, allow_network=False)
        pkg = find_package_by_id_or_tag(snap, module_tag_or_id)
        if not pkg:
            matches = search_ecosystem_packages(snap, module_tag_or_id, include_core_builtins=False, limit=1)
            pkg = matches[0] if matches and float(matches[0].get("_match_score") or 0) >= 25.0 else None

        if not pkg:
            return None

        pid = pkg["id"]
        pname = pkg["name"]
        st = pkg.get("status")
        mode = aw_cfg.acquisition_mode

        if st == "installed_disabled":
            return (
                f"[ECOSYSTEM AWARENESS NOTICE]: Module '{module_tag_or_id}' belongs to installed package "
                f"'{pname}' (`{pid}`), which is currently DISABLED (NOT active). "
                f"Policy is `{mode}`: NEVER claim it is already active! Only call `/pkg_install {pid}` "
                f"(or `AWARENESS__acquire_package(package_id='{pid}')`) if the user's explicit request requires this module."
            )
        if st == "available":
            if mode == "suggest_only":
                action_note = (
                    f"Policy is `suggest_only`: do NOT install it automatically and NEVER claim you installed it! "
                    f"Inform the user that **{pname}** (`{pid}`) is available in repository '{pkg.get('repo_name')}'."
                )
            elif mode == "ask_approval":
                action_note = (
                    f"Policy is `ask_approval`: **{pname}** (`{pid}`) is NOT installed yet — NEVER claim you installed it! "
                    f"Only if the user's request actually needs `{pname}`, inform them it is available in '{pkg.get('repo_name')}' "
                    f"and ask if they want to install it."
                )
            else:
                action_note = (
                    f"Policy is `auto_trusted_signed`: ONLY if fulfilling the user's explicit request requires `{pname}`, "
                    f"call `/pkg_install {pid}` (or `AWARENESS__acquire_package(package_id='{pid}')`). "
                    f"NEVER claim it was installed unless the tool returned INSTALLED!"
                )
            return (
                f"[ECOSYSTEM AWARENESS NOTICE]: Module '{module_tag_or_id}' is NOT installed yet "
                f"(available in repository '{pkg.get('repo_name')}' as package '{pname}' `{pid}` v{pkg.get('store_version')}: "
                f"{pkg.get('description', '')[:140]}). {action_note}"
            )
    except Exception:
        pass
    return None

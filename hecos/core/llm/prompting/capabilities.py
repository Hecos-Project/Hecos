"""Capability enumeration from registry.json, HPM PackageRegistry, and granular tool filters."""

from __future__ import annotations

import json
import os

from hecos.core.i18n import translator
from hecos.core.logging import logger

from .paths import HECOS_DIR, REGISTRY_PATH, parse_custom_allowed_tags


INTERNAL_SYSTEM_MODULES = {"MEMORY", "MODELS", "PERSONALITY", "WEB_UI", "HELP"}


def _get_installed_hpm_ids() -> set:
    installed_hpm_ids = set()
    try:
        from hecos.core.package_manager.registry import PackageRegistry

        data_dir = os.path.join(HECOS_DIR, "data")
        if os.path.exists(data_dir):
            reg = PackageRegistry(data_dir)
            for pkg in reg.list_all():
                if pkg.get("status") == "installed":
                    pkg_id = (pkg.get("id") or "").lower()
                    pkg_tag = (pkg.get("tag") or "").upper()
                    if pkg_id:
                        installed_hpm_ids.add(pkg_id)
                    if pkg_tag:
                        installed_hpm_ids.add(pkg_tag)
    except Exception as e:
        logger.debug(f"[PromptBuilder] PackageRegistry check failed: {e}")
    return installed_hpm_ids


def _should_advertise_action_plans(config: dict | None) -> bool:
    try:
        from hecos.core.action_plans import get_action_plans_config

        ap_c = get_action_plans_config(raw_config=config)
        ap_m = str(ap_c.get("plan_mode") or "manual").strip().lower()
        explicit_ap_turn = bool(
            isinstance(config, dict)
            and (
                config.get("_turn_plan_only")
                or config.get("_turn_execute_plan")
                or config.get("_turn_revise_plan_id")
                or config.get("_turn_allow_action_plan")
            )
        )
        if ap_m in ("off", "manual") and not explicit_ap_turn:
            return False
    except Exception:
        pass
    return True


def load_capabilities(config=None) -> str:
    """Build active Core + HPM protocol summary block from registry.json."""
    if not os.path.exists(REGISTRY_PATH):
        return translator.t("no_active_protocols")

    try:
        with open(REGISTRY_PATH, "r", encoding="utf-8") as f:
            db = json.load(f)
    except Exception as e:
        logger.error(f"PromptBuilder: Capability reading error: {e}")
        return ""

    installed_hpm_ids = _get_installed_hpm_ids()
    cfg_plugins = (config.get("plugins") or {}) if isinstance(config, dict) else {}
    sel_mode, custom_allowed_tags = parse_custom_allowed_tags(config)
    if sel_mode == "custom" and not custom_allowed_tags:
        return ""

    ap_visible_in_caps = _should_advertise_action_plans(config)
    try:
        from hecos.core.system.module_state import _lazy_tool_schemas as pb_lazy_schemas
    except Exception:
        pb_lazy_schemas = {}

    core_capabilities = []
    hpm_capabilities = []

    pctrl = (config.get("payload_control") or {}) if isinstance(config, dict) else {}
    include_slash = bool(pctrl.get("send_slash_commands", True)) and not bool((config or {}).get("disable_tools", False))

    for tag, info in db.items():
        tag_upper = tag.upper()
        if tag_upper in INTERNAL_SYSTEM_MODULES:
            continue
        if tag_upper == "ACTION_PLANS" and not ap_visible_in_caps:
            continue
        if tag_upper == "AWARENESS":
            try:
                from hecos.core.agent.module_awareness.config import resolve_effective_awareness_config
                if not resolve_effective_awareness_config(config).enabled:
                    continue
            except Exception:
                pass
        if custom_allowed_tags is not None:
            mcp_match = (tag_upper == "MCP_BRIDGE") and any(t.startswith("MCP_") for t in custom_allowed_tags)
            if tag_upper not in custom_allowed_tags and not mcp_match:
                continue
        if not cfg_plugins.get(tag_upper, {}).get("enabled", True):
            continue
        if tag_upper == "MESSENGER":
            try:
                import telegram  # noqa: F401
            except ImportError:
                continue

        m_type = info.get("module_type")
        is_hpm = (m_type == "hpm") or (tag.lower() in installed_hpm_ids) or (tag_upper in installed_hpm_ids)

        desc = info.get("description", "").strip()
        if desc.startswith("plugin_") and "_" in desc:
            translated_desc = translator.t(desc)
            if translated_desc and translated_desc != desc:
                desc = translated_desc

        cmds = [c for c in info.get("commands", {}).keys() if not c.startswith("_") and not c.startswith("slash_")]
        if not cmds and tag_upper in pb_lazy_schemas:
            for ts in (pb_lazy_schemas.get(tag_upper) or []):
                if not isinstance(ts, dict):
                    continue
                fn = ts.get("function") if isinstance(ts.get("function"), dict) else ts
                fname = str(fn.get("name") or "").strip()
                if fname:
                    cmds.append(fname.split("__", 1)[1] if "__" in fname else fname)

        cmds_str = ", ".join(cmds[:5])
        if len(cmds) > 5:
            cmds_str += f" (+{len(cmds) - 5} more)"

        slash_str = ""
        if include_slash:
            slash_aliases = []
            for sc in (info.get("slash_commands") or []):
                if isinstance(sc, dict):
                    als = sc.get("aliases") or []
                    if als:
                        slash_aliases.append(str(als[0]))
                    elif sc.get("usage"):
                        slash_aliases.append(str(sc.get("usage")).split()[0])
                elif isinstance(sc, str) and sc.strip():
                    slash_aliases.append(sc.strip())
            slash_str = ", ".join(dict.fromkeys(slash_aliases[:4]))

        entry = f"- {tag_upper}: {desc}"
        meta_parts = []
        if cmds_str:
            meta_parts.append(f"Commands: {cmds_str}")
        if slash_str:
            meta_parts.append(f"Slash: {slash_str}")
        if meta_parts:
            entry += f" [{' | '.join(meta_parts)}]"

        if is_hpm:
            if tag.lower() in installed_hpm_ids or tag_upper in installed_hpm_ids:
                hpm_capabilities.append(entry)
        else:
            core_capabilities.append(entry)

    sections = []
    if core_capabilities:
        sections.append("### ACTIVE CORE SYSTEM PROTOCOLS ###\n" + "\n".join(core_capabilities))
    if hpm_capabilities:
        sections.append("### ACTIVE INSTALLED PACKAGES (HPM) ###\n" + "\n".join(hpm_capabilities))

    if not sections:
        return ""
    return "\n" + "\n\n".join(sections) + "\n"


def load_slash_commands_catalog(config=None) -> str:
    """Build an ultra-compact direct /slash command catalog for Slash-Only mode (send_tools=False)."""
    if not os.path.exists(REGISTRY_PATH):
        return ""

    try:
        with open(REGISTRY_PATH, "r", encoding="utf-8") as f:
            db = json.load(f)
    except Exception as e:
        logger.error(f"PromptBuilder: Slash catalog reading error: {e}")
        return ""

    installed_hpm_ids = _get_installed_hpm_ids()
    cfg_plugins = (config.get("plugins") or {}) if isinstance(config, dict) else {}
    sel_mode, custom_allowed_tags = parse_custom_allowed_tags(config)
    if sel_mode == "custom" and not custom_allowed_tags:
        return ""

    ap_visible = _should_advertise_action_plans(config)
    lines = []

    for tag, info in db.items():
        tag_upper = tag.upper()
        if tag_upper in INTERNAL_SYSTEM_MODULES:
            continue
        if tag_upper == "ACTION_PLANS" and not ap_visible:
            continue
        if tag_upper == "AWARENESS":
            try:
                from hecos.core.agent.module_awareness.config import resolve_effective_awareness_config
                if not resolve_effective_awareness_config(config).enabled:
                    continue
            except Exception:
                pass
        if custom_allowed_tags is not None:
            mcp_match = (tag_upper == "MCP_BRIDGE") and any(t.startswith("MCP_") for t in custom_allowed_tags)
            if tag_upper not in custom_allowed_tags and not mcp_match:
                continue
        if not cfg_plugins.get(tag_upper, {}).get("enabled", True):
            continue
        if tag_upper == "MESSENGER":
            try:
                import telegram  # noqa: F401
            except ImportError:
                continue

        m_type = info.get("module_type")
        is_hpm = (m_type == "hpm") or (tag.lower() in installed_hpm_ids) or (tag_upper in installed_hpm_ids)
        if is_hpm and not (tag.lower() in installed_hpm_ids or tag_upper in installed_hpm_ids):
            continue

        usages = []
        for sc in (info.get("slash_commands") or []):
            if isinstance(sc, dict):
                usage = str(sc.get("usage") or "").strip()
                als = sc.get("aliases") or []
                if usage and "__" not in usage:
                    usages.append(usage)
                elif als and "__" not in str(als[0]):
                    usages.append(str(als[0]).strip())
            elif isinstance(sc, str) and sc.strip() and "__" not in sc:
                usages.append(sc.strip())

        deduped = list(dict.fromkeys(usages))[:4]
        if deduped:
            lines.append(f"- {tag_upper}: {', '.join(deduped)}")

    if not lines:
        return ""
    return (
        "\n### DIRECT SLASH COMMANDS (LIGHTWEIGHT MODE) ###\n"
        "Native JSON tool schemas are disabled for speed. To execute an action when requested, "
        "emit the exact slash command on its own line:\n"
        + "\n".join(lines)
        + "\n"
    )

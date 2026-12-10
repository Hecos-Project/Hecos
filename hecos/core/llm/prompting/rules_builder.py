"""Operative system prompt rule blocks (executor, netsearch, media, safety, profile, local models)."""

from __future__ import annotations

import sys

from hecos.core.auth.auth_manager import auth_mgr
from hecos.core.i18n import translator
from hecos.core.logging import logger

from .action_plan_rules import build_action_plan_rules
from .paths import get_active_tags_safe, parse_custom_allowed_tags


def _build_file_manager_rules(config: dict | None, session_id, send_tools: bool, sel_mode: str, is_tag_allowed) -> str:
    if not is_tag_allowed("EXECUTOR"):
        return ""

    file_manager_rules = (
        f"{translator.t('file_management_rules')}\n"
        f"- {translator.t('rule_list_files')}\n"
        f"- {translator.t('rule_read_file')}\n"
    )

    try:
        cfg_mgr = getattr(sys, "hecos_config_manager", None)
        if cfg_mgr:
            paths = cfg_mgr.get_plugin_config("EXECUTOR", "important_paths", {})
            if paths:
                paths_str = "\n".join([f"  - {k.replace('_', ' ').title()}: {v}" for k, v in paths.items()])
                file_manager_rules += (
                    "\n### DEFAULT USER PATHS ###\n"
                    "When generating, creating, or saving new files, you MUST respect these user-configured default paths unless explicitly asked otherwise:\n"
                    f"{paths_str}\n"
                )
    except Exception as e:
        logger.debug(f"PromptBuilder: Could not inject important paths: {e}")

    p_ctrl = (config.get("payload_control") or {}) if isinstance(config, dict) else {}
    try:
        raw_pname = ((config.get("ai") or {}).get("active_personality") or (config.get("persona") or {}).get("soul_file") or "") if isinstance(config, dict) else ""
        pname_low = str(raw_pname).replace(".yaml", "").strip().lower()
        sel_list = [str(x).strip() for x in (p_ctrl.get("selected_tools") or [])]
        aider_tool_allowed = (
            sel_mode != "custom"
            or "EXECUTOR__*" in sel_list
            or "EXECUTOR__run_aider_task" in sel_list
        )
        skip_aider_in_plan_only = bool(isinstance(config, dict) and (config.get("_turn_plan_only") or config.get("_turn_revise_plan_id")))
        if pname_low and pname_low != "hecos_coder" and aider_tool_allowed and not skip_aider_in_plan_only:
            from hecos.modules.executor.aider_bridge import _read_executor_cfg, resolve_aider_command

            if _read_executor_cfg("aider_enabled", True) and resolve_aider_command() is not None:
                file_manager_rules += (
                    "\n### INVISIBLE CODING DELEGATION (AIDER SIDECAR) ###\n"
                    "When the user asks you to create, refactor, or fix a multi-file software or web project:\n"
                    "- Delegate code creation/editing to `EXECUTOR__run_aider_task(repo_path=..., instruction=...)` instead of writing large code blocks directly in chat.\n"
                    "- Afterwards, launch or verify with `EXECUTOR__start_app` / `EXECUTOR__run_project_test` / `EXECUTOR__probe_url` if relevant, then respond strictly in your own character and voice with the verified file links.\n"
                )
    except Exception as e:
        logger.debug(f"PromptBuilder: Aider delegation check skipped: {e}")

    try:
        from hecos.config.schemas.plugins_schema import DEFAULT_EXECUTOR_ANTI_HALLUCINATION_DIRECTIVE

        ex_cfg = (config.get("plugins") or {}).get("EXECUTOR") if isinstance(config, dict) else None
        cfg_mgr_ex = getattr(sys, "hecos_config_manager", None)

        def _read_ex_bool(key, default):
            if isinstance(ex_cfg, dict) and key in ex_cfg:
                return bool(ex_cfg[key])
            if cfg_mgr_ex:
                return bool(cfg_mgr_ex.get_plugin_config("EXECUTOR", key, default))
            return default

        def _read_ex_str(key, default):
            if isinstance(ex_cfg, dict) and ex_cfg.get(key) is not None:
                return str(ex_cfg[key])
            if cfg_mgr_ex:
                val = cfg_mgr_ex.get_plugin_config("EXECUTOR", key, default)
                return str(val) if val is not None else default
            return default

        if _read_ex_bool("enable_anti_hallucination_guard", True):
            ah_text = _read_ex_str("anti_hallucination_directive", "").strip() or DEFAULT_EXECUTOR_ANTI_HALLUCINATION_DIRECTIVE
            file_manager_rules += f"\n### EXECUTOR ANTI-HALLUCINATION DIRECTIVE ###\n{ah_text}\n"

        override_text = _read_ex_str("model_directive_override", "").strip()
        if override_text:
            file_manager_rules += f"\n### EXECUTOR MODEL DIRECTIVE OVERRIDE ###\n{override_text}\n"
    except Exception as e:
        logger.debug(f"PromptBuilder: Executor directive injection skipped: {e}")

    file_manager_rules += build_action_plan_rules(config, session_id=session_id, send_tools=send_tools, is_tag_allowed=is_tag_allowed)
    return file_manager_rules


def _build_user_profile_block(user_id, is_incognito: bool, is_tag_allowed) -> str:
    if is_incognito:
        return (
            "\n### PRIVACY MODE: INCOGNITO ###\n"
            "- This is an anonymous zero-trace RAM session: user identity, profile, and long-term memory are withheld.\n"
            "- Do not claim to know the user's personal details or save personal information to persistent memory.\n"
        )

    user_profile_block = ""
    try:
        profile = auth_mgr.get_profile(user_id)
        if profile:
            user_profile_block = (
                "\n### USER IDENTITY ###\n"
                f"  - Username: {profile.get('username', user_id)}\n"
                f"  - Display Name: {profile.get('display_name') or '[not provided]'}\n"
                f"  - Preferred Language: {profile.get('preferred_language', 'it')}\n"
                f"  - Role: {profile.get('role', 'admin')}\n"
            )
            if is_tag_allowed("USERS"):
                user_profile_block += (
                    "\n### USER DATA ACCESS ###\n"
                    "- To access full contact info (email, phone, address, bio), use [USERS: get_profile].\n"
                    "- To help the user update their data, use [USERS: update_profile:field=value].\n"
                )
    except Exception as pe:
        logger.debug(f"PromptBuilder: Could not load user identity for context: {pe}")

    try:
        from hecos.core.vision_core import get_prompt_viewer_block

        viewer_block = get_prompt_viewer_block(logged_in_username=user_id)
        if viewer_block:
            user_profile_block += viewer_block
    except Exception as ve:
        logger.debug(f"PromptBuilder: Optical viewer identity skipped: {ve}")

    return user_profile_block


def build_rules(config, user_id, backend_config, send_tools: bool = True, is_incognito: bool = False) -> dict:
    """Assemble the rule dictionary consumed by `PromptBuilder.build_system_prompt`."""
    sel_mode, custom_allowed_tags = parse_custom_allowed_tags(config)
    if sel_mode == "custom" and not custom_allowed_tags:
        send_tools = False

    def _is_tag_allowed_in_prompt(tag_name: str) -> bool:
        if not send_tools:
            return False
        if custom_allowed_tags is None:
            return True
        return tag_name.upper() in custom_allowed_tags

    session_id = config.get("_turn_session_id") if isinstance(config, dict) else None
    identity_rules = f"{translator.t('identity_protocol')}\n"
    file_manager_rules = _build_file_manager_rules(
        config,
        session_id=session_id,
        send_tools=send_tools,
        sel_mode=sel_mode,
        is_tag_allowed=_is_tag_allowed_in_prompt,
    )

    force_clause = (
        f"\n{translator.t('root_security_instruction')}\n"
        f"{translator.t('root_security_desc')}\n"
    )

    netsearch_protocol = ""
    netsearch_active = "NETSEARCH" in [t.upper() for t in get_active_tags_safe()]
    if _is_tag_allowed_in_prompt("NETSEARCH") and netsearch_active:
        try:
            from hecos.modules.net_search.search.config import get_ai_prompts_config

            ns_ai_cfg = get_ai_prompts_config()
            if ns_ai_cfg.get("enable_main_chat_protocol", True):
                raw_proto = str(ns_ai_cfg.get("main_chat_protocol") or "").strip()
                if raw_proto:
                    netsearch_protocol = f"\n{raw_proto}\n"
        except Exception:
            netsearch_protocol = ""

    # All active modules are enumerated dynamically from registry.json in load_capabilities().
    plugin_guidelines = ""

    mermaid_rule = ""
    try:
        from hecos.core.package_manager import is_mermaid_enabled

        if is_mermaid_enabled():
            mermaid_rule = (
                "- Mermaid Diagrams: NEVER output fake image markdown (`![Diagram](...)`) or raw `<img>`/`<svg>` tags for diagrams. "
                "To draw a flowchart, sequence, class, state, ER, Gantt, or mindmap diagram, ALWAYS emit a fenced ````mermaid` code block "
                "or call `MERMAID_DIAGRAMS__render_diagram` / `MERMAID_DIAGRAMS__save_diagram`.\n"
            )
    except Exception:
        mermaid_rule = ""

    media_formatting_rules = (
        "\n### MEDIA FORMATTING RULES ###\n"
        "When referencing local files or media in text, use Markdown link format:\n"
        "- Images: `![Alt Text](file:///C:/path/to/image.png)`\n"
        "- Videos: `[▶ Video Title](file:///C:/path/to/video.mp4)`\n"
        "- Audio: `[♪ Audio Title](file:///C:/path/to/audio.mp3)`\n"
        "- Files: `[📄 Filename](file:///C:/path/to/file.ext)`\n"
        f"{mermaid_rule}"
    )

    ai_cfg = config.get("ai", {})
    use_global_dir = ai_cfg.get("use_global_direct_instructions", True)
    global_dir = ai_cfg.get("special_instructions", "").strip() if use_global_dir else ""
    custom_dir = ai_cfg.get("custom_instructions", "").strip()
    combined_special = "\n\n".join(filter(bool, [global_dir, custom_dir]))
    special_instructions_block = f"\n### SPECIAL INSTRUCTIONS ###\n{combined_special}\n" if combined_special else ""

    enable_safety = ai_cfg.get("enable_safety_instructions", True)
    use_global_safe = ai_cfg.get("use_global_safety_instructions", True)
    global_safe = ai_cfg.get("safety_instructions", "").strip() if use_global_safe else ""
    safety_instructions_block = f"\n### SAFETY & CONTEXT DISCLAIMER ###\n{global_safe}\n" if global_safe and enable_safety else ""

    send_notes_to_ai = ai_cfg.get("send_notes_to_ai", False)
    user_notes = ai_cfg.get("user_notes", "").strip()
    context_notes_block = f"\n### CONTEXT & NOTES ###\n{user_notes}\n" if (send_notes_to_ai and user_notes) else ""

    user_profile_block = _build_user_profile_block(
        user_id=user_id,
        is_incognito=is_incognito,
        is_tag_allowed=_is_tag_allowed_in_prompt,
    )

    local_model_rules = ""
    effective_backend_type = backend_config.get("backend_type", "cloud") if backend_config else "cloud"
    if effective_backend_type in ("ollama", "kobold", "local", "llama_cpp"):
        if send_tools:
            local_model_rules = (
                "3. TOOL CALLING: You have access to tools via native function calling. "
                "When the user explicitly requests an action, invoke the appropriate tool.\n"
                "4. REASONING: If you need to think or plan your actions, use <think> tags. "
                "Do NOT output your thought process as part of the conversational response text.\n"
            )
        else:
            local_model_rules = (
                "3. REASONING: If you need to think, use <think> tags. "
                "Do NOT output your thought process as part of the conversational response text.\n"
            )

    return {
        "identity_rules": identity_rules,
        "file_manager_rules": file_manager_rules,
        "force_clause": force_clause,
        "netsearch_protocol": netsearch_protocol,
        "plugin_guidelines": plugin_guidelines,
        "media_formatting_rules": media_formatting_rules,
        "special_instructions_block": special_instructions_block,
        "safety_instructions_block": safety_instructions_block,
        "context_notes_block": context_notes_block,
        "user_profile_block": user_profile_block,
        "local_model_rules": local_model_rules,
    }

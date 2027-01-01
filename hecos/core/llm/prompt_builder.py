"""
PromptBuilder facade & system prompt orchestrator.
Delegates domain sections to `hecos.core.llm.prompting` while preserving the full public API.
"""

from __future__ import annotations

from hecos.core.llm.prompting import (
    CORE_DIR,
    HECOS_DIR as _HECOS_DIR,
    PERSONAS_DIR,
    REGISTRY_PATH,
    build_closing_identity_block,
    build_rules,
    build_vision_note,
    inject_vision_avatars,
    is_image_gen_plugin_active as _is_image_gen_plugin_active,
    load_capabilities,
    load_memory_context,
    load_personality,
    load_playbook_chat_context,
    load_slash_commands_catalog,
    resolve_personality_name,
)
from hecos.core.llm.routing_manager import RoutingManager
from hecos.core.logging import logger


class PromptBuilder:
    """Handles assembling the LLM system prompt from modular prompting subsystems."""

    @staticmethod
    def build_system_prompt(user_text, images, config, user_id, session_id, backend_config):
        """Build the full system prompt for a single chat or agent turn."""
        is_incognito = False
        try:
            from hecos.core.privacy import privacy_manager
            is_incognito = bool(privacy_manager.is_session_incognito(session_id))
        except Exception:
            is_incognito = False

        PromptBuilder._inject_vision_avatars(
            user_text, images, config, user_id, backend_config, is_incognito=is_incognito
        )

        personality_name = resolve_personality_name(config)

        pctrl = config.get("payload_control") or {}
        send_personality = pctrl.get("send_personality", True)
        send_memory = pctrl.get("send_memory", True)
        send_tools = pctrl.get("send_tools", True)
        send_slash = pctrl.get("send_slash_commands", True)
        if config.get("disable_tools", False):
            send_tools = False
            send_slash = False

        if send_personality:
            personality_prompt, visual_identity_block, display_name, v_desc = PromptBuilder._load_personality(personality_name)
        else:
            personality_prompt = "You are Hecos, a helpful, precise, and objective AI assistant."
            visual_identity_block = ""
            display_name = "Hecos"
            v_desc = ""
            logger.info("[PromptBuilder] PayloadControl: Personality injection DISABLED.")

        if send_memory:
            memory_context, self_awareness, history_block, rag_context_block = PromptBuilder._load_memory_context(
                config,
                personality_name,
                user_id,
                session_id,
                user_text,
                display_name=display_name,
                backend_config=backend_config,
                is_incognito=is_incognito,
            )
        else:
            memory_context = ""
            self_awareness = ""
            history_block = ""
            rag_context_block = ""
            if backend_config is not None and isinstance(backend_config, dict):
                backend_config["history_turns"] = []
            logger.info("[PromptBuilder] PayloadControl: Memory and History injection DISABLED.")

        if send_tools:
            capabilities = PromptBuilder._load_capabilities(config=config)
        elif send_slash:
            capabilities = load_slash_commands_catalog(config=config)
            logger.info("[PromptBuilder] PayloadControl: Native JSON Tools DISABLED; using compact Direct Slash Commands catalog.")
        else:
            capabilities = ""
            logger.info("[PromptBuilder] PayloadControl: Capabilities, Tool protocols, and Slash Commands DISABLED.")

        # Inject active turn session_id non-destructively so rules/action-plan resolution stays decoupled
        rules_cfg = dict(config) if isinstance(config, dict) else {}
        if session_id is not None and "_turn_session_id" not in rules_cfg:
            rules_cfg["_turn_session_id"] = session_id

        rules = PromptBuilder._build_rules(
            rules_cfg, user_id, backend_config, send_tools=send_tools, is_incognito=is_incognito
        )
        vision_note = PromptBuilder._build_vision_note(images)

        is_presenter = config.get("is_presenter", False) or (config.get("ai") or {}).get("skip_chat_playbook", False)
        playbook_mission_block, playbook_chat_block, personality_prompt, visual_identity_block = load_playbook_chat_context(
            user_text=user_text,
            config=config,
            session_id=session_id,
            personality_name=personality_name,
            personality_prompt=personality_prompt,
            visual_identity_block=visual_identity_block,
        )

        closing_identity_block = build_closing_identity_block(
            send_personality=send_personality,
            personality_name=personality_name,
            display_name=display_name,
            v_desc=v_desc,
            is_presenter=is_presenter,
        )

        capabilities_block = f"{capabilities}\n" if capabilities else ""
        history_str = f"{history_block}\n" if history_block else ""

        if is_presenter:
            operative_rule_tools = (
                "2. OBSERVER RULE: You are a commentary observer. Do NOT use slash commands, generate images, or execute any tool. "
                "Provide ONLY text commentary in 1-2 sentences.\n"
            )
        else:
            if send_tools:
                slash_note = (
                    ""
                    if send_slash
                    else " Direct slash commands (/) are DISABLED for this session; use native JSON tool calls only."
                )
                operative_rule_tools = (
                    "2. IMPORTANT: Check [ACTIVE PROTOCOLS] before offering a service. If a specific protocol (like IMAGE_GEN, WEB, etc.) is NOT listed in the section above, YOU DO NOT HAVE THAT ABILITY. Do NOT offer to generate images, search the web, or perform other plugin actions if they are not active."
                    f"{slash_note}\n"
                )
            elif send_slash:
                operative_rule_tools = (
                    "2. DIRECT SLASH COMMANDS: Native JSON function calling schemas are disabled for this session. "
                    "Invoke active modules using ONLY the commands listed in [DIRECT SLASH COMMANDS] above (one command per line) when requested by the user.\n"
                )
            else:
                operative_rule_tools = (
                    "2. PURE CHAT MODE: All tools and direct slash commands are disabled for this session. "
                    "Answer conversationally in plain text; do NOT claim to execute actions, generate images, or search the web.\n"
                )

        system_prompt = (
            f"{playbook_mission_block}"
            f"{personality_prompt}\n"
            f"{visual_identity_block}"
            f"{memory_context}\n"
            f"{history_str}"
            f"{rag_context_block}"
            f"{self_awareness}\n"
            f"{capabilities_block}"
            "### OPERATIVE RULES ###\n"
            "1. Be consistent with your personality.\n"
            f"{operative_rule_tools}"
            f"{rules['local_model_rules']}\n"
            f"{rules['identity_rules']}"
            f"{rules['file_manager_rules']}"
            f"{rules['force_clause']}"
            f"{rules['netsearch_protocol']}"
            f"{rules['plugin_guidelines']}"
            f"{rules['media_formatting_rules']}"
            f"{RoutingManager.get_dynamic_instructions(config)}"
            f"{rules['safety_instructions_block']}"
            f"{closing_identity_block}"
            f"{rules['context_notes_block']}"
            f"{rules['user_profile_block']}"
            f"{rules['special_instructions_block']}"
            f"{playbook_chat_block}"
            f"{vision_note}"
        )

        logger.debug("PromptBuilder", f"System prompt created: {len(system_prompt)} characters")
        return system_prompt

    @staticmethod
    def _inject_vision_avatars(user_text, images, config, user_id, backend_config=None, is_incognito=False):
        inject_vision_avatars(user_text, images, config, user_id, backend_config=backend_config, is_incognito=is_incognito)

    @staticmethod
    def _load_personality(personality_name):
        return load_personality(personality_name)

    @staticmethod
    def _load_memory_context(
        config,
        personality_name,
        user_id,
        session_id,
        user_text,
        display_name=None,
        backend_config=None,
        is_incognito=False,
    ):
        return load_memory_context(
            config,
            personality_name,
            user_id,
            session_id,
            user_text,
            display_name=display_name,
            backend_config=backend_config,
            is_incognito=is_incognito,
        )

    @staticmethod
    def _load_capabilities(config=None):
        return load_capabilities(config=config)

    @staticmethod
    def _build_rules(config, user_id, backend_config, send_tools=True, is_incognito=False):
        return build_rules(config, user_id, backend_config, send_tools=send_tools, is_incognito=is_incognito)

    @staticmethod
    def _build_vision_note(images):
        return build_vision_note(images)


__all__ = [
    "PromptBuilder",
    "_is_image_gen_plugin_active",
    "REGISTRY_PATH",
    "PERSONAS_DIR",
    "CORE_DIR",
    "_HECOS_DIR",
]

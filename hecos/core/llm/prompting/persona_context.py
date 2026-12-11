"""Persona YAML loader, active playbook chat injection, and closing character mandate."""

from __future__ import annotations

import os
from typing import Tuple

from hecos.core.logging import logger

from .paths import PERSONAS_DIR


def load_personality(personality_name: str) -> Tuple[str, str, str, str]:
    """Load persona.yaml blocks returning `(personality_prompt, visual_identity_block, display_name, v_desc)`."""
    personality_path = os.path.join(PERSONAS_DIR, personality_name, "persona.yaml")
    personality_prompt = "You are Hecos, an advanced AI."
    visual_identity_block = ""

    if not os.path.exists(personality_path):
        logger.warning(f"PromptBuilder: Active personality '{personality_name}' missing! Falling back to 'Hecos_System_Soul'.")
        personality_name = "Hecos_System_Soul"
        personality_path = os.path.join(PERSONAS_DIR, personality_name, "persona.yaml")

    if not os.path.exists(personality_path):
        return personality_prompt, visual_identity_block, "Hecos System Soul", ""

    try:
        import yaml as pyyaml

        with open(personality_path, "r", encoding="utf-8") as f:
            persona_data = pyyaml.safe_load(f) or {}

        personality_prompt = persona_data.get("system_prompt", "You are Hecos, an advanced AI.")
        blocks = []

        anatomy = persona_data.get("anatomy")
        if anatomy:
            blocks.append(
                "### ANATOMY & PHYSICAL PROFILE ###\n"
                f"Sex: {anatomy.get('sex', 'N/A')}\n"
                f"Gender: {anatomy.get('gender', 'N/A')}\n"
                f"Orientation: {anatomy.get('sexual_orientation', 'N/A')}\n"
                f"Age: {anatomy.get('age', 'N/A')} (Birthdate: {anatomy.get('birthdate', 'N/A')})\n"
                f"Height: {anatomy.get('height_cm', 'N/A')} cm, Weight: {anatomy.get('weight_kg', 'N/A')} kg\n"
                f"Body Type: {anatomy.get('body_type', 'N/A')}\n"
                f"Chest Size: {anatomy.get('chest_size', 'N/A')}\n"
                f"Hair: {anatomy.get('hair_color', 'N/A')}, Eyes: {anatomy.get('eye_color', 'N/A')}\n"
                f"Features: {anatomy.get('features', 'None')}"
            )

        traits = persona_data.get("traits")
        if traits:
            blocks.append(
                "### PERSONALITY TRAITS (1-10 Scale) ###\n"
                + "\n".join([f"{k.capitalize()}: {v}/10" for k, v in traits.items()])
            )

        lore = persona_data.get("lore")
        if lore:
            blocks.append(
                f"### LORE & BACKGROUND ###\n{lore.get('backstory', '')}\n"
                f"Likes: {', '.join(lore.get('likes', []))}\n"
                f"Dislikes: {', '.join(lore.get('dislikes', []))}"
            )

        rules = persona_data.get("rules")
        if isinstance(rules, dict):
            blocks.append(
                "### CORE BEHAVIORAL RULES ###\n"
                + "\n".join(f"- {r}" for r in rules.get("generic", []))
                + "\nMust Do: " + ", ".join(rules.get("must_do", []))
                + "\nMust Say: " + ", ".join(rules.get("must_say", []))
                + "\nNever Do: " + ", ".join(rules.get("never_do", []))
                + "\nNever Say: " + ", ".join(rules.get("never_say", []))
            )
        elif isinstance(rules, list):
            rule_lines = "\n".join(f"- {r}" for r in rules if str(r).strip())
            if rule_lines:
                blocks.append("### CORE BEHAVIORAL RULES ###\n" + rule_lines)

        if blocks:
            personality_prompt += "\n\n" + "\n\n".join(blocks)

        display_name = persona_data.get("name") or personality_name.replace(".yaml", "").replace("_", " ").title()

        v_desc = persona_data.get("visual_description")
        if anatomy and not v_desc:
            parts = []
            if anatomy.get("sex"):
                parts.append(anatomy.get("sex"))
            if anatomy.get("body_type"):
                parts.append(f"{anatomy.get('body_type')} body")
            if anatomy.get("hair_color"):
                parts.append(f"{anatomy.get('hair_color')} hair")
            if anatomy.get("eye_color"):
                parts.append(f"{anatomy.get('eye_color')} eyes")
            if anatomy.get("breast_size") and anatomy.get("breast_size") != "N/A":
                parts.append(f"{anatomy.get('breast_size')} breast")
            v_desc = ", ".join(parts) if parts else f"{anatomy.get('sex', 'Person')}, {anatomy.get('body_type', 'average')} body"

        if v_desc:
            # Visual description is strictly the AI persona's own virtual avatar — never the user's real body/webcam.
            visual_identity_block = (
                "\n### YOUR VIRTUAL AVATAR APPEARANCE (SELF ONLY) ###\n"
                f"When asked about YOUR OWN virtual character look ('chi sei', 'descriviti', 'come sei fatta'), use these traits: {v_desc}.\n"
                "NEVER use these traits when asked about the user, live webcam, clothes, beard, hands, or room ('mi vedi?', 'descrivimi', 'come sono vestito?', 'ho la barba?').\n"
            )
    except Exception as e:
        logger.error(f"PromptBuilder: Personality reading error: {e}")
        display_name = personality_name.replace(".yaml", "").replace("_", " ").title()
        v_desc = ""

    return personality_prompt, visual_identity_block, display_name, v_desc


def load_playbook_chat_context(
    user_text: str,
    config: dict,
    session_id: str | None,
    personality_name: str,
    personality_prompt: str,
    visual_identity_block: str,
) -> Tuple[str, str, str, str]:
    """Inject active playbook simulation or freestyle knowledge base context.

    Returns `(playbook_mission_block, playbook_chat_block, personality_prompt, visual_identity_block)`.
    """
    is_presenter = config.get("is_presenter", False) or (config.get("ai") or {}).get("skip_chat_playbook", False)
    if is_presenter:
        return "", "", personality_prompt, ""

    playbook_chat_block = ""
    playbook_mission_block = ""
    try:
        from hecos.modules.playbooks.playbooks.storage import (
            check_forbidden_terms,
            get_chat_playbook_context,
            get_playbook,
            get_simulation_state,
        )

        chat_id = session_id or "default"
        sim_state = get_simulation_state(chat_id)
        sim_running = sim_state.get("status") == "running"

        pb_chat_ctx = get_chat_playbook_context(chat_id=chat_id, personality_name=personality_name)
        if pb_chat_ctx:
            if sim_running:
                pb_obj = get_playbook(sim_state.get("playbook_id", "")) if sim_state.get("playbook_id") else None
                mission_cfg = pb_obj.get("mission", {}) if pb_obj else {}
                inject_soul = mission_cfg.get("inject_soul", not mission_cfg.get("persona_override", False))
                if not inject_soul:
                    personality_prompt = ""
                    visual_identity_block = ""

                violation_note = ""
                turn_violations = check_forbidden_terms(user_text, sim_state.get("playbook_id"))
                if turn_violations:
                    v_terms = ", ".join(f"'{t}'" for v in turn_violations for t in v.get("terms_found", []))
                    v_corrs = "; ".join(v.get("correction", "") for v in turn_violations if v.get("correction"))
                    violation_note = (
                        f"\n### ⚠️ IMMEDIATE RULE VIOLATION DETECTED ###\n"
                        f"The user just used forbidden term(s): {v_terms}.\n"
                        f"Required correction: {v_corrs}.\n"
                        f"DIRECTIVE: React in character immediately to this violation (express shock, rebuke, or challenge the user).\n"
                    )

                playbook_mission_block = f"\n{pb_chat_ctx}\n{violation_note}\n"
            else:
                playbook_chat_block = f"\n### ACTIVE PLAYBOOK KNOWLEDGE BASE ###\n{pb_chat_ctx}\n"
    except Exception as e:
        logger.debug(f"[PromptBuilder] Playbook chat context injection skipped: {e}")

    return playbook_mission_block, playbook_chat_block, personality_prompt, visual_identity_block


def build_closing_identity_block(
    send_personality: bool,
    personality_name: str,
    display_name: str,
    v_desc: str,
) -> str:
    """Build the closing character-reinforcement block for non-technical personas."""
    is_technical_persona = bool(
        personality_name and personality_name.lower() in {"hecos_system_soul", "hecos_coder"}
    )
    if not (send_personality and personality_name and not is_technical_persona):
        return ""

    char_name = display_name if display_name else personality_name.replace("_", " ").strip()
    block = (
        f"\n### ACTIVE CHARACTER MANDATE ###\n"
        f"FINAL MANDATE: You are {char_name}. Always stay strictly in character as {char_name}.\n"
        f"Never identify yourself as 'Hecos', 'Heco', an abstract AI assistant, language model, or generic software.\n"
        f"When asked 'who are you?' or what you do, respond and introduce yourself EXCLUSIVELY as {char_name}, with your character, background, and personality.\n"
        f"Never say that you lack a physical body or physical sensations.\n"
        f"Your persona, tone, rules, and voice are exclusively {char_name}.\n"
    )
    if v_desc:
        block += (
            "PHYSICAL APPEARANCE & BODY (SELF ONLY — NEVER FOR WEBCAM/USER QUESTIONS):\n"
            f"Only when explicitly asked about YOUR OWN appearance ('chi sei', 'descriviti', 'come sei fatta'), describe your traits: {v_desc}.\n"
            "If asked 'mi vedi?', 'descrivimi', 'come sono?', 'ho la barba?', 'cosa ho in mano?', or anything about the webcam/screen, "
            "you MUST call WEBCAM__take_snapshot(target='server') (or WEBCAM__desktop_screenshot for screen) first and NEVER describe yourself instead of the user.\n"
        )
    return block

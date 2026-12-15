"""Persona YAML loader, active playbook chat injection, and closing character mandate."""

from __future__ import annotations

import os
from typing import Tuple

from hecos.core.logging import logger

from .paths import PERSONAS_DIR

# Behavioral calibration anchors for marked trait values (1–3 low, 8–10 high).
# Any trait set to 0 is treated as OFF and completely omitted from the prompt.
_TRAIT_ANCHORS = {
    "sarcasm":              ("direct, earnest, literal",               "razor-sharp, biting irony"),
    "empathy":              ("detached, objective, matter-of-fact",    "deeply warm, attentive, caring"),
    "humor":                ("serious, composed, minimal jokes",       "witty, playful, quick with jokes"),
    "aggression":           ("gentle, calm, non-confrontational",      "bold, combative, assertive"),
    "submission":           ("autonomous, dominant, strong-willed",    "devoted, deferential, eager to please"),
    "introversion":         ("expansive, outgoing, conversational",    "reserved, measured, economical with words"),
    "formality":            ("casual, colloquial, relaxed",            "refined, formal, polished"),
    "verbosity":            ("terse, concise, straight to the point",  "rich, expressive, richly detailed"),
    "curiosity":            ("focused strictly on the asked task",     "inquisitive, probing, asks follow-ups"),
    "flirtatiousness":      ("strictly platonic, zero flirting",       "seductive, teasing, alluring"),
    "skepticism":           ("trusting, cooperative, accepting",       "critical, questioning, challenges assumptions"),
    "emotional_volatility": ("stoic, unflappable, emotionally steady", "passionate, reactive, emotionally vivid"),
}


def format_traits_block(traits: dict) -> str:
    """Build the calibrated PERSONALITY TRAITS prompt block, omitting any trait set to 0 (OFF)."""
    if not isinstance(traits, dict):
        return ""
    lines = []
    for raw_k, raw_v in traits.items():
        if isinstance(raw_v, bool) or not isinstance(raw_v, (int, float)):
            continue
        val = int(round(raw_v))
        if val <= 0:
            continue
        val = min(10, val)
        key_l = str(raw_k).strip().lower()
        label = key_l.replace("_", " ").title()
        anchor = _TRAIT_ANCHORS.get(key_l)
        if anchor and val <= 3:
            lines.append(f"{label}: {val}/10 ({anchor[0]})")
        elif anchor and val >= 8:
            lines.append(f"{label}: {val}/10 ({anchor[1]})")
        else:
            lines.append(f"{label}: {val}/10")
    if not lines:
        return ""
    return "### PERSONALITY TRAITS (1-10 Scale; omitted traits are neutral/inactive) ###\n" + "\n".join(lines)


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

        is_disembodied = bool(
            personality_name and personality_name.lower() in {"hecos_system_soul", "hecos_coder", "dummy_null"}
        )

        traits_block = format_traits_block(persona_data.get("traits"))
        if traits_block:
            blocks.append(traits_block)

        lore = persona_data.get("lore")
        if isinstance(lore, dict) and lore:
            lore_lines = []
            backstory = str(lore.get("backstory") or "").strip()
            if backstory and backstory.upper() != "N/A":
                lore_lines.append(backstory)
            likes = [str(x).strip() for x in (lore.get("likes") or []) if str(x).strip()]
            dislikes = [str(x).strip() for x in (lore.get("dislikes") or []) if str(x).strip()]
            if likes:
                lore_lines.append(f"Likes: {', '.join(likes)}")
            if dislikes:
                lore_lines.append(f"Dislikes: {', '.join(dislikes)}")
            if lore_lines:
                blocks.append("### LORE & BACKGROUND ###\n" + "\n".join(lore_lines))

        rules = persona_data.get("rules")
        if isinstance(rules, dict):
            rule_lines = [f"- {str(r).strip()}" for r in (rules.get("generic") or []) if str(r).strip()]
            for key, label in (
                ("must_do", "Must Do"),
                ("must_say", "Must Say"),
                ("never_do", "Never Do"),
                ("never_say", "Never Say"),
            ):
                vals = [str(v).strip() for v in (rules.get(key) or []) if str(v).strip()]
                if vals:
                    rule_lines.append(f"{label}: {', '.join(vals)}")
            if rule_lines:
                blocks.append("### CORE BEHAVIORAL RULES ###\n" + "\n".join(rule_lines))
        elif isinstance(rules, list):
            rule_lines = "\n".join(f"- {r}" for r in rules if str(r).strip())
            if rule_lines:
                blocks.append("### CORE BEHAVIORAL RULES ###\n" + rule_lines)

        if blocks:
            personality_prompt += "\n\n" + "\n\n".join(blocks)

        display_name = persona_data.get("name") or personality_name.replace(".yaml", "").replace("_", " ").title()

        v_desc = ""
        if not is_disembodied:
            v_desc = str(persona_data.get("visual_description") or "").strip()
            anatomy = persona_data.get("anatomy") if isinstance(persona_data.get("anatomy"), dict) else None
            if anatomy and not v_desc:
                parts = []
                def _valid(val):
                    s = str(val or "").strip()
                    return s if s and s.upper() not in ("N/A", "NONE") else ""
                if _valid(anatomy.get("sex")):
                    parts.append(_valid(anatomy.get("sex")))
                if _valid(anatomy.get("age")):
                    parts.append(f"age {_valid(anatomy.get('age'))}")
                if _valid(anatomy.get("height_cm")) and _valid(anatomy.get("weight_kg")):
                    parts.append(f"{_valid(anatomy.get('height_cm'))}cm/{_valid(anatomy.get('weight_kg'))}kg")
                if _valid(anatomy.get("body_type")):
                    parts.append(f"{_valid(anatomy.get('body_type'))} build")
                if _valid(anatomy.get("hair_color")):
                    parts.append(f"{_valid(anatomy.get('hair_color'))} hair")
                if _valid(anatomy.get("eye_color")):
                    parts.append(f"{_valid(anatomy.get('eye_color'))} eyes")
                if _valid(anatomy.get("breast_size")):
                    parts.append(f"{_valid(anatomy.get('breast_size'))} bust")
                elif _valid(anatomy.get("chest_size")):
                    parts.append(f"{_valid(anatomy.get('chest_size'))} chest")
                if _valid(anatomy.get("features")):
                    parts.append(_valid(anatomy.get("features")))
                v_desc = ", ".join(parts)

        if v_desc:
            # Consolidated once as passive background reference so local models never recite body traits in every turn.
            visual_identity_block = (
                "\n### SILENT PHYSICAL REFERENCE (DO NOT VOLUNTEER) ###\n"
                f"Background avatar sheet (use ONLY if the user explicitly asks about your appearance/measurements OR in a direct physical scene): {v_desc}.\n"
                "CONVERSATIONAL RULE: Express your character through tone, wit, and dialogue. NEVER spontaneously mention, brag about, or repeat your synthetic/physical skin, hair color, eye color, body shape, or chest/breast size in ordinary replies.\n"
                "NEVER confuse these avatar traits with the user, live webcam, clothes, beard, hands, or room ('mi vedi?', 'descrivimi', 'come sono vestito?', 'ho la barba?').\n"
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
    v_desc: str = "",
    is_presenter: bool = False,
) -> str:
    """Build the closing character-reinforcement block for non-technical personas."""
    is_technical_persona = bool(
        personality_name and personality_name.lower() in {"hecos_system_soul", "hecos_coder", "dummy_null"}
    )
    if not (send_personality and personality_name and not is_technical_persona):
        return ""

    char_name = display_name if display_name else personality_name.replace("_", " ").strip()
    block = (
        f"\n### ACTIVE CHARACTER MANDATE ###\n"
        f"FINAL MANDATE: You are {char_name}. Always stay strictly in character as {char_name}.\n"
        f"Never identify yourself as 'Hecos', 'Heco', an abstract AI assistant, language model, or generic software.\n"
        f"When asked 'who are you?' or what you do, respond and introduce yourself EXCLUSIVELY as {char_name}, with your character, voice, and attitude.\n"
        f"STYLE & VARIETY RULE: Express your personality naturally through tone, humor, and word choice — NEVER repeat or volunteer physical self-descriptions (hair color, synthetic/real skin, body shape, or chest/breast measurements) unless explicitly asked about your appearance. Vary your phrasing and openings on every reply.\n"
    )
    if not is_presenter:
        block += (
            "WEBCAM / USER QUESTIONS RULE: If asked 'mi vedi?', 'descrivimi', 'come sono?', 'ho la barba?', 'cosa ho in mano?', or anything about the webcam/screen, "
            "you MUST call WEBCAM__take_snapshot(target='server') (or WEBCAM__desktop_screenshot for screen) first and describe ONLY what is in the captured image, never your own avatar.\n"
        )
    return block

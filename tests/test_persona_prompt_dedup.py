"""
Regression tests verifying that PromptBuilder and persona_context inject physical
appearance traits at most once as a passive silent reference, skip leftover anatomy
on disembodied personas, suppress avatar anatomy in presenter/proactive mode, and
include explicit anti-repetition / anti-self-description rules across all Souls.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.core.llm.prompt_builder import PromptBuilder
from hecos.core.llm.prompting.persona_context import (
    build_closing_identity_block,
    load_personality,
)


def test_load_personality_consolidates_physical_profile_to_single_silent_block():
    for persona_id, expected_trait in (
        ("Urania_9800", "34D"),
        ("motoko_kusanagi", "Quarta"),
        ("nova_x-01", "Quarta"),
        ("atlas_man", "Muscular"),
    ):
        personality_prompt, visual_block, display_name, v_desc = load_personality(persona_id)
        assert display_name
        assert v_desc
        # No separate legacy ANATOMY dump inside personality_prompt
        assert "### ANATOMY & PHYSICAL PROFILE ###" not in personality_prompt
        # Visual block appears once as passive background reference with do-not-volunteer guidance
        assert "### SILENT PHYSICAL REFERENCE (DO NOT VOLUNTEER) ###" in visual_block
        assert "NEVER spontaneously mention" in visual_block
        assert expected_trait in visual_block
        # Closing mandate must NOT repeat v_desc or physical traits
        closing = build_closing_identity_block(
            send_personality=True,
            personality_name=persona_id,
            display_name=display_name,
            v_desc=v_desc,
            is_presenter=False,
        )
        assert "STYLE & VARIETY RULE" in closing
        assert expected_trait not in closing
        assert "Turquoise hair" not in closing
        assert "lack a physical body" not in closing


def test_disembodied_personas_ignore_template_anatomy():
    for persona_id in ("Hecos_System_Soul", "Hecos_Coder", "dummy_null"):
        personality_prompt, visual_block, _, v_desc = load_personality(persona_id)
        assert "### ANATOMY & PHYSICAL PROFILE ###" not in personality_prompt
        assert visual_block == ""
        assert v_desc == ""


def test_presenter_and_proactive_mode_omit_anatomy_and_webcam_rules():
    cfg = {
        "ai": {"active_personality": "Urania_9800", "skip_chat_playbook": True},
        "is_presenter": True,
        "disable_tools": True,
        "payload_control": {"send_personality": True, "send_memory": False, "send_tools": False},
        "cognition": {"include_identity_context": False, "include_self_awareness": False},
    }
    sp = PromptBuilder.build_system_prompt(
        "Live system event", [], cfg, "admin", None, {"backend_type": "ollama"}
    )
    assert "### SILENT PHYSICAL REFERENCE" not in sp
    assert "34D" not in sp
    assert len(re.findall(r"Turquoise", sp, re.IGNORECASE)) == 0
    assert "WEBCAM__take_snapshot" not in sp
    assert "STYLE & VARIETY RULE" in sp

"""
hecos/core/vision_core/scene/live_spoken_memory.py
Separate conversational RAM memory formatter for Continuous Live Vision.
Tracks recent lines ACTUALLY spoken/emitted (`comment_text`) — completely
decoupled from `scene_summary` — and renders them with a user-visible,
user-editable anti-repetition & conversation-progression directive.
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

DEFAULT_LIVE_SPOKEN_MEMORY_PROMPT = (
    "These are the exact lines you ALREADY said out loud to the user.\n"
    "1. NEVER repeat, echo, or paraphrase any of them, and NEVER reuse their opening words or sentence template "
    "(e.g. do NOT keep starting with 'Guarda come...', 'Ecco...', or repeating the same hand/sleeve/mouse detail).\n"
    "2. If the scene is similar to before, advance the conversation naturally like a real person in character: "
    "react to the user's mood, intent, or gesture, ask a sharp/playful follow-up question, or bring a genuinely fresh angle.\n"
    "3. If you genuinely have nothing new or interesting to add right now, set `should_comment` to false "
    "and `comment_text` to an empty string."
)

DEFAULT_COMMENTARY_MODE_PROMPTS: Dict[str, str] = {
    "selective": (
        "Set `should_comment` to true whenever there is something genuinely fresh, interesting, social, or actionable "
        "a real friend/companion in the room would naturally comment on now (e.g. holding up or using a new item, "
        "waving/gesturing, outfit or state-of-dress change -> appearance, starting a meal/snack -> eating, pet appearing, "
        "new person arriving -> person_entered, clear new activity, or safety alert).\n"
        "Set `should_comment` to false if the scene is essentially a continuation of what was just observed."
    ),
    "continuous": (
        "Act like a real attentive companion watching the webcam live. Re-inspect the ENTIRE frame fresh "
        "(do NOT blindly copy previous wording or obsess over the same static posture/mouse/sleeve details). "
        "Set `should_comment` to true whenever you can contribute a genuinely fresh, engaging comment, reaction to a gesture, "
        "held object, expression/mood shift, clothing/state-of-dress change (use category `appearance`), or new activity worth talking about. "
        "Set `should_comment` to false if nothing meaningfully new is happening beyond what you already said."
    ),
    "silent_context": (
        "Set `should_comment` to false unless there is a critical safety alert (`category: alert`). "
        "Focus on producing an accurate `scene_summary` for live background context."
    ),
}


def resolve_commentary_mode_prompt(commentary_mode: str = "selective", custom_override: str = "") -> str:
    """Return user-supplied commentary directive if set, otherwise the default for the active mode."""
    ov = str(custom_override or "").strip()
    if ov:
        return ov
    mode = str(commentary_mode or "selective").strip().lower()
    return DEFAULT_COMMENTARY_MODE_PROMPTS.get(mode, DEFAULT_COMMENTARY_MODE_PROMPTS["selective"])


def format_spoken_memory_block(
    recent_spoken: Sequence[Dict[str, Any]] | None,
    *,
    now_ts: float,
    window: int = 5,
    prompt_enabled: bool = True,
    custom_prompt: str = "",
) -> str:
    """Format recently spoken lines plus the user-configurable conversational directive."""
    win = max(0, min(12, int(window if window is not None else 5)))
    if win <= 0 or not recent_spoken:
        return ""

    items = [it for it in list(recent_spoken)[-win:] if str(it.get("text") or "").strip()]
    if not items:
        return ""

    lines = ["\nRECENT LINES YOU ALREADY SAID OUT LOUD (conversational memory):"]
    for it in items:
        age = max(1, int(now_ts - float(it.get("ts") or now_ts)))
        cat = str(it.get("category") or "").strip()
        cat_tag = f" [{cat}]" if cat else ""
        lines.append(f'- ({age}s ago){cat_tag} "{str(it["text"]).strip()}"')

    if prompt_enabled:
        directive = str(custom_prompt or "").strip() or DEFAULT_LIVE_SPOKEN_MEMORY_PROMPT
        lines.append(directive)

    return "\n".join(lines) + "\n"

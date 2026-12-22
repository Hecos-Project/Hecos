"""
hecos/core/vision_core/instant_read/prompt_builder.py
Prompt builder for Instant Optical Read: sharp, concise VLM instructions for
immediately reading visible text, labels, screens, or objects in the user's
spoken language and clean plain-text prose suitable for instant TTS playback.
"""
from __future__ import annotations

from hecos.core.proactive.generation.language_resolver import get_language_display_name

_MODE_DIRECTIVES = {
    "ocr_text": (
        "Prioritize reading verbatim any visible text, labels, packaging, numbers, "
        "codes, receipts, or screen contents shown toward the camera. "
        "Quote key words/numbers accurately; if no legible text appears, briefly say so "
        "and mention what is visible."
    ),
    "object_detail": (
        "Identify the main object, tool, item, or scene held up or positioned in the "
        "foreground right now (name, color, material, visible brand/details, and state). "
        "Ignore irrelevant distant room clutter unless relevant."
    ),
    "auto": (
        "Look at what the user is showing or focusing on in the foreground right now. "
        "If legible text, a label, product packaging, document, or screen is visible, "
        "read the essential text clearly and accurately; otherwise describe the foreground "
        "object, person, or action directly."
    ),
}


def build_instant_read_prompt(
    *,
    focus_mode: str = "auto",
    language_code: str = "en",
    custom_prompt: str = "",
) -> str:
    """Build a concise prompt for Stage-1 optical inspection."""
    mode = str(focus_mode or "auto").strip().lower()
    directive = _MODE_DIRECTIVES.get(mode, _MODE_DIRECTIVES["auto"])
    lang_name = get_language_display_name(language_code)

    parts = [
        f"Respond in natural spoken {lang_name} in 1 to 3 concise sentences.",
        directive,
        "Spatial perspective: this is an unmirrored front-facing camera looking at the person — "
        "the LEFT side of the image is the person's RIGHT hand/side, and the RIGHT side of the image is their LEFT hand/side.",
        "Reply ONLY with plain spoken prose — no markdown, no bullet points, no asterisks, no emojis.",
    ]
    extra = str(custom_prompt or "").strip()
    if extra:
        parts.append(f"Additional user preference: {extra}")
    return " ".join(parts)


_CHAT_MODE_DIRECTIVES = {
    "ocr_text": (
        "Read verbatim any visible text, labels, numbers, codes, or screen content "
        "I am showing you in this camera snapshot right now."
    ),
    "object_detail": (
        "Identify and describe the object, tool, or item I am showing you in this "
        "camera snapshot right now."
    ),
    "auto": (
        "Look at what I am showing you in this camera snapshot right now: read any "
        "legible text/label/screen if present, otherwise tell me clearly what you see."
    ),
}


def build_instant_chat_instruction(
    *,
    focus_mode: str = "auto",
    custom_prompt: str = "",
) -> str:
    """Build user-side prompt sent with the RAM snapshot through a real Hecos Chat turn."""
    mode = str(focus_mode or "auto").strip().lower()
    base = _CHAT_MODE_DIRECTIVES.get(mode, _CHAT_MODE_DIRECTIVES["auto"])
    extra = str(custom_prompt or "").strip()
    return f"{base} ({extra})" if extra else base

"""
hecos/core/proactive/generation/text_cleaner.py
Sanitizes raw LLM proactive outputs for crisp voice synthesis and toast display.
"""
from __future__ import annotations

import re
from typing import Optional


def clean_proactive_text(text: str, *, max_sentences: Optional[int] = None) -> str:
    """
    Remove internal reasoning tags (<think>), Persona roleplay handshake tokens
    (SYNCHRONIZED), markdown wrappers, and redundant whitespace before speaking.
    When `max_sentences` is given, keep complete sentences up to that limit and
    avoid returning mid-word truncated fragments.
    """
    if not text:
        return ""
    cleaned = re.sub(r"<think>.*?</think>", "", str(text), flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"</?think>", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^\s*['\"]?SYNCHRONIZED['\"]?[\s:,\-—\.\n]*", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.replace("**", "").replace("__", "").replace("`", "")
    # Collapse multi-line breaks into natural spoken pauses
    cleaned = re.sub(r"\s*\n+\s*", " ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = cleaned.strip().strip('"').strip()

    if not cleaned:
        return ""

    if max_sentences is not None and max_sentences > 0:
        # Split on sentence-ending punctuation followed by whitespace + uppercase/quote/digit
        parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-ÖØ-Þ0-9\"'«¡¿])", cleaned) if p.strip()]
        complete = [p for p in parts if p[-1] in ".!?"]
        if len(complete) >= max_sentences:
            return " ".join(complete[:max_sentences])
        if complete:
            # Drop trailing incomplete fragment if we already have at least one complete sentence
            return " ".join(complete)
        # Single incomplete fragment (hit token cap mid-word): trim trailing partial word cleanly
        if cleaned[-1] not in ".!?" and " " in cleaned:
            cleaned = cleaned.rsplit(" ", 1)[0].rstrip(",;:-—") + "."

    return cleaned

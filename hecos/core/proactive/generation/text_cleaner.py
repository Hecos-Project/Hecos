"""
hecos/core/proactive/generation/text_cleaner.py
Sanitizes raw LLM proactive outputs for crisp voice synthesis and toast display.
"""
from __future__ import annotations

import re


def clean_proactive_text(text: str) -> str:
    """
    Remove internal reasoning tags (<think>), Persona roleplay handshake tokens
    (SYNCHRONIZED), markdown wrappers, and redundant whitespace before speaking.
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
    return cleaned.strip().strip('"').strip()

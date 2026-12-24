"""
hecos/core/audio/perception/stt_corrections.py
Transparent, user-editable STT word/phrase replacement helper.
NO hardcoded word lists or hidden phonetic guesses: only rules explicitly configured
by the user in `ambient_perception.stt_corrections` (format: `wrong=right, ...`) are applied.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple


def parse_stt_corrections(raw: Any) -> List[Tuple[str, str]]:
    """
    Parse user-configured `wrong=right` (or `wrong->right`) comma/newline-separated rules.
    Returns ordered list of `(source_phrase, replacement_phrase)` pairs (longest source first).
    """
    if not raw:
        return []
    text = str(raw)
    pairs: List[Tuple[str, str]] = []
    for chunk in re.split(r"[,;\n]+", text):
        item = chunk.strip()
        if not item:
            continue
        if "->" in item:
            src, dst = item.split("->", 1)
        elif "=" in item:
            src, dst = item.split("=", 1)
        else:
            continue
        src_c = src.strip()
        dst_c = dst.strip()
        if src_c and dst_c and src_c.lower() != dst_c.lower():
            pairs.append((src_c, dst_c))
    pairs.sort(key=lambda p: len(p[0]), reverse=True)
    return pairs


def apply_stt_corrections(transcript: str, cfg: Dict[str, Any]) -> Tuple[str, List[str]]:
    """
    Apply ONLY explicit user-configured STT corrections when `stt_corrections_enabled` is True.
    Returns `(rewritten_text, list_of_applied_rule_labels)`.
    """
    clean = str(transcript or "")
    if not clean or not cfg.get("stt_corrections_enabled", True):
        return clean, []
    rules = parse_stt_corrections(cfg.get("stt_corrections", ""))
    if not rules:
        return clean, []

    applied: List[str] = []
    out = clean
    for src, dst in rules:
        pattern = re.compile(rf"(?<![\wà-öø-ÿ]){re.escape(src)}(?![\wà-öø-ÿ])", re.IGNORECASE)
        if pattern.search(out):
            out = pattern.sub(dst, out)
            applied.append(f"{src}->{dst}")
    return out, applied

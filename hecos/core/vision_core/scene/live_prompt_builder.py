"""
hecos/core/vision_core/scene/live_prompt_builder.py
Configurable VLM prompt builder for Continuous Live Vision.
Supports user-selectable commentary modes, modular observation focus tags,
custom focus instructions, configurable history window (anti-repetition),
extensible categories (including `appearance`), and optional persona-aware
single-pass spoken commentary output.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence

BUILTIN_LIVE_CATEGORIES: tuple[str, ...] = (
    "eating",
    "drinking",
    "pet",
    "object_shown",
    "gesture",
    "appearance",
    "activity_change",
    "person_entered",
    "environment",
    "alert",
    "none",
)

OBSERVATION_FOCUS_DIRECTIVES: Dict[str, str] = {
    "objects": "objects picked up, held, moved, or placed in view (e.g. mug, phone, remote, book, box, tools)",
    "gestures": "clear deliberate hand gestures (waving, thumbs up, peace sign, pointing, signaling)",
    "activity": "changes in what the person is doing (working, typing, eating, drinking, standing up, leaving)",
    "expression": "visible facial expression or mood cues (smiling, focused, surprised, tired, yawning)",
    "attire_appearance": (
        "visible clothing, accessories, glasses, hairstyle, posture, and exact state of dress "
        "(fully dressed, changed outfit, shirtless, underwear, or unclothed) stated directly, naturally, and factually"
    ),
    "pets": "pets entering, leaving, or interacting in the frame",
    "people": "anyone entering, leaving, or approaching the camera view",
    "safety_alerts": "potential safety issues, smoke, spills, hazards, or unexpected intrusion",
    "text_ocr": "clearly legible text, labels, notes, or screens presented toward the camera",
}

DEFAULT_FOCUS_TEXT = (
    "objects picked up or held toward the camera (e.g. mug, TV remote, phone, book, box), "
    "hand gestures (waving, thumbs up, peace sign, pointing, funny/rude gestures), "
    "visible clothing or state of dress changes, pets entering or moving, "
    "someone entering/leaving the room, eating/drinking, or potential safety issues"
)


def normalize_category_list(custom_categories: Sequence[str] | None = None) -> List[str]:
    """Return built-in categories plus any sanitized user-defined custom categories."""
    out: List[str] = list(BUILTIN_LIVE_CATEGORIES)
    seen = set(out)
    for raw in custom_categories or []:
        slug = re.sub(r"[^a-z0-9_]+", "_", str(raw or "").strip().lower()).strip("_")
        if slug and slug not in seen:
            seen.add(slug)
            out.insert(max(0, len(out) - 1), slug)  # keep `none` last
    return out


def _format_focus_clause(observation_focus: Sequence[str] | None) -> str:
    keys = [str(k or "").strip().lower() for k in (observation_focus or []) if str(k or "").strip()]
    parts = [OBSERVATION_FOCUS_DIRECTIVES[k] for k in keys if k in OBSERVATION_FOCUS_DIRECTIVES]
    if not parts:
        return DEFAULT_FOCUS_TEXT
    return "; ".join(parts)


def _resolve_comment_language_name() -> str:
    """Resolve the user's configured spoken language name for optional single-pass commentary."""
    try:
        from hecos.core.vision_core.scene.live_persona_context import resolve_live_persona_context
        return resolve_live_persona_context().get("language_name") or "English"
    except Exception:
        return "English"


def _resolve_guard_line(cfg_obj: Any) -> str:
    try:
        from hecos.modules.web_ui.vision.config import get_vision_anti_hallucination_directive

        vcfg_dict = (
            cfg_obj.model_dump(mode="json")
            if hasattr(cfg_obj, "model_dump")
            else (cfg_obj if isinstance(cfg_obj, dict) else None)
        )
        guard = get_vision_anti_hallucination_directive(vcfg_dict)
        return f"\n{guard}\n" if guard else ""
    except Exception:
        return ""


def build_live_vlm_prompt(
    *,
    camera_id: str,
    camera_name: str,
    time_of_day: str,
    history: List[Dict[str, Any]],
    now_ts: float,
    viewer_name: str = "",
    cfg_obj: Any = None,
    commentary_mode: str = "selective",
    observation_focus: Sequence[str] | None = None,
    custom_focus_prompt: str = "",
    single_pass_commentary: bool = False,
    language_name: str = "",
    history_window: int = 4,
    custom_categories: Sequence[str] | None = None,
    use_persona_in_single_pass: bool = True,
    persona_context: Dict[str, str] | None = None,
    allowed_categories: Sequence[str] | None = None,
    category_rules_block: str = "",
    spoken_memory_block: str = "",
    commentary_rule_prompt: str = "",
) -> str:
    """Build a structured, fully configurable Live Vision VLM prompt."""
    win = max(0, min(5, int(history_window if history_window is not None else 4)))
    sliced_hist = history[-win:] if win > 0 else []

    if win == 0:
        hist_block = (
            "- (Fresh independent inspection — ignore prior phrasing and re-inspect the person's "
            "face, body, clothing/state of dress, hands, objects, and background from scratch.)"
        )
    elif sliced_hist:
        hist_lines: List[str] = []
        for item in sliced_hist:
            age = max(1, int(now_ts - float(item.get("ts") or now_ts)))
            hist_lines.append(
                f"- ({age}s ago) [{item.get('category', 'scene')}] {item.get('scene_summary', '')}"
            )
        hist_block = "\n".join(hist_lines)
    else:
        hist_block = "- (First observation since Live Vision started)"

    viewer_line = f"Recognized person at desk: {viewer_name}\n" if viewer_name else ""
    has_rules_block = bool(str(category_rules_block or "").strip())
    explicit_focus_keys = [str(k or "").strip().lower() for k in (observation_focus or []) if str(k or "").strip()]
    if has_rules_block and not explicit_focus_keys:
        focus_line = ""
    else:
        focus_line = f"Pay special attention to: {_format_focus_clause(observation_focus)}.\n"
    guard_line = _resolve_guard_line(cfg_obj)
    cat_union = "|".join(list(allowed_categories) if allowed_categories else normalize_category_list(custom_categories))
    rules_section = f"\n{category_rules_block.rstrip()}\n" if has_rules_block else ""

    from hecos.core.vision_core.scene.live_spoken_memory import resolve_commentary_mode_prompt
    comment_rule = resolve_commentary_mode_prompt(commentary_mode, commentary_rule_prompt)
    spoken_section = f"\n{spoken_memory_block.rstrip()}\n" if str(spoken_memory_block or "").strip() else ""

    custom_line = ""
    extra = str(custom_focus_prompt or "").strip()
    if extra:
        custom_line = f"Additional user focus instruction: {extra}\n"

    persona_line = ""
    comment_field = ""
    if single_pass_commentary:
        pctx: Dict[str, str] = {}
        if persona_context is not None:
            pctx = dict(persona_context)
        elif use_persona_in_single_pass:
            try:
                from hecos.core.vision_core.scene.live_persona_context import resolve_live_persona_context
                pctx = resolve_live_persona_context()
            except Exception:
                pctx = {}
        lang = str(language_name or "").strip() or pctx.get("language_name") or _resolve_comment_language_name()
        if use_persona_in_single_pass and pctx.get("persona_name"):
            pname = pctx["persona_name"]
            hint = f" Tone hint: {pctx['style_hint']}" if pctx.get("style_hint") else ""
            persona_line = (
                f"Active persona voice for `comment_text`: speak in first person as '{pname}' "
                f"directly to {viewer_name or 'the user'} like a real companion in the room (never like a CCTV log).{hint}\n"
            )
        comment_field = (
            f'  "comment_text": "1 short natural conversational sentence in {lang} reacting directly to what is visible (empty string if should_comment is false)",\n'
        )

    return (
        "You are watching a live webcam feed as an observant real-time visual companion.\n"
        f"Camera: '{camera_name}' (id={camera_id}) | Time of day: {time_of_day}\n"
        f"{viewer_line}"
        f"{persona_line}"
        f"Recent visual observations on this camera:\n{hist_block}\n\n"
        "Inspect the CURRENT frame carefully from scratch (face, body, clothing/state of dress, hands, held objects, background).\n"
        f"{focus_line}"
        f"{custom_line}"
        f"{rules_section}"
        "Be truthful and strictly grounded in what is actually visible — NEVER invent unseen details.\n"
        f"{comment_rule}\n"
        f"{spoken_section}"
        f"{guard_line}\n"
        "Return ONLY one compact JSON object with these exact keys:\n"
        "{\n"
        '  "scene_summary": "concise factual description in <= 28 words (include current clothing/state of dress when visible)",\n'
        '  "notable_change": "what changed compared to recent observations, or none",\n'
        f'  "category": "{cat_union}",\n'
        '  "subject": "main subject e.g. user, cat, coffee mug, package, none",\n'
        '  "action": "short present action e.g. eating pasta, holding a book, changed clothes, waving",\n'
        '  "should_comment": true,\n'
        '  "urgency": "info|important|critical",\n'
        '  "suggested_reaction": "bon_appetit|react_pet|inspect_object|greet_wave|casual_comment|safety_alert|none"'
        + (",\n" + comment_field.rstrip(",\n") if comment_field else "")
        + "\n}"
    )

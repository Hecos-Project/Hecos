"""
hecos/core/proactive/generation/creative_generator.py
Dynamic LLM prompt builder and Anti-Repetition Memory Ring for Proactive Companion.

Supports two distinct LLM generation modes:
  - `creative_live`: Free spontaneous generation — NEVER feeds a hardcoded sentence
    to copy. Gives the model ONLY structured event facts, time-of-day context, strict
    target spoken language, and the last N phrases spoken for that event so every
    utterance is genuinely fresh, natural, and varied.
  - `persona_llm`: Guided rephrase — pairs event facts with a localized reference
    intent for consistent, concise in-character alerts.
"""
from __future__ import annotations

import copy
import threading
import time
from collections import deque
from datetime import datetime
from typing import Any, Deque, Dict, List, Optional

from hecos.core.logging import logger
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.events_catalog import format_duration_human
from hecos.core.proactive.generation.language_resolver import get_language_display_name
from hecos.core.proactive.generation.text_cleaner import clean_proactive_text
from hecos.core.proactive.policy import PolicyDecision

PROFILE_STYLE_HINTS: Dict[str, str] = {
    "hecos": "Stay completely faithful to your own active Hecos Persona voice: helpful, pragmatic, clear, and naturally conversational.",
    "teletraan": "Adopt a crisp, tactical sentinel reporting tone: brief, factual, zero small talk.",
    "jarvis": "Adopt a poised, calm, operational assistant tone: refined, composed, and efficient.",
    "kitt": "Adopt a sharp, witty, loyal high-tech companion tone with subtle personality and situational awareness.",
    "synergy": "Adopt a warm, empathetic, attentive companion tone focused on user comfort and helpfulness.",
}


class RecentPhrasesMemory:
    """In-memory RAM-only anti-repetition ring buffer per event topic + global recent openers (Incognito-safe)."""

    def __init__(self, max_per_topic: int = 6) -> None:
        self._lock = threading.RLock()
        self._max = max(1, int(max_per_topic))
        self._history: Dict[str, Deque[str]] = {}
        self._global_recent: Deque[str] = deque(maxlen=8)

    def get_recent(self, topic: str) -> List[str]:
        with self._lock:
            dq = self._history.get(topic)
            return list(dq) if dq else []

    def get_recent_openers(self, limit: int = 5) -> List[str]:
        """Return unique 2-4 word opening phrases used across recent proactive lines."""
        with self._lock:
            out: List[str] = []
            seen = set()
            for phrase in reversed(self._global_recent):
                words = str(phrase or "").strip().split()
                if not words:
                    continue
                opener = " ".join(words[:3]).rstrip(",:;.-—")
                key = opener.lower()
                if opener and key not in seen:
                    seen.add(key)
                    out.append(opener)
                    if len(out) >= limit:
                        break
            return out

    def remember(self, topic: str, phrase: str) -> None:
        clean = (phrase or "").strip()
        if not clean:
            return
        with self._lock:
            dq = self._history.setdefault(topic, deque(maxlen=self._max))
            dq.append(clean)
            self._global_recent.append(clean)

    def clear(self) -> None:
        with self._lock:
            self._history.clear()
            self._global_recent.clear()


_phrase_memory = RecentPhrasesMemory(max_per_topic=6)


def get_phrase_memory() -> RecentPhrasesMemory:
    return _phrase_memory


def _time_of_day_label() -> str:
    hour = datetime.now().hour
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 18:
        return "afternoon"
    if 18 <= hour < 22:
        return "evening"
    return "late night"


def _build_facts_summary(event: Dict[str, Any], lang: str) -> str:
    event_type = str(event.get("type") or "")
    payload = dict(event.get("payload") or {})
    if "downtime_sec" in payload and payload.get("downtime_sec") is not None:
        payload["downtime_human"] = format_duration_human(float(payload["downtime_sec"]), lang=lang)

    if event_type == "vision.presence.left":
        prev = payload.get("previous_person")
        if isinstance(prev, dict) and prev.get("display_name"):
            payload["who_left"] = prev["display_name"]
        payload.pop("previous_person", None)
        payload["fact_note"] = "Viewer walked away or is out of camera view (not a network disconnect)."
    elif event_type == "vision.identity.unknown_person":
        payload["fact_note"] = "Unrecognized face detected by webcam; could be a visitor or bad lighting/distance."
    elif event_type == "vision.identity.changed":
        primary = payload.get("primary_person")
        if isinstance(primary, dict) and primary.get("display_name"):
            payload["new_viewer"] = primary["display_name"]
        payload.pop("primary_person", None)
    elif event_type.startswith("vision.live."):
        payload.pop("camera_id", None)
        payload.pop("observed_at", None)
        if not payload.get("viewer_name"):
            payload.pop("viewer_name", None)
        if payload.get("notable_change") in ("", "none", None):
            payload.pop("notable_change", None)

    # Exclude raw Markdown cards from spoken LLM prompt (the card is appended directly to Chat)
    skip_keys = {"contacts_card", "append_markdown_to_chat"}
    filtered = {k: v for k, v in payload.items() if v is not None and v != "" and k not in skip_keys}
    if not filtered:
        return "No extra parameters."
    return ", ".join(f"{k}={v}" for k, v in filtered.items())


def _resolve_target_user_name(event: Dict[str, Any], decision: PolicyDecision) -> str:
    """Prefer verified live viewer display name over generic 'Admin' when available."""
    fallback = str(decision.effective_address_user_as or "Admin").strip() or "Admin"
    payload = event.get("payload") or {}
    explicit_viewer = str(payload.get("viewer_name") or "").strip()
    if explicit_viewer:
        return explicit_viewer
    if fallback.lower() == "admin":
        try:
            from hecos.core.vision_core import get_vision_core
            vc = get_vision_core()
            viewer = vc.get_live_viewer_state() or {}
            if viewer.get("present") and isinstance(viewer.get("primary_person"), dict):
                dname = str(viewer["primary_person"].get("display_name") or "").strip()
                if dname:
                    return dname
        except Exception:
            pass
    return fallback


def _get_optional_live_scene_hint(event_type: str) -> str:
    """Return a concise grounded live-scene note for social/wellbeing check-ins when Live Vision is active."""
    if not event_type.startswith(("companion.", "care.")):
        return ""
    try:
        from hecos.core.vision_core import get_vision_core
        vc = get_vision_core()
        vcfg = vc.get_config()
        if not (vcfg.enabled and vcfg.optical_privacy.shutter_open and vcfg.live_vision.enabled):
            return ""
        st = vc.live_watcher.get_status() or {}
        if not st.get("active") or st.get("incognito_active"):
            return ""
        scenes = st.get("latest_scenes") or []
        if not scenes:
            return ""
        newest = scenes[0]
        age = time.time() - float(newest.get("ts") or 0.0)
        summary = str(newest.get("scene_summary") or "").strip()
        if summary and 0.0 <= age <= 45.0:
            return summary
    except Exception:
        pass
    return ""


def generate_dynamic_announcement(
    event: Dict[str, Any],
    decision: PolicyDecision,
    cfg: CompanionConfig,
    *,
    effective_cfg: Dict[str, Any],
    backend_type: str,
    lang_code: str,
    localized_reference: str,
    style_mode: str,
    event_meta: Optional[Dict[str, Any]] = None,
    llm_generate_fn=None,
) -> Optional[str]:
    """
    Invoke the resolved LLM backend to generate a spoken proactive line in `lang_code`.
    Returns cleaned text on success, or None if the LLM fails/errors.
    """
    event_type = str(event.get("type") or "")
    lang_name = get_language_display_name(lang_code)
    is_creative = style_mode == "creative_live"
    precision_mode = str(getattr(decision, "effective_precision_mode", "conversational") or "conversational").lower()
    if precision_mode not in ("operational", "balanced", "conversational"):
        precision_mode = "conversational"
    is_operational = precision_mode == "operational"
    is_balanced = precision_mode == "balanced"
    style_hint = PROFILE_STYLE_HINTS.get(decision.autonomy_profile, PROFILE_STYLE_HINTS["hecos"])
    target_user = _resolve_target_user_name(event, decision)

    run_cfg = copy.deepcopy(effective_cfg)
    run_cfg["disable_tools"] = True
    run_cfg["is_presenter"] = True
    run_cfg.setdefault("payload_control", {})["send_tools"] = False
    run_cfg["payload_control"]["enable_thinking"] = False
    run_cfg["payload_control"]["send_memory"] = False
    run_cfg.setdefault("ai", {})["skip_chat_playbook"] = True

    token_budget = max(16, int(cfg.max_spoken_tokens or 110))
    # Give Ollama/Kobold headroom above the target budget (for SYNCHRONIZED prefix & Italian BPE)
    # so the model finishes its sentences cleanly without mid-word truncation.
    hard_cap = max(token_budget + 40, int(token_budget * 1.65))
    if backend_type in run_cfg.get("backend", {}):
        b_dict = run_cfg["backend"][backend_type]
        b_dict["max_tokens"] = hard_cap
        # Ollama reads `num_predict` (not `max_tokens`), Kobold reads `max_length`.
        b_dict["num_predict"] = hard_cap
        if backend_type == "kobold":
            b_dict["max_length"] = hard_cap
        if is_operational:
            # Precision register: keep Soul voice, enforce factual accuracy & low variance
            b_dict["temperature"] = min(float(b_dict.get("temperature") or 0.5), 0.35)
            b_dict["repeat_penalty"] = max(float(b_dict.get("repeat_penalty") or 1.05), 1.08)
        elif is_balanced:
            b_dict["temperature"] = min(max(float(b_dict.get("temperature") or 0.6), 0.45), 0.65)
            b_dict["repeat_penalty"] = max(float(b_dict.get("repeat_penalty") or 1.05), 1.12)
        elif is_creative:
            # Encourage genuine phrasing variety on every call
            cur_temp = float(b_dict.get("temperature") or 0.7)
            b_dict["temperature"] = max(cur_temp, 0.88)
            cur_rp = float(b_dict.get("repeat_penalty") or 1.05)
            b_dict["repeat_penalty"] = max(cur_rp, 1.16)
        # Mirror effective runtime inference tuning onto effective_cfg for rich chat tooltip metadata
        orig_b = (effective_cfg.get("backend") or {}).get(backend_type)
        if isinstance(orig_b, dict):
            for k in ("max_tokens", "num_predict", "max_length", "temperature", "repeat_penalty"):
                if k in b_dict:
                    orig_b[k] = b_dict[k]

    if token_budget <= 55:
        brevity_rule = "Keep it crisp: 1 expressive spoken sentence (12-20 words), ending cleanly with punctuation."
        prompt_len_hint = "1 crisp expressive sentence"
        max_sentences = 1
    elif token_budget <= 95:
        brevity_rule = "Keep it natural and expressive: 1 to 2 complete spoken sentences (roughly 20-38 words) with real personality."
        prompt_len_hint = "1-2 expressive conversational sentences"
        max_sentences = 2
    else:
        brevity_rule = (
            "Write a vivid, genuinely engaging 2 to 3 sentence spoken remark in character (roughly 32-62 words): "
            "deliver the event facts naturally, add a witty/warm personal touch or brief follow-up hook when appropriate."
        )
        prompt_len_hint = "2-3 vivid, natural conversational sentences"
        max_sentences = 3

    precision_rule = (
        "PRECISION REGISTER = OPERATIONAL: Stay in your active Soul's natural voice and identity, "
        "but keep the report serious, concise, and exact. State the concrete metrics, affected component/drive, "
        "and configured threshold FIRST (plus a brief practical next step when relevant). Zero jokes, zero banter, zero filler."
        if is_operational
        else (
            "PRECISION REGISTER = BALANCED: Stay in your active Soul's voice, deliver the exact event facts clearly first, "
            "then optionally add one short natural remark."
            if is_balanced
            else "Sound like a real, sharp, living companion in your active Persona's voice — avoid stiff notification clichés "
                 "(never start with robotic prefixes like 'Notice:', 'Alert:', 'System online:', or repetitive CCTV-style openers unless critical)."
        )
    )

    sys_directive = (
        f"You are Hecos Proactive System Companion (profile: {decision.autonomy_profile}). "
        f"{style_hint} "
        f"Address the user directly in 2nd person as '{target_user}' — NEVER speak about them in 3rd person. "
        f"MANDATORY OUTPUT LANGUAGE: Write and speak EXCLUSIVELY in {lang_name} ({lang_code.upper()}). "
        f"Never mix languages unless quoting technical identifiers like IP addresses or drive letters. "
        f"{brevity_rule} "
        f"{precision_rule} "
        f"Focus purely on the moment and facts — never mention your own physical appearance, skin, hair, or body. "
        f"Do NOT output markdown, bullet lists, emojis, or tool tags. Keep factual numbers accurate."
    )
    if decision.effective_instructions:
        sys_directive += f"\n\n[COMPANION DIRECTIVES]:\n{decision.effective_instructions}"
    if isinstance(event_meta, dict) and event_meta.get("llm_directive"):
        sys_directive += f"\n\n[EVENT DIRECTIVE]:\n{event_meta['llm_directive']}"

    run_cfg["ai"]["special_instructions"] = sys_directive
    facts = _build_facts_summary(event, lang_code)
    live_scene_hint = _get_optional_live_scene_hint(event_type) if is_creative else ""
    scene_line = (
        f"Current live desk ambiance (verified, optional subtle context — do not invent extra details): {live_scene_hint}\n"
        if live_scene_hint
        else ""
    )

    if is_creative:
        recent = _phrase_memory.get_recent(event_type)
        recent_openers = _phrase_memory.get_recent_openers(limit=5)
        avoid_block = ""
        if recent:
            lines = "\n".join(f"- {p}" for p in recent[-5:])
            avoid_block += (
                f"\nPhrases you ALREADY said recently (do NOT repeat their opening, structure, or wording — "
                f"invent a completely fresh angle):\n{lines}\n"
            )
        if recent_openers:
            avoid_block += (
                f"Recent opening words to AVOID reusing: {', '.join(repr(o) for o in recent_openers)}.\n"
            )
        user_instruction = (
            f"Deliver a crisp, accurate operational report in {lang_name} ({prompt_len_hint}) in your active Soul's natural voice. "
            f"Put exact numbers, affected component, and threshold first; no jokes or small talk."
            if is_operational
            else f"React spontaneously in character in {lang_name} with a brand-new, engaging {prompt_len_hint} "
                 f"that communicates the facts naturally and invites real conversation."
        )
        user_prompt = (
            f"Live system event: '{event_type}' (severity: {decision.severity}, time of day: {_time_of_day_label()}).\n"
            f"Observed facts: {facts}\n"
            f"{scene_line}"
            f"{avoid_block}"
            f"{user_instruction}"
        )
    else:
        user_prompt = (
            f"System event triggered: '{event_type}' (severity: {decision.severity}).\n"
            f"Event facts: {facts}\n"
            f"Meaning to convey: {localized_reference}\n"
            f"Express this naturally in character in {lang_name} as {prompt_len_hint}."
        )

    try:
        gen_fn = llm_generate_fn
        if gen_fn is None:
            from hecos.core.llm.brain import generate_response
            gen_fn = generate_response

        model_hint = (run_cfg.get("backend", {}).get(backend_type, {}) or {}).get("model", "auto")
        logger.info(
            f"[PROACTIVE:GEN] Calling LLM ({style_mode}, lang={lang_code}/{lang_name}, "
            f"backend='{backend_type}', model='{model_hint}') for '{event_type}'..."
        )
        t0 = time.perf_counter()
        raw = gen_fn(
            user_text=user_prompt,
            external_config=run_cfg,
            save_history=False,
            tag="COMPANION",
            session_id="__proactive_ephemeral__",
        )
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        cleaned = clean_proactive_text(str(raw or ""), max_sentences=max_sentences)
        logger.info(
            f"[PROACTIVE:GEN] LLM ({style_mode}) responded in {elapsed_ms}ms (len={len(cleaned)}): '{cleaned}'"
        )
        if cleaned and not cleaned.lower().startswith("error"):
            _phrase_memory.remember(event_type, cleaned)
            return cleaned
    except Exception as exc:
        logger.warning(f"[PROACTIVE:GEN] LLM generation ({style_mode}) failed: {exc}")

    return None

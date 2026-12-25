"""
hecos/core/proactive/composer.py
Lean announcement coordinator for Hecos Proactive Companion.
Resolves the active/dedicated Global Preset, detects the user's real spoken language,
enforces Privacy-Locked Failover, and delegates text production to the modular
`hecos.core.proactive.generation` package (template_fast, persona_llm, or creative_live).
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Dict

from hecos.core.logging import logger
from hecos.core.proactive.actions.runner import run_event_context_action
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.events.registry import get_event_metadata
from hecos.core.proactive.failover import resolve_execution_backend
from hecos.core.proactive.generation import (
    clean_proactive_text,
    generate_dynamic_announcement,
    render_localized_template,
    resolve_spoken_language,
)
from hecos.core.proactive.policy import PolicyDecision

# Backward-compatible aliases for callers/tests
_strip_thinking_tags = clean_proactive_text
format_fallback_template = render_localized_template


@dataclass
class ComposedAnnouncement:
    text: str
    spoken_text: str = ""
    language: str = "en"
    preset_id: str = ""
    preset_name: str = ""
    persona_name: str = ""
    avatar_url: str = ""
    avatar_type: str = "image"
    backend_used: str = "template"
    failover_mode: str = "none"
    style_used: str = "template_fast"
    merged_config: Dict[str, Any] = field(default_factory=dict)
    suppress_delivery: bool = False
    suppress_reason: str = ""


def resolve_persona_identity(merged_cfg: Dict[str, Any]) -> tuple[str, str, str]:
    """
    Resolve the real Soul/Persona identifier and avatar URL from the merged
    Global Preset runtime config (`ai.active_personality`), so chat bubbles show
    the Dedicated/Active Global Preset's actual character avatar instead of a fallback logo.
    Returns (persona_name, avatar_url, avatar_type).
    """
    ai_cfg = (merged_cfg or {}).get("ai") or {}
    raw_persona = str(
        ai_cfg.get("active_personality")
        or ai_cfg.get("personality")
        or "Hecos_System_Soul"
    ).strip()
    persona_name = raw_persona[:-5] if raw_persona.lower().endswith(".yaml") else raw_persona
    if not persona_name:
        persona_name = "Hecos_System_Soul"

    avatar_url = ""
    avatar_type = "image"
    try:
        from hecos.core.persona.persona_media import PersonaMediaManager
        info = PersonaMediaManager.resolve_avatar(persona_name) or {}
        avatar_url = str(info.get("url") or "")
        avatar_type = str(info.get("type") or "image")
    except Exception as exc:
        logger.debug(f"[PROACTIVE:COMPOSER] Could not resolve avatar for persona '{persona_name}': {exc}")

    return persona_name, avatar_url, avatar_type


def resolve_preset_config(decision: PolicyDecision) -> tuple[Dict[str, Any], str, str]:
    """
    Resolve effective runtime config by merging the selected Global Preset
    (Dedicated Preset override OR Active System Global Preset) over base config.
    Returns (merged_config, resolved_preset_id, resolved_preset_name).
    """
    try:
        from hecos.core.llm.brain import load_config
        base_cfg = copy.deepcopy(load_config() or {})
    except Exception:
        base_cfg = {}

    preset_id = (decision.effective_preset_id or "").strip()
    if not preset_id:
        preset_id = str(
            base_cfg.get("ai", {}).get("active_global_preset")
            or base_cfg.get("global_presets", {}).get("active_preset")
            or ""
        ).strip()

    if not preset_id:
        return base_cfg, "", "Active System Config"

    try:
        from hecos.core.global_presets.manager import get_soul
        from hecos.core.global_presets.merger import merge_soul_into_config

        soul = get_soul(preset_id)
        if soul:
            merged = merge_soul_into_config(base_cfg, soul)
            pname = getattr(getattr(soul, "meta", None), "name", "") or preset_id
            return merged, preset_id, pname
    except Exception as exc:
        logger.warning(f"[PROACTIVE:COMPOSER] Could not merge Global Preset '{preset_id}': {exc}")

    return base_cfg, preset_id, preset_id


def compose_announcement(
    event: Dict[str, Any],
    decision: PolicyDecision,
    cfg: CompanionConfig,
    *,
    force_offline: bool | None = None,
    dry_run: bool = False,
    is_interactive_test: bool = False,
    llm_generate_fn=None,
    ollama_probe_fn=None,
    search_fn=None,
) -> ComposedAnnouncement:
    """Coordinate language resolution, whitelisted Context Actions, Privacy-Locked Failover, and text generation."""
    merged_cfg, preset_id, preset_name = resolve_preset_config(decision)
    persona_name, avatar_url, avatar_type = resolve_persona_identity(merged_cfg)
    lang_code, lang_source = resolve_spoken_language(getattr(cfg, "language", "auto"), merged_cfg)

    event_type = str(event.get("type") or "")
    event_meta = get_event_metadata(event_type, custom_events=getattr(cfg, "custom_events", None))

    # Execute legacy context_action only if the event is not already using unified execution_action
    enriched_event = dict(event)
    base_payload = dict(event.get("payload") or {})
    legacy_ctx = str((event_meta or {}).get("context_action") or "none").strip().lower()
    if legacy_ctx != "none" and str(getattr(decision, "execution_action", "none") or "none").strip().lower() == "none":
        action_ctx = run_event_context_action(
            event_meta,
            cfg,
            lang=lang_code,
            user_label=decision.effective_address_user_as or "Admin",
            dry_run=dry_run,
            is_interactive_test=is_interactive_test,
            force_offline=force_offline,
            search_fn=search_fn,
        )
    else:
        action_ctx = {}
    if action_ctx:
        if action_ctx.get("suppress_delivery_if_not_test") and not is_interactive_test:
            logger.debug(
                f"[PROACTIVE:COMPOSER] Skipping empty scheduled action for '{event_type}' (no items to announce)."
            )
            return ComposedAnnouncement(
                text="",
                spoken_text="",
                language=lang_code,
                preset_id=preset_id,
                preset_name=preset_name,
                persona_name=persona_name,
                avatar_url=avatar_url,
                avatar_type=avatar_type,
                backend_used="none",
                failover_mode="none",
                style_used="suppressed_empty",
                merged_config=merged_cfg,
                suppress_delivery=True,
                suppress_reason="action_nothing_to_report",
            )
        for k, v in action_ctx.items():
            if k not in base_payload or not base_payload[k]:
                base_payload[k] = v
    enriched_event["payload"] = base_payload
    chat_markdown_appendix = str(base_payload.get("append_markdown_to_chat") or "").strip()

    localized_template = render_localized_template(
        enriched_event,
        decision,
        lang=lang_code,
        custom_events=getattr(cfg, "custom_events", None),
    )

    def _finalize_texts(raw_spoken: str) -> tuple[str, str]:
        spoken = (raw_spoken or "").strip()
        if chat_markdown_appendix and chat_markdown_appendix not in spoken:
            full_chat = f"{spoken}\n\n{chat_markdown_appendix}" if spoken else chat_markdown_appendix
            return full_chat, spoken
        # If template already embedded a long multi-line markdown card, keep spoken concise
        if chat_markdown_appendix and chat_markdown_appendix in spoken:
            if "\n" in chat_markdown_appendix or len(chat_markdown_appendix) > 120:
                clean_spoken = spoken.replace(chat_markdown_appendix, "").strip()
                return spoken, clean_spoken or spoken
            return spoken, spoken
        return spoken, spoken

    logger.info(
        f"[PROACTIVE:COMPOSER] Preset='{preset_name}' (id='{preset_id}', persona='{persona_name}'), "
        f"spoken_lang='{lang_code}' (via {lang_source}), style='{decision.effective_style_mode}', "
        f"action='{(event_meta or {}).get('context_action', 'none')}'"
    )

    # 1. Fast zero-LLM localized static template mode
    if decision.effective_style_mode == "template_fast":
        full_txt, spoken_txt = _finalize_texts(localized_template)
        logger.info(f"[PROACTIVE:COMPOSER] Static template ({lang_code}): '{spoken_txt}'")
        return ComposedAnnouncement(
            text=full_txt,
            spoken_text=spoken_txt,
            language=lang_code,
            preset_id=preset_id,
            preset_name=preset_name,
            persona_name=persona_name,
            avatar_url=avatar_url,
            avatar_type=avatar_type,
            backend_used="template",
            failover_mode="none",
            style_used="template_fast",
            merged_config=merged_cfg,
        )

    # 1b. Optional single-pass precomposed commentary (avoids redundant second LLM call)
    precomposed_raw = clean_proactive_text(str(base_payload.get("precomposed_text") or "").strip())
    if precomposed_raw and llm_generate_fn is None:
        full_txt, spoken_txt = _finalize_texts(precomposed_raw)
        logger.info(f"[PROACTIVE:COMPOSER] Using single-pass precomposed commentary ({lang_code}): '{spoken_txt}'")
        return ComposedAnnouncement(
            text=full_txt,
            spoken_text=spoken_txt,
            language=lang_code,
            preset_id=preset_id,
            preset_name=preset_name,
            persona_name=persona_name,
            avatar_url=avatar_url,
            avatar_type=avatar_type,
            backend_used="single_pass_vlm",
            failover_mode="none",
            style_used="single_pass_vlm",
            merged_config=merged_cfg,
        )

    # 2. Enforce Privacy-Locked Failover BEFORE contacting any LLM
    fo = resolve_execution_backend(
        merged_cfg,
        cfg.failover,
        force_offline=force_offline,
        ollama_probe_fn=ollama_probe_fn,
    )
    logger.info(
        f"[PROACTIVE:COMPOSER] Failover check: use_llm={fo.use_llm}, "
        f"backend='{fo.backend_type}', mode='{fo.failover_mode}' ({fo.reason})"
    )
    if not fo.use_llm:
        full_txt, spoken_txt = _finalize_texts(localized_template)
        return ComposedAnnouncement(
            text=full_txt,
            spoken_text=spoken_txt,
            language=lang_code,
            preset_id=preset_id,
            preset_name=preset_name,
            persona_name=persona_name,
            avatar_url=avatar_url,
            avatar_type=avatar_type,
            backend_used=fo.backend_type,
            failover_mode=fo.failover_mode,
            style_used="template_fallback",
            merged_config=fo.effective_config,
        )

    # 3. Dynamic LLM generation (`creative_live` or `persona_llm`)
    generated = generate_dynamic_announcement(
        enriched_event,
        decision,
        cfg,
        effective_cfg=fo.effective_config,
        backend_type=fo.backend_type,
        lang_code=lang_code,
        localized_reference=localized_template,
        style_mode=decision.effective_style_mode,
        event_meta=event_meta,
        llm_generate_fn=llm_generate_fn,
    )
    if generated:
        full_txt, spoken_txt = _finalize_texts(generated)
        return ComposedAnnouncement(
            text=full_txt,
            spoken_text=spoken_txt,
            language=lang_code,
            preset_id=preset_id,
            preset_name=preset_name,
            persona_name=persona_name,
            avatar_url=avatar_url,
            avatar_type=avatar_type,
            backend_used=fo.backend_type,
            failover_mode=fo.failover_mode,
            style_used=decision.effective_style_mode,
            merged_config=fo.effective_config,
        )

    # 4. Resilient fallback to localized static template if LLM returned empty/error
    full_txt, spoken_txt = _finalize_texts(localized_template)
    return ComposedAnnouncement(
        text=full_txt,
        spoken_text=spoken_txt,
        language=lang_code,
        preset_id=preset_id,
        preset_name=preset_name,
        persona_name=persona_name,
        avatar_url=avatar_url,
        avatar_type=avatar_type,
        backend_used="template",
        failover_mode=fo.failover_mode if fo.failover_mode != "none" else "llm_error_template_fallback",
        style_used="template_fallback",
        merged_config=fo.effective_config,
    )

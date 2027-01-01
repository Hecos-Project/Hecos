"""
hecos/modules/web_ui/routes_global_presets_activation.py
Activation helpers for Global Presets (system.yaml patch, audio.yaml sync,
per-session overrides, persona event emission, Ollama warm-up, Presenter feed).
"""

from __future__ import annotations

import sys
from flask import jsonify
from hecos.core.logging import logger
from hecos.core.global_presets import SoulProfile, get_soul


_PERSONA_FIELDS = (
    ("soul_file", "active_personality"),
    ("use_global_direct_instructions", "use_global_direct_instructions"),
    ("use_global_safety_instructions", "use_global_safety_instructions"),
    ("custom_instructions", "custom_instructions"),
    ("user_notes", "user_notes"),
    ("send_notes_to_ai", "send_notes_to_ai"),
)

_PAYLOAD_BOOL_FIELDS = (
    "send_tools",
    "send_slash_commands",
    "send_personality",
    "send_memory",
    "include_thinking_in_history",
    "enable_thinking",
)

_KOKORO_VOICE_MAP = (
    ("kokoro_blend_voice", "blend_voice"),
    ("kokoro_speed", "speed"),
    ("kokoro_alpha", "alpha"),
    ("kokoro_beta", "beta"),
    ("kokoro_silence", "sentence_silence"),
    ("kokoro_volume", "volume"),
    ("kokoro_normalize", "normalize"),
)

_FISH_VOICE_MAP = (
    ("fish_reference_text", "reference_text"),
    ("fish_temperature", "temperature"),
    ("fish_top_p", "top_p"),
    ("fish_repetition_penalty", "repetition_penalty"),
    ("fish_chunk_length", "chunk_length"),
    ("fish_max_new_tokens", "max_new_tokens"),
)


def _apply_global_preset_patch(cfg_mgr, soul_id: str, soul: SoulProfile | None) -> None:
    patch: dict = {}
    ai_patch = patch.setdefault("ai", {})
    ai_patch["active_global_preset"] = soul_id

    if soul:
        for src_attr, dst_key in _PERSONA_FIELDS:
            val = getattr(soul.persona, src_attr, None)
            if (src_attr == "soul_file" and val) or (src_attr != "soul_file" and val is not None):
                ai_patch[dst_key] = val

        if soul.payload:
            p_ctrl = patch.setdefault("payload_control", {})
            for field_name in _PAYLOAD_BOOL_FIELDS:
                val = getattr(soul.payload, field_name, None)
                if val is not None:
                    p_ctrl[field_name] = val
            p_ctrl["tool_selection_mode"] = soul.payload.tool_selection_mode or "all"
            p_ctrl["selected_tools"] = (
                list(soul.payload.selected_tools)
                if soul.payload.selected_tools is not None
                else []
            )

        if soul.voice.tts_engine:
            ai_patch["tts_engine"] = soul.voice.tts_engine
            patch.setdefault("audio", {})["active_engine"] = soul.voice.tts_engine
        if soul.voice.tts_voice:
            ai_patch["tts_voice"] = soul.voice.tts_voice

        btype = soul.model.backend_type or cfg_mgr.config.get("backend", {}).get("type", "ollama")
        if soul.model.backend_type:
            patch.setdefault("backend", {})["type"] = btype
            if soul.model.model_name:
                patch["backend"].setdefault(btype, {})["model"] = soul.model.model_name

        if soul.inference:
            b_patch = patch.setdefault("backend", {}).setdefault(btype, {})
            inf_dump = soul.inference.model_dump(exclude_none=True)
            for k in ("temperature", "top_p", "repeat_penalty", "num_predict", "num_ctx", "n_gpu_layers"):
                if k in inf_dump:
                    b_patch[k] = inf_dump[k]
                    if k == "n_gpu_layers":
                        b_patch["num_gpu"] = inf_dump[k]

    cfg_mgr.update_from_webui(patch)


def _sync_audio_config_for_soul(soul: SoulProfile) -> None:
    try:
        from hecos.core.audio.device_manager import get_audio_config, _save_audio_config

        acfg = get_audio_config()
        if soul.voice:
            voice_unset = soul.voice.model_dump(exclude_unset=True)
            for k, v in voice_unset.items():
                if k in acfg.get("xtts", {}):
                    acfg["xtts"][k] = v if v is not None else ""
                elif k in acfg.get("kokoro", {}):
                    acfg["kokoro"][k] = v if v is not None else ""

            if "tts_voice" in voice_unset and soul.voice.tts_voice is not None:
                acfg.setdefault("xtts", {})["speaker"] = soul.voice.tts_voice
                acfg.setdefault("kokoro", {})["voice"] = soul.voice.tts_voice

            if "xtts_preset" in voice_unset:
                acfg["xtts"]["current_preset"] = (
                    soul.voice.xtts_preset if soul.voice.xtts_preset is not None else "default"
                )

            if soul.voice.tts_engine == "kokoro":
                acfg["active_engine"] = "kokoro"
                k_cfg = acfg.setdefault("kokoro", {})
                if soul.voice.tts_voice:
                    k_cfg["voice"] = soul.voice.tts_voice
                if soul.voice.kokoro_voice:
                    k_cfg["voice"] = soul.voice.kokoro_voice
                for src_attr, dst_key in _KOKORO_VOICE_MAP:
                    val = getattr(soul.voice, src_attr, None)
                    if val is not None:
                        k_cfg[dst_key] = val
                if soul.voice.kokoro_preset:
                    k_cfg["current_preset"] = soul.voice.kokoro_preset
                if soul.voice.kokoro_inference_preset:
                    k_cfg["current_inference_preset"] = soul.voice.kokoro_inference_preset

            if soul.voice.tts_engine in ("fish_speech", "fish"):
                acfg["active_engine"] = "fish_speech"
                f_cfg = acfg.setdefault("fish_speech", {})
                ref_aud = soul.voice.fish_reference_audio or soul.voice.tts_voice
                if ref_aud:
                    f_cfg["reference_audio"] = ref_aud
                for src_attr, dst_key in _FISH_VOICE_MAP:
                    val = getattr(soul.voice, src_attr, None)
                    if val is not None:
                        f_cfg[dst_key] = val
                f_cfg["current_preset"] = soul.voice.fish_preset or ""

        _save_audio_config(acfg)

        if soul.voice and soul.voice.tts_engine in ("fish_speech", "fish"):
            from hecos.core.audio.tts.fish_speech_daemon import FishSpeechDaemon

            daemon = FishSpeechDaemon.get_instance()
            if daemon.is_local_target() and not daemon.is_healthy():
                daemon.preload(delay=0.2)
    except Exception as e:
        logger.error(f"[GlobalPresets] Error updating audio.yaml: {e}")


def _sync_vision_config_for_soul(soul: SoulProfile) -> None:
    """Apply optional Global Preset Visual Perception overrides without touching privacy locks."""
    try:
        vis = getattr(soul, "vision", None)
        if vis is None:
            return
        vis_unset = vis.model_dump(exclude_unset=True, exclude_none=True)
        if not vis_unset:
            return
        from hecos.config.schemas.vision_schema import DEFAULT_VISION_INSPECTION_PROMPTS
        from hecos.core.vision_core import (
            get_vision_core,
            save_vision_core_config,
        )
        from hecos.core.vision_core.presets import (
            apply_vision_preset_to_config,
            get_vision_preset,
        )

        svc = get_vision_core()
        cfg = svc.get_config(force_reload=True)
        changed = False

        if vis.vision_preset_id:
            pack = get_vision_preset(vis.vision_preset_id)
            if pack is not None:
                cfg = apply_vision_preset_to_config(cfg, pack, preserve_privacy_and_hw=True)
                changed = True

        if vis.vision_enabled is not None:
            cfg.enabled = bool(vis.vision_enabled)
            changed = True
        if vis.bridge_mode and vis.bridge_mode != "cloud":
            cfg.bridge.mode = vis.bridge_mode
            changed = True
        if vis.inspection_prompt_preset:
            cfg.bridge.inspection_prompt_preset = vis.inspection_prompt_preset
            if vis.inspection_prompt_preset in DEFAULT_VISION_INSPECTION_PROMPTS:
                cfg.bridge.inspection_prompt = DEFAULT_VISION_INSPECTION_PROMPTS[vis.inspection_prompt_preset]
            changed = True
        if vis.anti_hallucination_guard_enabled is not None:
            cfg.anti_hallucination_guard_enabled = bool(vis.anti_hallucination_guard_enabled)
            changed = True
        if vis.live_vision_enabled is not None:
            cfg.live_vision.enabled = bool(vis.live_vision_enabled)
            changed = True
        if vis.live_reactivity_profile in ("quiet", "balanced", "live"):
            cfg.live_vision.reactivity_profile = vis.live_reactivity_profile
            changed = True

        if changed:
            save_vision_core_config(cfg)
            svc.sync_from_config()
    except Exception as exc:
        logger.error(f"[GlobalPresets] Error updating vision.yaml: {exc}")


def _apply_session_preset_overrides(session_id: str, soul_id: str, soul: SoulProfile | None, data: dict) -> None:
    from hecos.memory.session_config_db import get_session_config, set_session_config

    overrides = get_session_config(session_id) or {}

    if soul:
        for k in ["ai", "backend", "inference", "voice", "vision", "persona", "model", "payload", "payload_control", "draft"]:
            overrides.pop(k, None)

        overrides["active_global_preset"] = soul_id
        overrides["ai"] = {}

        if soul.persona.soul_file:
            overrides["ai"]["active_personality"] = soul.persona.soul_file
        if soul.voice.tts_engine:
            overrides["ai"]["tts_engine"] = soul.voice.tts_engine
        if soul.voice.tts_voice:
            overrides["ai"]["tts_voice"] = soul.voice.tts_voice

        overrides["persona"] = soul.persona.model_dump(exclude_none=True)
        overrides["model"] = soul.model.model_dump(exclude_none=True)

        if soul.model.backend_type:
            btype = soul.model.backend_type
            overrides.setdefault("backend", {})["type"] = btype
            if soul.model.model_name:
                overrides["backend"].setdefault(btype, {})["model"] = soul.model.model_name

        if soul.inference:
            overrides["inference"] = soul.inference.model_dump(exclude_none=True)
        if soul.voice:
            overrides["voice"] = soul.voice.model_dump(exclude_none=True)
        if getattr(soul, "vision", None):
            v_dump = soul.vision.model_dump(exclude_none=True)
            if v_dump:
                overrides["vision"] = v_dump
        if soul.payload:
            p_dump = soul.payload.model_dump(exclude_none=True)
            overrides["payload"] = p_dump
            overrides["payload_control"] = dict(p_dump)
    else:
        if bool(data.get("reset_to_global_default")):
            overrides = {}
        else:
            overrides = {"active_global_preset": ""}

    set_session_config(session_id, overrides)


def _emit_post_activation_hooks(soul: SoulProfile | None, soul_id: str, session_id: str | None, cfg_mgr) -> None:
    active_cfg_mgr = cfg_mgr or getattr(sys, "hecos_config_manager", None)

    if soul:
        logger.info(f"[GlobalPresets] About to emit persona_switched for '{soul.persona.soul_file}'")
        from hecos.core.events import emit

        emit("persona_switched", {"new_persona": soul.persona.soul_file})
        logger.info("[GlobalPresets] persona_switched emitted OK")

        try:
            base_cfg = active_cfg_mgr.config if active_cfg_mgr else {}
            if base_cfg.get("backend", {}).get("ollama", {}).get("warmup_model", False):
                from hecos.core.llm.ollama_lifecycle import OllamaLifecycleManager

                OllamaLifecycleManager.get_instance().maybe_warmup_model(
                    base_cfg, delay=0.5, session_id=session_id
                )
        except Exception as _we:
            logger.debug(f"[GlobalPresets] Soul LLM warm-up skipped: {_we}")

        try:
            from hecos.modules.web_ui.extensions.presenter.feed import add_feed_entry

            st = soul.payload.send_tools if (soul.payload and soul.payload.send_tools is not None) else True
            s_name = soul.meta.name if (soul.meta and soul.meta.name) else (soul_id or "Preset")
            msg = (
                f"🛠️ Preset '{s_name}' active: Native Tool Calling (function schemas loaded)."
                if st
                else f"⚡ Preset '{s_name}' active: Direct Commands (tool schemas stripped, maximum speed)."
            )
            add_feed_entry("action_confirm", msg, session_id=session_id)
        except Exception:
            pass
    else:
        logger.info("[GlobalPresets] Base Configuration (No Preset) activated — syncing base persona")
        try:
            base_p = (active_cfg_mgr.config if active_cfg_mgr else {}).get("ai", {}).get("active_personality")
            if base_p:
                from hecos.core.events import emit

                emit("persona_switched", {"new_persona": base_p})
        except Exception:
            pass


def activate_soul_preset(data: dict, cfg_mgr, serialize_fn):
    """Execute full global or per-session preset activation and return Flask JSON response."""
    soul_id = data.get("soul_id")
    session_id = data.get("session_id")

    if soul_id is None:
        return jsonify({"ok": False, "error": "Missing soul_id"}), 400

    soul = None
    if soul_id != "":
        soul = get_soul(soul_id)
        if not soul:
            return jsonify({"ok": False, "error": "Soul not found"}), 404
    elif "soul" in data and data["soul"]:
        soul = SoulProfile.model_validate(data["soul"])

    logger.info(
        f"[GlobalPresets] /activate: soul_id='{soul_id}', session_id='{session_id}', "
        f"soul_name='{soul.meta.name if soul else 'None'}'"
    )

    if not session_id or session_id == "global":
        if cfg_mgr:
            _apply_global_preset_patch(cfg_mgr, soul_id, soul)
            if soul:
                _sync_audio_config_for_soul(soul)
                _sync_vision_config_for_soul(soul)
    else:
        _apply_session_preset_overrides(session_id, soul_id, soul, data)

    _emit_post_activation_hooks(soul, soul_id, session_id, cfg_mgr)
    return jsonify({"ok": True, "soul": serialize_fn(soul) if soul else None})

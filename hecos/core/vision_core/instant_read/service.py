"""
hecos/core/vision_core/instant_read/service.py
Orchestrates on-demand Instant Optical Read:
1. Optional preemption: immediately halts any playing TTS & active LLM turn.
2. RAM-only frame capture (browser high-res frame OR FrameBroker hardware fallback).
3. Privacy-locked VLM analysis (`local_ollama` default, Cloud ONLY if unlocked).
4. Synchronized Optical Telemetry HUD pulse + Chat bubble persistence + TTS readout
   honoring sidebar Voice Output toggle (or user-configured voice_policy).
"""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, Optional

from hecos.core.vision_core.instant_read.delivery import _InstantReadDeliveryMixin
from hecos.core.vision_core.monitor import get_vision_monitor


def is_global_voice_enabled() -> bool:
    from hecos.core.proactive.voice_dispatcher import is_global_voice_enabled as _fn
    return _fn()


def generate_dynamic_announcement(*args, **kwargs):
    from hecos.core.proactive.generation import generate_dynamic_announcement as _fn
    return _fn(*args, **kwargs)


def append_proactive_message_to_active_session(*args, **kwargs):
    from hecos.core.proactive.chat_bridge import append_proactive_message_to_active_session as _fn
    return _fn(*args, **kwargs)


def _clean_text(text: str) -> str:
    from hecos.core.proactive.generation import clean_proactive_text
    return clean_proactive_text(text)


def interrupt_active_outputs(*, stop_tts: bool = True, stop_llm: bool = True) -> Dict[str, Any]:
    """Immediately silence active TTS/Companion speech and cancel running chat generation."""
    stopped = {"tts": False, "proactive_voice": False, "turns_cancelled": 0}
    if stop_tts:
        try:
            from hecos.core.proactive.voice_dispatcher import ProactiveVoiceDispatcher
            ProactiveVoiceDispatcher.stop_active_playback()
            stopped["proactive_voice"] = True
        except Exception:
            pass
        try:
            from hecos.core.audio.tts_manager import TTSManager
            TTSManager.stop()
            stopped["tts"] = True
        except Exception:
            pass
        try:
            from hecos.modules.web_ui.server import get_state_manager
            sm = get_state_manager()
            if sm is not None:
                sm.system_speaking = False
                sm.speaking_session_id = None
                sm.speaking_persona = ""
                sm.speaking_source = ""
        except Exception:
            pass

    if stop_llm:
        try:
            from hecos.core.agent.turn_control import cancel_all_turns
            stopped["turns_cancelled"] = int(cancel_all_turns(by_user=True) or 0)
        except Exception:
            pass
        try:
            from hecos.modules.web_ui.server import get_state_manager
            sm = get_state_manager()
            if sm is not None:
                sm.webui_stop_requested = True
        except Exception:
            pass
    return stopped


class InstantOpticalReadService(_InstantReadDeliveryMixin):
    """Stateless-per-call coordinator for Instant Optical Read."""

    def __init__(self) -> None:
        self._voice = None

    def _get_voice(self):
        if self._voice is None:
            from hecos.core.proactive.voice_dispatcher import ProactiveVoiceDispatcher
            self._voice = ProactiveVoiceDispatcher()
        return self._voice

    @staticmethod
    def _resolve_persona_and_language() -> tuple[Any, Any, Dict[str, Any], str, str, str, str, str, str]:
        """Resolve CompanionConfig, active/dedicated Global Preset, persona identity, avatar, and spoken language."""
        from hecos.core.proactive.composer import resolve_persona_identity, resolve_preset_config
        from hecos.core.proactive.config.schema import CompanionConfig
        from hecos.core.proactive.config.store import load_companion_config
        from hecos.core.proactive.generation import resolve_spoken_language
        from hecos.core.proactive.policy import PolicyDecision

        try:
            comp_cfg = load_companion_config()
            eff_preset_id = str(getattr(comp_cfg, "dedicated_preset_id", "") or "").strip()
            comp_lang = str(getattr(comp_cfg, "language", "auto") or "auto")
        except Exception:
            comp_cfg = CompanionConfig()
            eff_preset_id = ""
            comp_lang = "auto"

        stub_decision = PolicyDecision(
            allowed=True,
            reason="instant_read",
            event_type="vision.instant.read",
            severity="info",
            autonomy_profile=str(getattr(comp_cfg, "autonomy_profile", "hecos") or "hecos"),
            effective_preset_id=eff_preset_id,
            effective_address_user_as=str(getattr(comp_cfg, "address_user_as", "Admin") or "Admin"),
            effective_instructions=str(getattr(comp_cfg, "custom_instructions", "") or ""),
        )
        merged_cfg, preset_id, preset_name = resolve_preset_config(stub_decision)
        persona_name, avatar_url, avatar_type = resolve_persona_identity(merged_cfg)
        lang_code, _ = resolve_spoken_language(comp_lang, merged_cfg)
        return comp_cfg, stub_decision, merged_cfg, preset_id, preset_name, persona_name, avatar_url, avatar_type, lang_code

    @staticmethod
    def _resolve_viewer_name(svc: Any, fallback_name: str) -> str:
        try:
            tracker = getattr(svc, "tracker", None)
            st = tracker.get_state() if tracker and hasattr(tracker, "get_state") else {}
            if isinstance(st, dict) and st.get("present"):
                primary = st.get("primary_person") or {}
                if isinstance(primary, dict) and primary.get("display_name"):
                    return str(primary["display_name"]).strip()
        except Exception:
            pass
        return str(fallback_name or "Admin").strip()

    def execute(
        self,
        *,
        image_b64: Optional[str] = None,
        camera_id: Optional[str] = None,
        focus_mode: Optional[str] = None,
        delivery_mode: Optional[str] = None,
        session_id: Optional[str] = None,
        has_chat_frontend: bool = False,
        interrupt_active: Optional[bool] = None,
        analyze_fn: Optional[Callable[..., Dict[str, Any]]] = None,
        llm_generate_fn: Optional[Callable[..., Any]] = None,
    ) -> Dict[str, Any]:
        """Run immediate optical capture + Chat-turn prep OR 2-stage Companion Persona readout."""
        from hecos.core.vision_core import get_vision_core

        t0 = time.perf_counter()
        svc = get_vision_core()
        cfg = svc.get_config(force_reload=True)
        ir_cfg = cfg.instant_read

        if not cfg.enabled:
            return {"ok": False, "error": "Visual Perception is disabled in Vision settings."}
        if not ir_cfg.enabled:
            return {"ok": False, "error": "Instant Optical Read is disabled in Vision settings."}

        should_interrupt = ir_cfg.interrupt_active_speech if interrupt_active is None else bool(interrupt_active)
        preempt_info = interrupt_active_outputs(stop_tts=True, stop_llm=True) if should_interrupt else {}

        frame = svc.capture_frame(camera_id=camera_id, image_b64=image_b64, explicit_user_action=True)
        if frame is None:
            return {
                "ok": False,
                "error": "No camera frame available. Open Webcam Feed, enable Live Vision, or connect a camera.",
                "interrupted": preempt_info,
            }

        mon = get_vision_monitor()
        cam_id = frame.source_id or str(camera_id or cfg.camera_hub.active_camera_id or "camera")
        cam_name = frame.source_kind or cam_id

        eff_focus = str(focus_mode or ir_cfg.focus_mode or "auto").strip().lower()
        if eff_focus not in ("auto", "ocr_text", "object_detail"):
            eff_focus = "auto"

        eff_delivery = str(delivery_mode or getattr(ir_cfg, "delivery_mode", "chat_message") or "chat_message").strip().lower()
        if eff_delivery not in ("chat_message", "proactive_companion"):
            eff_delivery = "chat_message"

        if eff_delivery == "chat_message" and has_chat_frontend:
            return self._prepare_chat_turn_snap(frame, ir_cfg, mon, cam_id, eff_focus, preempt_info, t0)

        (
            comp_cfg, stub_decision, merged_cfg, preset_id, preset_name,
            persona_name, avatar_url, avatar_type, lang_code,
        ) = self._resolve_persona_and_language()

        res = self._run_vlm_stage1(frame, cfg, ir_cfg, mon, cam_id, cam_name, eff_focus, lang_code, analyze_fn)
        raw_text = str(res.get("description") or "").strip()
        raw_observation = _clean_text(raw_text) if raw_text else ""
        mode_used = str(res.get("mode_used") or "local_ollama")

        if not (res.get("ok") and raw_observation):
            err_msg = str(res.get("error") or "VLM returned an empty optical description.")
            mon.record_vlm_result(
                ok=False, camera_id=cam_id, camera_name=cam_name,
                category="instant_read", mode_used=mode_used, error=err_msg,
            )
            return {"ok": False, "error": err_msg, "interrupted": preempt_info, "mode_used": mode_used}

        viewer_name = self._resolve_viewer_name(svc, stub_decision.effective_address_user_as)
        stub_decision.effective_address_user_as = viewer_name
        read_text, stage2_backend = self._synthesize_persona_stage2(
            raw_observation, mode_used, viewer_name, eff_focus, lang_code,
            stub_decision, comp_cfg, merged_cfg, llm_generate_fn,
        )

        mon.record_vlm_result(
            ok=True, camera_id=cam_id, camera_name=cam_name,
            category="instant_read", subject=eff_focus, action="instant_read",
            summary=read_text, notable_change=read_text, emitted=True,
            mode_used=stage2_backend, event_type="vision.instant.read",
        )
        return self._deliver_proactive_readout(
            t0=t0, ir_cfg=ir_cfg, stub_decision=stub_decision, merged_cfg=merged_cfg,
            preset_id=preset_id, preset_name=preset_name, persona_name=persona_name,
            avatar_url=avatar_url, avatar_type=avatar_type, lang_code=lang_code,
            viewer_name=viewer_name, eff_focus=eff_focus, read_text=read_text,
            stage2_backend=stage2_backend, session_id=session_id, preempt_info=preempt_info,
        )

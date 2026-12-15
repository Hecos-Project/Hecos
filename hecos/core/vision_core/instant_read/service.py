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
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, Optional

from hecos.core.logging import logger
from hecos.core.proactive.chat_bridge import (
    _resolve_active_session_id,
    append_proactive_message_to_active_session,
    build_proactive_model_info,
)
from hecos.core.proactive.composer import resolve_persona_identity, resolve_preset_config
from hecos.core.proactive.config.store import load_companion_config
from hecos.core.proactive.generation import clean_proactive_text, resolve_spoken_language
from hecos.core.proactive.policy import PolicyDecision
from hecos.core.proactive.voice_dispatcher import (
    ProactiveVoiceDispatcher,
    is_global_voice_enabled,
)
from hecos.core.vision_core.config.store import is_incognito
from hecos.core.vision_core.instant_read.prompt_builder import build_instant_read_prompt
from hecos.core.vision_core.monitor import get_vision_monitor
from hecos.core.vision_core.scene.scene_analyzer import analyze_ephemeral_scene


def interrupt_active_outputs(*, stop_tts: bool = True, stop_llm: bool = True) -> Dict[str, Any]:
    """Immediately silence active TTS/Companion speech and cancel running chat generation."""
    stopped = {"tts": False, "proactive_voice": False, "turns_cancelled": 0}
    if stop_tts:
        try:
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


class InstantOpticalReadService:
    """Stateless-per-call coordinator for Instant Optical Read."""

    def __init__(self) -> None:
        self._voice = ProactiveVoiceDispatcher()

    @staticmethod
    def _resolve_persona_and_language() -> tuple[Dict[str, Any], str, str, str, str, str, str]:
        """Resolve active/dedicated Global Preset, persona identity, avatar, and spoken language."""
        try:
            comp_cfg = load_companion_config()
            eff_preset_id = str(getattr(comp_cfg, "dedicated_preset_id", "") or "").strip()
            comp_lang = str(getattr(comp_cfg, "language", "auto") or "auto")
        except Exception:
            eff_preset_id = ""
            comp_lang = "auto"

        stub_decision = PolicyDecision(
            allowed=True,
            reason="instant_read",
            event_type="vision.instant.read",
            severity="info",
            autonomy_profile="hecos",
            effective_preset_id=eff_preset_id,
        )
        merged_cfg, preset_id, preset_name = resolve_preset_config(stub_decision)
        persona_name, avatar_url, avatar_type = resolve_persona_identity(merged_cfg)
        lang_code, _ = resolve_spoken_language(comp_lang, merged_cfg)
        return merged_cfg, preset_id, preset_name, persona_name, avatar_url, avatar_type, lang_code

    def execute(
        self,
        *,
        image_b64: Optional[str] = None,
        camera_id: Optional[str] = None,
        focus_mode: Optional[str] = None,
        interrupt_active: Optional[bool] = None,
        analyze_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Run one immediate capture + VLM read + voice/chat dispatch."""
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

        frame = svc.capture_frame(
            camera_id=camera_id,
            image_b64=image_b64,
            explicit_user_action=True,
        )
        if frame is None:
            return {
                "ok": False,
                "error": "No camera frame available. Open Webcam Feed, enable Live Vision, or connect a camera.",
                "interrupted": preempt_info,
            }

        mon = get_vision_monitor()
        cam_id = frame.source_id or str(camera_id or cfg.camera_hub.active_camera_id or "camera")
        cam_name = frame.source_kind or cam_id

        (
            merged_cfg,
            preset_id,
            preset_name,
            persona_name,
            avatar_url,
            avatar_type,
            lang_code,
        ) = self._resolve_persona_and_language()

        eff_focus = str(focus_mode or ir_cfg.focus_mode or "auto").strip().lower()
        if eff_focus not in ("auto", "ocr_text", "object_detail"):
            eff_focus = "auto"

        prompt = build_instant_read_prompt(
            focus_mode=eff_focus,
            language_code=lang_code,
            custom_prompt=ir_cfg.custom_prompt,
        )

        try:
            mon.record_vlm_start(
                camera_id=cam_id,
                camera_name=cam_name,
                motion_score=1.0,
                trigger="instant_read",
            )
            analyzer = analyze_fn or analyze_ephemeral_scene
            res = analyzer(
                frame,
                cfg,
                custom_prompt=prompt,
                max_resolution_px=int(ir_cfg.vlm_max_resolution_px),
                jpeg_quality=int(ir_cfg.vlm_jpeg_quality),
                num_predict=int(ir_cfg.vlm_num_predict),
                timeout_sec=int(ir_cfg.vlm_timeout_sec),
            )
        finally:
            frame.wipe()

        raw_text = str((res or {}).get("description") or "").strip()
        read_text = clean_proactive_text(raw_text) if raw_text else ""
        mode_used = str((res or {}).get("mode_used") or "local_ollama")

        if not (res and res.get("ok") and read_text):
            err_msg = str((res or {}).get("error") or "VLM returned an empty optical description.")
            mon.record_vlm_result(
                ok=False,
                camera_id=cam_id,
                camera_name=cam_name,
                category="instant_read",
                mode_used=mode_used,
                error=err_msg,
            )
            return {
                "ok": False,
                "error": err_msg,
                "interrupted": preempt_info,
                "mode_used": mode_used,
            }

        mon.record_vlm_result(
            ok=True,
            camera_id=cam_id,
            camera_name=cam_name,
            category="instant_read",
            subject=eff_focus,
            action="instant_read",
            summary=read_text,
            notable_change=read_text,
            emitted=True,
            mode_used=mode_used,
            event_type="vision.instant.read",
        )

        # Voice output obeys the master sidebar/system Voice Output toggle identically to normal chat
        should_speak = is_global_voice_enabled()

        target_sid = _resolve_active_session_id() or ""
        audio_url = ""
        auto_play_browser = False
        if should_speak:
            # Force fresh synthesis for Instant Read without cooldown suppression
            ProactiveVoiceDispatcher.stop_active_playback()
            audio_url, auto_play_browser = self._voice.synthesize_and_route(
                read_text,
                merged_cfg,
                voice_output="auto",
                is_interactive_test=False,
                dry_run=False,
                session_id=target_sid,
                persona_name=persona_name,
            )

        event_id = f"vis_snap_{uuid.uuid4().hex[:8]}"
        rich_model_info = build_proactive_model_info(
            event_id=event_id,
            event_type="vision.instant.read",
            severity="info",
            source="VISION_INSTANT_READ",
            preset_id=preset_id,
            preset_name=preset_name,
            persona_name=persona_name,
            backend_used=mode_used,
            style_used=f"instant_read:{eff_focus}",
            failover_mode="none",
            merged_config=merged_cfg,
            audio_url=audio_url,
        )

        channels = ["webui_toast"]
        if ir_cfg.post_to_chat:
            channels.insert(0, "webui_chat")
        if audio_url:
            channels.append("voice_tts")

        chat_session_id = ""
        if ir_cfg.post_to_chat:
            chat_session_id = append_proactive_message_to_active_session(
                read_text,
                event_id=event_id,
                event_type="vision.instant.read",
                severity="info",
                source="VISION_INSTANT_READ",
                preset_id=preset_id,
                preset_name=preset_name,
                persona_name=persona_name,
                backend_used=mode_used,
                style_used=f"instant_read:{eff_focus}",
                failover_mode="none",
                merged_config=merged_cfg,
                model_info_override=rich_model_info,
                audio_url=audio_url,
            ) or ""

        sse_payload: Dict[str, Any] = {
            "event_id": event_id,
            "event_type": "vision.instant.read",
            "source": "VISION_INSTANT_READ",
            "severity": "info",
            "autonomy_profile": "instant",
            "text": read_text,
            "language": lang_code,
            "preset_id": preset_id,
            "preset_name": preset_name,
            "persona_name": persona_name,
            "avatar_url": avatar_url,
            "avatar_type": avatar_type,
            "backend_used": mode_used,
            "failover_mode": "none",
            "style_used": f"instant_read:{eff_focus}",
            "channels": channels,
            "audio_url": audio_url,
            "auto_play_browser": auto_play_browser,
            "model_info": rich_model_info,
            "is_interactive_test": False,
            "show_toast": True,
            "show_in_chat": bool(ir_cfg.post_to_chat),
            "session_id": chat_session_id or target_sid,
            "dry_run": False,
            "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        }

        try:
            from hecos.modules.web_ui.server import get_state_manager
            sm = get_state_manager()
            if sm is not None:
                sm.add_event("companion_event", sse_payload)
        except Exception as exc:
            logger.debug(f"[VISION:INSTANT] SSE emit skipped: {exc}")

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        logger.info(
            f"[VISION:INSTANT] Read completed in {elapsed_ms}ms | focus={eff_focus} | "
            f"mode={mode_used} | speak={should_speak} | incognito={is_incognito()}"
        )
        return {
            "ok": True,
            "text": read_text,
            "focus_mode": eff_focus,
            "mode_used": mode_used,
            "elapsed_ms": elapsed_ms,
            "audio_url": audio_url,
            "spoke": bool(audio_url),
            "interrupted": preempt_info,
            "event": sse_payload,
        }

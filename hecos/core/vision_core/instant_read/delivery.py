"""
hecos/core/vision_core/instant_read/delivery.py
Chat-turn prep, Stage-1 VLM inspection, Stage-2 Persona rewrite, and proactive delivery mixin
for InstantOpticalReadService.
"""
from __future__ import annotations

import sys
import time
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, Optional

from hecos.core.logging import logger
from hecos.core.vision_core.config.store import is_incognito
from hecos.core.vision_core.instant_read.prompt_builder import (
    build_instant_chat_instruction,
    build_instant_read_prompt,
)
from hecos.core.vision_core.monitor import get_vision_monitor
from hecos.core.vision_core.scene.scene_analyzer import analyze_ephemeral_scene


def _svc_mod():
    """Access service module dynamically so unittest.mock patches on service.py stay effective."""
    return sys.modules[__package__ + ".service"]


class _InstantReadDeliveryMixin:
    """Mixin encapsulating Instant Read execution stages and delivery pipelines."""

    def _prepare_chat_turn_snap(self, frame, ir_cfg, mon, cam_id: str, eff_focus: str, preempt_info: dict, t0: float) -> Dict[str, Any]:
        try:
            img_dict = frame.to_b64_dict(
                name="instant_snap.jpg",
                max_px=int(ir_cfg.vlm_max_resolution_px),
                jpeg_quality=int(ir_cfg.vlm_jpeg_quality),
            )
        finally:
            frame.wipe()

        mon.push_system_notice(
            phase="vlm_inspecting",
            kind="INSTANT_READ",
            severity="ok",
            title="Instant Snap captured -> routed to Chat",
            detail=f"focus={eff_focus}",
            camera_id=cam_id,
        )
        chat_prompt = build_instant_chat_instruction(
            focus_mode=eff_focus,
            custom_prompt=ir_cfg.custom_prompt,
        )
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        logger.info(
            f"[VISION:INSTANT] Prepared Chat turn SNAP in {elapsed_ms}ms | "
            f"focus={eff_focus} | cam={cam_id} | incognito={is_incognito()}"
        )
        return {
            "ok": True,
            "delivery_mode": "chat_message",
            "focus_mode": eff_focus,
            "chat_prompt": chat_prompt,
            "image_dict": img_dict,
            "interrupted": preempt_info,
            "elapsed_ms": elapsed_ms,
        }

    def _run_vlm_stage1(self, frame, cfg, ir_cfg, mon, cam_id: str, cam_name: str, eff_focus: str, lang_code: str, analyze_fn: Optional[Callable[..., Dict[str, Any]]]) -> Dict[str, Any]:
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
        return res or {}

    def _synthesize_persona_stage2(
        self,
        raw_observation: str,
        mode_used: str,
        viewer_name: str,
        eff_focus: str,
        lang_code: str,
        stub_decision,
        comp_cfg,
        merged_cfg: dict,
        llm_generate_fn: Optional[Callable[..., Any]],
    ) -> tuple[str, str]:
        svc_mod = _svc_mod()
        read_text = raw_observation
        stage2_backend = mode_used
        try:
            from hecos.core.proactive.failover import resolve_execution_backend
            route = resolve_execution_backend(merged_cfg, comp_cfg.failover)
            if route.use_llm and route.backend_type != "template":
                stage2_event = {
                    "type": "vision.instant.read",
                    "severity": "info",
                    "payload": {
                        "viewer_in_front": viewer_name,
                        "optical_observation": raw_observation,
                        "focus_mode": eff_focus,
                    },
                }
                stage2_directive = (
                    f"You are speaking directly in first person to {viewer_name}, who just pressed SNAP to ask "
                    f"what you see right now. NEVER refer to {viewer_name} in the third person (do NOT say "
                    f"'there is a man/person sitting'). Address {viewer_name} naturally in character using "
                    f"your Global Preset personality, keeping all visible facts/text from optical_observation accurate."
                )
                persona_line = svc_mod.generate_dynamic_announcement(
                    stage2_event,
                    stub_decision,
                    comp_cfg,
                    effective_cfg=route.effective_config,
                    backend_type=route.backend_type,
                    lang_code=lang_code,
                    localized_reference=raw_observation,
                    style_mode="creative_live",
                    event_meta={"llm_directive": stage2_directive},
                    llm_generate_fn=llm_generate_fn,
                )
                if persona_line:
                    read_text = persona_line
                    stage2_backend = route.backend_type
        except Exception as exc:
            logger.debug(f"[VISION:INSTANT] Stage-2 Persona synthesis fallback to Stage-1 observation: {exc}")
        return read_text, stage2_backend

    def _deliver_proactive_readout(
        self,
        *,
        t0: float,
        ir_cfg,
        stub_decision,
        merged_cfg: dict,
        preset_id: str,
        preset_name: str,
        persona_name: str,
        avatar_url: str,
        avatar_type: str,
        lang_code: str,
        viewer_name: str,
        eff_focus: str,
        read_text: str,
        stage2_backend: str,
        session_id: Optional[str],
        preempt_info: dict,
    ) -> Dict[str, Any]:
        svc_mod = _svc_mod()
        should_speak = svc_mod.is_global_voice_enabled()

        from hecos.core.proactive.chat_bridge import (
            _resolve_active_session_id,
            build_proactive_model_info,
        )
        from hecos.core.proactive.voice_dispatcher import ProactiveVoiceDispatcher

        target_sid = str(session_id or "").strip() or _resolve_active_session_id() or ""
        audio_url, auto_play_browser = "", False
        if should_speak:
            ProactiveVoiceDispatcher.stop_active_playback()
            audio_url, auto_play_browser = self._get_voice().synthesize_and_route(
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
            backend_used=stage2_backend,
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
            chat_session_id = svc_mod.append_proactive_message_to_active_session(
                read_text,
                event_id=event_id,
                event_type="vision.instant.read",
                severity="info",
                source="VISION_INSTANT_READ",
                preset_id=preset_id,
                preset_name=preset_name,
                persona_name=persona_name,
                backend_used=stage2_backend,
                style_used=f"instant_read:{eff_focus}",
                failover_mode="none",
                merged_config=merged_cfg,
                model_info_override=rich_model_info,
                audio_url=audio_url,
                session_id=target_sid or None,
            ) or ""

        sse_payload: Dict[str, Any] = {
            "event_id": event_id,
            "event_type": "vision.instant.read",
            "source": "VISION_INSTANT_READ",
            "severity": "info",
            "autonomy_profile": stub_decision.autonomy_profile,
            "text": read_text,
            "language": lang_code,
            "preset_id": preset_id,
            "preset_name": preset_name,
            "persona_name": persona_name,
            "avatar_url": avatar_url,
            "avatar_type": avatar_type,
            "backend_used": stage2_backend,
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
            f"[VISION:INSTANT] Companion SNAP completed in {elapsed_ms}ms | viewer='{viewer_name}' | "
            f"focus={eff_focus} | backend={stage2_backend} | speak={should_speak} | incognito={is_incognito()}"
        )
        return {
            "ok": True,
            "delivery_mode": "proactive_companion",
            "text": read_text,
            "viewer_name": viewer_name,
            "focus_mode": eff_focus,
            "mode_used": stage2_backend,
            "elapsed_ms": elapsed_ms,
            "audio_url": audio_url,
            "spoke": bool(audio_url),
            "interrupted": preempt_info,
            "event": sse_payload,
        }

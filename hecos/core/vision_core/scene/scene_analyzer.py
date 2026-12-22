"""
hecos/core/vision_core/scene/scene_analyzer.py
Privacy-locked visual scene description wrapper for live camera frames.
Used by Proactive Companion (visual banter/greetings) and any future module needing
semantic scene understanding from an EphemeralFrame.
- Enforces OpticalPrivacyConfig: camera frames stay strictly LOCAL Ollama unless
  cloud_vision_unlocked AND allow_cloud_vision_on_camera are explicitly enabled.
- Always blocks Cloud calls in Incognito mode.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, Optional

from hecos.core.logging import logger
from hecos.core.vision_core.camera.frame_broker import EphemeralFrame
from hecos.core.vision_core.config.schema import VisionConfig
from hecos.core.vision_core.config.store import is_incognito

DEFAULT_SCENE_PROMPT = (
    "Describe briefly and objectively what is visible in this live webcam frame in 2-3 sentences: "
    "presence of person(s), approximate lighting, visible posture/expression or notable desk items "
    "(e.g. headphones, coffee mug, glasses, hoodie). Do not speculate about sensitive identity details."
)


def analyze_ephemeral_scene(
    frame: EphemeralFrame,
    cfg: VisionConfig,
    *,
    custom_prompt: Optional[str] = None,
    max_resolution_px: Optional[int] = None,
    jpeg_quality: Optional[int] = None,
    num_predict: Optional[int] = None,
    timeout_sec: Optional[int] = None,
    num_ctx: Optional[int] = None,
    temperature: Optional[float] = None,
    repeat_penalty: Optional[float] = None,
    flip_horizontal: bool = False,
) -> Dict[str, Any]:
    """Run privacy-gated visual inspection on a RAM-only EphemeralFrame."""
    if frame is None or not frame.jpeg_bytes:
        return {"ok": False, "error": "empty_frame", "description": ""}
    if not cfg.enabled:
        return {"ok": False, "error": "vision_disabled", "description": ""}

    # Build sanitized vision config dict enforcing Local-Only Camera Lock
    raw_cfg = cfg.model_dump(mode="json")
    bridge = dict(raw_cfg.get("bridge") or {})
    bridge["enabled"] = True

    if num_predict is not None:
        bridge["num_predict"] = int(num_predict)
    if timeout_sec is not None:
        bridge["timeout_sec"] = int(timeout_sec)
    if num_ctx is not None and int(num_ctx) > 0:
        bridge["num_ctx"] = int(num_ctx)
    if temperature is not None:
        bridge["temperature"] = max(0.0, min(1.5, float(temperature)))
    if repeat_penalty is not None:
        bridge["repeat_penalty"] = max(0.8, min(1.6, float(repeat_penalty)))

    allow_cloud = (
        bool(cfg.optical_privacy.cloud_vision_unlocked)
        and bool(cfg.optical_privacy.allow_cloud_vision_on_camera)
        and not is_incognito()
    )
    if not allow_cloud:
        bridge["mode"] = "local_ollama"
    raw_cfg["bridge"] = copy.deepcopy(bridge)

    px_limit = int(max_resolution_px) if max_resolution_px is not None else 0
    q_val = int(jpeg_quality) if jpeg_quality is not None else int(getattr(cfg, "jpeg_quality", 85) or 85)

    prompt = str(custom_prompt or DEFAULT_SCENE_PROMPT).strip()
    try:
        from hecos.modules.web_ui.vision.inspector import inspect_image
        img_dict = frame.to_b64_dict(
            "live_optical_frame.jpg",
            max_px=px_limit,
            jpeg_quality=q_val,
            flip_horizontal=bool(flip_horizontal),
        )
        desc = inspect_image(img_dict, custom_prompt=prompt, config=raw_cfg)
        if desc:
            return {
                "ok": True,
                "description": str(desc).strip(),
                "cloud_allowed": allow_cloud,
                "mode_used": bridge.get("mode", "local_ollama"),
            }
        return {
            "ok": False,
            "error": "vision_inspector_returned_empty",
            "description": "",
            "cloud_allowed": allow_cloud,
            "mode_used": bridge.get("mode", "local_ollama"),
        }
    except Exception as exc:
        logger.warning(f"[VISION:SCENE] Scene analysis error: {exc}")
        return {"ok": False, "error": str(exc), "description": "", "cloud_allowed": allow_cloud}

"""
tests/test_proactive_optimizations.py
Targeted regression tests for Proactive Companion & Live Vision optimizations:
- Camera spatial perspective grounding (unmirrored front camera vs mirrored feed)
- Optional horizontal flip strictly on ephemeral VLM copy (never mutating frame.bgr)
- Real persona YAML loading in live_persona_context (description + tone + marked traits)
- Lexical similarity deduplication suppressing near-identical single-pass commentary
- Rollback of suppressed vision.live.* comments from spoken memory in ProactiveEngine
- Richer Proactive Companion creative generation (token budget, opener anti-repetition, viewer name)
"""
from __future__ import annotations

import base64
import io
import json
import os
import sys
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.config.schemas.vision_schema import (
    VisionCameraHubConfig,
    VisionConfig,
    VisionLiveVisionConfig,
    VisionOpticalPrivacyConfig,
)
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.engine import ProactiveEngine
from hecos.core.proactive.generation.creative_generator import (
    RecentPhrasesMemory,
    generate_dynamic_announcement,
    get_phrase_memory,
)
from hecos.core.proactive.journal import ProactiveJournal
from hecos.core.proactive.policy import PolicyDecision
from hecos.core.vision_core.camera.frame_broker import EphemeralFrame
from hecos.core.vision_core.camera.frame_encoder import encode_frame_to_b64_dict
from hecos.core.vision_core.scene.live_persona_context import resolve_live_persona_context
from hecos.core.vision_core.scene.live_prompt_builder import build_live_vlm_prompt
from hecos.core.vision_core.scene.live_watcher import (
    EVT_VISION_LIVE_COMMENTARY,
    LiveVisionWatcher,
)


def _make_split_frame() -> EphemeralFrame:
    """Create a 160x100 frame: LEFT half blue (BGR 255,0,0), RIGHT half red (BGR 0,0,255)."""
    bgr = np.zeros((100, 160, 3), dtype=np.uint8)
    bgr[:, :80] = (255, 0, 0)   # left = blue
    bgr[:, 80:] = (0, 0, 255)   # right = red
    ok, enc = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 98])
    assert ok
    return EphemeralFrame(
        bgr=bgr,
        jpeg_bytes=enc.tobytes(),
        width=160,
        height=100,
        source_id="usb_0",
        source_kind="usb",
        captured_at=1000.0,
    )


def test_spatial_perspective_prompt_unmirrored_vs_mirrored():
    # Default unmirrored front-facing camera: LEFT of image = person's RIGHT hand
    p_unmirrored = build_live_vlm_prompt(
        camera_id="usb_0",
        camera_name="Desk Cam",
        time_of_day="morning",
        history=[],
        now_ts=1000.0,
        viewer_name="Tony",
        single_pass_commentary=True,
        language_name="Italian",
        cfg_obj=VisionConfig(
            camera_hub=VisionCameraHubConfig(camera_feed_mirrored=False),
            live_vision=VisionLiveVisionConfig(mirror_vlm_frames=False),
        ),
    )
    assert "UNMIRRORED FRONT CAMERA" in p_unmirrored
    assert "LEFT side of the image = the person's anatomical RIGHT side" in p_unmirrored
    assert "RIGHT side of the image = the person's anatomical LEFT side" in p_unmirrored
    assert "MANDATORY OUTPUT LANGUAGE FOR `comment_text`" in p_unmirrored
    assert "EXCLUSIVELY in Italian" in p_unmirrored

    # Opt-in VLM horizontal mirror switches prompt cleanly to mirrored view
    p_mirrored = build_live_vlm_prompt(
        camera_id="usb_0",
        camera_name="Desk Cam",
        time_of_day="morning",
        history=[],
        now_ts=1000.0,
        cfg_obj=VisionConfig(
            camera_hub=VisionCameraHubConfig(camera_feed_mirrored=False),
            live_vision=VisionLiveVisionConfig(mirror_vlm_frames=True),
        ),
    )
    assert "MIRRORED VIEW" in p_mirrored
    assert "LEFT side of the image is the person's LEFT side" in p_mirrored


def test_frame_encoder_horizontal_flip_does_not_mutate_source_bgr():
    fr = _make_split_frame()
    # Original left pixel is blue (B=255, R=0)
    assert int(fr.bgr[50, 10, 0]) > 200 and int(fr.bgr[50, 10, 2]) < 30

    flipped = encode_frame_to_b64_dict(
        bgr=fr.bgr,
        jpeg_bytes=fr.jpeg_bytes,
        width=fr.width,
        height=fr.height,
        max_px=0,
        jpeg_quality=95,
        flip_horizontal=True,
    )
    # Source BGR array MUST remain untouched (HUD/Face Identity coordinates preserved)
    assert int(fr.bgr[50, 10, 0]) > 200 and int(fr.bgr[50, 10, 2]) < 30

    # Decoded JPEG must have RED on the left and BLUE on the right (RGB in PIL)
    with Image.open(io.BytesIO(base64.b64decode(flipped["data_b64"]))) as im:
        left_px = im.getpixel((10, 50))
        right_px = im.getpixel((150, 50))
        assert left_px[0] > 200 and left_px[2] < 40    # Red on left
        assert right_px[2] > 200 and right_px[0] < 40  # Blue on right


def test_live_persona_context_loads_real_persona_yaml():
    fake_cfg = {
        "ai": {"active_personality": "Urania_9800", "tts_voice": "it_IT-serena-high"},
    }
    with patch("hecos.core.proactive.composer.resolve_preset_config", return_value=(fake_cfg, "urania_9800_gp", "Urania 9800 GP")):
        ctx = resolve_live_persona_context()
    assert ctx["persona_name"] == "Urania 9800"
    assert ctx["language_name"] == "Italian"
    assert ctx["style_hint"] != ""
    assert "sarcastic" in ctx["style_hint"].lower() or "sarcastica" in ctx["style_hint"].lower()
    # Physical body measurement block must NOT leak into style_hint
    assert "34D" not in ctx["style_hint"]
    assert "CORPO IN PELLE SINTETICA" not in ctx["style_hint"]


def test_lexical_similarity_suppresses_near_identical_single_pass_comments():
    cfg = VisionConfig(
        enabled=True,
        optical_privacy=VisionOpticalPrivacyConfig(shutter_open=True),
        live_vision=VisionLiveVisionConfig(
            enabled=True,
            reactivity_profile="live",
            heartbeat_vlm_sec=0.0,
            commentary_mode="continuous",
            single_pass_commentary=True,
            enforce_category_cooldowns=False,
            min_comment_interval_sec=1.0,
            duplicate_window_sec=15,
        ),
    )
    colors = [(30, 80, 150), (210, 190, 40), (20, 20, 20)]
    turn = {"n": 0}

    def _cap(*_a, **_kw):
        f = _make_split_frame()
        f.bgr[:, :] = colors[turn["n"] % len(colors)]
        turn["n"] += 1
        return f

    # Tick 1 and Tick 2 differ by only ONE word ("tuo") despite slightly different action string
    responses = [
        {"ok": True, "description": json.dumps({
            "scene_summary": "Tony at desk.",
            "category": "appearance",
            "subject": "Tony",
            "action": "clenched fist",
            "should_comment": True,
            "urgency": "info",
            "comment_text": "Guarda come il pugno destro è lì che si stringe mentre la mano sinistra gestisce il mouse blu.",
        })},
        {"ok": True, "description": json.dumps({
            "scene_summary": "Tony at desk.",
            "category": "appearance",
            "subject": "Tony",
            "action": "clenching fist",
            "should_comment": True,
            "urgency": "info",
            "comment_text": "Guarda come il tuo pugno destro è lì che si stringe mentre la mano sinistra gestisce il mouse blu.",
        })},
        {"ok": True, "description": json.dumps({
            "scene_summary": "Tony smiling and raising a coffee mug.",
            "category": "object_shown",
            "subject": "coffee mug",
            "action": "lifting mug",
            "should_comment": True,
            "urgency": "info",
            "comment_text": "Finalmente una pausa caffè meritata, eh Tony? Spero sia bello carico!",
        })},
    ]
    idx = {"i": 0}
    emitted = []

    def _ana(*_a, **_kw):
        out = responses[idx["i"]]
        idx["i"] += 1
        return out

    watcher = LiveVisionWatcher(
        get_cfg_fn=lambda: cfg,
        capture_fn=_cap,
        analyze_fn=_ana,
        is_busy_fn=lambda: False,
        emit_event_fn=lambda etype, payload, **kw: emitted.append((etype, payload)),
    )
    with patch("hecos.core.vision_core.scene.live_watcher.is_incognito", return_value=False):
        r1 = watcher.process_single_camera_tick(now_mono=10.0, now_wall=1010.0)
        assert r1["emitted"] is True

        r2 = watcher.process_single_camera_tick(now_mono=20.0, now_wall=1020.0)
        assert r2["emitted"] is False
        assert r2["gate_reason"] == "similar_recent_comment"

        r3 = watcher.process_single_camera_tick(now_mono=30.0, now_wall=1030.0)
        assert r3["emitted"] is True
    assert len(emitted) == 2


def test_suppressed_live_event_rolls_back_spoken_memory(tmp_path):
    cfg_v = VisionConfig(
        enabled=True,
        optical_privacy=VisionOpticalPrivacyConfig(shutter_open=True),
        live_vision=VisionLiveVisionConfig(enabled=True),
    )
    watcher = LiveVisionWatcher(get_cfg_fn=lambda: cfg_v)
    line = "Ottimo tempismo con quel pollice alzato, Tony!"
    watcher.record_spoken_line("usb_0", line, category="gesture", ts=1000.0)
    assert watcher.get_status()["recent_spoken_count"] == 1

    eng = ProactiveEngine()
    eng._journal = ProactiveJournal(db_path=str(tmp_path / "rb_test.db"))
    eng._outbox._journal = eng._journal

    # First event sets cooldown; second event is suppressed -> must roll back from spoken memory
    comp_cfg = CompanionConfig(enabled=True, default_style_mode="creative_live", language="it")
    comp_cfg.rules[EVT_VISION_LIVE_COMMENTARY].cooldown_sec = 60

    class _FakeVC:
        live_watcher = watcher

    with patch("hecos.core.vision_core.get_vision_core", return_value=_FakeVC()):
        ev1 = {
            "id": "e1",
            "type": EVT_VISION_LIVE_COMMENTARY,
            "source": "VISION_LIVE",
            "severity": "info",
            "payload": {"camera_id": "usb_0", "precomposed_text": "Prima frase consegnata."},
        }
        r1 = eng.process_event(ev1, cfg_override=comp_cfg, active_preset_override={}, ignore_quiet_hours=True)
        assert r1["delivered"] is True

        ev2 = {
            "id": "e2",
            "type": EVT_VISION_LIVE_COMMENTARY,
            "source": "VISION_LIVE",
            "severity": "info",
            "payload": {"camera_id": "usb_0", "precomposed_text": line},
        }
        r2 = eng.process_event(ev2, cfg_override=comp_cfg, active_preset_override={}, ignore_quiet_hours=True)
        assert r2["suppressed"] is True
        assert watcher.get_status()["recent_spoken_count"] == 0


def test_creative_generator_richer_budget_openers_and_viewer_name():
    mem = RecentPhrasesMemory()
    mem.remember("topic_a", "Guarda come splende il sole oggi.")
    mem.remember("topic_b", "Ehi Tony, come procede la giornata?")
    openers = mem.get_recent_openers(limit=5)
    assert "Ehi Tony, come" in openers
    assert "Guarda come splende" in openers

    captured = {}

    def _fake_llm(*, user_text, external_config, **_kw):
        captured["user_text"] = user_text
        captured["special"] = external_config["ai"]["special_instructions"]
        captured["num_predict"] = external_config["backend"]["ollama"]["num_predict"]
        return "Finalmente un attimo di respiro, Tony! Hai già deciso cosa fare per la prossima mossa?"

    get_phrase_memory().clear()
    get_phrase_memory().remember("companion.social.friendly_checkin", "Ehi Admin, come va oggi?")

    cfg = CompanionConfig(enabled=True, max_spoken_tokens=110, language="it")
    assert cfg.max_spoken_tokens == 110

    decision = PolicyDecision(
        allowed=True,
        reason="allowed",
        event_type="companion.social.friendly_checkin",
        severity="info",
        autonomy_profile="hecos",
        effective_channels=["webui_chat"],
        effective_style_mode="creative_live",
        effective_address_user_as="Admin",
    )
    eff_cfg = {"backend": {"ollama": {"model": "qwen3.5:9b"}}, "ai": {}}
    out = generate_dynamic_announcement(
        {"type": "companion.social.friendly_checkin", "payload": {"viewer_name": "Tony"}},
        decision,
        cfg,
        effective_cfg=eff_cfg,
        backend_type="ollama",
        lang_code="it",
        localized_reference="Ciao Admin!",
        style_mode="creative_live",
        llm_generate_fn=_fake_llm,
    )
    assert out is not None and "Tony" in out
    assert "as 'Tony'" in captured["special"]
    assert "2 to 3 sentence" in captured["special"]
    assert captured["num_predict"] >= 180
    assert "Recent opening words to AVOID reusing" in captured["user_text"]


def test_piper_global_preset_voice_overrides_base_onnx_model_in_audio_metadata():
    from hecos.core.llm.payload_tracker import classify_audio_backend_metadata

    base_audio_cfg = {
        "active_engine": "piper",
        "onnx_model": r"C:\Hecos\bin\piper\it_IT-paola-medium.onnx",
        "stt_engine": "whisper_local",
        "stt_whisper": {"model_size": "small"},
    }
    # Global Preset overrides Piper voice to Serena -> tts_model & tts_label MUST show Serena, not Paola
    meta = classify_audio_backend_metadata(
        audio_cfg=base_audio_cfg,
        tts_engine="piper",
        tts_voice="it_IT-serena-high",
    )
    assert meta["tts_voice"] == "it_IT-serena-high"
    assert meta["tts_model"] == "it_IT-serena-high"
    assert meta["tts_label"] == "Local (piper · it_IT-serena-high)"

    # When no preset voice override is passed, falls back cleanly to audio.yaml onnx_model
    meta_fb = classify_audio_backend_metadata(
        audio_cfg=base_audio_cfg,
        tts_engine="piper",
        tts_voice=None,
    )
    assert meta_fb["tts_voice"] == "it_IT-paola-medium"
    assert meta_fb["tts_model"] == "it_IT-paola-medium"
    assert meta_fb["tts_label"] == "Local (piper · it_IT-paola-medium)"


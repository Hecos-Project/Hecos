"""Regression tests for Hecos Instant Optical Read (Chat Turn + 2-Stage Companion + HKS)."""
from __future__ import annotations

import os
import sys
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from flask import Flask
from flask_login import LoginManager, UserMixin

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.config.schemas.vision_schema import VisionConfig, VisionInstantReadConfig  # noqa: E402
from hecos.core.proactive.config.schema import CompanionConfig  # noqa: E402
from hecos.core.proactive.policy import PolicyDecision  # noqa: E402
from hecos.core.vision_core.camera.frame_broker import EphemeralFrame  # noqa: E402
from hecos.core.vision_core.instant_read import (  # noqa: E402
    InstantOpticalReadService,
    build_instant_chat_instruction,
    build_instant_read_prompt,
)
from hecos.modules.web_ui.routes_shortcuts import DEFAULT_BINDINGS  # noqa: E402


class _FakeUser(UserMixin):
    id = "admin"
    username = "admin"


def _make_fake_frame() -> EphemeralFrame:
    bgr = np.zeros((240, 320, 3), dtype=np.uint8)
    return EphemeralFrame(
        bgr=bgr,
        jpeg_bytes=b"\xff\xd8\xff\xd9",
        width=320,
        height=240,
        source_id="usb_0",
        source_kind="usb",
        captured_at=1234.0,
    )


def test_instant_read_schema_and_prompts():
    cfg = VisionConfig()
    assert cfg.instant_read.enabled is True
    assert cfg.instant_read.delivery_mode == "chat_message"
    assert cfg.instant_read.focus_mode == "auto"
    assert cfg.instant_read.vlm_max_resolution_px == 1280
    assert cfg.instant_read.interrupt_active_speech is True
    assert not hasattr(cfg.instant_read, "voice_policy")

    p_ocr = build_instant_read_prompt(focus_mode="ocr_text", language_code="it", custom_prompt="Read totals")
    assert "Italian" in p_ocr
    assert "verbatim" in p_ocr.lower()
    assert "Read totals" in p_ocr

    p_chat = build_instant_chat_instruction(focus_mode="object_detail", custom_prompt="Check brand")
    assert "camera snapshot" in p_chat.lower()
    assert "Check brand" in p_chat


def test_instant_read_chat_message_delivery_prepares_ram_image_and_preempts():
    cfg = VisionConfig()
    cfg.instant_read = VisionInstantReadConfig(
        enabled=True,
        delivery_mode="chat_message",
        focus_mode="auto",
        interrupt_active_speech=True,
    )
    frame = _make_fake_frame()
    fake_svc = SimpleNamespace(
        get_config=lambda force_reload=False: cfg,
        capture_frame=lambda **kw: frame,
    )

    svc = InstantOpticalReadService()
    with patch("hecos.core.vision_core.get_vision_core", return_value=fake_svc), \
         patch("hecos.core.vision_core.instant_read.service.interrupt_active_outputs", return_value={"tts": True, "turns_cancelled": 1}) as mock_int:
        res = svc.execute(has_chat_frontend=True)

    assert res["ok"] is True
    assert res["delivery_mode"] == "chat_message"
    assert res["image_dict"]["data_b64"]
    assert res["image_dict"]["mime_type"] == "image/jpeg"
    assert "camera snapshot" in res["chat_prompt"].lower()
    mock_int.assert_called_once_with(stop_tts=True, stop_llm=True)
    assert frame.jpeg_bytes == b""  # wiped strictly in RAM


def test_instant_read_proactive_companion_2stage_persona_and_viewer_identity():
    cfg = VisionConfig()
    cfg.instant_read = VisionInstantReadConfig(
        enabled=True,
        delivery_mode="proactive_companion",
        focus_mode="ocr_text",
        interrupt_active_speech=True,
    )
    frame = _make_fake_frame()
    fake_tracker = SimpleNamespace(
        get_state=lambda: {"present": True, "primary_person": {"display_name": "Tony"}},
    )
    fake_svc = SimpleNamespace(
        get_config=lambda force_reload=False: cfg,
        capture_frame=lambda **kw: frame,
        tracker=fake_tracker,
    )
    comp_cfg = CompanionConfig()
    stub_dec = PolicyDecision(
        allowed=True,
        reason="instant_read",
        event_type="vision.instant.read",
        severity="info",
        autonomy_profile="hecos",
    )

    svc = InstantOpticalReadService()
    with patch("hecos.core.vision_core.get_vision_core", return_value=fake_svc), \
         patch("hecos.core.vision_core.instant_read.service.interrupt_active_outputs", return_value={}), \
         patch.object(InstantOpticalReadService, "_resolve_persona_and_language", return_value=(comp_cfg, stub_dec, {"backend": {"type": "ollama", "ollama": {"model": "gemma"}}}, "urania_9800_gp", "Urania 9800 GP", "Urania_9800", "", "image", "it")), \
         patch("hecos.core.vision_core.instant_read.service.is_global_voice_enabled", return_value=False), \
         patch("hecos.core.proactive.failover.is_ollama_reachable", return_value=(True, "gemma")), \
         patch("hecos.core.vision_core.instant_read.service.generate_dynamic_announcement", return_value="Tony, vedo la scadenza 12/2026 sull'etichetta!") as mock_stage2, \
         patch.object(svc._get_voice(), "synthesize_and_route") as mock_tts, \
         patch("hecos.core.vision_core.instant_read.service.append_proactive_message_to_active_session", return_value="sess_explicit") as mock_append:

        res = svc.execute(
            delivery_mode="proactive_companion",
            session_id="sess_explicit",
            has_chat_frontend=True,
            analyze_fn=lambda f, c, **kw: {
                "ok": True,
                "description": "Etichetta con testo scadenza 12/2026.",
                "mode_used": "local_ollama",
            },
        )

    assert res["ok"] is True
    assert res["delivery_mode"] == "proactive_companion"
    assert res["viewer_name"] == "Tony"
    assert res["text"] == "Tony, vedo la scadenza 12/2026 sull'etichetta!"
    assert res["spoke"] is False  # sidebar TTS toggle is OFF
    mock_tts.assert_not_called()
    mock_stage2.assert_called_once()
    assert mock_stage2.call_args.args[0]["payload"]["viewer_in_front"] == "Tony"
    assert mock_append.call_args.kwargs["session_id"] == "sess_explicit"


def test_instant_read_proactive_speaks_when_sidebar_tts_is_on():
    cfg = VisionConfig()
    cfg.instant_read = VisionInstantReadConfig(enabled=True, delivery_mode="proactive_companion")
    frame = _make_fake_frame()
    fake_svc = SimpleNamespace(get_config=lambda force_reload=False: cfg, capture_frame=lambda **kw: frame, tracker=None)
    comp_cfg = CompanionConfig()
    stub_dec = PolicyDecision(allowed=True, reason="instant_read", event_type="vision.instant.read", severity="info", autonomy_profile="hecos")
    svc = InstantOpticalReadService()

    with patch("hecos.core.vision_core.get_vision_core", return_value=fake_svc), \
         patch("hecos.core.vision_core.instant_read.service.interrupt_active_outputs", return_value={}), \
         patch.object(InstantOpticalReadService, "_resolve_persona_and_language", return_value=(comp_cfg, stub_dec, {}, "u", "U", "U", "", "image", "it")), \
         patch("hecos.core.vision_core.instant_read.service.generate_dynamic_announcement", return_value="Vedo una scadenza 12/2026."), \
         patch("hecos.core.vision_core.instant_read.service.is_global_voice_enabled", return_value=True), \
         patch.object(svc._get_voice(), "synthesize_and_route", return_value=("/api/ext/companion/audio/clip1", True)) as mock_tts, \
         patch("hecos.core.vision_core.instant_read.service.append_proactive_message_to_active_session", return_value="sess_1"):
        res = svc.execute(
            delivery_mode="proactive_companion",
            analyze_fn=lambda f, c, **kw: {"ok": True, "description": "Scadenza 12/2026.", "mode_used": "local_ollama"},
        )
    assert res["ok"] is True
    assert res["spoke"] is True
    assert res["audio_url"] == "/api/ext/companion/audio/clip1"
    mock_tts.assert_called_once()


def test_instant_read_route_and_hks_defaults():
    assert DEFAULT_BINDINGS.get("vision.instant_read") == "f2"
    assert DEFAULT_BINDINGS.get("vision.toggle_live") == "alt+v"

    from hecos.modules.web_ui.extensions.vision_core.main import init_routes

    app = Flask("instant_read_route_test")
    app.secret_key = "test-secret"
    lm = LoginManager(app)

    @lm.user_loader
    def _load(uid):
        return _FakeUser()

    with patch("hecos.modules.web_ui.extensions.vision_core.main.start_vision_core"):
        init_routes(app)

    with app.test_client() as cl:
        with cl.session_transaction() as sess:
            sess["_user_id"] = "admin"
        with patch(
            "hecos.core.vision_core.instant_read.InstantOpticalReadService.execute",
            return_value={"ok": True, "delivery_mode": "chat_message", "chat_prompt": "Look", "image_dict": {"data_b64": "x"}},
        ) as mock_exec:
            r = cl.post(
                "/api/ext/vision_core/instant-read",
                json={"focus_mode": "ocr_text", "delivery_mode": "chat_message", "session_id": "s1", "has_chat_frontend": True},
            )
            assert r.status_code == 200
            data = r.get_json()
            assert data["ok"] is True
            assert data["delivery_mode"] == "chat_message"
            assert mock_exec.call_args.kwargs["session_id"] == "s1"
            assert mock_exec.call_args.kwargs["has_chat_frontend"] is True

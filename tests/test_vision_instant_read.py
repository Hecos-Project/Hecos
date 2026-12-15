"""Regression tests for Hecos Instant Optical Read (modular backend + API + HKS)."""
from __future__ import annotations

import logging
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

from hecos.config.schemas.vision_schema import VisionConfig, VisionInstantReadConfig
from hecos.core.vision_core.camera.frame_broker import EphemeralFrame
from hecos.core.vision_core.instant_read import (
    InstantOpticalReadService,
    build_instant_read_prompt,
)
from hecos.modules.web_ui.routes_shortcuts import DEFAULT_BINDINGS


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


def test_instant_read_schema_and_prompt_builder():
    cfg = VisionConfig()
    assert cfg.instant_read.enabled is True
    assert cfg.instant_read.focus_mode == "auto"
    assert cfg.instant_read.vlm_max_resolution_px == 1280
    assert cfg.instant_read.interrupt_active_speech is True
    assert not hasattr(cfg.instant_read, "voice_policy")

    p_ocr = build_instant_read_prompt(focus_mode="ocr_text", language_code="it", custom_prompt="Read totals")
    assert "Italian" in p_ocr
    assert "verbatim" in p_ocr.lower()
    assert "Read totals" in p_ocr

    p_obj = build_instant_read_prompt(focus_mode="object_detail", language_code="en")
    assert "English" in p_obj
    assert "foreground" in p_obj.lower()


def test_instant_read_preempts_and_respects_sidebar_tts_toggle():
    cfg = VisionConfig()
    cfg.instant_read = VisionInstantReadConfig(
        enabled=True,
        focus_mode="ocr_text",
        interrupt_active_speech=True,
    )
    frame = _make_fake_frame()
    fake_svc = SimpleNamespace(
        get_config=lambda force_reload=False: cfg,
        capture_frame=lambda **kw: frame,
    )

    svc = InstantOpticalReadService()
    with patch("hecos.core.vision_core.get_vision_core", return_value=fake_svc), \
         patch("hecos.core.vision_core.instant_read.service.interrupt_active_outputs", return_value={"tts": True, "turns_cancelled": 1}) as mock_int, \
         patch.object(InstantOpticalReadService, "_resolve_persona_and_language", return_value=({}, "urania", "Urania", "Urania", "", "image", "it")), \
         patch("hecos.core.vision_core.instant_read.service.is_global_voice_enabled", return_value=False), \
         patch.object(svc._voice, "synthesize_and_route") as mock_tts, \
         patch("hecos.core.vision_core.instant_read.service.append_proactive_message_to_active_session", return_value="sess_1") as mock_append, \
         patch("hecos.core.vision_core.instant_read.service._resolve_active_session_id", return_value="sess_1"):

        res = svc.execute(
            analyze_fn=lambda f, c, **kw: {
                "ok": True,
                "description": "**Ingredienti**: Farina 00, Zucchero.",
                "mode_used": "local_ollama",
            }
        )

    assert res["ok"] is True
    assert res["spoke"] is False
    assert res["audio_url"] == ""
    assert "Ingredienti" in res["text"]
    assert "**" not in res["text"]
    mock_int.assert_called_once_with(stop_tts=True, stop_llm=True)
    mock_tts.assert_not_called()
    mock_append.assert_called_once()
    assert frame.jpeg_bytes == b""  # wiped cleanly in RAM


def test_instant_read_speaks_when_sidebar_tts_is_on():
    cfg = VisionConfig()
    cfg.instant_read = VisionInstantReadConfig(enabled=True)
    frame_a = _make_fake_frame()
    fake_svc_a = SimpleNamespace(get_config=lambda force_reload=False: cfg, capture_frame=lambda **kw: frame_a)
    svc = InstantOpticalReadService()

    with patch("hecos.core.vision_core.get_vision_core", return_value=fake_svc_a), \
         patch("hecos.core.vision_core.instant_read.service.interrupt_active_outputs", return_value={}), \
         patch.object(InstantOpticalReadService, "_resolve_persona_and_language", return_value=({}, "u", "U", "U", "", "image", "it")), \
         patch("hecos.core.vision_core.instant_read.service.is_global_voice_enabled", return_value=True), \
         patch.object(svc._voice, "synthesize_and_route", return_value=("/api/ext/companion/audio/clip1", True)) as mock_tts, \
         patch("hecos.core.vision_core.instant_read.service.append_proactive_message_to_active_session", return_value="sess_1"), \
         patch("hecos.core.vision_core.instant_read.service._resolve_active_session_id", return_value="sess_1"):
        res = svc.execute(analyze_fn=lambda f, c, **kw: {"ok": True, "description": "Scadenza 12/2026.", "mode_used": "local_ollama"})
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
            return_value={"ok": True, "text": "Etichetta letta.", "spoke": True},
        ) as mock_exec:
            r = cl.post("/api/ext/vision_core/instant-read", json={"focus_mode": "ocr_text"})
            assert r.status_code == 200
            data = r.get_json()
            assert data["ok"] is True
            assert data["text"] == "Etichetta letta."
            mock_exec.assert_called_once()

"""
Regression tests for Piper voice resolution, override precedence, TTSCache key normalization,
Global Preset Manager Piper preset/inference preset merging, and /api/audio/test draft priority.
"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from flask import Flask
import jinja2

from hecos.core.audio.tts.piper_engine import PiperEngine
from hecos.core.audio.tts_cache import TTSCache
from hecos.core.global_presets.merger import merge_soul_into_config
from hecos.core.global_presets.schema import SoulMeta, SoulProfile, SoulVoice
from hecos.modules.web_ui.routes_audio_stream import init_audio_stream_routes


def test_piper_resolve_params_resolves_onnx_without_extension_and_prefers_overrides():
    engine = PiperEngine()
    fake_audio_cfg = {
        "onnx_model": os.path.join(_REPO_ROOT, "bin", "piper", "it_IT-paola-medium.onnx"),
        "noise_scale": 0.6,
        "noise_w": 0.8,
        "sentence_silence": 0.2,
        "speed": 1.0,
        "volume": 1.0,
    }
    with patch("hecos.core.audio.device_manager.get_audio_config", return_value=fake_audio_cfg):
        resolved = engine._resolve_piper_params(
            {
                "tts_voice": "it_IT-serena-high",
                "piper_noise_scale": 1.2,
                "piper_sentence_silence": 0.35,
                "piper_speed": 1.15,
            }
        )

    assert os.path.basename(resolved["model_path"]).lower() == "it_it-serena-high.onnx"
    assert os.path.isfile(resolved["model_path"])
    assert resolved["noise_scale"] == 1.2
    assert resolved["sentence_silence"] == 0.35
    assert resolved["speed"] == 1.15


def test_tts_cache_normalizes_piper_onnx_suffix_and_tracks_piper_params(tmp_path):
    cache = TTSCache(cache_dir=str(tmp_path))

    v1, p1 = cache._extract_voice_and_params(
        "piper",
        {"tts_voice": "it_IT-serena-high", "piper_noise_scale": 1.2, "piper_sentence_silence": 0.35},
    )
    v2, p2 = cache._extract_voice_and_params(
        "piper",
        {"onnx_model": os.path.join(_REPO_ROOT, "bin", "piper", "it_IT-serena-high.onnx"), "piper_noise_scale": 1.2, "piper_sentence_silence": 0.35},
    )

    assert v1 == "it_it-serena-high"
    assert v1 == v2
    assert p1 == p2
    assert p1["noise_scale"] == 1.2
    assert p1["sentence_silence"] == 0.35


def test_merge_soul_into_config_applies_piper_inference_preset():
    base_cfg = {
        "ai": {"tts_engine": "piper", "tts_voice": "it_IT-paola-medium", "voice_overrides": {}},
        "audio": {},
        "voice": {},
    }
    fake_acfg = {
        "piper_presets": {},
        "piper_inference_presets": {
            "Expressive & Dynamic": {
                "speed": 1.05,
                "noise_scale": 1.2,
                "noise_w": 1.2,
                "sentence_silence": 0.25,
                "volume": 1.0,
            }
        },
    }
    soul = SoulProfile(
        meta=SoulMeta(id="test_piper_soul", name="Test Piper Soul"),
        voice=SoulVoice(
            tts_engine="piper",
            tts_voice="it_IT-serena-high",
            piper_inference_preset="Expressive & Dynamic",
        ),
    )

    with patch("hecos.core.audio.device_manager.get_audio_config", return_value=fake_acfg):
        merged = merge_soul_into_config(base_cfg, soul)

    assert merged["ai"]["tts_engine"] == "piper"
    assert merged["ai"]["tts_voice"] == "it_IT-serena-high"
    vo = merged["ai"]["voice_overrides"]
    assert vo["piper_inference_preset"] == "Expressive & Dynamic"
    assert vo["piper_speed"] == 1.05
    assert vo["piper_noise_scale"] == 1.2
    assert vo["piper_noise_w"] == 1.2
    assert vo["piper_sentence_silence"] == 0.25
    assert vo["piper_volume"] == 1.0


def test_audio_test_route_keeps_draft_over_saved_disk_preset(tmp_path):
    app = Flask(__name__)
    fake_cfg_mgr = SimpleNamespace(
        config={
            "ai": {"tts_engine": "piper", "tts_voice": "it_IT-paola-medium", "voice_overrides": {}},
            "audio": {
                "piper_presets": {},
                "piper_inference_presets": {
                    "Expressive & Dynamic": {
                        "speed": 1.05,
                        "noise_scale": 1.2,
                        "noise_w": 1.2,
                        "sentence_silence": 0.25,
                        "volume": 1.0,
                    }
                },
            },
            "voice": {},
        }
    )
    fake_logger = MagicMock()
    init_audio_stream_routes(app, fake_cfg_mgr, _REPO_ROOT, fake_logger)

    saved_disk_soul = SoulProfile(
        meta=SoulMeta(id="urania_9800_gp", name="Urania Disk"),
        voice=SoulVoice(tts_engine="piper", tts_voice="it_IT-paola-medium"),
    )

    captured = {}
    done_evt = threading.Event()

    def _fake_generate(text, cfg, job_id=None, bypass_cache=False):
        captured["text"] = text
        captured["session_overrides"] = dict((cfg or {}).get("session_overrides", {}))
        done_evt.set()
        return str(tmp_path / "dummy.wav"), "dummy_id"

    with patch("hecos.core.global_presets.manager.get_active_soul_id", return_value="urania_9800_gp"), \
         patch("hecos.core.global_presets.manager.get_soul", return_value=saved_disk_soul), \
         patch("hecos.modules.web_ui.routes_chat_tts.generate_voice_file", side_effect=_fake_generate), \
         patch("hecos.modules.web_ui.routes_chat_tts.set_last_audio_path"), \
         patch("hecos.core.audio.voice.stop_voice"), \
         patch("hecos.modules.web_ui.routes_chat.stop_voice_generation"):
        client = app.test_client()
        resp = client.post(
            "/api/audio/test",
            json={
                "text": "Prova Serena",
                "mode": "web",
                "preset_id": "urania_9800_gp",
                "draft": {
                    "voice": {
                        "tts_engine": "piper",
                        "tts_voice": "it_IT-serena-high",
                        "piper_inference_preset": "Expressive & Dynamic",
                    }
                },
            },
        )
        assert resp.status_code == 200
        assert resp.get_json()["ok"] is True
        assert done_evt.wait(timeout=3.0)

    so = captured["session_overrides"]
    assert so["tts_engine"] == "piper"
    assert so["tts_voice"] == "it_IT-serena-high"
    assert so["piper_noise_scale"] == 1.2
    assert so["piper_sentence_silence"] == 0.25


def test_chat_global_presets_template_parses_with_piper_controls():
    tpl_path = Path(_REPO_ROOT) / "hecos" / "modules" / "web_ui" / "templates" / "modules" / "chat_global_presets.html"
    src = tpl_path.read_text(encoding="utf-8")
    env = jinja2.Environment()
    env.parse(src)
    for dom_id in (
        "sf-piper-controls",
        "sf-piper-preset-select",
        "sf-piper-inference-preset-select",
        "sf-piper-speed",
        "sf-piper-silence",
        "sf-piper-noise-scale",
        "sf-piper-noise-w",
        "sf-piper-volume",
    ):
        assert dom_id in src

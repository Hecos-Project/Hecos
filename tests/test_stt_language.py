import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from flask import Flask

from hecos.config.schemas.audio_schema import AudioConfig
from hecos.core.audio.stt_language import resolve_stt_language, to_stt_locale
from hecos.modules.web_ui.routes_audio_settings import register_audio_settings_routes
from hecos.modules.web_ui.routes_audio_stream import init_audio_stream_routes


def test_audio_schema_has_stt_defaults():
    cfg = AudioConfig()
    assert cfg.stt_language == "auto"
    assert cfg.stt_engine == "whisper_local"
    assert cfg.stt_allow_cloud is False
    assert cfg.stt_whisper.autostart is True
    assert cfg.stt_whisper.model_size == "small"
    assert cfg.stt_whisper.quality_profile == "balanced"
    assert cfg.stt_whisper.device == "auto"
    assert cfg.stt_whisper.compute_type == "auto"
    assert cfg.stt_whisper.backend == "auto"


def test_to_stt_locale_normalization():
    assert to_stt_locale("it") == "it-IT"
    assert to_stt_locale("en") == "en-US"
    assert to_stt_locale("en_gb") == "en-GB"
    assert to_stt_locale("es-ES") == "es-ES"
    assert to_stt_locale("auto", fallback="fr-FR") == "fr-FR"


def test_resolve_stt_language_priority_and_auto_detection():
    # 1. Request override beats global audio.stt_language
    lang, src = resolve_stt_language(
        requested_lang="fr",
        audio_cfg={"stt_language": "en-GB"},
        system_cfg={"language": "it"},
    )
    assert (lang, src) == ("fr-FR", "request_override")

    # 2. Global audio.stt_language beats auto-detection when request is auto or empty
    lang, src = resolve_stt_language(
        requested_lang="auto",
        audio_cfg={"stt_language": "en-GB", "active_engine": "piper", "onnx_model": "it_IT-paola-medium.onnx"},
        system_cfg={"language": "it"},
    )
    assert (lang, src) == ("en-GB", "audio_config")

    # 3. Auto mode follows system.yaml language EVEN IF TTS voice is a different language
    lang, src = resolve_stt_language(
        audio_cfg={"stt_language": "auto", "active_engine": "piper", "onnx_model": r"C:\piper\it_IT-paola-medium.onnx"},
        system_cfg={"language": "en"},
    )
    assert (lang, src) == ("en-US", "system_config")

    # 4. 'tts' mode (via global audio.stt_language='tts' or per-request='tts') follows active TTS voice
    lang, src = resolve_stt_language(
        audio_cfg={"stt_language": "tts", "active_engine": "kokoro", "kokoro": {"lang_code": "auto", "voice": "bf_emma"}},
        system_cfg={"language": "it"},
    )
    assert (lang, src) == ("en-GB", "audio_tts_voice")

    lang, src = resolve_stt_language(
        audio_cfg={"stt_language": "tts", "active_engine": "xtts", "xtts": {"language": "es"}},
        system_cfg={"language": "en"},
    )
    assert (lang, src) == ("es-ES", "audio_tts_voice")

    lang, src = resolve_stt_language(
        requested_lang="tts",
        audio_cfg={"stt_language": "en-US", "active_engine": "piper", "onnx_model": r"C:\piper\it_IT-paola-medium.onnx"},
        system_cfg={"language": "en"},
    )
    assert (lang, src) == ("it-IT", "audio_tts_voice")

    # 5. Auto mode falls back to active TTS voice if system language is empty/auto
    lang, src = resolve_stt_language(
        audio_cfg={"stt_language": "auto", "active_engine": "piper", "onnx_model": r"C:\piper\it_IT-paola-medium.onnx"},
        system_cfg={"language": ""},
    )
    assert (lang, src) == ("it-IT", "audio_tts_voice")


def test_audio_config_api_persists_stt_language():
    app = Flask(__name__)
    stored = AudioConfig().model_dump()
    cfg_mgr = SimpleNamespace(config={"language": "en"})
    logger = MagicMock()

    with patch("hecos.core.audio.device_manager.get_audio_config", side_effect=lambda: dict(stored)), \
         patch("hecos.core.audio.device_manager._save_audio_config", side_effect=lambda c: stored.update(c) or True), \
         patch("hecos.core.audio.stt.preload_configured_stt"):
        register_audio_settings_routes(app, cfg_mgr, ".", logger)
        client = app.test_client()

        resp = client.post(
            "/api/audio/config",
            json={
                "stt_language": " en-GB ",
                "stt_engine": "whisper_local",
                "stt_whisper": {"model_size": "large-v3-turbo", "quality_profile": "accurate"},
            },
        )
        assert resp.status_code == 200
        assert resp.get_json()["ok"] is True
        assert stored["stt_language"] == "en-GB"
        assert stored["stt_engine"] == "whisper_local"
        assert stored["stt_whisper"]["model_size"] == "large-v3-turbo"
        assert stored["stt_whisper"]["quality_profile"] == "accurate"
        assert stored["stt_whisper"]["device"] == "auto"

        get_resp = client.get("/api/audio/config")
        assert get_resp.status_code == 200
        assert get_resp.get_json()["config"]["stt_language"] == "en-GB"
        assert get_resp.get_json()["config"]["stt_engine"] == "whisper_local"

        status_resp = client.get("/api/audio/stt-status")
        assert status_resp.status_code == 200
        status_body = status_resp.get_json()
        assert status_body["ok"] is True
        assert status_body["active_engine"] == "whisper_local"
        assert "whisper" in status_body

        unload_resp = client.post("/api/audio/stt/runtime", json={"action": "unload"})
        assert unload_resp.status_code == 200
        assert unload_resp.get_json()["ok"] is True

        with patch("hecos.setup.setup_stt.download_whisper_stt_engine", return_value={"loaded": True, "model_size": "small"}) as mock_pre:
            pre_resp = client.post("/api/audio/stt/runtime", json={"action": "preload", "stt_whisper": {"model_size": "small"}})
            assert pre_resp.status_code == 200
            assert pre_resp.get_json()["runtime"]["loaded"] is True
            mock_pre.assert_called_once()


def test_setup_pyproject_and_whisper_bootstrap(tmp_path):
    from hecos.setup.deps_guard import find_missing_dependencies
    from hecos.setup.setup_stt import (
        download_whisper_stt_engine,
        ensure_whisper_dependencies,
        is_whisper_model_cached,
    )

    _, missing = find_missing_dependencies(r"C:\Hecos\pyproject.toml", extras=())
    missing_names = {m.split(">")[0].split("<")[0].split("=")[0].strip().lower() for m in missing}
    for req in ("transformers", "huggingface_hub", "torch", "soundfile", "numpy", "speechrecognition", "pyaudio"):
        assert req not in missing_names, f"Core STT dep missing in pyproject/env check: {req}"

    assert ensure_whisper_dependencies("auto") is True

    # Missing faster-whisper triggers on-demand _run_pip_install
    with patch("hecos.setup.setup_stt._has_pkg", side_effect=lambda n: n in ("numpy", "soundfile")), \
         patch("hecos.setup.setup_stt._run_pip_install", return_value=True) as mock_pip:
        assert ensure_whisper_dependencies("faster_whisper") is True
        mock_pip.assert_called_once()
        assert "faster-whisper>=1.0.0,<2.0" in mock_pip.call_args.args[1]

    # Cache detection check
    assert is_whisper_model_cached("small", cache_dir=str(tmp_path)) is False
    snap_dir = tmp_path / "models--openai--whisper-small" / "snapshots" / "rev1"
    snap_dir.mkdir(parents=True)
    (snap_dir / "model.safetensors").write_bytes(b"stub")
    assert is_whisper_model_cached("small", cache_dir=str(tmp_path)) is True

    # First-run bootstrap triggers dependency check, model snapshot download, and preload
    with patch("hecos.setup.setup_stt.ensure_whisper_dependencies", return_value=True) as mock_deps, \
         patch("hecos.setup.setup_stt.is_whisper_model_cached", return_value=False), \
         patch("hecos.core.audio.stt.whisper_local_engine._resolve_backend", return_value="transformers"), \
         patch("huggingface_hub.snapshot_download") as mock_snap, \
         patch("hecos.core.audio.stt.whisper_local_engine.preload_whisper_local", return_value={"loaded": True, "model_size": "small"}) as mock_load:
        res = download_whisper_stt_engine({"model_size": "small", "quality_profile": "balanced"}, preload_to_memory=True)
        assert res["loaded"] is True
        mock_deps.assert_called_once()
        mock_snap.assert_called_once()
        mock_load.assert_called_once()


def test_stt_bootstrap_emits_centralized_logs(caplog):
    import logging
    from hecos.setup.setup_stt import _build_hf_progress_tqdm, download_whisper_stt_engine

    caplog.set_level(logging.DEBUG)
    tqdm_cls = _build_hf_progress_tqdm()
    if tqdm_cls is not None:
        bar = tqdm_cls(total=10 * 1024 * 1024, desc="model.safetensors", disable=True)
        bar.update(3 * 1024 * 1024)
        bar.close()

    with patch("hecos.setup.setup_stt.ensure_whisper_dependencies", return_value=True), \
         patch("hecos.setup.setup_stt.is_whisper_model_cached", return_value=False), \
         patch("hecos.core.audio.stt.whisper_local_engine._resolve_backend", return_value="transformers"), \
         patch("huggingface_hub.snapshot_download", return_value=r"C:\Hecos\models\whisper\small"), \
         patch("hecos.core.audio.stt.whisper_local_engine.preload_whisper_local", return_value={"loaded": True, "model_size": "small"}):
        download_whisper_stt_engine({"model_size": "small"}, preload_to_memory=True)

    joined = "\n".join(r.message for r in caplog.records)
    assert "[STT-SETUP] Bootstrap started" in joined
    assert "[STT-SETUP] Downloading Whisper 'small'" in joined
    assert "[STT-SETUP] Whisper 'small' download complete" in joined
    assert "[STT-SETUP] Bootstrap completed" in joined


def test_preload_configured_stt_respects_autostart_toggle():
    from hecos.core.audio.stt import stt_manager

    # When autostart=False, boot preload must NOT load Whisper into memory
    with patch.object(stt_manager, "_load_audio_cfg", return_value={"stt_engine": "whisper_local", "stt_whisper": {"autostart": False, "model_size": "small"}}), \
         patch.object(stt_manager, "preload_local_stt") as mock_preload:
        stt_manager.preload_configured_stt(delay=0.0, force=True)
        import time
        time.sleep(0.05)
        mock_preload.assert_not_called()

    # When autostart=True, boot preload DOES invoke preload_local_stt
    with patch.object(stt_manager, "_load_audio_cfg", return_value={"stt_engine": "whisper_local", "stt_whisper": {"autostart": True, "model_size": "small"}}), \
         patch.object(stt_manager, "preload_local_stt") as mock_preload:
        stt_manager.preload_configured_stt(delay=0.0, force=True)
        import time
        time.sleep(0.05)
        mock_preload.assert_called_once()


def test_transcribe_routes_to_whisper_local_and_normalizes_commands():
    import speech_recognition as sr
    from hecos.core.audio.stt import transcribe_audio_data
    from hecos.core.audio.stt.whisper_local_engine import _audio_data_to_float32_16k

    pcm = (b"\x10\x00" * 3200)
    audio = sr.AudioData(pcm, 16000, 2)
    samples, rate = _audio_data_to_float32_16k(audio)
    assert rate == 16000
    assert len(samples) == 3200

    with patch("hecos.core.audio.stt.stt_manager.transcribe_with_whisper_local", return_value="slash help") as mock_wl:
        text, lang, engine = transcribe_audio_data(
            audio,
            audio_cfg={
                "stt_engine": "whisper_local",
                "stt_language": "auto",
                "stt_whisper": {"model_size": "medium", "quality_profile": "accurate"},
            },
            system_cfg={"language": "en"},
        )
    assert (text, lang, engine) == ("/help", "en-US", "whisper_local")
    mock_wl.assert_called_once()
    assert mock_wl.call_args.kwargs["whisper_cfg"]["model_size"] == "medium"


def test_transcribe_endpoint_uses_global_stt_language_when_omitted():
    app = Flask(__name__)
    cfg_mgr = SimpleNamespace(
        config={
            "language": "en",
            "audio": {"stt_engine": "google", "stt_allow_cloud": True, "stt_language": "en-US"},
        }
    )
    logger = MagicMock()
    init_audio_stream_routes(app, cfg_mgr, ".", logger)
    client = app.test_client()

    captured = {}

    class DummyAudioFile:
        def __init__(self, path):
            self.path = path
        def __enter__(self):
            return object()
        def __exit__(self, *args):
            return False

    class DummyRecognizer:
        def record(self, src):
            return b"fake-audio"
        def recognize_google(self, audio_data, language=None, show_all=False):
            captured["language"] = language
            return "hello hecos"

    with patch("speech_recognition.AudioFile", DummyAudioFile), \
         patch("speech_recognition.Recognizer", DummyRecognizer):
        res = client.post(
            "/api/audio/transcribe",
            data={"audio_file": (io.BytesIO(b"RIFF0000WAVE"), "speech.wav")},
            content_type="multipart/form-data",
        )
        assert res.status_code == 200
        body = res.get_json()
        assert body["ok"] is True
        assert body["text"] == "hello hecos"
        assert body["language"] == "en-US"
        assert body["engine"] == "google"
        assert captured["language"] == "en-US"


def test_cloud_stt_blocked_without_consent_or_in_incognito():
    app = Flask(__name__)
    cfg_mgr = SimpleNamespace(
        config={"language": "en", "audio": {"stt_engine": "google", "stt_allow_cloud": False, "stt_language": "en-US"}}
    )
    logger = MagicMock()
    init_audio_stream_routes(app, cfg_mgr, ".", logger)
    client = app.test_client()

    class DummyAudioFile:
        def __init__(self, path):
            self.path = path
        def __enter__(self):
            return object()
        def __exit__(self, *args):
            return False

    class DummyRecognizer:
        def record(self, src):
            return b"fake-audio"

    with patch("speech_recognition.AudioFile", DummyAudioFile), \
         patch("speech_recognition.Recognizer", DummyRecognizer):
        res = client.post(
            "/api/audio/transcribe",
            data={"audio_file": (io.BytesIO(b"RIFF0000WAVE"), "speech.wav")},
            content_type="multipart/form-data",
        )
        assert res.status_code == 403
        assert res.get_json()["privacy_blocked"] is True

        # Even if stt_allow_cloud=True, Incognito mode still blocks cloud STT
        cfg_mgr.config["audio"]["stt_allow_cloud"] = True
        with patch("hecos.core.privacy.privacy_manager.is_incognito", return_value=True):
            res_inc = client.post(
                "/api/audio/transcribe",
                data={"audio_file": (io.BytesIO(b"RIFF0000WAVE"), "speech.wav")},
                content_type="multipart/form-data",
            )
            assert res_inc.status_code == 403
            assert res_inc.get_json()["privacy_blocked"] is True


def test_desktop_listen_uses_resolved_stt_language():
    import hecos.core.audio.listen as listen_mod

    captured = {}

    class FakeSource:
        CHUNK = 1024
        SAMPLE_RATE = 16000
        SAMPLE_WIDTH = 2
        stream = None
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    fake_source = FakeSource()
    fake_state = SimpleNamespace(system_speaking=False, listening_status=True, push_to_talk=False)
    fake_audio_data = SimpleNamespace(frame_data=b"\x01" * 8000)

    def fake_recognize(audio, language=None, show_all=False):
        captured["language"] = language
        return "open dashboard"

    with patch.object(listen_mod, "_persistent_source", fake_source), \
         patch.object(listen_mod, "_is_calibrated", True), \
         patch("hecos.core.audio.device_manager.get_audio_config", return_value={"stt_engine": "google", "stt_allow_cloud": True, "stt_language": "en-US", "energy_threshold": 450}), \
         patch.object(listen_mod._recognizer, "listen", return_value=fake_audio_data), \
         patch.object(listen_mod._recognizer, "recognize_google", side_effect=fake_recognize):
        out = listen_mod.listen(state=fake_state)

    assert out == "open dashboard"
    assert captured["language"] == "en-US"


def test_locale_files_valid_and_contain_stt_keys():
    import re
    from jinja2 import Environment, FileSystemLoader
    from hecos.core.i18n.translator import Translator

    root = Path(r"C:\Hecos\hecos\core\i18n\locales")
    mic_html = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\voice\card_microphone.html").read_text(encoding="utf-8")
    voice_html = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\config_voice.html").read_text(encoding="utf-8")
    routing_html = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\voice\card_routing.html").read_text(encoding="utf-8")
    sys_card_html = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\voice\card_system.html").read_text(encoding="utf-8")
    users_html = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\users\_users_profile_main.html").read_text(encoding="utf-8")
    referenced_keys = set(re.findall(r"t\('([^']+)'", mic_html + "\n" + voice_html + "\n" + routing_html + "\n" + sys_card_html))
    assert "webui_conf_voice_stt_title" in referenced_keys
    assert "webui_conf_voice_stt_engine" in referenced_keys
    assert "webui_conf_voice_macro_tts" in referenced_keys
    assert "webui_conf_voice_macro_stt" in referenced_keys
    assert "webui_conf_voice_tts_section_title" in referenced_keys
    assert "webui_conf_voice_system_listening" in referenced_keys
    assert "webui_conf_voice_system_voice" in referenced_keys
    assert "webui_conf_voice_tts_disabled_banner" in referenced_keys
    assert "webui_conf_voice_stt_disabled_banner" in referenced_keys

    for loc in ("en", "it", "es"):
        data = json.loads((root / loc / "webui" / "conf.json").read_text(encoding="utf-8"))
        voice_data = json.loads((root / loc / "webui" / "voice.json").read_text(encoding="utf-8"))
        combined = {**data, **voice_data}
        missing = sorted(k for k in referenced_keys if k not in combined)
        assert not missing, f"Locale '{loc}' missing keys from templates: {missing}"
        assert "webui_conf_sys_lang" in data
        assert "webui_conf_sys_lang_tt" in data
        assert "(F4)" in data["webui_conf_voice_system_listening"]
        assert "(F6)" in data["webui_conf_voice_system_voice"]

        # Ensure Jinja rendering with Translator never emits raw underscore keys
        tr = Translator.__new__(Translator)
        tr.language = loc
        tr.translations = combined
        tr.base_translations = combined
        tr._package_locale_dirs = []
        tr._loaded_mtimes = {}
        tr._last_mtime_check = 0.0
        env = Environment(loader=FileSystemLoader(r"C:\Hecos\hecos\modules\web_ui\templates"))
        env.globals["t"] = tr.t
        for tpl in ("modules/voice/card_routing.html", "modules/voice/card_microphone.html", "modules/users/_users_profile_main.html"):
            rendered = env.get_template(tpl).render()
            leaked = re.findall(r"webui_(?:conf|voice)_[a-z0-9_]+", rendered)
            assert not leaked, f"Raw translation keys leaked in {tpl} ({loc}): {leaked}"

    # Even with empty translation dict, default='...' prevents raw keys in our STT/Voice/Users labels
    tr_empty = Translator.__new__(Translator)
    tr_empty.language = "en"
    tr_empty.translations = {}
    tr_empty.base_translations = {}
    tr_empty._package_locale_dirs = []
    tr_empty._loaded_mtimes = {}
    tr_empty._last_mtime_check = 0.0
    env_empty = Environment(loader=FileSystemLoader(r"C:\Hecos\hecos\modules\web_ui\templates"))
    env_empty.globals["t"] = tr_empty.t
    rendered_mic = env_empty.get_template("modules/voice/card_microphone.html").render()
    assert not re.findall(r"webui_(?:conf|voice)_[a-z0-9_]+", rendered_mic)
    rendered_routing = env_empty.get_template("modules/voice/card_routing.html").render()
    assert "webui_conf_voice_tts_section_title" not in rendered_routing
    assert "webui_conf_sys_lang" not in users_html or "default=" in users_html


def test_system_tab_has_no_duplicate_language_selector():
    sys_html = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\config_system.html").read_text(encoding="utf-8")
    users_html = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\users\_users_profile_main.html").read_text(encoding="utf-8")
    mic_html = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\voice\card_microphone.html").read_text(encoding="utf-8")
    assert 'id="sys-language"' not in sys_html
    assert 'id="my_language"' in users_html
    assert "webui_conf_sys_lang_tt" in users_html
    assert 'value="auto"' in mic_html and 'value="tts"' in mic_html
    assert 'id="a-stt-engine"' in mic_html
    assert 'id="a-stt-whisper-model"' in mic_html
    assert 'id="a-stt-whisper-quality"' in mic_html
    assert 'id="a-push-to-talk"' not in mic_html
    voice_html = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\config_voice.html").read_text(encoding="utf-8")
    routing_html = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\voice\card_routing.html").read_text(encoding="utf-8")
    sys_card_html = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\voice\card_system.html").read_text(encoding="utf-8")
    assert 'id="voice-macro-tts"' in voice_html
    assert 'id="voice-macro-stt"' in voice_html
    assert 'id="voice-macro-tts-body"' in voice_html
    assert 'id="voice-macro-stt-body"' in voice_html
    assert 'onSystemListeningToggle' in sys_card_html
    assert 'onSystemVoiceToggle' in sys_card_html
    assert "GLOBAL DEFAULTS" not in routing_html


def test_system_listening_and_voice_off_block_stt_and_tts():
    from hecos.core.audio.tts_manager import TTSManager

    app = Flask(__name__)
    sm = SimpleNamespace(listening_status=False, voice_status=False, push_to_talk=False)
    cfg_mgr = SimpleNamespace(config={"language": "en", "audio": {"listening_status": False, "voice_status": False}})
    logger = MagicMock()
    init_audio_stream_routes(app, cfg_mgr, ".", logger, get_sm=sm)
    client = app.test_client()

    res_stt = client.post(
        "/api/audio/transcribe",
        data={"audio_file": (io.BytesIO(b"RIFF0000WAVE"), "speech.wav")},
        content_type="multipart/form-data",
    )
    assert res_stt.status_code == 403
    assert res_stt.get_json()["listening_disabled"] is True

    res_tts = client.post("/api/audio/test", json={"text": "ciao", "mode": "web"})
    assert res_tts.status_code == 403
    assert res_tts.get_json()["voice_disabled"] is True

    # TTSManager.speak must no-op when voice_status is False
    with patch("hecos.core.audio.tts_manager.get_engine_for_session") as mock_eng:
        TTSManager.speak("hello world", state=SimpleNamespace(voice_status=False))
        mock_eng.assert_not_called()

    # Turning listening_status=False via /api/audio/config auto-disables push_to_talk
    stored = AudioConfig(listening_status=True, push_to_talk=True, voice_status=True).model_dump()
    app2 = Flask(__name__)
    sm2 = SimpleNamespace(listening_status=True, voice_status=True, push_to_talk=True)
    with patch("hecos.core.audio.device_manager.get_audio_config", side_effect=lambda: dict(stored)), \
         patch("hecos.core.audio.device_manager._save_audio_config", side_effect=lambda c: stored.update(c) or True):
        register_audio_settings_routes(app2, cfg_mgr, ".", logger, get_sm=sm2)
        c2 = app2.test_client()
        r_off = c2.post("/api/audio/config", json={"listening_status": False})
        assert r_off.status_code == 200
        assert stored["listening_status"] is False
        assert stored["push_to_talk"] is False
        assert sm2.listening_status is False
        assert sm2.push_to_talk is False

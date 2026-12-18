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


def test_audio_schema_has_stt_language_default():
    cfg = AudioConfig()
    assert cfg.stt_language == "auto"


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
         patch("hecos.core.audio.device_manager._save_audio_config", side_effect=lambda c: stored.update(c) or True):
        register_audio_settings_routes(app, cfg_mgr, ".", logger)
        client = app.test_client()

        resp = client.post("/api/audio/config", json={"stt_language": " en-GB "})
        assert resp.status_code == 200
        assert resp.get_json()["ok"] is True
        assert stored["stt_language"] == "en-GB"

        get_resp = client.get("/api/audio/config")
        assert get_resp.status_code == 200
        assert get_resp.get_json()["config"]["stt_language"] == "en-GB"


def test_transcribe_endpoint_uses_global_stt_language_when_omitted():
    app = Flask(__name__)
    cfg_mgr = SimpleNamespace(config={"language": "en", "audio": {"stt_language": "en-US"}})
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
        assert captured["language"] == "en-US"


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
         patch("hecos.core.audio.device_manager.get_audio_config", return_value={"stt_language": "en-US", "energy_threshold": 450}), \
         patch.object(listen_mod._recognizer, "listen", return_value=fake_audio_data), \
         patch.object(listen_mod._recognizer, "recognize_google", side_effect=fake_recognize):
        out = listen_mod.listen(state=fake_state)

    assert out == "open dashboard"
    assert captured["language"] == "en-US"


def test_locale_files_valid_and_contain_stt_keys():
    root = Path(r"C:\Hecos\hecos\core\i18n\locales")
    for loc in ("en", "it", "es"):
        data = json.loads((root / loc / "webui" / "conf.json").read_text(encoding="utf-8"))
        assert "webui_conf_voice_stt_lang" in data
        assert "webui_conf_voice_stt_lang_auto" in data
        assert "webui_conf_voice_stt_lang_tts" in data
        assert "webui_conf_voice_stt_lang_hint" in data
        assert "webui_conf_sys_lang" in data
        assert "webui_conf_sys_lang_tt" in data


def test_system_tab_has_no_duplicate_language_selector():
    sys_html = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\config_system.html").read_text(encoding="utf-8")
    users_html = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\users\_users_profile_main.html").read_text(encoding="utf-8")
    mic_html = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\voice\card_microphone.html").read_text(encoding="utf-8")
    assert 'id="sys-language"' not in sys_html
    assert 'id="my_language"' in users_html
    assert "webui_conf_sys_lang_tt" in users_html
    assert 'value="auto"' in mic_html and 'value="tts"' in mic_html

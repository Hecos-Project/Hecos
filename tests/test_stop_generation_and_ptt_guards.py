import array
import queue
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.core.audio.listen import _is_accidental_ptt_tap, _pcm16_rms
from hecos.core.audio.stt.whisper_local_engine import (
    _compute_audio_levels,
    _sanitize_whisper_output,
    transcribe_with_whisper_local,
)
from hecos.modules.web_ui.routes_chat_inference_phases import handle_tts_delivery


def test_accidental_ptt_tap_ignores_short_hotkey_press():
    assert _is_accidental_ptt_tap(0.14, "keyboard_hotkey") is True
    assert _is_accidental_ptt_tap(0.18, "custom_key") is True
    assert _is_accidental_ptt_tap(0.45, "keyboard_hotkey") is False
    assert _is_accidental_ptt_tap(0.12, "media_play_pause") is False


def test_pcm16_rms_detects_silence_vs_signal():
    silence = bytes(array.array("h", [0] * 1000))
    tone = bytes(array.array("h", [2000, -2000] * 500))
    assert _pcm16_rms(silence) == 0.0
    assert _pcm16_rms(tone) > 1000.0


def test_whisper_silence_skips_model_load():
    fake_audio = MagicMock()
    silence_pcm = bytes(array.array("h", [2] * 16000))
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(silence_pcm)
    fake_audio.get_wav_data.return_value = buf.getvalue()

    with patch("hecos.core.audio.stt.whisper_local_engine._ensure_loaded") as mock_load:
        out = transcribe_with_whisper_local(fake_audio, "it-IT", {"model_size": "medium"})
    assert out == ""
    mock_load.assert_not_called()


def test_whisper_sanitizer_drops_punctuation_qtss_and_quiet_short_phantoms():
    assert _sanitize_whisper_output("...", 0.58, 0.02) == ""
    assert _sanitize_whisper_output("Sottotitoli e revisione a cura di QTSS", 1.5, 0.03) == ""
    assert _sanitize_whisper_output("Allè", 0.63, 0.003) == ""
    assert _sanitize_whisper_output("Apri la mappa di Roma", 1.4, 0.03) == "Apri la mappa di Roma"

    rms, peak = _compute_audio_levels(np.array([0.0, 0.5, -0.5], dtype=np.float32))
    assert rms > 0.4 and peak == 0.5


def test_handle_tts_delivery_respects_cancel_event_before_and_during_tts():
    sess = {"queue": queue.Queue(), "user_id": "admin"}
    ev_cancelled = threading.Event()
    ev_cancelled.set()
    tts_mock = MagicMock(return_value=("web", "aud-1"))

    ok_before = handle_tts_delivery(
        sess,
        "sid-1",
        "tab-1",
        "Ciao mondo",
        "Ciao mondo",
        SimpleNamespace(config={}),
        False,
        [0.0],
        tts_mock,
        cancel_event=ev_cancelled,
    )
    assert ok_before is False
    tts_mock.assert_not_called()
    assert sess["queue"].empty()

    ev_mid = threading.Event()

    def _tts_cancelled_midway(_text, _cfg, on_chunk_ready=None):
        ev_mid.set()
        if on_chunk_ready:
            on_chunk_ready(0, 2)
        return ("web", "aud-2")

    with patch("hecos.modules.web_ui.routes_chat_tts.stop_voice_generation") as mock_stop_tts:
        ok_mid = handle_tts_delivery(
            sess,
            "sid-2",
            "tab-1",
            "Testo lungo",
            "Testo lungo",
            SimpleNamespace(config={}),
            False,
            [0.0],
            _tts_cancelled_midway,
            cancel_event=ev_mid,
        )
    assert ok_mid is False
    mock_stop_tts.assert_called_once()
    assert sess["queue"].empty()

import sys
from pathlib import Path
from unittest.mock import patch

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.core.llm.history_manager import HistoryManager
from hecos.core.llm.payload_tracker import classify_audio_backend_metadata


def test_classify_audio_backend_local_tts_and_stt():
    meta = classify_audio_backend_metadata(
        audio_cfg={
            "active_engine": "piper",
            "onnx_model": "C:/piper/it_IT-paola-medium.onnx",
            "stt_engine": "whisper_local",
            "stt_whisper": {"model_size": "medium"},
        }
    )
    assert meta["tts_mode"] == "local"
    assert meta["tts_engine"] == "piper"
    assert meta["tts_model"] == "it_IT-paola-medium"
    assert meta["tts_label"] == "Local (piper · it_IT-paola-medium)"
    assert meta["stt_mode"] == "local"
    assert meta["stt_engine"] == "whisper_local"
    assert meta["stt_model"] == "medium"
    assert meta["stt_label"] == "Local (whisper_local · medium)"
    assert meta["audio_backend_mode"] == "local"
    assert meta["audio_backend_label"] == "TTS: Local (piper · it_IT-paola-medium) · STT: Local (whisper_local · medium)"


def test_classify_audio_backend_cloud_and_hybrid_cases():
    # Remote Fish Speech URL + Cloud Google STT -> cloud
    cloud_meta = classify_audio_backend_metadata(
        audio_cfg={
            "active_engine": "fish_speech",
            "fish_speech": {
                "api_url": "https://api.fish.audio/v1/tts",
                "reference_id": "voice_123",
                "model_checkpoint": "s2-pro",
            },
            "stt_engine": "google",
        }
    )
    assert cloud_meta["tts_mode"] == "cloud"
    assert cloud_meta["stt_mode"] == "cloud"
    assert cloud_meta["audio_backend_mode"] == "cloud"
    assert "Cloud (fish_speech · s2-pro)" in cloud_meta["audio_backend_label"]
    assert "Cloud (google · Web Speech)" in cloud_meta["audio_backend_label"]

    # Local Kokoro TTS + Cloud Google STT -> hybrid
    hybrid_meta = classify_audio_backend_metadata(
        audio_cfg={
            "active_engine": "kokoro",
            "kokoro": {"voice": "if_sara"},
            "stt_engine": "google",
        }
    )
    assert hybrid_meta["tts_mode"] == "local"
    assert hybrid_meta["tts_model"] == "Kokoro-82M"
    assert hybrid_meta["stt_mode"] == "cloud"
    assert hybrid_meta["audio_backend_mode"] == "hybrid"


def test_history_manager_enrich_model_info_includes_audio_backend():
    audio_cfg = {
        "active_engine": "piper",
        "onnx_model": "C:/piper/it_IT-paola-medium.onnx",
        "stt_engine": "whisper_local",
        "stt_whisper": {"model_size": "medium"},
    }
    sys_cfg = {
        "backend": {"type": "ollama", "ollama": {"model": "gemma3:12b"}},
        "ai": {"active_personality": "Hecos_System_Soul.yaml", "tts_engine": "piper", "tts_voice": "it_IT-paola-medium"},
        "llm": {"temperature": 0.7, "top_p": 0.9, "repeat_penalty": 1.1},
    }
    with patch("hecos.core.audio.device_manager.get_audio_config", return_value=audio_cfg):
        _, info_dict = HistoryManager.enrich_model_info(
            raw_model_info={"model": "gemma3:12b", "backend": "ollama"},
            config=sys_cfg,
            session_id=None,
        )

    assert info_dict["backend_mode"] == "local"
    assert info_dict["audio_backend_mode"] == "local"
    assert "Local (piper · it_IT-paola-medium)" in info_dict["audio_backend_label"]
    assert "Local (whisper_local · medium)" in info_dict["audio_backend_label"]
    assert info_dict["stt_model"] == "medium"

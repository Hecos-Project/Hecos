"""
PACKAGE: hecos.core.audio.stt
DESCRIPTION: Modular Speech-to-Text subsystem supporting Google Web Speech
             and Local Offline Whisper (faster-whisper / transformers PyTorch).
"""

from .stt_manager import (
    SttNotReadyError,
    check_stt_ready,
    get_stt_status,
    preload_configured_stt,
    preload_local_stt,
    transcribe_audio_data,
    transcribe_wav_file,
    unload_local_stt,
)

__all__ = [
    "SttNotReadyError",
    "check_stt_ready",
    "transcribe_audio_data",
    "transcribe_wav_file",
    "get_stt_status",
    "preload_configured_stt",
    "preload_local_stt",
    "unload_local_stt",
]

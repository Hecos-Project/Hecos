"""
hecos/core/audio/perception/__init__.py
Facade for the Shared Audio Perception Core.
"""
from hecos.core.audio.perception.service import AudioPerceptionService, get_audio_perception
from hecos.core.audio.perception.vad_manager import (
    download_silero_vad,
    ensure_silero_vad_async,
    get_vad_status,
    is_silero_present,
)

__all__ = [
    "AudioPerceptionService",
    "download_silero_vad",
    "ensure_silero_vad_async",
    "get_audio_perception",
    "get_vad_status",
    "is_silero_present",
]

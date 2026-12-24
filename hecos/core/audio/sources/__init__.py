"""
hecos/core/audio/sources/__init__.py
Public facade for the modular Multi-Device Audio Input & Satellite Router.
"""
from hecos.core.audio.sources.discovery import list_local_microphones
from hecos.core.audio.sources.ingest import ingest_source_capture
from hecos.core.audio.sources.output_router import (
    DEFAULT_REMOTE_AUDIO_OUTPUT,
    VALID_AUDIO_OUTPUTS,
    emit_satellite_audio_event,
    get_chime_path,
    get_clip,
    get_online_satellite_targets,
    normalize_audio_output,
    route_spoken_reply,
    synthesize_clip_url,
)
from hecos.core.audio.sources.registry import (
    AudioSourcesRegistry,
    VALID_SOURCE_KINDS,
    get_sources_registry,
)

__all__ = [
    "AudioSourcesRegistry",
    "DEFAULT_REMOTE_AUDIO_OUTPUT",
    "VALID_AUDIO_OUTPUTS",
    "VALID_SOURCE_KINDS",
    "emit_satellite_audio_event",
    "get_chime_path",
    "get_clip",
    "get_online_satellite_targets",
    "get_sources_registry",
    "ingest_source_capture",
    "list_local_microphones",
    "normalize_audio_output",
    "route_spoken_reply",
    "synthesize_clip_url",
]

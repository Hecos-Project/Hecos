"""
hecos/core/audio/sources/__init__.py
Public facade for the modular Multi-Device Audio Input & Satellite Router.
"""
from hecos.core.audio.sources.discovery import list_local_microphones
from hecos.core.audio.sources.ingest import ingest_source_capture
from hecos.core.audio.sources.registry import (
    AudioSourcesRegistry,
    VALID_SOURCE_KINDS,
    get_sources_registry,
)

__all__ = [
    "AudioSourcesRegistry",
    "VALID_SOURCE_KINDS",
    "get_sources_registry",
    "ingest_source_capture",
    "list_local_microphones",
]

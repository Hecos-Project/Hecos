"""
hecos/core/audio/tts/kokoro
Modular subsystem for Kokoro TTS synthesis, voice cloning, custom voice management,
DSP loudness normalization, pipeline lifecycle, and style embeddings.
"""

from .cloner import KokoroCloner
from .voice_manager import KokoroVoiceManager
from .audio_dsp import (
    SOUNDDEVICE_AVAILABLE,
    SOUNDFILE_AVAILABLE,
    normalize_float32_audio,
    play_audio_chunk,
    prepare_audio_chunk,
    stop_audio_playback,
    write_wav_file,
)
from .compat import (
    KOKORO_VOICES,
    LANG_NAMES,
    MISAKI_NATIVE_LANGS,
    ensure_kokoro_compat,
    espeak_available,
    get_available_voices,
    patch_espeak_path,
)
from .config_resolver import (
    get_preset_dict,
    resolve_alpha,
    resolve_beta,
    resolve_blend_voice,
    resolve_lang_code,
    resolve_normalize,
    resolve_sentence_silence,
    resolve_speed,
    resolve_synthesis_params,
    resolve_voice,
    resolve_voice_and_lang,
    resolve_voice_tensor,
    resolve_volume,
)
from .pipeline_loader import (
    acquire_pipeline_with_fallback,
    build_runtime_status,
    evict_pipeline,
    get_or_load_pipeline,
)

__all__ = [
    "KokoroCloner",
    "KokoroVoiceManager",
    "KOKORO_VOICES",
    "LANG_NAMES",
    "MISAKI_NATIVE_LANGS",
    "SOUNDDEVICE_AVAILABLE",
    "SOUNDFILE_AVAILABLE",
    "normalize_float32_audio",
    "prepare_audio_chunk",
    "write_wav_file",
    "play_audio_chunk",
    "stop_audio_playback",
    "patch_espeak_path",
    "espeak_available",
    "ensure_kokoro_compat",
    "get_available_voices",
    "get_preset_dict",
    "resolve_voice",
    "resolve_voice_and_lang",
    "resolve_speed",
    "resolve_alpha",
    "resolve_beta",
    "resolve_blend_voice",
    "resolve_lang_code",
    "resolve_volume",
    "resolve_normalize",
    "resolve_sentence_silence",
    "resolve_synthesis_params",
    "resolve_voice_tensor",
    "evict_pipeline",
    "get_or_load_pipeline",
    "acquire_pipeline_with_fallback",
    "build_runtime_status",
]

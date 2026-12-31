"""
MODULE: Audio Config Schema
DESCRIPTION: Pydantic v2 model for config/audio.yaml
"""

from typing import Any, List, Optional

from pydantic import BaseModel


class PttSources(BaseModel):
    """Toggleable PTT input sources for the PTT Bus."""
    keyboard_hotkey:  bool = True    # Ctrl+Shift (configurable via ptt_hotkey)
    media_play_pause: bool = False   # BT headset media Play-Pause key (VK 179)
    watch_button:     bool = False   # Smartwatch HID: sends CTRL_L hold-to-talk
    webhook:          bool = False   # HTTP /api/remote-triggers/ptt/*
    custom_key:       bool = False   # Arbitrary key defined by custom_ptt_key

class KokoroConfig(BaseModel):
    autostart: bool = True    # Preload Kokoro pipeline at Hecos boot when active
    speed: float = 1.0
    voice: str = "af_heart"   # Default kokoro voice ID
    lang_code: str = "auto"   # Auto-detect or explicit G2P language ('i', 'a', 'b', 'e', 'f', 'j', 'z', 'p', 'h')
    blend_voice: str = ""     # Secondary voice for StyleTTS 2 voice blending
    alpha: float = 1.0        # Timbre / Style weight (0.0 - 2.0, 1.0 = standard / 100% primary)
    beta: float = 1.0         # Prosody / Cadence weight (0.0 - 2.0, 1.0 = standard / 100% primary)
    sentence_silence: float = 0.0 # Pause in seconds between chunks
    model_path: str = ""      # Optional offline model path
    volume: float = 1.0       # Audio output volume factor / gain (0.5 - 2.0)
    normalize: bool = True    # Loudness normalization to match broadcast / system levels
    current_preset: str = "default"
    current_inference_preset: str = "" # Selected inference preset

class XttsConfig(BaseModel):
    autostart: bool = True            # Preload XTTSv2 model at Hecos boot when active
    speed: float = 1.0
    language: str = "it"
    speaker: str = "Claribel Dervla"  # Default XTTS speaker name
    gpu_acceleration: str = "auto"    # 'auto', 'cpu', 'gpu'
    chunk_sentences: bool = True
    speaker_wav: str = ""             # Optional WAV path for voice cloning
    temperature: float = 0.75
    repetition_penalty: float = 5.0
    top_k: int = 50
    top_p: float = 0.85
    length_penalty: float = 1.0
    current_preset: str = "default"

class FishSpeechConfig(BaseModel):
    autostart: bool = True            # Auto-start local Fish Speech server at Hecos boot when active
    api_url: str = "http://127.0.0.1:18480/v1/tts"
    api_key: str = ""
    reference_id: str = ""            # Local folder in references/ or Fish Audio cloud model ID
    reference_audio: str = ""         # Path or filename in assets/voice_clones
    reference_text: str = ""          # Transcript of reference audio
    temperature: float = 0.7
    top_p: float = 0.7
    repetition_penalty: float = 1.2
    max_new_tokens: int = 1024
    chunk_length: int = 200           # Iterative prompt window length (100 - 300)
    seed: int = 0                     # 0 = random, >0 = deterministic
    normalize: bool = True            # Text normalization
    use_memory_cache: bool = True     # In-memory VQ-GAN cache for fast repeat inference
    chunk_sentences: bool = True
    current_preset: str = "default"
    current_inference_preset: str = ""
    model_checkpoint: str = "s2-pro"  # Subfolder in hecos/engines/fish_speech/checkpoints/
    volume: float = 1.0               # Audio output loudness normalization and volume factor

class SttWhisperConfig(BaseModel):
    """Configuration for local Whisper Speech-to-Text."""
    autostart: bool = True             # Automatically download/preload configured model on Hecos boot
    model_size: str = "small"          # 'tiny', 'base', 'small', 'medium', 'large-v3-turbo', 'large-v3'
    quality_profile: str = "balanced"  # 'fast' (beam=1), 'balanced' (beam=3), 'accurate' (beam=5)
    device: str = "auto"               # 'auto', 'cuda', 'cpu'
    compute_type: str = "auto"         # 'auto', 'int8', 'float16', 'float32'
    backend: str = "auto"              # 'auto' (faster-whisper -> transformers), 'faster_whisper', 'transformers'


class AmbientPerceptionConfig(BaseModel):
    """Shared Audio Perception Core settings for continuous listening, PTT, Vision & Episode Watch Mode."""
    enabled: bool = True
    mode: str = "ai_discretion"          # 'ai_discretion' (default) | 'smart_filter' | 'wake_word' | 'passive_only'
    share_with_vision: bool = True       # ON by default: inject [RECENT AMBIENT AUDIO] into Live Vision & Episodes
    context_window_sec: int = 45         # RAM-only rolling context duration (seconds, wiped in Incognito)
    merge_window_sec: float = 1.8        # Stitch consecutive fragments spoken closer than N seconds
    min_words_smart: int = 3             # Minimum words to trigger chat_reply in 'smart_filter' mode
    wake_words_enabled: bool = True      # Toggle wake-word matching ON/OFF
    wake_words: str = ""                 # Empty = auto ('hecos', 'haicos' + active persona name); or CSV
    alert_keywords: str = ""             # Empty = auto multilingual preset (EN + active audio/TTS/UI langs); or CSV
    stt_corrections_enabled: bool = True # Toggle transparent user-configured STT word corrections ON/OFF
    stt_corrections: str = ""            # Empty by default (no hidden rules); CSV/multiline 'wrong=right'
    cross_source_dedup_sec: float = 2.5  # Deduplicate identical phrases across different mics (0 = disabled)
    voice_aliases_enabled: bool = True   # Toggle zero-LLM instant Voice Aliases ON/OFF
    voice_alias_preset: str = "active"   # 'active' (Global Preset) | 'system' (audio.yaml/Piper) | <preset_id>
    voice_aliases: Optional[List[dict[str, Any]]] = None  # None = dynamic multilingual defaults; list = user-customized
    log_retention_sec: int = 900         # Legacy RAM monitor retention (kept for backward compatibility)
    journal_retention: str = "1_day"     # Live Perception Journal retention: 'today_only' | '1_day' | '1_month' | '3_months' | '6_months' | 'forever'
    echo_mode: str = "smart_barge_in"    # 'smart_barge_in' (semantic echo filter, mic stays open) | 'mute_while_speaking'
    post_tts_cooldown_sec: float = 0.7   # Echo tail after TTS finishes speaking (mute mode & stricter echo window)
    silero_vad_enabled: bool = True      # Use Silero VAD ONNX (~2 MB) for human speech vs noise/impulse gating
    yamnet_enabled: bool = False         # Use YAMNet AudioSet ONNX (~15.4 MB) for 521 environmental sound classes
    silero_vad_auto_download: bool = True # Auto-download Silero VAD ONNX when missing (with explicit UI/log status)
    silero_vad_threshold: float = 0.45   # Speech probability threshold (0.2..0.85)
    filter_whisper_hallucinations: bool = True
    debug_log_enabled: bool = True       # Emit clear [AUDIO:PERCEPTION] decision logs for transparency
    # Configurable raw sound event trigger (zero-VRAM DSP -> Event Bus `audio.sound.detected`)
    sound_event_enabled: bool = False    # Opt-in: emit `audio.sound.detected` when RMS >= threshold
    sound_event_rms_threshold: float = 0.020  # Normalized RMS energy threshold (0.002..0.500)
    sound_event_cooldown_sec: float = 10.0    # Minimum seconds between consecutive events per source
    sound_event_kinds: str = "loud_impulse,soft_sigh,speech"  # CSV acoustic kinds (empty = all non-silence)
    # Configurable standalone audio-only clip recorder (`AUDIO__record_clip`)
    audio_clip_default_duration_sec: int = 15 # Default recording duration in seconds (2..600)
    audio_clip_output_dir: str = ""      # Empty = hecos/media/recordings/audio/


class AudioSourcesConfig(BaseModel):
    """Multi-device audio input & satellite router settings."""
    active_local_device: str = "default"   # 'default' or local:<slug>
    web_satellite_enabled: bool = True
    devices: list = []


class AudioConfig(BaseModel):
    """Root schema for config/audio.yaml"""

    # --- Audio Perception & Sources ---
    ambient_perception: AmbientPerceptionConfig = AmbientPerceptionConfig()
    audio_sources: AudioSourcesConfig = AudioSourcesConfig()

    # --- TTS Engine Routing ---
    active_engine: str = "piper"  # 'piper', 'kokoro', 'xtts2', 'fish_speech'
    
    # --- TTS (Piper) ---
    voice_status: bool = True
    piper_autostart: bool = True  # Keep lightweight Piper IPC daemon warm (active & fallback)
    piper_path: str = "C:/piper/piper.exe"
    onnx_model: str = "C:/piper/it_IT-paola-medium.onnx"
    speed: float = 1.2
    noise_scale: float = 0.817
    noise_w: float = 0.9
    sentence_silence: float = 0.1
    volume: float = 1.0
    piper_timeout: int = 180
    piper_current_preset: str = "default"
    piper_presets: dict = {}
    piper_current_inference_preset: str = ""
    piper_inference_presets: dict = {
        "Standard & Balanced": {"speed": 1.0, "sentence_silence": 0.2, "noise_scale": 0.67, "noise_w": 0.8, "volume": 1.0},
        "Expressive & Dynamic": {"speed": 1.05, "sentence_silence": 0.25, "noise_scale": 1.2, "noise_w": 1.2, "volume": 1.0},
        "Fast & Direct": {"speed": 1.35, "sentence_silence": 0.05, "noise_scale": 0.6, "noise_w": 0.7, "volume": 1.0},
        "Stable & Monotone": {"speed": 1.0, "sentence_silence": 0.15, "noise_scale": 0.0, "noise_w": 0.0, "volume": 1.0},
        "Creative & Wild": {"speed": 1.15, "sentence_silence": 0.35, "noise_scale": 1.6, "noise_w": 1.5, "volume": 1.0}
    }

    # --- TTS (Kokoro) ---
    kokoro: KokoroConfig = KokoroConfig()
    kokoro_presets: dict = {}
    kokoro_inference_presets: dict = {
        "Standard & Balanced": {"speed": 1.0, "alpha": 1.0, "beta": 1.0, "sentence_silence": 0.0, "blend_voice": "", "lang_code": "auto", "volume": 1.0, "normalize": True},
        "Fast & Direct": {"speed": 1.35, "alpha": 1.0, "beta": 1.0, "sentence_silence": 0.05, "blend_voice": "", "lang_code": "auto", "volume": 1.0, "normalize": True},
        "Slow & Articulated": {"speed": 0.85, "alpha": 1.0, "beta": 1.1, "sentence_silence": 0.2, "blend_voice": "", "lang_code": "auto", "volume": 1.0, "normalize": True},
        "Hyper-Speed Assistant": {"speed": 1.6, "alpha": 1.0, "beta": 1.0, "sentence_silence": 0.0, "blend_voice": "", "lang_code": "auto", "volume": 1.0, "normalize": True},
        "Dynamic Prosody": {"speed": 1.0, "alpha": 1.0, "beta": 1.25, "sentence_silence": 0.1, "blend_voice": "", "lang_code": "auto", "volume": 1.0, "normalize": True}
    }
    
    # --- TTS (XTTS2) ---
    xtts: XttsConfig = XttsConfig()
    xtts_presets: dict = {}
    xtts_inference_presets: dict = {
        "Fast & Direct": {"speed": 1.4, "temperature": 0.6, "repetition_penalty": 4.0, "top_k": 40, "top_p": 0.8, "length_penalty": 0.9},
        "Expressive & Dynamic": {"speed": 1.0, "temperature": 0.9, "repetition_penalty": 6.0, "top_k": 70, "top_p": 0.9, "length_penalty": 1.2},
        "Slow & Clear": {"speed": 0.8, "temperature": 0.4, "repetition_penalty": 3.0, "top_k": 30, "top_p": 0.7, "length_penalty": 0.8},
        "Creative & Wild": {"speed": 1.1, "temperature": 1.2, "repetition_penalty": 8.0, "top_k": 90, "top_p": 0.95, "length_penalty": 1.5},
        "Stable & Monotone": {"speed": 1.0, "temperature": 0.1, "repetition_penalty": 10.0, "top_k": 10, "top_p": 0.5, "length_penalty": 1.0}
    }

    # --- TTS (Fish Speech) ---
    fish_speech: FishSpeechConfig = FishSpeechConfig()
    fish_speech_presets: dict = {}
    fish_speech_inference_presets: dict = {
        "Standard & Balanced": {"temperature": 0.7, "top_p": 0.7, "repetition_penalty": 1.2, "max_new_tokens": 512, "chunk_length": 200, "normalize": True, "use_memory_cache": True},
        "Expressive & Dynamic": {"temperature": 0.75, "top_p": 0.8, "repetition_penalty": 1.25, "max_new_tokens": 512, "chunk_length": 220, "normalize": True, "use_memory_cache": True},
        "Fast & Direct": {"temperature": 0.5, "top_p": 0.6, "repetition_penalty": 1.15, "max_new_tokens": 384, "chunk_length": 160, "normalize": True, "use_memory_cache": True},
        "Creative & Wild": {"temperature": 0.75, "top_p": 0.8, "repetition_penalty": 1.25, "max_new_tokens": 512, "chunk_length": 220, "normalize": True, "use_memory_cache": True},
        "Stable & Monotone": {"temperature": 0.4, "top_p": 0.5, "repetition_penalty": 1.3, "max_new_tokens": 512, "chunk_length": 200, "normalize": True, "use_memory_cache": True}
    }

    # --- STT / Listening ---
    listening_status: bool = False
    ambient_perception: AmbientPerceptionConfig = AmbientPerceptionConfig()
    stt_engine: str = "whisper_local"  # Local-first default: 'whisper_local' (offline) or 'google' (cloud opt-in)
    stt_allow_cloud: bool = False      # Explicit user consent required before sending audio to Google Cloud STT
    stt_allow_cloud_in_incognito: bool = False  # Default OFF: keep Cloud STT blocked in Incognito unless user unlocks it
    stt_language: str = "auto"         # 'auto' (System Language), 'tts' (Follow TTS Voice), or BCP-47 locale
    stt_whisper: SttWhisperConfig = SttWhisperConfig()
    energy_threshold: int = 450
    silence_timeout: int = 5
    phrase_limit: int = 15
    push_to_talk: bool = False
    ptt_hotkey: str = "ctrl+shift"

    # --- PTT Sources ---
    ptt_sources:    PttSources = PttSources()
    custom_ptt_key: str = ""           # e.g. "f8" or "ctrl+alt+space"

    # --- TTS Audio History & Cache ---
    tts_history_max_files: int = 100   # Max WAV files to keep in media/audio/history/
    tts_cache_enabled: bool = True     # Persistent cache for synthesized TTS audio
    tts_cache_max_mb: int = 500        # Maximum size in MB for TTS cache folder

"""
hecos/core/global_presets/schema.py
Pydantic v2 models for the Global Preset (Soul) and Inference Presets.
"""

from typing import Optional, List, Dict
from pydantic import BaseModel, ConfigDict, Field

# ── Inference Presets ──

class InferencePreset(BaseModel):
    model_config = ConfigDict(extra='ignore')
    
    temperature: Optional[float] = None
    top_p: Optional[float] = None
    repeat_penalty: Optional[float] = None
    num_predict: Optional[int] = None
    num_ctx: Optional[int] = None
    max_tokens: Optional[int] = None
    description: str = ""

class InferencePresetsFile(BaseModel):
    presets: Dict[str, InferencePreset] = Field(default_factory=dict)

# ── Soul Profile (Global Preset) ──

class SoulMeta(BaseModel):
    id: str = "default_soul"
    name: str = "Default Soul"
    description: str = ""
    author: str = "Hecos"
    version: str = "1.0.0"
    tags: List[str] = Field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""
    icon: str = "fa-bolt"

class SoulPersona(BaseModel):
    soul_file: Optional[str] = None
    special_instructions: Optional[str] = None # Legacy/override
    safety_instructions: Optional[str] = None # Legacy/override
    use_global_direct_instructions: Optional[bool] = None
    use_global_safety_instructions: Optional[bool] = None
    custom_instructions: Optional[str] = None
    user_notes: Optional[str] = None
    send_notes_to_ai: Optional[bool] = None

class SoulInference(BaseModel):
    preset_name: Optional[str] = None
    temperature: Optional[float] = None
    top_p: Optional[float] = None
    repeat_penalty: Optional[float] = None
    num_predict: Optional[int] = None
    num_ctx: Optional[int] = None
    max_tokens: Optional[int] = None
    n_gpu_layers: Optional[int] = None

class SoulVoice(BaseModel):
    tts_engine: Optional[str] = None
    tts_voice: Optional[str] = None
    xtts_preset: Optional[str] = None
    xtts_inference_preset: Optional[str] = None
    xtts_temperature: Optional[float] = None
    xtts_repetition_penalty: Optional[float] = None
    xtts_top_k: Optional[int] = None
    xtts_top_p: Optional[float] = None
    xtts_speed: Optional[float] = None
    xtts_length_penalty: Optional[float] = None
    xtts_speaker_wav: Optional[str] = None
    piper_preset: Optional[str] = None
    piper_inference_preset: Optional[str] = None
    piper_speed: Optional[float] = None
    piper_noise_scale: Optional[float] = None
    piper_noise_w: Optional[float] = None
    piper_sentence_silence: Optional[float] = None
    piper_volume: Optional[float] = None
    kokoro_preset: Optional[str] = None
    kokoro_inference_preset: Optional[str] = None
    kokoro_speed: Optional[float] = None
    kokoro_voice: Optional[str] = None
    kokoro_blend_voice: Optional[str] = None
    kokoro_alpha: Optional[float] = None
    kokoro_beta: Optional[float] = None
    kokoro_silence: Optional[float] = None
    kokoro_volume: Optional[float] = None
    kokoro_normalize: Optional[bool] = None
    fish_preset: Optional[str] = None
    fish_inference_preset: Optional[str] = None
    fish_api_url: Optional[str] = None
    fish_reference_audio: Optional[str] = None
    fish_reference_text: Optional[str] = None
    fish_temperature: Optional[float] = None
    fish_top_p: Optional[float] = None
    fish_repetition_penalty: Optional[float] = None
    fish_max_new_tokens: Optional[int] = None
    fish_chunk_length: Optional[int] = None
    fish_seed: Optional[int] = None
    fish_normalize: Optional[bool] = None
    fish_use_memory_cache: Optional[bool] = None
    fish_reference_id: Optional[str] = None
    fish_volume: Optional[float] = None

class SoulModel(BaseModel):
    backend_type: Optional[str] = None
    model_name: Optional[str] = None

class SoulPayload(BaseModel):
    send_tools: Optional[bool] = None
    send_slash_commands: Optional[bool] = None  # Independent direct /slash commands toggle
    tool_selection_mode: Optional[str] = None  # "all" (default) | "custom"
    selected_tools: Optional[List[str]] = None  # ["EXECUTOR__*", "NETSEARCH__web_search", ...]
    send_personality: Optional[bool] = None
    send_memory: Optional[bool] = None
    include_thinking_in_history: Optional[bool] = None
    enable_thinking: Optional[bool] = None  # If False, sends think=false to Ollama (faster, no reasoning)

class SoulAwareness(BaseModel):
    model_config = ConfigDict(extra='ignore')
    enabled: Optional[bool] = None
    acquisition_mode: Optional[str] = None  # "suggest_only" | "ask_approval" | "auto_trusted_signed"
    auto_enable_disabled_packages: Optional[str] = None  # "never" | "ask_approval" | "auto"

class SoulCompanionRuleOverride(BaseModel):
    model_config = ConfigDict(extra='ignore')
    enabled: Optional[bool] = None
    channels: Optional[List[str]] = None
    style_mode: Optional[str] = None  # "template_fast" | "persona_llm"

class SoulCompanion(BaseModel):
    model_config = ConfigDict(extra='ignore')
    # None = inherit Central Hub Master Switch; True/False = force ON or OFF while this preset is active
    proactive_enabled: Optional[bool] = None
    # None or "" = inherit Central Hub active Companion Preset; "<id>" = switch rules/events pack with this Global Preset
    companion_preset_id: Optional[str] = None
    # None = inherit Hub severity threshold; or "info" | "important" | "critical"
    min_severity: Optional[str] = None
    # Legacy field kept for backwards compatibility ("hecos" | "silent" | "teletraan" | ...)
    autonomy_profile: Optional[str] = None
    # None or "" = use this preset itself; "<preset_id>" = delegate proactive voice/model to another Global Preset
    dedicated_preset_id: Optional[str] = None
    # Custom proactive style instructions for this personality
    proactive_instructions: Optional[str] = None
    # Custom user address name (e.g. "Admin", "Commander", "Tony")
    address_user_as: Optional[str] = None
    # Optional per-topic overrides
    rule_overrides: Dict[str, SoulCompanionRuleOverride] = Field(default_factory=dict)

class SoulVision(BaseModel):
    model_config = ConfigDict(extra='ignore')
    # None or "" = inherit Central Hub active Visual Perception preset; "<id>" = switch preset with this Global Preset
    vision_preset_id: Optional[str] = None
    # None = inherit Hub switch; True/False = force Vision ON/OFF
    vision_enabled: Optional[bool] = None
    # Optional per-preset bridge / grounding / live overrides
    bridge_mode: Optional[str] = None  # "active_model" | "local_ollama" | "auto" | "disabled"
    inspection_prompt_preset: Optional[str] = None
    anti_hallucination_guard_enabled: Optional[bool] = None
    live_vision_enabled: Optional[bool] = None
    live_reactivity_profile: Optional[str] = None


class SoulProfile(BaseModel):
    model_config = ConfigDict(extra='ignore')
    
    meta: SoulMeta = Field(default_factory=SoulMeta)
    persona: SoulPersona = Field(default_factory=SoulPersona)
    inference: SoulInference = Field(default_factory=SoulInference)
    voice: SoulVoice = Field(default_factory=SoulVoice)
    vision: SoulVision = Field(default_factory=SoulVision)
    model: SoulModel = Field(default_factory=SoulModel)
    payload: SoulPayload = Field(default_factory=SoulPayload)
    awareness: SoulAwareness = Field(default_factory=SoulAwareness)
    companion: SoulCompanion = Field(default_factory=SoulCompanion)


# Canonical Preset Manager aliases (leaving Soul* free for Persona/Soul modules)
GlobalPresetMeta = SoulMeta
GlobalPresetPersona = SoulPersona
GlobalPresetInference = SoulInference
GlobalPresetVoice = SoulVoice
GlobalPresetVision = SoulVision
GlobalPresetModel = SoulModel
GlobalPresetPayload = SoulPayload
GlobalPresetAwareness = SoulAwareness
GlobalPresetCompanion = SoulCompanion
GlobalPresetProfile = SoulProfile

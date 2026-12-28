"""
MODULE: System Config Schema
DESCRIPTION: Pydantic v2 models for config/system.yaml (core system only).
             Plugins, extensions and widgets have their own schema files:
               - plugins_schema.py  → config/data/builtin_modules.yaml
               - widgets_schema.py  → config/widgets.yaml
"""

from __future__ import annotations
from typing import Any, Dict, List, Literal, Optional, Union
from pydantic import BaseModel, ConfigDict, Field, field_validator


# ─── INPUT HISTORY ──────────────────────────────────────────────────────────────

class InputHistoryConfig(BaseModel):
    enabled: bool = True
    max_entries: int = 5
    persist: bool = True
    deduplicate: bool = True
    scope: str = "per_user"


# ─── PRIVACY ──────────────────────────────────────────────────────────────────

class PrivacyConfig(BaseModel):
    default_mode: str = "normal"
    auto_wipe_on_clear: bool = True
    wipe_messages: bool = True
    wipe_profile: bool = False
    wipe_context: bool = False


# ─── AI ───────────────────────────────────────────────────────────────────────

class AIConfig(BaseModel):
    model_config = ConfigDict(extra='ignore')
    active_global_preset: str = ""
    active_personality: str = "Hecos_System_Soul.yaml"
    available_personalities: Dict[str, str] = {}
    save_special_instructions: bool = False
    special_instructions: str = ""
    enable_safety_instructions: bool = True
    safety_instructions: str = ""
    avatar_size: str = "medium"


# ─── BACKEND ──────────────────────────────────────────────────────────────────

class CloudBackendConfig(BaseModel):
    model_config = ConfigDict(extra='ignore')
    model: str = "gemini/gemini-2.5-flash"
    temperature: float = 0.7


class KoboldBackendConfig(BaseModel):
    url: str = "http://localhost:5001"
    model: str = ""
    max_length: int = 512
    temperature: float = 0.8
    top_p: float = 0.92
    rep_pen: float = 1.1
    request_timeout_sec: int = 900


class OllamaBackendConfig(BaseModel):
    url: str = "http://localhost:11434"
    model: str = "qwen2.5:1.5b"
    available_models: Dict[str, str] = {}
    num_ctx: int = 4096
    num_gpu: int = 25
    num_predict: int = 250
    temperature: float = 0.3
    top_p: float = 0.9
    repeat_penalty: float = 1.1
    keep_alive: str = "120m"
    probe_timeout_sec: int = 3
    request_timeout_sec: int = 900
    enable_thinking: Optional[bool] = None  # None = auto; False = disable reasoning; True = force reasoning
    # ── Lifecycle / startup flags ─────────────────────────────────────────────
    binary_path: str = ""            # Path to ollama.exe or 'ollama app.exe' (auto-detected if empty)
    auto_start_server: bool = False  # Launch Ollama automatically if not running
    auto_stop_server: bool = True    # Stop Ollama and release VRAM/RAM when Hecos exits
    warmup_model: bool = False       # Pre-load the default model into GPU VRAM at boot
    warmup_keep_alive: str = "120m"  # keep_alive duration used during warm-up
    # ── VRAM Adaptive Engine ──────────────────────────────────────────────────
    adaptive_ctx: bool = False                       # Enable VRAM-based dynamic num_ctx selection
    adaptive_ctx_auto: bool = True                   # True = auto-select profile; False = use manual profile
    adaptive_ctx_manual_profile: str = "BALANCED"    # Manual profile: HIGH_POWER | BALANCED | ECONOMY | MINIMAL

class LlamaCPPBackendConfig(BaseModel):
    model: str = ""
    n_gpu_layers: int = -1
    n_ctx: int = 32768
    threads: int = 4
    temperature: float = 0.7
    top_p: float = 0.95
    native_tool_calling: bool = True   # Pass tools as JSON to llama-server (requires a capable model)
    text_commands_enabled: bool = True  # Inject /img and text-command hints into the system prompt
    request_timeout_sec: int = 900


class BackendConfig(BaseModel):
    type: str = "cloud"
    active_model_source: str = "cloud"
    cloud: CloudBackendConfig = Field(default_factory=CloudBackendConfig)
    kobold: KoboldBackendConfig = Field(default_factory=KoboldBackendConfig)
    ollama: OllamaBackendConfig = Field(default_factory=OllamaBackendConfig)
    llama_cpp: LlamaCPPBackendConfig = Field(default_factory=LlamaCPPBackendConfig)


# ─── COGNITION ────────────────────────────────────────────────────────────────

class RAGConfig(BaseModel):
    enabled: bool = False
    embedder: str = "sentence_transformers"
    embedder_model: str = "all-MiniLM-L6-v2"
    chunk_size: int = 512
    chunk_overlap: int = 64
    top_k: int = 5
    similarity_threshold: float = 0.3
    auto_ingest_history: bool = False
    persist_path: str = "memory/vector_store"


class CognitionConfig(BaseModel):
    memory_enabled: bool = True
    episodic_memory: bool = True
    clear_on_restart: bool = False
    include_identity_context: bool = True
    include_self_awareness: bool = True
    max_history_messages: int = 20
    max_stored_chat_messages: int = 2000
    max_stored_proactive_messages: int = 500
    proactive_source_prefixes: List[str] = Field(
        default_factory=lambda: ["PROACTIVE_", "VISION_LIVE", "VISION_CORE", "HECOS_BOOT"]
    )
    include_thinking_in_history: bool = False
    rag: RAGConfig = Field(default_factory=RAGConfig)


# ─── FILTERS ──────────────────────────────────────────────────────────────────

class CustomFilterObj(BaseModel):
    find: str
    replace: str = ""
    target: str = "both"


class FiltersConfig(BaseModel):
    remove_asterisks: str = "both"
    remove_round_brackets: str = "voice"
    remove_square_brackets: str = "none"
    custom_filters: List[CustomFilterObj] = Field(default_factory=list)
    custom_replacements: Dict[str, str] = {}

    @classmethod
    def __get_pydantic_core_schema__(cls, source_type, handler):
        from pydantic_core import core_schema
        schema = handler(source_type)
        return core_schema.no_info_before_validator_function(cls._migrate_legacy_bools, schema)

    @staticmethod
    def _migrate_legacy_bools(values: Any) -> Any:
        if not isinstance(values, dict):
            return values
        for key in ["remove_asterisks", "remove_round_brackets", "remove_square_brackets"]:
            val = values.get(key)
            if isinstance(val, bool):
                values[key] = "both" if val else "none"
        return values


# ─── LLM ──────────────────────────────────────────────────────────────────────

class ProviderConfig(BaseModel):
    api_key: str = ""
    models: List[str] = []


class LLMConfig(BaseModel):
    model_config = ConfigDict(extra='ignore')
    allow_cloud: bool = True
    debug_llm: bool = True
    providers: Dict[str, ProviderConfig] = Field(default_factory=lambda: {
        "gemini": ProviderConfig(models=["gemini/gemini-2.0-flash"]),
        "openai": ProviderConfig(models=["openai/gpt-4o"]),
        "anthropic": ProviderConfig(models=["anthropic/claude-3-5-sonnet-20240620"]),
        "groq": ProviderConfig(models=["groq/llama-3.3-70b-versatile"]),
    })


# ─── LOGGING ──────────────────────────────────────────────────────────────────

class LoggingConfig(BaseModel):
    level: str = "DEBUG"
    destination: str = "console"
    message_types: str = "both"
    web_level: str = "BOTH"
    web_max_history: int = 100
    web_autoscroll: bool = True
    web_split: bool = False


# ─── MONITOR ──────────────────────────────────────────────────────────────────

class MonitorConfig(BaseModel):
    check_interval: int = 1
    restart_delay: int = 2


# ─── PROCESSOR & ROUTING & SYSTEM FLAGS ───────────────────────────────────────

class ProcessorConfig(BaseModel):
    debug_mode: bool = False
    log_level: str = "INFO"


class RoutingEngineConfig(BaseModel):
    mode: str = "auto"
    legacy_models: str = ""


class SystemFlagsConfig(BaseModel):
    flask_debug: bool = False
    check_local_backend_on_boot: bool = False



# ─── AGENT (inline in system.yaml for legacy compatibility) ───────────────────
# NOTE: The canonical agent config lives in agent.yaml (AgentConfig schema).
# This block is kept in SystemConfig only to absorb the `agent:` key that
# some old system.yaml files still carry, preventing Pydantic validation errors.
# On save, the `agent:` key is NOT written back to system.yaml.

class AgentInlineConfig(BaseModel):
    model_config = ConfigDict(extra='ignore')
    enabled: bool = True
    max_iterations: int = 12
    verbose_traces: bool = True
    action_console_enabled: bool = True


# ─── HPM (HECOS PACKAGE MANAGER) ──────────────────────────────────────────────

class HpmRepoItem(BaseModel):
    model_config = ConfigDict(extra='ignore')
    name: str = ""
    url: str


class HpmConfig(BaseModel):
    model_config = ConfigDict(extra='ignore')
    store_catalog_url: str = "https://hecos-project.github.io/store/index.json"
    repositories: List[Union[HpmRepoItem, str, Dict[str, Any]]] = Field(default_factory=lambda: [
        {"name": "Hecos Official", "url": "https://hecos-project.github.io/store/index.json"}
    ])
    # Security: token is strictly stored in local untracked hpm_auth.json, never in system.yaml
    github_token: str = Field(default="", exclude=True)
    # Post-install restart behavior for packages requiring restart: "manual" or "auto_batch"
    restart_mode: Literal["manual", "auto_batch"] = "manual"


# ─── ROOT ─────────────────────────────────────────────────────────────────────

class SystemConfig(BaseModel):
    """Root schema for config/system.yaml (core system keys only).
    plugins, extensions and widgets are NOT part of this schema —
    they live in builtin_modules.yaml (PluginsFileConfig) and widgets.yaml (WidgetsFileConfig).
    """
    model_config = ConfigDict(extra='ignore')
    ai: AIConfig = Field(default_factory=AIConfig)
    backend: BackendConfig = Field(default_factory=BackendConfig)
    cognition: CognitionConfig = Field(default_factory=CognitionConfig)
    filters: FiltersConfig = Field(default_factory=FiltersConfig)
    language: str = "en"
    llm: LLMConfig = Field(default_factory=LLMConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    monitor: MonitorConfig = Field(default_factory=MonitorConfig)
    privacy: PrivacyConfig = Field(default_factory=PrivacyConfig)
    input_history: InputHistoryConfig = Field(default_factory=InputHistoryConfig)
    processor: ProcessorConfig = Field(default_factory=ProcessorConfig)
    routing_engine: RoutingEngineConfig = Field(default_factory=RoutingEngineConfig)
    system: SystemFlagsConfig = Field(default_factory=SystemFlagsConfig)
    hpm: HpmConfig = Field(default_factory=HpmConfig)
    # Absorb legacy `agent:` key from old system.yaml — NOT re-serialized on save
    agent: AgentInlineConfig = Field(default_factory=AgentInlineConfig)


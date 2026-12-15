"""
MODULE: Vision (Multimodal Perception) Config Schema
DESCRIPTION: Pydantic v2 model for config/vision.yaml, including shared Vision Core
             (Camera Hub, Optical Privacy Shutter, and Local Face Identity).
"""
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field, model_validator


class VisionBridgeConfig(BaseModel):
    """Configuration for the Vision Bridge / Sidecar (gives vision to text-only models)."""
    enabled: bool = Field(default=True, description="Enable vision bridge for text-only models")
    mode: str = Field(default="auto", description="Bridge mode: local_ollama | cloud | active_model | auto | disabled")
    cloud_enabled: bool = Field(
        default=False,
        description="Explicit opt-in allowing Cloud Vision Inspector / Fallback (OFF by default per privacy policy)",
    )
    cloud_model: str = Field(default="gemini/gemini-2.5-flash", description="Cloud vision model for rapid image inspection")
    local_model: str = Field(default="default", description="Ollama vision model (or 'default' to use active chat model)")
    inspection_prompt: str = Field(
        default="Describe in detail and objectively the visual elements of the image: subjects, actions, visible text, colors, setting, and notable details.",
        description="Prompt sent to the vision inspector model"
    )


class VisionNetSearchConfig(BaseModel):
    """Configuration for Net Search multimodal visual verification."""
    verify_results: bool = Field(default=True, description="Whether the AI visually inspects search result thumbnails")
    max_thumbnails: int = Field(default=4, ge=1, le=12, description="Max thumbnails to review per search query")


class VisionCameraSourceConfig(BaseModel):
    """Descriptor for a configured external/IP camera or virtual relay source."""
    id: str = Field(min_length=1, max_length=64, description="Unique camera source identifier")
    name: str = Field(default="Camera", max_length=120, description="Human-friendly camera label")
    kind: Literal["usb", "rtsp", "http_mjpeg", "browser"] = Field(default="rtsp")
    index: Optional[int] = Field(default=None, ge=0, le=16)
    url: str = Field(default="", description="RTSP/HTTP snapshot or stream URL (for IP cameras or OmniStage relay)")
    enabled: bool = Field(default=True)


class VisionCameraHubConfig(BaseModel):
    """Shared multi-camera broker configuration (used by Vision Core, Companion, and OmniStage)."""
    active_camera_id: str = Field(default="usb_0", description="Selected primary camera ID (e.g. usb_0, browser, rtsp_*)")
    prefer_browser_relay: bool = Field(
        default=True,
        description="Use active browser/webcam_feed frame relay when live to avoid Windows DirectShow device-busy locks"
    )
    capture_resolution_mode: str = Field(
        default="auto_max",
        description="Camera capture resolution policy: auto_max | 3840x2160 | 2560x1440 | 1920x1080 | 1280x720 | 640x480 | custom"
    )
    capture_width: int = Field(default=1920, ge=320, le=3840)
    capture_height: int = Field(default=1080, ge=240, le=2160)
    warmup_frames: int = Field(default=3, ge=0, le=15)
    omnistage_relay_url: str = Field(
        default="",
        description="Optional OmniStage / go2rtc HTTP frame snapshot URL for zero-conflict shared streaming"
    )
    custom_cameras: List[VisionCameraSourceConfig] = Field(default_factory=list)


class VisionOpticalPrivacyConfig(BaseModel):
    """
    Privacy-First Optical Shutter & Cloud Vision Lock.
    Hardware camera access is CLOSED by default and frames stay 100% RAM-only.
    """
    shutter_open: bool = Field(
        default=False,
        description="Master Optical Shutter: when False, background presence/proactive loops cannot touch any camera"
    )
    ram_only_frames: bool = Field(
        default=True,
        description="Keep ephemeral camera frames strictly in RAM (never write snapshots to disk)"
    )
    cloud_vision_unlocked: bool = Field(
        default=False,
        description="Explicit Step-1 privacy unlock required before allowing webcam frames to reach Cloud Vision LLMs"
    )
    allow_cloud_vision_on_camera: bool = Field(
        default=False,
        description="Explicit Step-2 opt-in allowing camera frames to be sent to Cloud Vision models"
    )
    pause_in_incognito: bool = Field(
        default=True,
        description="Automatically suspend background camera presence tracking while Hecos is in Incognito privacy mode"
    )

    @model_validator(mode="after")
    def _enforce_cloud_vision_lock(self) -> "VisionOpticalPrivacyConfig":
        if not self.cloud_vision_unlocked:
            self.allow_cloud_vision_on_camera = False
        return self


class VisionFaceIdentityConfig(BaseModel):
    """Local CPU Face Detection & Identity Recognition (OpenCV YuNet + SFace ONNX, zero VRAM)."""
    enabled: bool = Field(default=False, description="Enable local face identity recognition engine")
    presence_tracking_enabled: bool = Field(
        default=False,
        description="Enable periodic background viewer presence & identity verification"
    )
    poll_interval_sec: float = Field(default=8.0, ge=2.0, le=300.0)
    absence_timeout_sec: float = Field(default=45.0, ge=5.0, le=600.0)
    similarity_threshold: float = Field(
        default=0.38, ge=0.20, le=0.85,
        description="SFace cosine similarity threshold for viewer recognition (OpenCV recommended baseline: 0.363)"
    )
    continuity_threshold_delta: float = Field(
        default=0.06, ge=0.0, le=0.15,
        description="Cosine similarity grace margin to keep an already-confirmed viewer recognized at full-body distance"
    )
    continuity_window_sec: float = Field(
        default=120.0, ge=10.0, le=600.0,
        description="Seconds since last confirmed recognition during which continuity grace margin applies"
    )
    confirm_unknown_misses: int = Field(
        default=3, ge=1, le=10,
        description="Consecutive unrecognized background ticks before confirming identity transition to Unknown"
    )
    min_face_px_for_unknown: int = Field(
        default=44, ge=16, le=200,
        description="Minimum face pixel dimension required to trigger an Unknown Visitor alert"
    )
    min_det_score_for_unknown: float = Field(
        default=0.78, ge=0.50, le=0.98,
        description="Minimum YuNet detection score required to trigger an Unknown Visitor alert"
    )
    suppress_changed_on_unknown: bool = Field(
        default=True,
        description="Emit only vision.identity.unknown_person (instead of firing both changed and unknown_person) on unknown transitions"
    )
    align_crop_on_native: bool = Field(
        default=True,
        description="Map YuNet landmarks back to the native full-resolution frame before SFace alignment for sharper long-distance recognition"
    )
    static_ghost_filter_enabled: bool = Field(
        default=True,
        description="Suppress stationary low-motion background false positives (walls/posters/objects) during background unknown transitions"
    )
    static_ghost_min_motion: float = Field(
        default=0.008, ge=0.001, le=0.10,
        description="Minimum normalized luminance delta inside a recurring unknown face ROI to distinguish a real visitor from a static wall phantom"
    )
    face_login_enabled: bool = Field(
        default=False,
        description="Allow optional Face Unlock on /login for enrolled profiles with can_face_login=True"
    )
    face_login_threshold: float = Field(
        default=0.45, ge=0.30, le=0.90,
        description="Stricter cosine similarity threshold required for biometric login"
    )
    face_login_require_liveness: bool = Field(
        default=True,
        description="Require subtle 2-frame liveness delta during Face Login to mitigate static photo spoofing"
    )
    inject_viewer_in_chat: bool = Field(
        default=True,
        description="Inform Chat LLM of live recognized viewer identity (and warn on mismatch with logged-in user)"
    )
    emit_bus_events: bool = Field(
        default=True,
        description="Publish vision.identity.* and vision.presence.* envelopes on hecos.core.events.bus"
    )
    auto_identify_on_chat_turn: bool = Field(
        default=False,
        description="Perform an on-demand ephemeral check on chat turns when background tracking is off (requires shutter_open)"
    )


class VisionLiveVisionConfig(BaseModel):
    """
    Continuous Live Vision Watcher ("Eyes Always Open"):
    - 2-stage pipeline: lightweight CPU motion/change gate -> privacy-locked VLM semantic delta.
    - Strictly gated by OpticalPrivacyConfig (shutter_open, RAM-only, Incognito auto-pause).
    - Local Ollama by default; Cloud Vision remains locked unless unlocked via 2-Step Privacy Lock.
    """
    enabled: bool = Field(
        default=False,
        description="Enable continuous background visual commentary across watched cameras (requires shutter_open)",
    )
    watched_camera_ids: List[str] = Field(
        default_factory=list,
        description="Camera IDs to monitor in round-robin (empty = follow camera_hub.active_camera_id)",
    )
    reactivity_profile: Literal["quiet", "balanced", "live"] = Field(
        default="balanced",
        description="Commentary cadence profile: quiet | balanced | live",
    )
    poll_interval_sec: float = Field(
        default=0.0, ge=0.0, le=60.0,
        description="Override CPU frame-motion check interval in seconds (0 = auto from reactivity_profile)",
    )
    motion_threshold: float = Field(
        default=0.0, ge=0.0, le=0.5,
        description="Override CPU normalized frame-delta threshold [0.005..0.5] (0 = auto from reactivity_profile)",
    )
    min_vlm_interval_sec: float = Field(
        default=0.0, ge=0.0, le=300.0,
        description="Override minimum seconds between VLM scene calls per camera (0 = auto from reactivity_profile)",
    )
    heartbeat_vlm_sec: float = Field(
        default=45.0, ge=0.0, le=600.0,
        description="Periodic fallback VLM check interval even on low motion (0 disables low-motion heartbeat)",
    )
    min_comment_interval_sec: float = Field(
        default=0.0, ge=0.0, le=600.0,
        description="Override minimum global cooldown between non-critical live commentary events (0 = auto)",
    )
    inject_scene_in_chat: bool = Field(
        default=True,
        description="Inject latest live scene summary into Chat LLM system prompt while Live Vision is active",
    )
    pause_when_llm_busy: bool = Field(
        default=True,
        description="Skip VLM polling while Chat LLM or TTS voice output is actively running to prevent VRAM/audio contention",
    )
    emit_bus_events: bool = Field(
        default=True,
        description="Publish vision.live.* events on hecos.core.events.bus for Proactive Companion",
    )
    category_cooldowns: Dict[str, int] = Field(
        default_factory=lambda: {
            "eating": 2700,
            "drinking": 1800,
            "pet": 600,
            "object_shown": 60,
            "gesture": 60,
            "activity_change": 420,
            "person_entered": 300,
            "environment": 900,
            "alert": 30,
        },
        description="Per-category anti-spam cooldown in seconds so ongoing states (e.g. a meal) are commented once",
    )
    vlm_max_resolution_px: int = Field(
        default=640, ge=0, le=4096,
        description="Max pixel dimension for Live Vision VLM frames (0 = Native / Maximum camera resolution, >0 = fast RAM downscale)",
    )
    vlm_jpeg_quality: int = Field(
        default=82, ge=30, le=100,
        description="JPEG compression quality (30-100) for Live Vision frames when downscaled",
    )
    vlm_num_predict: int = Field(
        default=240, ge=64, le=1024,
        description="Max output tokens generated per Live Vision JSON scene check",
    )
    vlm_timeout_sec: int = Field(
        default=25, ge=5, le=120,
        description="HTTP timeout in seconds per Live Vision VLM call",
    )
    live_category_cooldown_scale: float = Field(
        default=0.25, ge=0.05, le=1.0,
        description="Multiplier applied to category cooldowns when Reactivity Profile is 'live' (0.05-1.0)",
    )
    bypass_global_voice_cooldown: Optional[bool] = Field(
        default=None,
        description="Allow Live Vision voice reactions to bypass Companion global voice cooldown (None = auto enabled in 'live' profile)",
    )


class VisionOpticalHudConfig(BaseModel):
    """Configurable Optical Telemetry HUD & Event Monitor for the Webcam Feed widget."""
    enabled: bool = Field(
        default=True,
        description="Enable live Optical Telemetry HUD overlays, VLM capture sync pulse, and diagnostic event stream on the Webcam Feed monitor",
    )
    show_face_reticles: bool = Field(
        default=True,
        description="Draw live corner tracking reticles and identity tags over detected faces",
    )
    show_motion_bar: bool = Field(
        default=True,
        description="Display CPU motion gate meter and live threshold indicator",
    )
    show_vlm_sync_banner: bool = Field(
        default=True,
        description="Show optical frame-capture pulse and VLM inspection lock banner",
    )
    show_event_log: bool = Field(
        default=True,
        description="Show scrolling optical detection & recognition telemetry ticker",
    )
    max_log_lines: int = Field(
        default=16, ge=4, le=40,
        description="Maximum number of live telemetry entries retained in the monitor console",
    )


class VisionInstantReadConfig(BaseModel):
    """Configuration for Instant Optical Read (on-demand snap, text OCR, and immediate voice readout)."""
    enabled: bool = Field(
        default=True,
        description="Enable Instant Optical Read (sidebar Look & Read button + customizable hotkey)",
    )
    focus_mode: Literal["auto", "ocr_text", "object_detail"] = Field(
        default="auto",
        description="Reading priority: auto (smart text + object) | ocr_text (verbatim text/labels) | object_detail (object & state)",
    )
    vlm_max_resolution_px: int = Field(
        default=1280, ge=0, le=4096,
        description="Max pixel dimension sent to VLM for Instant Optical Read (0 = Native / Maximum camera resolution)",
    )
    vlm_jpeg_quality: int = Field(
        default=90, ge=40, le=100,
        description="JPEG quality (40-100) for Instant Optical Read captures when downscaled",
    )
    vlm_num_predict: int = Field(
        default=180, ge=64, le=1024,
        description="Max output tokens for Instant Optical Read response",
    )
    vlm_timeout_sec: int = Field(
        default=30, ge=5, le=120,
        description="HTTP timeout in seconds per Instant Optical Read VLM request",
    )
    interrupt_active_speech: bool = Field(
        default=True,
        description="Immediately stop any playing TTS and active chat generation before inspecting the camera frame",
    )
    post_to_chat: bool = Field(
        default=True,
        description="Append the Instant Optical Read result as a rich bubble in the active chat session",
    )
    custom_prompt: str = Field(
        default="",
        max_length=1200,
        description="Optional extra instruction appended to the Instant Optical Read VLM prompt",
    )


class VisionConfig(BaseModel):
    """Root schema for config/vision.yaml (Multimodal Perception + Shared Vision Core)."""
    enabled: bool = Field(default=True, description="Master switch for vision / multimodal perception")
    max_resolution_px: int = Field(
        default=0,
        ge=0,
        le=4096,
        description="Max width/height for AI vision image resizing (0 = Native / No Downscale)"
    )
    jpeg_quality: int = Field(default=90, ge=30, le=100, description="JPEG quality for encoded images")
    timeout_seconds: int = Field(default=5, ge=2, le=30, description="Download timeout for external images")
    bridge: VisionBridgeConfig = Field(default_factory=VisionBridgeConfig)
    net_search: VisionNetSearchConfig = Field(default_factory=VisionNetSearchConfig)
    camera_hub: VisionCameraHubConfig = Field(default_factory=VisionCameraHubConfig)
    optical_privacy: VisionOpticalPrivacyConfig = Field(default_factory=VisionOpticalPrivacyConfig)
    face_identity: VisionFaceIdentityConfig = Field(default_factory=VisionFaceIdentityConfig)
    live_vision: VisionLiveVisionConfig = Field(default_factory=VisionLiveVisionConfig)
    optical_hud: VisionOpticalHudConfig = Field(default_factory=VisionOpticalHudConfig)
    instant_read: VisionInstantReadConfig = Field(default_factory=VisionInstantReadConfig)

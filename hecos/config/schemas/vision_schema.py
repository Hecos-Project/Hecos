"""
MODULE: Vision (Multimodal Perception) Config Schema
DESCRIPTION: Pydantic v2 model for config/vision.yaml, including shared Vision Core
             (Camera Hub, Optical Privacy Shutter, and Local Face Identity).
"""
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, model_validator


DEFAULT_VISION_ANTI_HALLUCINATION_PROMPT = (
    "STRICT VISUAL GROUNDING & ANTI-HALLUCINATION RULES:\n"
    "1. Describe ONLY objects, people, clothing, facial features (such as glasses or facial hair), "
    "text, and background details that are clearly and unambiguously visible in the frame.\n"
    "2. Do NOT invent, guess, extrapolate, or assume unseen details, text, brand names, actions, or props "
    "from persona lore or prior turns.\n"
    "3. If a detail is dark, blurry, cropped, occluded, or too small to read reliably, explicitly state "
    "that it is unclear or not visible rather than filling in the gap."
)

DEFAULT_VISION_INSPECTION_PROMPTS = {
    "standard": (
        "Describe in detail and objectively the visual elements of the image: "
        "subjects, actions, visible text, colors, setting, and notable details."
    ),
    "full_scene_background": (
        "Describe thoroughly and objectively BOTH the foreground subject(s) and the full surrounding environment/background: "
        "people (posture, clothing, expression, accessories), furniture, objects on tables/desks, walls, lighting, "
        "doors/windows, and spatial layout of the room."
    ),
    "person_clothing": (
        "Focus objectively on the person(s) visible in frame: approximate age/appearance, hair/glasses/facial features, "
        "exact clothing items and colors, hand positions, gaze direction, and posture, plus brief room context behind them."
    ),
    "held_object": (
        "Focus closely on the item, tool, package, food/drink, or device held or placed in the foreground: "
        "shape, material, colors, labels, logos, indicator lights, and current state or quantity."
    ),
    "ocr_screen": (
        "Transcribe accurately any legible text, labels, numbers, codes, receipts, documents, UI elements, "
        "or screen content visible in the image verbatim, then briefly note where each text appears."
    ),
    "security_anomaly": (
        "Audit the scene objectively for presence, movement, entryways, unfamiliar objects, or potential anomalies: "
        "note how many people are visible, their positions relative to doors/windows/desks, and any unusual state."
    ),
}

DEFAULT_LIVE_SPOKEN_MEMORY_PROMPT = (
    "These are the exact lines you ALREADY said out loud to the user.\n"
    "1. NEVER repeat, echo, or paraphrase any of them, and NEVER reuse their opening words or sentence template "
    "(e.g. do NOT keep starting with the same opener or repeating the same hand/sleeve/mouse detail).\n"
    "2. If the scene is similar to before, advance the conversation naturally like a real person in character: "
    "react to the user's mood, intent, or gesture, ask a sharp/playful follow-up question, or bring a genuinely fresh angle.\n"
    "3. If you genuinely have nothing new or interesting to add right now, set `should_comment` to false "
    "and `comment_text` to an empty string."
)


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
    local_num_ctx: int = Field(
        default=0, ge=0, le=131072,
        description="Optional dedicated Ollama num_ctx for Vision Bridge inspections (0 = inherit system.yaml num_ctx; 2048-4096 recommended for fast VRAM-friendly calls)",
    )
    inspection_prompt_preset: str = Field(
        default="standard",
        description="Selected preset key for the Objective Inspection Prompt (standard, full_scene_background, person_clothing, held_object, ocr_screen, security_anomaly, custom)",
    )
    inspection_prompt: str = Field(
        default=DEFAULT_VISION_INSPECTION_PROMPTS["standard"],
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


class VisionTripwireConfig(BaseModel):
    """Normalized camera-space virtual Laser Tripwire segment persisted server-side in vision.yaml."""
    id: str = Field(min_length=1, max_length=64)
    camera_id: str = Field(default="", description="Optional camera ID filter; empty = applies to active/all cameras")
    label: str = Field(default="Tripwire", max_length=80)
    p1: List[float] = Field(min_length=2, max_length=2, description="Start point [x, y] normalized [0.0 .. 1.0]")
    p2: List[float] = Field(min_length=2, max_length=2, description="End point [x, y] normalized [0.0 .. 1.0]")
    enabled: bool = Field(default=True)
    cooldown_sec: float = Field(default=3.5, ge=0.5, le=60.0)
    watch_faces: bool = Field(default=True)
    watch_objects: bool = Field(default=True)
    watch_motion: bool = Field(default=True)


class VisionIgnoredZoneConfig(BaseModel):
    """Normalized camera-space rectangle or polygon masked out as a known false-positive / privacy zone (e.g. mirror, TV, poster)."""
    id: str = Field(min_length=1, max_length=64)
    camera_id: str = Field(default="", description="Optional camera ID filter; empty = applies to active/all cameras")
    label: str = Field(default="False Positive Zone", max_length=120)
    norm_bbox: List[float] = Field(
        min_length=4, max_length=4,
        description="Normalized [x, y, w, h] coordinates in camera frame space [0.0 .. 1.0]",
    )
    polygon: List[List[float]] = Field(
        default_factory=list,
        description="Optional normalized contour polygon [[x, y], ...] for exact shape masking",
    )
    privacy_blur: bool = Field(default=False, description="Visually obscure/blur this zone on live stage & recordings")
    ignore_faces: bool = Field(default=True)
    ignore_objects: bool = Field(default=True)
    ignore_motion: bool = Field(default=True)


def _point_in_polygon(px: float, py: float, poly: Any) -> bool:
    """Fast 2D ray-casting point-in-polygon test on normalized [[x, y], ...] vertices."""
    if not poly or len(poly) < 3:
        return False
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        try:
            xi, yi = float(poly[i][0]), float(poly[i][1])
            xj, yj = float(poly[j][0]), float(poly[j][1])
        except Exception:
            return False
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


_LOCAL_PRIMARY_CAMERA_IDS = frozenset({
    "browser", "browser_relay", "browser_upload",
    "usb_0", "usb0", "local", "default",
    "webcam", "webcam_feed", "webcam_feed_pro",
})


def camera_ids_compatible(zone_cam: str, frame_cam: str) -> bool:
    """Return True if an ignored zone's camera_id applies to the given captured frame source_id."""
    zc = str(zone_cam or "").strip().lower()
    fc = str(frame_cam or "").strip().lower()
    if not zc or not fc or zc == fc:
        return True
    if zc in _LOCAL_PRIMARY_CAMERA_IDS and fc in _LOCAL_PRIMARY_CAMERA_IDS:
        return True
    return False


def match_ignored_zone(
    norm_bbox: Any,
    ignored_zones: Any,
    *,
    camera_id: str = "",
    kind: str = "face",
) -> Optional[Any]:
    """Return the matching VisionIgnoredZoneConfig (or dict) if `norm_bbox` falls inside it, else None."""
    if not norm_bbox or len(norm_bbox) < 4 or not ignored_zones:
        return None
    bx, by, bw, bh = [float(v) for v in norm_bbox[:4]]
    if bw <= 0.0 or bh <= 0.0:
        return None
    cx = bx + bw * 0.5
    cy = by + bh * 0.5
    area = max(1e-9, bw * bh)
    cam = str(camera_id or "").strip().lower()
    flag_map = {"face": "ignore_faces", "object": "ignore_objects", "motion": "ignore_motion"}
    flag_key = flag_map.get(kind, "ignore_faces")

    for zone in ignored_zones:
        z_get = (lambda k, d=None: zone.get(k, d)) if isinstance(zone, dict) else (lambda k, d=None: getattr(zone, k, d))
        if not bool(z_get(flag_key, True)):
            continue
        z_cam = str(z_get("camera_id", "") or "").strip().lower()
        if not camera_ids_compatible(z_cam, cam):
            continue
        z_poly = z_get("polygon", None)
        if z_poly and len(z_poly) >= 3:
            if _point_in_polygon(cx, cy, z_poly):
                return zone
            # Also check 4 box corners against polygon (2+ corners inside = masked)
            corners = ((bx, by), (bx + bw, by), (bx + bw, by + bh), (bx, by + bh))
            if sum(1 for (qx, qy) in corners if _point_in_polygon(qx, qy, z_poly)) >= 2:
                return zone
            continue
        zb = z_get("norm_bbox", None)
        if not zb or len(zb) < 4:
            continue
        zx, zy, zw, zh = [float(v) for v in zb[:4]]
        if zw <= 0.0 or zh <= 0.0:
            continue
        if zx <= cx <= (zx + zw) and zy <= cy <= (zy + zh):
            return zone
        ix1 = max(bx, zx)
        iy1 = max(by, zy)
        ix2 = min(bx + bw, zx + zw)
        iy2 = min(by + bh, zy + zh)
        if ix2 > ix1 and iy2 > iy1:
            inter = (ix2 - ix1) * (iy2 - iy1)
            if (inter / area) >= 0.40:
                return zone
    return None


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
    max_relay_age_sec: float = Field(
        default=15.0, ge=2.0, le=120.0,
        description="Maximum age in seconds for cached BrowserFrameRelay frames before they are treated as stale",
    )
    omnistage_relay_url: str = Field(
        default="",
        description="Optional OmniStage / go2rtc HTTP frame snapshot URL for zero-conflict shared streaming"
    )
    custom_cameras: List[VisionCameraSourceConfig] = Field(default_factory=list)
    camera_feed_mirrored: bool = Field(
        default=False,
        description="Set True ONLY if the raw incoming camera/OBS driver feed is already horizontally mirrored (standard webcams are False/unmirrored)",
    )
    ignored_zones: List[VisionIgnoredZoneConfig] = Field(
        default_factory=list,
        description="User-masked false-positive camera zones (e.g. mirrors/posters) excluded from Face, Motion, and Object alerts",
    )
    tripwires: List[VisionTripwireConfig] = Field(
        default_factory=list,
        description="Server-side virtual Laser Tripwire segments monitored 24/7 by Vision Core (even when browser is closed)",
    )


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
        default=0.35, ge=0.20, le=0.85,
        description="SFace cosine similarity threshold for viewer recognition (OpenCV recommended baseline: 0.363)"
    )
    continuity_threshold_delta: float = Field(
        default=0.10, ge=0.0, le=0.18,
        description="Cosine similarity grace margin to keep an already-confirmed viewer recognized at full-body distance or angled poses"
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
        default=0.020, ge=0.001, le=0.20,
        description="Minimum normalized luminance delta inside a recurring unknown face ROI to distinguish a real visitor from a static wall phantom"
    )
    solo_home_desk_mode: bool = Field(
        default=False,
        description="Hardens unknown-visitor gates (min detection score 0.88, 4+ misses, extended stationary phantom memory) for single-person home desk setups"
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


class VisionLiveCategoryRule(BaseModel):
    """Per-category rule, tags, & VLM directive for Continuous Live Vision."""
    label: str = Field(default="", max_length=60)
    enabled: bool = Field(default=True)
    priority: int = Field(default=5, ge=1, le=10, description="Priority rank 1..10 (10 = highest; wins when multiple categories appear in the same frame)")
    cooldown_sec: int = Field(default=120, ge=0, le=7200, description="Base anti-spam cooldown in seconds (used when enforce_category_cooldowns=True)")
    directive: str = Field(default="", max_length=600, description="Custom instruction sent directly to the VLM explaining what to look for and how strongly to prioritize/react")
    bypass_global_cooldown: bool = Field(default=False, description="Allow this category to bypass the global min_comment_interval_sec cooldown")
    tags: List[str] = Field(default_factory=list, description="Reusable user-defined tag/group slugs organizing this category (e.g. people, objects, safety, driving, outdoor)")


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
            "appearance": 180,
            "alert": 30,
        },
        description="Per-category anti-spam cooldown in seconds so ongoing states (e.g. a meal) are commented once",
    )
    enforce_category_cooldowns: bool = Field(
        default=True,
        description="When False, categories only label and route events without blocking repeated observations",
    )
    custom_categories: List[str] = Field(
        default_factory=list,
        description="Optional user-defined Live Vision categories merged with built-in categories",
    )
    category_tags: List[str] = Field(
        default_factory=list,
        description="User-defined reusable tag/group slugs used to organize, filter, and bulk-toggle Live Vision category rules",
    )
    category_rules: Dict[str, VisionLiveCategoryRule] = Field(
        default_factory=dict,
        description="Per-category custom directives, priorities (1..10), cooldowns, enabled flags, and global-cooldown bypass (overrides built-in defaults & legacy lists)",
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
    vlm_num_ctx: int = Field(
        default=0, ge=0, le=131072,
        description="Dedicated Ollama num_ctx override for Live Vision checks (0 = inherit system.yaml num_ctx; 2048-4096 recommended for fast low-VRAM inference)",
    )
    vlm_temperature: float = Field(
        default=0.15, ge=0.0, le=1.2,
        description="Sampling temperature for Live Vision VLM calls (0.15 = strict JSON, 0.45-0.65 = natural human commentary)",
    )
    history_window: int = Field(
        default=4, ge=0, le=5,
        description="Number of previous scene summaries passed back to the VLM (0-1 prevents repetition lock so clothing/body/objects are re-inspected fresh)",
    )
    spoken_memory_window: int = Field(
        default=5, ge=0, le=12,
        description="Number of recent spoken/emitted lines (`comment_text`) passed to the VLM separately from `scene_summary` so it remembers what it already said and adds something new",
    )
    spoken_memory_prompt_enabled: bool = Field(
        default=True,
        description="Inject the visible, editable Spoken Memory anti-repetition directive alongside recent spoken lines",
    )
    spoken_memory_prompt: str = Field(
        default=DEFAULT_LIVE_SPOKEN_MEMORY_PROMPT,
        max_length=1500,
        description="Editable directive explaining how Live Vision should avoid repeating recent spoken lines and progress the conversation naturally",
    )
    commentary_rule_prompt: str = Field(
        default="",
        max_length=1500,
        description="Optional custom override replacing the built-in selective/continuous/silent_context commentary rule directive (empty = mode default)",
    )
    vlm_repeat_penalty: float = Field(
        default=1.0, ge=0.8, le=1.6,
        description="Optional Ollama repeat_penalty applied to Live Vision calls (1.0 = neutral/off, 1.1-1.25 reduces repeated phrasing)",
    )
    use_persona_in_single_pass: bool = Field(
        default=True,
        description="Inject active Global Preset persona name and tone hint into single-pass VLM commentary",
    )
    mirror_vlm_frames: bool = Field(
        default=False,
        description="Opt-in: horizontally flip only the ephemeral VLM copy so image-left matches the user's left hand on small local VLMs (disable when prioritizing text/OCR)",
    )
    ignore_stale_relay_frames: bool = Field(
        default=True,
        description="Skip Live Vision ticks when BrowserFrameRelay returns the exact same frozen frame sequence",
    )
    commentary_mode: Literal["selective", "continuous", "silent_context"] = Field(
        default="selective",
        description="selective (comment only notable fresh changes) | continuous (comment every observed change/state) | silent_context (update Chat live scene context without proactive popups)",
    )
    single_pass_commentary: bool = Field(
        default=False,
        description="Generate the spoken/chat commentary directly inside the same VLM call (avoids a second Ollama call for faster live reactions)",
    )
    observation_focus: List[str] = Field(
        default_factory=list,
        description="Legacy focus tag list (superseded by unified Category Rules & Tags when category_rules is configured)",
    )
    custom_focus_prompt: str = Field(
        default="",
        max_length=1200,
        description="Optional custom user instruction appended to the Live Vision VLM prompt",
    )
    duplicate_window_sec: int = Field(
        default=60, ge=0, le=600,
        description="Minimum deduplication window in seconds suppressing identical category+subject+action repeats (0 disables duplicate suppression)",
    )
    pause_when_commentary_active: bool = Field(
        default=True,
        description="Skip starting the next VLM check while a previous Live Vision proactive commentary LLM call is still running on the GPU",
    )
    emit_severity: Literal["auto", "info", "important", "critical"] = Field(
        default="auto",
        description="Event Bus severity override for vision.live.* commentary/interaction events (auto = match urgency and event type)",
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
    show_filtered_phantoms: bool = Field(
        default=False,
        description="Draw dashed debug reticles over suppressed background phantoms / low-score false faces to help physically block or adjust them",
    )
    show_motion_regions: bool = Field(
        default=False,
        description="Highlight real-time CPU motion contours as cyan tracking boxes on the Webcam Feed HUD",
    )
    show_object_reticles: bool = Field(
        default=False,
        description="Run local CPU multi-object detection (YOLOv8n ONNX) to draw labeled tracking reticles across visible objects and people",
    )
    show_pose_skeleton: bool = Field(
        default=False,
        description="Run local CPU human pose estimation (YOLOv8n-Pose ONNX, 17 keypoints) for posture and fall detection",
    )
    show_person_body: bool = Field(
        default=True,
        description="Include YOLO full-body 'person' tracking boxes alongside face reticles (turn off at desk to show only face + non-person objects)",
    )
    object_det_confidence: float = Field(
        default=0.42, ge=0.15, le=0.90,
        description="Minimum confidence score (0.15-0.90) for local YOLOv8n multi-object tracking reticles",
    )
    object_det_interval_sec: float = Field(
        default=1.2, ge=0.2, le=10.0,
        description="Minimum interval in seconds between CPU multi-object detection passes",
    )
    motion_event_enabled: bool = Field(
        default=True,
        description="Emit `vision.motion.detected` on the Event Bus when classic CPU motion exceeds threshold",
    )
    motion_event_threshold: float = Field(
        default=0.020, ge=0.002, le=0.500,
        description="Normalized frame-diff motion threshold (0.002-0.500) to trigger `vision.motion.detected`",
    )
    motion_event_cooldown_sec: float = Field(
        default=10.0, ge=0.5, le=300.0,
        description="Minimum seconds between consecutive `vision.motion.detected` events per camera",
    )
    tripwire_poll_interval_sec: float = Field(
        default=0.30, ge=0.10, le=5.0,
        description="Fast CPU polling interval (seconds) when a motion-enabled Laser Tripwire or occlusion check is armed",
    )
    motion_pixel_diff: int = Field(
        default=32, ge=5, le=120,
        description="Minimum per-pixel brightness change (5-120) to count as motion; raise to suppress dark-surface/ISO noise",
    )
    motion_min_area_pct: float = Field(
        default=2.0, ge=0.2, le=25.0,
        description="Minimum motion contour area (% of frame, 0.2-25.0) to trigger motion boxes or tripwires",
    )
    tripwire_confirm_frames: int = Field(
        default=2, ge=1, le=6,
        description="Consecutive motion hits required before a motion tripwire fires (1 = instant, 2+ = ignores single-frame flashes)",
    )
    occlusion_detection_enabled: bool = Field(
        default=True,
        description="Detect covered/blacked-out camera lens (e.g. cloth or hand) and emit `vision.camera.occluded`",
    )
    occlusion_max_mean_luma: float = Field(
        default=28.0, ge=0.0, le=255.0,
        description="Mean grayscale luminance (0-255) below which a darkened frame is treated as covered",
    )
    occlusion_max_std_luma: float = Field(
        default=12.0, ge=0.0, le=100.0,
        description="Grayscale standard deviation (0-100) below which a flat frame is treated as occluded",
    )
    occlusion_min_hold_sec: float = Field(
        default=1.5, ge=0.2, le=30.0,
        description="Seconds the lens must stay covered before firing `vision.camera.occluded`",
    )
    occlusion_cooldown_sec: float = Field(
        default=30.0, ge=1.0, le=600.0,
        description="Minimum seconds between consecutive `vision.camera.occluded` events per camera",
    )
    object_det_classes: List[str] = Field(
        default_factory=list,
        description="Optional COCO class allowlist (empty = all 80 classes, e.g. ['person','cup','bottle','cell phone','cat'])",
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
        default=80, ge=4, le=200,
        description="Maximum number of live telemetry entries retained in the monitor console",
    )


class VisionInstantReadConfig(BaseModel):
    """Configuration for Instant Optical Read (on-demand snap, text OCR, and immediate readout)."""
    enabled: bool = Field(
        default=True,
        description="Enable Instant Optical Read (sidebar SNAP button + customizable hotkey)",
    )
    delivery_mode: Literal["chat_message", "proactive_companion"] = Field(
        default="chat_message",
        description="chat_message (real Chat turn with Global Preset, Memory, Viewer Identity & Tools) | proactive_companion (2-stage Soul Companion alert)",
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


class VisionRecordingConfig(BaseModel):
    """Configuration for NVR Video Recording, segmentation, retention, and event auto-triggers."""
    enabled: bool = Field(
        default=True,
        description="Enable explicit user video recording (Stop/Rec buttons on Webcam Feed & Hub)",
    )
    output_dir: str = Field(
        default="",
        description="Recording folder path (empty = default hecos/media/video)",
    )
    fps: int = Field(
        default=15, ge=5, le=60,
        description="Target frame rate (FPS) for server-side RTSP/USB recordings",
    )
    max_segment_minutes: int = Field(
        default=15, ge=1, le=120,
        description="Split continuous NVR recordings into safe segments every N minutes",
    )
    retention_days: int = Field(
        default=7, ge=0, le=365,
        description="Auto-delete clips older than N days (0 = keep forever until storage cap)",
    )
    max_storage_gb: float = Field(
        default=10.0, ge=0.5, le=500.0,
        description="Maximum disk space quota (GB) for video recordings (oldest clips rotated FIFO)",
    )
    record_audio_default: bool = Field(
        default=False,
        description="Include microphone audio by default during browser WebRTC recordings (OFF by default for privacy)",
    )
    auto_record_on_motion: bool = Field(
        default=False,
        description="Automatically record a short clip when CPU motion triggers (respecting Ignored Zones)",
    )
    auto_record_on_unknown_face: bool = Field(
        default=False,
        description="Automatically record a short clip when an unrecognized face is confirmed",
    )
    pre_roll_seconds: int = Field(
        default=4, ge=0, le=15,
        description="RAM ring-buffer seconds prepended before automatic event triggers (wiped on privacy lock)",
    )
    post_roll_seconds: int = Field(
        default=10, ge=2, le=120,
        description="Keep recording N seconds after the last motion/unknown-face trigger",
    )
    burn_in_timestamp: bool = Field(
        default=True,
        description="Burn real-time date, time, camera ID, and trigger OSD directly into recorded video frames",
    )


class VisionEpisodesConfig(BaseModel):
    """Configuration for Episode / Watch Mode inside LiveVisionWatcher (full-res frame-by-frame scene tracking)."""
    enabled: bool = Field(
        default=True,
        description="Enable Episode / Watch Mode (double-press SNAP / F2 or /watch start|stop)",
    )
    delivery_mode: Literal["chat_message", "proactive_companion", "both"] = Field(
        default="chat_message",
        description="Where the final episode summary is delivered: 'chat_message' (default), 'proactive_companion', or 'both'",
    )
    auto_record_on_alert: bool = Field(
        default=False,
        description="Opt-in: automatically start NVR MP4 recording when an alert/high-risk episode opens",
    )
    auto_escalate: bool = Field(
        default=True,
        description="Automatically open an episode when Live Vision detects an alert or critical event",
    )
    watch_min_vlm_sec: float = Field(
        default=0.8, ge=0.2, le=10.0,
        description="Minimum gap between consecutive full-resolution VLM frame inspections while Watch Mode is active",
    )
    auto_end_idle_sec: float = Field(
        default=90.0, ge=20.0, le=600.0,
        description="Auto-close an active episode after N seconds with no camera activity",
    )
    double_press_ms: int = Field(
        default=320, ge=180, le=500,
        description="Double-click / double-F2 detection window on the SNAP button and F2 shortcut (ms)",
    )

    class Config:
        extra = "ignore"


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
    recording: VisionRecordingConfig = Field(default_factory=VisionRecordingConfig)
    episodes: VisionEpisodesConfig = Field(default_factory=VisionEpisodesConfig)
    anti_hallucination_guard_enabled: bool = Field(
        default=True,
        description="Inject strict visual-grounding and anti-hallucination rules across Vision Bridge, Native Chat Vision, Live Vision, and Instant Optical Read"
    )
    anti_hallucination_prompt: str = Field(
        default=DEFAULT_VISION_ANTI_HALLUCINATION_PROMPT,
        description="Configurable anti-hallucination directive appended to all visual analysis prompts when enabled"
    )
    active_vision_preset: str = Field(
        default="balanced_companion",
        description="ID of the currently active Visual Perception preset pack"
    )
    default_vision_preset: str = Field(
        default="balanced_companion",
        description="Startup fallback Visual Perception preset pack ID"
    )

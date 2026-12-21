"""
hecos/core/vision_core/__init__.py
Public entrypoints for the shared Hecos Vision Core service
(Multi-Camera Hub, Optical Privacy Shutter, Local Face Identity Vault, Presence Tracker, Scene Analyzer).
"""
from hecos.core.vision_core.camera import (
    EphemeralFrame,
    capture_ephemeral_frame,
    get_browser_relay,
    list_all_cameras,
    probe_usb_cameras,
)
from hecos.core.vision_core.config import (
    VisionCameraHubConfig,
    VisionCameraSourceConfig,
    VisionConfig,
    VisionFaceIdentityConfig,
    VisionInstantReadConfig,
    VisionLiveVisionConfig,
    VisionOpticalHudConfig,
    VisionOpticalPrivacyConfig,
    VisionRecordingConfig,
    load_vision_core_config,
    save_vision_core_config,
    update_vision_core_sections,
)
from hecos.core.vision_core.identity import (
    EVT_VISION_CHANGED,
    EVT_VISION_LEFT,
    EVT_VISION_RECOGNIZED,
    EVT_VISION_UNKNOWN,
    FaceIdentityVault,
    download_face_models,
    get_face_engine,
    get_models_status,
    models_ready,
)
from hecos.core.vision_core.instant_read import (
    InstantOpticalReadService,
    build_instant_read_prompt,
    interrupt_active_outputs,
)
from hecos.core.vision_core.scene import (
    EVT_VISION_LIVE_ALERT,
    EVT_VISION_LIVE_COMMENTARY,
    EVT_VISION_LIVE_INTERACTION,
    LiveVisionWatcher,
)
from hecos.core.vision_core.service import (
    VisionCoreService,
    get_prompt_viewer_block,
    get_vision_core,
    reload_vision_core_config,
    start_vision_core,
)

__all__ = [
    "VisionCoreService",
    "get_vision_core",
    "start_vision_core",
    "reload_vision_core_config",
    "get_prompt_viewer_block",
    "VisionConfig",
    "VisionCameraHubConfig",
    "VisionCameraSourceConfig",
    "VisionOpticalPrivacyConfig",
    "VisionFaceIdentityConfig",
    "VisionLiveVisionConfig",
    "VisionOpticalHudConfig",
    "VisionInstantReadConfig",
    "VisionRecordingConfig",
    "InstantOpticalReadService",
    "build_instant_read_prompt",
    "interrupt_active_outputs",
    "LiveVisionWatcher",
    "load_vision_core_config",
    "save_vision_core_config",
    "update_vision_core_sections",
    "EphemeralFrame",
    "capture_ephemeral_frame",
    "get_browser_relay",
    "list_all_cameras",
    "probe_usb_cameras",
    "FaceIdentityVault",
    "get_face_engine",
    "get_models_status",
    "models_ready",
    "download_face_models",
    "EVT_VISION_RECOGNIZED",
    "EVT_VISION_CHANGED",
    "EVT_VISION_UNKNOWN",
    "EVT_VISION_LEFT",
    "EVT_VISION_LIVE_COMMENTARY",
    "EVT_VISION_LIVE_INTERACTION",
    "EVT_VISION_LIVE_ALERT",
]

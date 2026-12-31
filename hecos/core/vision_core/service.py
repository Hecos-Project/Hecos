"""
hecos/core/vision_core/service.py
Shared VisionCoreService orchestrating:
- Multi-camera RAM-only acquisition (CameraHub)
- Local CPU Face Detection & Identity Recognition (YuNet + SFace ONNX)
- Hermetic SQLite Face Identity Vault (vectors only, zero raw photos)
- Background Presence & Identity Tracking + Event Bus notifications
- Privacy-Locked Scene Analysis & Opt-in Biometric Face Login
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional

from hecos.core.logging import logger
from hecos.core.vision_core.config.store import is_incognito
from hecos.core.vision_core.camera import (
    EphemeralFrame,
    capture_ephemeral_frame,
    get_browser_relay,
    list_all_cameras,
)
from hecos.core.vision_core.config import (
    VisionConfig,
    load_vision_core_config,
    reload_vision_core_config,
    update_vision_core_sections,
)
from hecos.core.vision_core.hud_tracker import run_hud_tracker_loop
from hecos.core.vision_core.identity import (
    FaceIdentityVault,
    PresenceTracker,
    compute_liveness_delta,
    download_face_models,
    get_face_engine,
    get_models_status,
    get_object_model_status,
    is_object_model_ready,
    models_ready,
)
from hecos.core.vision_core.identity.face_login import verify_face_login_for_service
from hecos.core.vision_core.scene import (
    LiveVisionWatcher,
    analyze_ephemeral_scene,
)
from hecos.core.vision_core.monitor import get_vision_monitor
from hecos.core.vision_core.recording import VideoRecorderManager
from hecos.core.vision_core.face_identity import _VisionFaceIdentityMixin


class VisionCoreService(_VisionFaceIdentityMixin):
    """Shared singleton service for Optical Cameras, Face Identity, and Scene Perception."""

    def __init__(self, vault_db_path: Optional[str] = None):
        self._lock = threading.RLock()
        self._vault = FaceIdentityVault(db_path=vault_db_path)
        self._engine = get_face_engine()
        self._unknown_roi_ring = []  # RAM-only list of {bbox, roi, ts, hits} for multi-zone static phantom filtering
        self._tracker = PresenceTracker(
            poll_callback=lambda: self._poll_presence_tick(),
            get_cfg_fn=lambda: self.get_config(),
        )
        self._recorder = VideoRecorderManager(get_cfg_fn=lambda: self.get_config())
        from hecos.core.vision_core.scene.episode_manager import EpisodeManager
        self.episodes = EpisodeManager(
            get_cfg_fn=lambda: self.get_config(),
            recorder=self._recorder,
            enable_live_fn=lambda en: self.set_live_vision_enabled(en, open_shutter=en),
        )
        self._live_watcher = LiveVisionWatcher(
            get_cfg_fn=lambda: self.get_config(),
            get_viewer_fn=lambda: self._tracker.get_state(),
            on_motion_frame_fn=self._recorder.push_preroll_frame,
            on_motion_hit_fn=lambda cid: self._recorder.notify_event_trigger("motion", camera_id=cid),
            episode_manager=self.episodes,
        )
        self._hud_stop_ev = threading.Event()
        self._hud_thread: Optional[threading.Thread] = None
        self._hud_prev_gray: Any = None

    @property
    def vault(self) -> FaceIdentityVault:
        return self._vault

    @property
    def recorder(self) -> VideoRecorderManager:
        return self._recorder

    @property
    def tracker(self) -> PresenceTracker:
        return self._tracker

    @property
    def live_watcher(self) -> LiveVisionWatcher:
        return self._live_watcher

    def get_config(self, force_reload: bool = False) -> VisionConfig:
        return load_vision_core_config(force_reload=force_reload)

    def sync_from_config(self) -> None:
        """Start or stop background presence & live vision loops to match current vision.yaml settings."""
        cfg = self.get_config(force_reload=True)
        if not cfg.enabled:
            self.stop()
            return
        if not cfg.optical_privacy.shutter_open:
            self._recorder.stop_all_for_privacy("shutter_closed")
        elif cfg.optical_privacy.pause_in_incognito and is_incognito():
            self._recorder.stop_all_for_privacy("incognito_active")
        should_run_presence = (
            cfg.enabled
            and cfg.optical_privacy.shutter_open
            and cfg.face_identity.enabled
            and cfg.face_identity.presence_tracking_enabled
            and models_ready()
        )
        if should_run_presence:
            self._tracker.start()
        elif self._tracker.is_running():
            self._tracker.stop()

        should_run_live = (
            cfg.enabled
            and cfg.optical_privacy.shutter_open
            and (cfg.live_vision.enabled or self.episodes.is_watching())
        )
        if should_run_live:
            self._live_watcher.start()
        elif self._live_watcher.is_running():
            self._live_watcher.stop()

        hud_cfg = getattr(cfg, "optical_hud", None)
        tripwires = list(getattr(getattr(cfg, "camera_hub", None), "tripwires", None) or [])
        has_tw_obj = any(bool(getattr(tw, "enabled", True) and getattr(tw, "watch_objects", True)) for tw in tripwires)
        has_tw_motion = any(bool(getattr(tw, "enabled", True) and getattr(tw, "watch_motion", True)) for tw in tripwires)
        try:
            from hecos.core.vision_core.scene.pose_detector import is_pose_model_present
            pose_ready = is_pose_model_present()
        except Exception:
            pose_ready = False
        need_pose = bool(
            cfg.enabled
            and cfg.optical_privacy.shutter_open
            and pose_ready
            and hud_cfg
            and getattr(hud_cfg, "show_pose_skeleton", False)
        )
        need_obj = bool(
            cfg.enabled
            and cfg.optical_privacy.shutter_open
            and is_object_model_ready("yolov8n")
            and ((hud_cfg and hud_cfg.enabled and hud_cfg.show_object_reticles) or has_tw_obj)
        )
        need_standalone_motion = bool(
            cfg.enabled
            and cfg.optical_privacy.shutter_open
            and (
                has_tw_motion
                or bool(getattr(hud_cfg, "occlusion_detection_enabled", True))
                or bool(getattr(hud_cfg, "motion_event_enabled", True))
                or (hud_cfg and hud_cfg.enabled and hud_cfg.show_motion_regions and not should_run_live)
            )
        )
        if need_obj or need_pose or need_standalone_motion:
            self._start_hud_tracker()
        else:
            self._stop_hud_tracker()
        self._broadcast_live_status()

    def _start_hud_tracker(self) -> None:
        with self._lock:
            if self._hud_thread and self._hud_thread.is_alive():
                return
            self._hud_stop_ev.clear()
            self._hud_thread = threading.Thread(
                target=self._hud_tracker_loop,
                name="VisionHudMultiTracker",
                daemon=True,
            )
            self._hud_thread.start()

    def _stop_hud_tracker(self) -> None:
        self._hud_stop_ev.set()
        th = self._hud_thread
        if th and th.is_alive():
            th.join(timeout=1.5)
        self._hud_thread = None
        self._hud_prev_gray = None

    def _hud_tracker_loop(self) -> None:
        run_hud_tracker_loop(self)

    def stop(self) -> None:
        self._tracker.stop()
        self._live_watcher.stop()
        self._recorder.stop_all_for_privacy("service_stopped")
        self._stop_hud_tracker()
        self._unknown_roi_ring = []
        get_vision_monitor().clear()
        get_browser_relay().clear()
        try:
            from hecos.core.vision_core.camera.live_stream import get_live_stream_hub
            get_live_stream_hub().release_all()
        except Exception:
            pass
        self._broadcast_live_status()

    def _broadcast_live_status(self) -> None:
        try:
            from hecos.modules.web_ui.server import get_state_manager
            sm = get_state_manager()
            if sm is not None:
                sm.add_event("vision_live_updated", self._live_watcher.get_status())
        except Exception:
            pass

    def set_live_vision_enabled(
        self,
        enabled: Optional[bool] = None,
        *,
        open_shutter: bool = True,
        reactivity_profile: Optional[str] = None,
        watched_camera_ids: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Toggle Continuous Live Vision (and safely coordinate the Optical Shutter)."""
        cfg = self.get_config(force_reload=True)
        target = (not bool(cfg.live_vision.enabled and cfg.optical_privacy.shutter_open)) if enabled is None else bool(enabled)

        if target and cfg.optical_privacy.pause_in_incognito and is_incognito():
            return {
                "ok": False,
                "error": "incognito_active",
                "message": "Cannot enable Live Vision while Incognito mode is active.",
                "live_vision": self._live_watcher.get_status(),
            "episodes": self.episodes.get_status(),
            }

        patch: Dict[str, Any] = {
            "live_vision": {
                "enabled": target,
            }
        }
        if target and not cfg.enabled:
            patch["enabled"] = True
        if reactivity_profile in ("quiet", "balanced", "live"):
            patch["live_vision"]["reactivity_profile"] = reactivity_profile
        if watched_camera_ids is not None:
            patch["live_vision"]["watched_camera_ids"] = [str(x).strip() for x in watched_camera_ids if str(x).strip()]

        if target and open_shutter:
            patch["optical_privacy"] = {"shutter_open": True}
        elif not target:
            # Close shutter when turning off Live Vision unless Presence Tracking separately needs it
            presence_active = bool(cfg.face_identity.enabled and cfg.face_identity.presence_tracking_enabled)
            if not presence_active:
                patch["optical_privacy"] = {"shutter_open": False}

        update_vision_core_sections(patch)
        self.sync_from_config()
        if not target:
            get_browser_relay().clear()
        return {
            "ok": True,
            "enabled": target,
            "live_vision": self._live_watcher.get_status(),
            "episodes": self.episodes.get_status(),
            "status": self.get_status(probe_cameras=False),
        }

    def get_status(self, *, probe_cameras: bool = False, force_refresh_cameras: bool = False) -> Dict[str, Any]:
        cfg = self.get_config()
        return {
            "enabled": bool(cfg.enabled),
            "shutter_open": bool(cfg.optical_privacy.shutter_open),
            "ram_only_frames": bool(cfg.optical_privacy.ram_only_frames),
            "cloud_vision_locked": not bool(cfg.optical_privacy.cloud_vision_unlocked and cfg.optical_privacy.allow_cloud_vision_on_camera),
            "incognito_active": bool(is_incognito()),
            "face_identity_enabled": bool(cfg.face_identity.enabled),
            "face_login_enabled": bool(cfg.face_identity.face_login_enabled),
            "face_login_ready": bool(
                cfg.enabled
                and cfg.face_identity.enabled
                and cfg.face_identity.face_login_enabled
                and models_ready()
                and self._vault.has_face_login_profiles()
            ),
            "presence_running": self._tracker.is_running(),
            "live_vision": self._live_watcher.get_status(),
            "episodes": self.episodes.get_status(),
            "recording": self._recorder.get_status(),
            "models": get_models_status(),
            "object_model": get_object_model_status(),
            "browser_relay": get_browser_relay().get_status(),
            "cameras": list_all_cameras(
                cfg.camera_hub,
                probe_hardware=probe_cameras,
                force_refresh=force_refresh_cameras,
            ),
            "viewer": self._tracker.get_state(),
            "optical_hud": cfg.optical_hud.model_dump(mode="json"),
            "enrolled_count": len(self._vault.list_profiles()),
        }

    def capture_frame(
        self,
        *,
        camera_id: Optional[str] = None,
        image_b64: Optional[str] = None,
        image_bytes: Optional[bytes] = None,
        explicit_user_action: bool = False,
    ) -> Optional[EphemeralFrame]:
        """Acquire a RAM-only EphemeralFrame respecting the Optical Privacy Shutter."""
        cfg = self.get_config()
        if not cfg.enabled:
            return None
        if not explicit_user_action:
            if not cfg.optical_privacy.shutter_open:
                return None
            if cfg.optical_privacy.pause_in_incognito and is_incognito():
                return None
        return capture_ephemeral_frame(
            cfg.camera_hub,
            camera_id=camera_id,
            image_b64=image_b64,
            image_bytes=image_bytes,
            jpeg_quality=cfg.jpeg_quality,
            allow_backoff=not explicit_user_action,
        )


    def analyze_live_scene(
        self,
        *,
        prompt: Optional[str] = None,
        camera_id: Optional[str] = None,
        image_b64: Optional[str] = None,
        explicit_user_action: bool = False,
    ) -> Dict[str, Any]:
        """Capture an ephemeral RAM-only frame and describe it via privacy-locked SceneAnalyzer."""
        cfg = self.get_config()
        if not cfg.enabled:
            return {"ok": False, "error": "vision_disabled", "description": ""}
        frame = self.capture_frame(
            camera_id=camera_id,
            image_b64=image_b64,
            explicit_user_action=explicit_user_action,
        )
        if frame is None:
            return {"ok": False, "error": "camera_unavailable_or_shutter_closed", "description": ""}
        try:
            return analyze_ephemeral_scene(frame, cfg, custom_prompt=prompt)
        finally:
            frame.wipe()

    def get_prompt_viewer_block(self, logged_in_username: Optional[str] = None) -> str:
        """
        Return the live optical context block for PromptBuilder:
        - Live recognized viewer identity (when face identity is enabled)
        - Live visual scene observation (when Continuous Live Vision is active & fresh)
        """
        cfg = self.get_config()
        if not (cfg.enabled and cfg.optical_privacy.shutter_open):
            return ""
        if cfg.optical_privacy.pause_in_incognito and is_incognito():
            return ""

        out_parts: List[str] = []

        if cfg.face_identity.enabled and cfg.face_identity.inject_viewer_in_chat:
            if cfg.face_identity.auto_identify_on_chat_turn and not self._tracker.is_running() and models_ready():
                try:
                    self.identify_now(
                        logged_in_username=logged_in_username,
                        explicit_user_action=False,
                        update_tracker=True,
                        emit_events=True,
                        allow_hysteresis=True,
                    )
                except Exception as exc:
                    logger.debug(f"[VISION:CHAT] On-demand viewer check skipped: {exc}")
            viewer_txt = self._tracker.format_prompt_viewer_block(logged_in_username=logged_in_username)
            if viewer_txt:
                out_parts.append(viewer_txt)

        if cfg.live_vision.enabled and cfg.live_vision.inject_scene_in_chat:
            scene_txt = self._live_watcher.format_prompt_scene_block()
            if scene_txt:
                out_parts.append(scene_txt)

        return "".join(out_parts)

    def _poll_presence_tick(self) -> Dict[str, Any]:
        return self.identify_now(
            explicit_user_action=False,
            update_tracker=True,
            emit_events=True,
            allow_hysteresis=True,
        )


_SERVICE_LOCK = threading.RLock()
_SERVICE_INSTANCE: Optional[VisionCoreService] = None


def get_vision_core() -> VisionCoreService:
    global _SERVICE_INSTANCE
    with _SERVICE_LOCK:
        if _SERVICE_INSTANCE is None:
            _SERVICE_INSTANCE = VisionCoreService()
        return _SERVICE_INSTANCE


def start_vision_core() -> VisionCoreService:
    svc = get_vision_core()
    svc.sync_from_config()
    return svc


def reload_vision_core_config() -> VisionConfig:
    cfg = reload_vision_core_config_store()
    try:
        if _SERVICE_INSTANCE is not None:
            _SERVICE_INSTANCE.sync_from_config()
    except Exception:
        pass
    return cfg


def reload_vision_core_config_store() -> VisionConfig:
    from hecos.core.vision_core.config.store import reload_vision_core_config as _reload
    return _reload()


def get_prompt_viewer_block(logged_in_username: Optional[str] = None) -> str:
    try:
        return get_vision_core().get_prompt_viewer_block(logged_in_username=logged_in_username)
    except Exception:
        return ""

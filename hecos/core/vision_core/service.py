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
from hecos.core.vision_core.identity import (
    FaceIdentityVault,
    PresenceTracker,
    compute_liveness_delta,
    download_face_models,
    get_face_engine,
    get_models_status,
    models_ready,
)
from hecos.core.vision_core.scene import (
    LiveVisionWatcher,
    analyze_ephemeral_scene,
)
from hecos.core.vision_core.monitor import get_vision_monitor


class VisionCoreService:
    """Shared singleton service for Optical Cameras, Face Identity, and Scene Perception."""

    def __init__(self, vault_db_path: Optional[str] = None):
        self._lock = threading.RLock()
        self._vault = FaceIdentityVault(db_path=vault_db_path)
        self._engine = get_face_engine()
        self._prev_unknown_roi = None  # RAM-only (bbox, 64x64 BGR ROI, ts) for static background phantom filtering
        self._tracker = PresenceTracker(
            poll_callback=lambda: self._poll_presence_tick(),
            get_cfg_fn=lambda: self.get_config(),
        )
        self._live_watcher = LiveVisionWatcher(
            get_cfg_fn=lambda: self.get_config(),
            get_viewer_fn=lambda: self._tracker.get_state(),
        )

    @property
    def vault(self) -> FaceIdentityVault:
        return self._vault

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
            and cfg.live_vision.enabled
        )
        if should_run_live:
            self._live_watcher.start()
        elif self._live_watcher.is_running():
            self._live_watcher.stop()
        self._broadcast_live_status()

    def stop(self) -> None:
        self._tracker.stop()
        self._live_watcher.stop()
        self._prev_unknown_roi = None
        get_vision_monitor().clear()
        get_browser_relay().clear()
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
            "models": get_models_status(),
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

    @staticmethod
    def _bbox_iou(box_a: list, box_b: list) -> float:
        ax, ay, aw, ah = [float(v) for v in box_a[:4]]
        bx, by, bw, bh = [float(v) for v in box_b[:4]]
        ix1, iy1 = max(ax, bx), max(ay, by)
        ix2, iy2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
        inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
        union = (aw * ah) + (bw * bh) - inter
        return (inter / union) if union > 0 else 0.0

    @staticmethod
    def _extract_roi_64(bgr: Any, bbox: list) -> Any:
        """Crop a 64x64 BGR patch centered on bbox for RAM-only static-phantom motion comparison."""
        try:
            import cv2
            h, w = bgr.shape[:2]
            bx, by, bw, bh = [float(v) for v in bbox[:4]]
            pad_x = max(4.0, bw * 0.25)
            pad_y = max(4.0, bh * 0.25)
            x1 = max(0, int(round(bx - pad_x)))
            y1 = max(0, int(round(by - pad_y)))
            x2 = min(w, int(round(bx + bw + pad_x)))
            y2 = min(h, int(round(by + bh + pad_y)))
            roi = bgr[y1:y2, x1:x2]
            if roi is None or getattr(roi, "size", 0) == 0 or roi.shape[0] < 8 or roi.shape[1] < 8:
                return None
            return cv2.resize(roi, (64, 64), interpolation=cv2.INTER_AREA)
        except Exception:
            return None

    def _check_static_ghost(self, bgr: Any, bbox: list, min_motion: float) -> tuple[bool, float]:
        """
        Return (is_static_ghost, motion_delta) if an unrecognized bbox sits in the exact
        same background location with near-zero luminance change across consecutive polls.
        """
        cur_roi = self._extract_roi_64(bgr, bbox)
        if cur_roi is None:
            return False, 1.0
        now_ts = time.time()
        with self._lock:
            prev = self._prev_unknown_roi
            self._prev_unknown_roi = (list(bbox[:4]), cur_roi, now_ts)
        if prev is None:
            return False, 1.0
        prev_bbox, prev_roi, prev_ts = prev
        if (now_ts - float(prev_ts)) > 30.0:
            return False, 1.0
        iou = self._bbox_iou(prev_bbox, bbox)
        if iou < 0.55:
            return False, 1.0
        motion_delta = compute_liveness_delta(prev_roi, cur_roi)
        return (motion_delta < float(min_motion)), float(motion_delta)

    @classmethod
    def _significant_faces(cls, faces: list) -> list:
        """
        Keep the primary (largest) face plus only genuine secondary human faces.
        Filters low-confidence shadows, posters, cushions, and overlapping duplicates.
        """
        if not faces or len(faces) <= 1:
            return list(faces or [])
        primary = faces[0]
        p_area = max(1.0, float(getattr(primary, "area", 0) or (primary.bbox[2] * primary.bbox[3])))
        kept = [primary]
        for sec in faces[1:]:
            sw, sh = float(sec.bbox[2]), float(sec.bbox[3])
            s_area = max(1.0, float(getattr(sec, "area", 0) or (sw * sh)))
            score = float(getattr(sec, "det_score", 0.0))
            iou = cls._bbox_iou(primary.bbox, sec.bbox)
            if iou >= 0.35 or score < 0.78 or min(sw, sh) < 38.0 or (s_area / p_area) < 0.18:
                logger.debug(
                    f"[VISION:FACE] Ignored phantom/minor secondary detection "
                    f"(bbox={sec.bbox}, score={score:.2f}, ratio={s_area / p_area:.2f}, iou={iou:.2f})."
                )
                continue
            kept.append(sec)
        return kept

    @staticmethod
    def _extract_face_thumb_jpeg(bgr, bbox: list, max_px: int = 192) -> Optional[bytes]:
        """Crop a clean square thumbnail around the detected face for Vault UI preview."""
        try:
            if bgr is None or not bbox or len(bbox) < 4:
                return None
            import cv2
            img_h, img_w = bgr.shape[:2]
            x, y, w, h = [int(v) for v in bbox[:4]]
            if w <= 0 or h <= 0:
                return None
            pad_x = int(w * 0.35)
            pad_top = int(h * 0.40)
            pad_bot = int(h * 0.30)
            x1 = max(0, x - pad_x)
            y1 = max(0, y - pad_top)
            x2 = min(img_w, x + w + pad_x)
            y2 = min(img_h, y + h + pad_bot)
            crop = bgr[y1:y2, x1:x2]
            if crop is None or crop.size == 0:
                return None
            ch, cw = crop.shape[:2]
            if max(ch, cw) > max_px:
                scale = max_px / float(max(ch, cw))
                crop = cv2.resize(crop, (max(32, int(cw * scale)), max(32, int(ch * scale))), interpolation=cv2.INTER_AREA)
            ok, enc = cv2.imencode(".jpg", crop, [int(cv2.IMWRITE_JPEG_QUALITY), 84])
            return enc.tobytes() if ok else None
        except Exception:
            return None

    def enroll_face_sample(
        self,
        *,
        person_key: str,
        display_name: str,
        linked_username: str = "",
        relation: str = "guest",
        can_face_login: bool = False,
        notes: str = "",
        sample_label: str = "angle",
        camera_id: Optional[str] = None,
        image_b64: Optional[str] = None,
        save_thumbnail: bool = True,
    ) -> Dict[str, Any]:
        """Capture an ephemeral frame, extract 128-D embedding (plus optional face crop preview), and wipe the raw frame."""
        if not self.get_config().enabled:
            return {
                "ok": False,
                "code": "vision_disabled",
                "error": "Visual Perception is disabled in Module Manager -> Core System.",
            }
        if not self._engine.is_ready():
            return {
                "ok": False,
                "code": "models_missing",
                "error": "Local face models (YuNet + SFace) are not downloaded yet. Click 'Download Models (~37 MB)' first.",
            }

        frame = self.capture_frame(camera_id=camera_id, image_b64=image_b64, explicit_user_action=True)
        if frame is None:
            return {
                "ok": False,
                "code": "capture_failed",
                "error": "Unable to capture frame from camera or uploaded photo. Start Live Camera Preview, select a valid camera, or upload a photo.",
            }

        try:
            raw_faces = self._engine.detect_and_embed(frame.bgr, max_faces=3)
            faces = self._significant_faces(raw_faces)
            if not faces:
                return {
                    "ok": False,
                    "code": "no_face",
                    "error": "No clear face detected in the image. Use a well-lit front or angled face photo without heavy occlusion.",
                }
            if len(faces) > 1:
                return {
                    "ok": False,
                    "code": "multiple_faces",
                    "error": f"Multiple faces ({len(faces)}) detected. Ensure only one person appears during enrollment.",
                }

            face = faces[0]
            thumb_jpeg = self._extract_face_thumb_jpeg(frame.bgr, face.bbox) if save_thumbnail else None
            profile = self._vault.upsert_profile(
                person_key=person_key,
                display_name=display_name,
                linked_username=linked_username,
                relation=relation,
                can_face_login=can_face_login,
                notes=notes,
            )
            profile = self._vault.add_embedding(
                profile["person_key"],
                face.embedding,
                det_score=face.det_score,
                sample_label=sample_label,
                thumb_jpeg=thumb_jpeg,
            )
            logger.info(
                f"[VISION:VAULT] Enrolled vector sample for '{profile['person_key']}' "
                f"(total_samples={profile['sample_count']}, det_score={face.det_score:.3f}, thumb={bool(thumb_jpeg)}, RAM-only frame wiped)."
            )
            return {
                "ok": True,
                "profile": profile,
                "det_score": face.det_score,
                "bbox": face.bbox,
                "source_id": frame.source_id,
            }
        finally:
            frame.wipe()

    def identify_now(
        self,
        *,
        camera_id: Optional[str] = None,
        image_b64: Optional[str] = None,
        logged_in_username: Optional[str] = None,
        explicit_user_action: bool = False,
        update_tracker: bool = True,
        emit_events: bool = True,
        allow_hysteresis: bool = False,
    ) -> Dict[str, Any]:
        """Capture an ephemeral frame and identify all visible faces against FaceIdentityVault."""
        cfg = self.get_config()
        if not cfg.enabled:
            return {"ok": False, "status": "vision_disabled", "error": "Visual Perception is disabled in Module Manager -> Core System."}
        if not self._engine.is_ready():
            return {"ok": False, "status": "models_missing", "error": "Local face models not installed."}

        frame = self.capture_frame(
            camera_id=camera_id,
            image_b64=image_b64,
            explicit_user_action=explicit_user_action,
        )
        if frame is None:
            status = "shutter_closed" if (not explicit_user_action and not cfg.optical_privacy.shutter_open) else "camera_unavailable"
            return {"ok": False, "status": status, "error": f"Camera frame unavailable ({status})."}

        try:
            use_native_crop = bool(getattr(cfg.face_identity, "align_crop_on_native", True))
            static_ghost_enabled = bool(getattr(cfg.face_identity, "static_ghost_filter_enabled", True))
            static_ghost_min_motion = float(getattr(cfg.face_identity, "static_ghost_min_motion", 0.008))
            faces = self._significant_faces(
                self._engine.detect_and_embed(frame.bgr, max_faces=5, use_native_crop=use_native_crop)
            )
            threshold = float(cfg.face_identity.similarity_threshold)
            cont_delta = float(getattr(cfg.face_identity, "continuity_threshold_delta", 0.06))
            cont_window = float(getattr(cfg.face_identity, "continuity_window_sec", 120.0))
            min_px = int(getattr(cfg.face_identity, "min_face_px_for_unknown", 44))
            min_det = float(getattr(cfg.face_identity, "min_det_score_for_unknown", 0.78))
            anchor_key = self._tracker.get_continuity_anchor(window_sec=cont_window)
            cont_threshold = max(0.20, threshold - cont_delta) if anchor_key else None

            all_faces: List[Dict[str, Any]] = []
            primary_person: Optional[Dict[str, Any]] = None

            for idx, f in enumerate(faces):
                match = self._vault.match_embedding(
                    f.embedding,
                    threshold=threshold,
                    require_face_login=False,
                    continuity_person_key=anchor_key if idx == 0 else None,
                    continuity_threshold=cont_threshold if idx == 0 else None,
                )
                entry = {
                    "bbox": f.bbox,
                    "det_score": f.det_score,
                    "matched": bool(match.get("matched")),
                    "continuity_match": bool(match.get("continuity_match")),
                    "confidence": match.get("confidence", 0.0),
                    "person_key": match.get("person_key") if match.get("matched") else None,
                    "display_name": match.get("display_name") if match.get("matched") else "Unknown",
                    "linked_username": match.get("linked_username", "") if match.get("matched") else "",
                    "relation": match.get("relation", "unknown") if match.get("matched") else "unknown",
                    "notes": match.get("notes", "") if match.get("matched") else "",
                }
                all_faces.append(entry)
                if idx == 0 and entry["matched"]:
                    primary_person = entry

            primary_quality_ok = True
            static_ghost = False
            ghost_motion = 1.0
            if faces and not primary_person:
                bw, bh = faces[0].bbox[2], faces[0].bbox[3]
                primary_quality_ok = (min(bw, bh) >= min_px) and (float(faces[0].det_score) >= min_det)
                top_conf = float(all_faces[0].get("confidence", 0.0)) if all_faces else 0.0
                if allow_hysteresis and primary_quality_ok and static_ghost_enabled:
                    static_ghost, ghost_motion = self._check_static_ghost(
                        frame.bgr,
                        faces[0].bbox,
                        static_ghost_min_motion,
                    )
                if static_ghost:
                    logger.info(
                        f"[VISION:FACE] Suppressed static background phantom "
                        f"(bbox={faces[0].bbox}, score={faces[0].det_score:.2f}, motion={ghost_motion:.4f} < {static_ghost_min_motion:.4f})."
                    )
                elif not primary_quality_ok:
                    logger.info(
                        f"[VISION:FACE] Ignored inconclusive distant/low-score face "
                        f"(bbox={faces[0].bbox}, score={faces[0].det_score:.2f}, best_sim={top_conf:.4f}, min_px={min_px}, min_det={min_det:.2f})."
                    )
                elif allow_hysteresis:
                    logger.info(
                        f"[VISION:FACE] Unrecognized face observation "
                        f"(bbox={faces[0].bbox}, score={faces[0].det_score:.2f}, best_sim={top_conf:.4f}, threshold={threshold:.2f}, motion={ghost_motion:.4f})."
                    )
            else:
                with self._lock:
                    self._prev_unknown_roi = None

            if not faces:
                status = "absent"
            elif primary_person:
                status = "multiple" if len(faces) > 1 else "recognized"
            else:
                status = "unknown"

            uname = str(logged_in_username or "").strip().lower()
            matches_logged_in = bool(
                uname and primary_person and str(primary_person.get("linked_username") or "").strip().lower() == uname
            )

            inconclusive = bool(faces and not primary_person and (not primary_quality_ok or static_ghost))
            try:
                fh, fw = frame.bgr.shape[:2]
                get_vision_monitor().record_face_scan(
                    frame_width=int(getattr(frame, "width", 0) or fw or 640),
                    frame_height=int(getattr(frame, "height", 0) or fh or 480),
                    faces=all_faces,
                    status=status,
                    camera_id=frame.source_id,
                    inconclusive=inconclusive,
                    static_ghost=static_ghost,
                )
            except Exception:
                pass
            obs = {
                "ok": True,
                "status": status,
                "present": len(faces) > 0,
                "face_count": len(faces),
                "primary_person": primary_person,
                "all_faces": all_faces,
                "inconclusive": inconclusive,
                "static_ghost": static_ghost,
                "matches_logged_in_user": matches_logged_in if uname else None,
                "source_id": frame.source_id,
                "source_kind": frame.source_kind,
            }
            if update_tracker:
                self._tracker.record_observation(
                    obs,
                    emit_events=emit_events,
                    allow_hysteresis=allow_hysteresis,
                )
            return obs
        finally:
            frame.wipe()

    def verify_face_login(
        self,
        *,
        image_b64_frames: Optional[List[str]] = None,
        camera_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Verify biometric Face Login with strict security gates:
        - Global face_identity.enabled & face_login_enabled must be True
        - Profile must have can_face_login=True and linked_username non-empty
        - Strict face_login_threshold cosine score & multi-user margin
        - Optional 2-frame liveness check to resist static-photo replay
        """
        cfg = self.get_config(force_reload=True)
        if not (cfg.enabled and cfg.face_identity.enabled and cfg.face_identity.face_login_enabled):
            return {"ok": False, "error": "Face Login is disabled in Visual Perception settings."}
        if not self._engine.is_ready():
            return {"ok": False, "error": "Local face recognition models are not installed."}
        if not self._vault.has_face_login_profiles():
            return {"ok": False, "error": "No user profiles are authorized for Face Login."}

        frames: List[EphemeralFrame] = []
        try:
            if image_b64_frames:
                for raw in image_b64_frames[:2]:
                    fr = self.capture_frame(image_b64=raw, explicit_user_action=True)
                    if fr is not None:
                        frames.append(fr)
            else:
                f1 = self.capture_frame(camera_id=camera_id, explicit_user_action=True)
                if f1 is not None:
                    frames.append(f1)
                if cfg.face_identity.face_login_require_liveness:
                    time.sleep(0.35)
                    f2 = self.capture_frame(camera_id=camera_id, explicit_user_action=True)
                    if f2 is not None:
                        frames.append(f2)

            if not frames:
                return {"ok": False, "error": "Unable to capture frame for Face Login."}

            liveness_delta = 1.0
            if cfg.face_identity.face_login_require_liveness:
                if len(frames) < 2:
                    return {"ok": False, "error": "Liveness verification requires 2 sequential frames."}
                liveness_delta = compute_liveness_delta(frames[0].bgr, frames[1].bgr)
                # Static identical frame has delta == 0.0; live webcam noise + micro-movement > 0.0025
                if liveness_delta < 0.002:
                    logger.warning(f"[VISION:AUTH] Face Login rejected: static frame suspected (delta={liveness_delta:.5f}).")
                    return {"ok": False, "error": "Liveness check failed (image appears static). Move slightly and retry."}

            check_frame = frames[-1]
            raw_faces = self._engine.detect_and_embed(check_frame.bgr, max_faces=3)
            faces = self._significant_faces(raw_faces)
            if not faces:
                return {"ok": False, "error": "No face detected. Look directly at the camera."}
            if len(faces) > 1:
                logger.warning(
                    f"[VISION:AUTH] Face Login rejected: {len(faces)} significant faces in frame: "
                    + ", ".join(f"(bbox={f.bbox}, score={f.det_score:.2f})" for f in faces)
                )
                return {"ok": False, "error": "Multiple faces visible. Only the authenticating user may be in frame."}

            match = self._vault.match_embedding(
                faces[0].embedding,
                threshold=float(cfg.face_identity.face_login_threshold),
                require_face_login=True,
            )
            if not match.get("matched"):
                logger.warning(
                    f"[VISION:AUTH] Face Login denied (best={match.get('confidence', 0):.3f}, reason={match.get('reason')})."
                )
                return {
                    "ok": False,
                    "error": "Face not recognized or below security threshold.",
                    "confidence": match.get("confidence", 0.0),
                }

            logger.info(
                f"[VISION:AUTH] Face Login VERIFIED for user '{match['linked_username']}' "
                f"(profile='{match['person_key']}', conf={match['confidence']:.3f}, liveness={liveness_delta:.4f})."
            )
            return {
                "ok": True,
                "username": match["linked_username"],
                "person_key": match["person_key"],
                "display_name": match["display_name"],
                "confidence": match["confidence"],
                "liveness_delta": round(liveness_delta, 4),
            }
        finally:
            for fr in frames:
                fr.wipe()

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

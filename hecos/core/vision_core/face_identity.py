"""
hecos/core/vision_core/face_identity.py
Face Detection, Enrollment, Recognition & Anti-Ghost Mixin for VisionCoreService.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from hecos.core.logging import logger
from hecos.core.vision_core.identity import compute_liveness_delta
from hecos.core.vision_core.identity.face_login import verify_face_login_for_service
from hecos.core.vision_core.monitor import get_vision_monitor


class _VisionFaceIdentityMixin:
    """Mixin providing face enrollment, recognition, and anti-ghost logic."""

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

    def _check_static_ghost(
        self,
        bgr: Any,
        bbox: list,
        min_motion: float,
        *,
        ttl_sec: float = 180.0,
        iou_threshold: float = 0.45,
    ) -> tuple[bool, float]:
        """
        Return (is_static_ghost, motion_delta) when an unrecognized bbox matches one of
        up to 8 recently tracked static background slots with low luminance change.
        Never reset when the real owner is recognized, preventing alternating phantom alerts.
        """
        cur_roi = self._extract_roi_64(bgr, bbox)
        if cur_roi is None:
            return False, 1.0
        now_ts = time.time()
        matched_slot = None
        best_iou = 0.0
        with self._lock:
            ring = [
                slot for slot in self._unknown_roi_ring
                if (now_ts - float(slot.get("ts") or 0.0)) <= float(ttl_sec)
            ]
            for slot in ring:
                iou = self._bbox_iou(slot["bbox"], bbox)
                if iou >= float(iou_threshold) and iou > best_iou:
                    best_iou = iou
                    matched_slot = slot
            if matched_slot is None:
                ring.append({"bbox": list(bbox[:4]), "roi": cur_roi, "ts": now_ts, "hits": 1})
                if len(ring) > 8:
                    ring = ring[-8:]
                self._unknown_roi_ring = ring
                return False, 1.0
            motion_delta = compute_liveness_delta(matched_slot["roi"], cur_roi)
            matched_slot["bbox"] = list(bbox[:4])
            matched_slot["roi"] = cur_roi
            matched_slot["ts"] = now_ts
            matched_slot["hits"] = int(matched_slot.get("hits") or 1) + 1
            self._unknown_roi_ring = ring
        return (motion_delta < float(min_motion)), float(motion_delta)

    @classmethod
    def _partition_faces(cls, faces: list) -> tuple[list, list]:
        """Split faces into (kept_significant, rejected_phantoms) for HUD debug diagnostics."""
        if not faces or len(faces) <= 1:
            return list(faces or []), []
        primary = faces[0]
        p_area = max(1.0, float(getattr(primary, "area", 0) or (primary.bbox[2] * primary.bbox[3])))
        kept = [primary]
        rejected = []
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
                if iou < 0.35:
                    rejected.append({
                        "bbox": list(sec.bbox),
                        "det_score": round(score, 4),
                        "reason": "minor_bg_phantom",
                    })
                continue
            kept.append(sec)
        return kept, rejected

    @classmethod
    def _significant_faces(cls, faces: list) -> list:
        """Keep the primary (largest) face plus only genuine secondary human faces."""
        kept, _ = cls._partition_faces(faces)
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
            solo_home = bool(getattr(cfg.face_identity, "solo_home_desk_mode", False))
            static_ghost_enabled = bool(getattr(cfg.face_identity, "static_ghost_filter_enabled", True))
            static_ghost_min_motion = float(getattr(cfg.face_identity, "static_ghost_min_motion", 0.020))
            eff_ghost_motion = max(static_ghost_min_motion, 0.040) if solo_home else static_ghost_min_motion
            ghost_ttl = 600.0 if solo_home else 180.0
            ghost_iou = 0.40 if solo_home else 0.45
            rejected_phantoms: List[Dict[str, Any]] = []
            ignored_zones = list(getattr(getattr(cfg, "camera_hub", None), "ignored_zones", []) or [])
            detect_face_bgr = frame.bgr
            applied_face_mask_ids: List[str] = []
            if ignored_zones:
                from hecos.core.vision_core.contour_mask import apply_ignored_zones_mask
                detect_face_bgr, applied_face_mask_ids = apply_ignored_zones_mask(
                    frame.bgr,
                    ignored_zones,
                    camera_id=frame.source_id,
                    kind="face",
                )
            try:
                raw_detected = self._engine.detect_and_embed(
                    detect_face_bgr,
                    max_faces=5,
                    use_native_crop=use_native_crop,
                    rejected_out=rejected_phantoms,
                )
            except TypeError:
                raw_detected = self._engine.detect_and_embed(
                    detect_face_bgr,
                    max_faces=5,
                    use_native_crop=use_native_crop,
                )
            blocked_face_zone_ids: List[str] = []
            if ignored_zones and raw_detected:
                from hecos.config.schemas.vision_schema import match_ignored_zone
                fh_f, fw_f = frame.bgr.shape[:2]
                fw_i = max(1, int(getattr(frame, "width", 0) or fw_f or 640))
                fh_i = max(1, int(getattr(frame, "height", 0) or fh_f or 480))
                kept_after_zones = []
                for det in raw_detected:
                    bx, by, bw, bh = [float(v) for v in det.bbox[:4]]
                    nb = [bx / fw_i, by / fh_i, bw / fw_i, bh / fh_i]
                    z_hit = match_ignored_zone(nb, ignored_zones, camera_id=frame.source_id, kind="face")
                    if z_hit is not None:
                        zid = z_hit.get("id") if isinstance(z_hit, dict) else getattr(z_hit, "id", "")
                        if zid:
                            blocked_face_zone_ids.append(str(zid))
                        rejected_phantoms.append({
                            "bbox": list(det.bbox),
                            "det_score": round(float(det.det_score), 4),
                            "reason": "ignored_zone",
                        })
                        continue
                    kept_after_zones.append(det)
                raw_detected = kept_after_zones
            if applied_face_mask_ids or blocked_face_zone_ids:
                get_vision_monitor().record_mask_activity(
                    applied_zone_ids=applied_face_mask_ids or None,
                    blocked_zone_ids=blocked_face_zone_ids,
                )

            faces, minor_rejected = self._partition_faces(raw_detected)
            rejected_phantoms.extend(minor_rejected)
            threshold = float(cfg.face_identity.similarity_threshold)
            cont_delta = float(getattr(cfg.face_identity, "continuity_threshold_delta", 0.10))
            cont_window = float(getattr(cfg.face_identity, "continuity_window_sec", 120.0))
            min_px = int(getattr(cfg.face_identity, "min_face_px_for_unknown", 44))
            min_det = float(getattr(cfg.face_identity, "min_det_score_for_unknown", 0.78))
            if solo_home:
                min_px = max(min_px, 56)
                min_det = max(min_det, 0.88)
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
                        eff_ghost_motion,
                        ttl_sec=ghost_ttl,
                        iou_threshold=ghost_iou,
                    )
                if static_ghost:
                    logger.info(
                        f"[VISION:FACE] Suppressed static background phantom "
                        f"(bbox={faces[0].bbox}, score={faces[0].det_score:.2f}, motion={ghost_motion:.4f} < {eff_ghost_motion:.4f})."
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
                fw_i = int(getattr(frame, "width", 0) or fw or 640)
                fh_i = int(getattr(frame, "height", 0) or fh or 480)
                get_vision_monitor().record_face_scan(
                    frame_width=fw_i,
                    frame_height=fh_i,
                    faces=all_faces,
                    status=status,
                    camera_id=frame.source_id,
                    inconclusive=inconclusive,
                    static_ghost=static_ghost,
                    filtered_phantoms=rejected_phantoms,
                )
                tripwires = list(getattr(getattr(cfg, "camera_hub", None), "tripwires", None) or [])
                if tripwires and all_faces and not static_ghost:
                    from hecos.core.vision_core.tripwire import get_tripwire_evaluator
                    face_targets = []
                    for idx, f_ent in enumerate(all_faces):
                        fb = f_ent.get("bbox")
                        if not fb or len(fb) < 4:
                            continue
                        lbl = str(f_ent.get("display_name") or "Unknown").upper()
                        face_targets.append({
                            "key": f"face_{f_ent.get('person_key') or lbl}_{idx}",
                            "label": lbl,
                            "norm_bbox": [
                                float(fb[0]) / max(1, fw_i),
                                float(fb[1]) / max(1, fh_i),
                                float(fb[2]) / max(1, fw_i),
                                float(fb[3]) / max(1, fh_i),
                            ],
                        })
                    if face_targets:
                        get_tripwire_evaluator().evaluate_targets(
                            tripwires,
                            face_targets,
                            camera_id=frame.source_id,
                            kind="face",
                            source="VISION_TRIPWIRE",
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
                if emit_events and str(self._tracker.get_state().get("status") or "") == "unknown":
                    self._recorder.notify_event_trigger("unknown_face", camera_id=frame.source_id)
            return obs
        finally:
            frame.wipe()

    def verify_face_login(
        self,
        *,
        image_b64_frames: Optional[List[str]] = None,
        camera_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Verify biometric Face Login with opt-in, threshold, and liveness gates."""
        return verify_face_login_for_service(
            self,
            image_b64_frames=image_b64_frames,
            camera_id=camera_id,
        )

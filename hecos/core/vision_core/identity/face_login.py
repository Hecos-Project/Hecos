"""
hecos/core/vision_core/identity/face_login.py
Opt-in biometric Face Login verification with 2-frame liveness & strict threshold gates.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from hecos.core.logging import logger
from hecos.core.vision_core.camera import EphemeralFrame
from hecos.core.vision_core.identity import compute_liveness_delta


def verify_face_login_for_service(
    service: Any,
    *,
    image_b64_frames: Optional[List[str]] = None,
    camera_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Verify biometric Face Login using VisionCoreService's camera, engine, and vault."""
    cfg = service.get_config(force_reload=True)
    if not (cfg.enabled and cfg.face_identity.enabled and cfg.face_identity.face_login_enabled):
        return {"ok": False, "error": "Face Login is disabled in Visual Perception settings."}
    if not service._engine.is_ready():
        return {"ok": False, "error": "Local face recognition models are not installed."}
    if not service._vault.has_face_login_profiles():
        return {"ok": False, "error": "No user profiles are authorized for Face Login."}

    frames: List[EphemeralFrame] = []
    try:
        if image_b64_frames:
            for raw in image_b64_frames[:2]:
                fr = service.capture_frame(image_b64=raw, explicit_user_action=True)
                if fr is not None:
                    frames.append(fr)
        else:
            f1 = service.capture_frame(camera_id=camera_id, explicit_user_action=True)
            if f1 is not None:
                frames.append(f1)
            if cfg.face_identity.face_login_require_liveness:
                time.sleep(0.35)
                f2 = service.capture_frame(camera_id=camera_id, explicit_user_action=True)
                if f2 is not None:
                    frames.append(f2)

        if not frames:
            return {"ok": False, "error": "Unable to capture frame for Face Login."}

        liveness_delta = 1.0
        if cfg.face_identity.face_login_require_liveness:
            if len(frames) < 2:
                return {"ok": False, "error": "Liveness verification requires 2 sequential frames."}
            liveness_delta = compute_liveness_delta(frames[0].bgr, frames[1].bgr)
            if liveness_delta < 0.002:
                logger.warning(f"[VISION:AUTH] Face Login rejected: static frame suspected (delta={liveness_delta:.5f}).")
                return {"ok": False, "error": "Liveness check failed (image appears static). Move slightly and retry."}

        check_frame = frames[-1]
        raw_faces = service._engine.detect_and_embed(check_frame.bgr, max_faces=3)
        faces = service._significant_faces(raw_faces)
        if not faces:
            return {"ok": False, "error": "No face detected. Look directly at the camera."}
        if len(faces) > 1:
            logger.warning(
                f"[VISION:AUTH] Face Login rejected: {len(faces)} significant faces in frame: "
                + ", ".join(f"(bbox={f.bbox}, score={f.det_score:.2f})" for f in faces)
            )
            return {"ok": False, "error": "Multiple faces visible. Only the authenticating user may be in frame."}

        match = service._vault.match_embedding(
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

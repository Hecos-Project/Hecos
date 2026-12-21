"""
hecos/core/vision_core/identity/face_engine.py
Local CPU face detection & 128-D embedding extractor powered by OpenCV 4.13+
native FaceDetectorYN (YuNet) + FaceRecognizerSF (SFace).
Zero VRAM overhead, zero dlib/CMake build requirements, 100% offline.
"""
from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from hecos.core.logging import logger
from hecos.core.vision_core.identity.model_manager import get_model_path, models_ready


@dataclass
class DetectedFace:
    """Single detected face bounding box, detector confidence, and L2-normalized 128-D embedding."""
    bbox: List[int]  # [x, y, w, h]
    det_score: float
    embedding: np.ndarray  # float32 shape (128,) L2-normalized
    area: int


def normalize_embedding(vec: np.ndarray) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(arr))
    if norm > 1e-8:
        arr = arr / norm
    return arr.astype(np.float32)


def cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    a = normalize_embedding(vec_a)
    b = normalize_embedding(vec_b)
    if a.shape != b.shape or a.size == 0:
        return 0.0
    return float(np.dot(a, b))


def compute_liveness_delta(bgr_first: Any, bgr_second: Any) -> float:
    """
    Compute normalized mean absolute luminance delta [0.0..1.0] between two sequential frames
    to mitigate static printed-photo or frozen-frame spoofing during Face Login.
    """
    if bgr_first is None or bgr_second is None:
        return 0.0
    try:
        import cv2
        g1 = cv2.cvtColor(bgr_first, cv2.COLOR_BGR2GRAY)
        g2 = cv2.cvtColor(bgr_second, cv2.COLOR_BGR2GRAY)
        if g1.shape != g2.shape:
            g2 = cv2.resize(g2, (g1.shape[1], g1.shape[0]))
        g1 = cv2.GaussianBlur(g1, (5, 5), 0)
        g2 = cv2.GaussianBlur(g2, (5, 5), 0)
        diff = cv2.absdiff(g1, g2)
        return float(np.mean(diff) / 255.0)
    except Exception:
        return 0.0


class LocalFaceEngine:
    """Thread-safe OpenCV YuNet + SFace inference engine running strictly on CPU."""

    def __init__(self):
        self._lock = threading.RLock()
        self._detector = None
        self._recognizer = None

    def is_ready(self) -> bool:
        try:
            import cv2
            return hasattr(cv2, "FaceDetectorYN") and hasattr(cv2, "FaceRecognizerSF") and models_ready()
        except Exception:
            return False

    def reset_models(self) -> None:
        with self._lock:
            self._detector = None
            self._recognizer = None

    def _ensure_loaded(self, width: int, height: int) -> bool:
        if not models_ready():
            return False
        import cv2
        if self._detector is None:
            self._detector = cv2.FaceDetectorYN.create(
                get_model_path("yunet"),
                "",
                (int(width), int(height)),
                score_threshold=0.68,
                nms_threshold=0.3,
                top_k=10,
            )
        else:
            self._detector.setInputSize((int(width), int(height)))

        if self._recognizer is None:
            self._recognizer = cv2.FaceRecognizerSF.create(get_model_path("sface"), "")
        return True

    def _run_yunet_on(self, target_bgr: Any):
        th, tw = target_bgr.shape[:2]
        if not self._ensure_loaded(tw, th):
            return None
        _ret, raw = self._detector.detect(target_bgr)
        return raw if (raw is not None and len(raw) > 0) else None

    @staticmethod
    def _align_face_roi(recognizer: Any, src_bgr: Any, row: Any, cv2_mod: Any) -> Any:
        """Align a detected face onto SFace's 112x112 canvas, upscaling tiny ROIs with bicubic interpolation."""
        sh, sw = src_bgr.shape[:2]
        bx, by, bw, bh = [float(v) for v in row[:4]]
        if min(bw, bh) < 72.0:
            pad = max(bw, bh) * 0.45
            rx1 = max(0, int(round(bx - pad)))
            ry1 = max(0, int(round(by - pad)))
            rx2 = min(sw, int(round(bx + bw + pad)))
            ry2 = min(sh, int(round(by + bh + pad)))
            roi = src_bgr[ry1:ry2, rx1:rx2]
            if roi.size > 0 and roi.shape[0] >= 20 and roi.shape[1] >= 20:
                roi_scale = min(3.0, 112.0 / max(16.0, min(bw, bh)))
                roi_up = cv2_mod.resize(
                    roi,
                    (max(32, int(round(roi.shape[1] * roi_scale))), max(32, int(round(roi.shape[0] * roi_scale)))),
                    interpolation=cv2_mod.INTER_CUBIC,
                )
                row_adj = row.copy()
                row_adj[0] = (row[0] - float(rx1)) * roi_scale
                row_adj[1] = (row[1] - float(ry1)) * roi_scale
                row_adj[2] = row[2] * roi_scale
                row_adj[3] = row[3] * roi_scale
                row_adj[4:14:2] = (row[4:14:2] - float(rx1)) * roi_scale
                row_adj[5:14:2] = (row[5:14:2] - float(ry1)) * roi_scale
                return recognizer.alignCrop(roi_up, row_adj)
        return recognizer.alignCrop(src_bgr, row)

    @staticmethod
    def _has_plausible_face_geometry(row: Any) -> bool:
        """
        Reject obvious non-face false positives (dark corners, folded cloth, horizontal
        shelves) using YuNet bbox aspect ratio and 5-point facial landmark geometry.
        Passes transparently if landmarks are absent/zeroed (e.g. unit-test mocks).
        """
        try:
            bx, by, bw, bh = [float(v) for v in row[:4]]
            if bw <= 0.0 or bh <= 0.0:
                return False
            aspect = bw / bh
            if aspect < 0.42 or aspect > 1.85:
                return False
            if len(row) < 14:
                return True
            pts = [float(v) for v in row[4:14]]
            if all(abs(v) < 1e-6 for v in pts):
                return True
            rex, rey, lex, ley, nx, ny, rmx, rmy, lmx, lmy = pts
            eye_dist = math.hypot(lex - rex, ley - rey)
            if eye_dist < (0.14 * bw):
                return False
            eye_y = 0.5 * (rey + ley)
            mouth_y = 0.5 * (rmy + lmy)
            if mouth_y <= eye_y + (0.06 * bh):
                return False
            # Ensure core landmarks sit broadly inside an expanded bbox margin
            x0, x1 = bx - 0.30 * bw, bx + 1.30 * bw
            y0, y1 = by - 0.30 * bh, by + 1.30 * bh
            for lx, ly in ((0.5 * (rex + lex), eye_y), (nx, ny), (0.5 * (rmx + lmx), mouth_y)):
                if not (x0 <= lx <= x1 and y0 <= ly <= y1):
                    return False
            return True
        except Exception:
            return True

    def detect_and_embed(
        self,
        bgr: Any,
        max_faces: int = 5,
        *,
        use_native_crop: bool = True,
        rejected_out: Optional[List[Dict[str, Any]]] = None,
    ) -> List[DetectedFace]:
        """Detect faces in an in-memory BGR numpy frame and extract 128-D embeddings."""
        if bgr is None or getattr(bgr, "size", 0) == 0:
            return []
        with self._lock:
            try:
                import cv2
                h, w = bgr.shape[:2]
                max_dim = max(h, w)

                # Pass 1: 640px max dimension (YuNet's optimal anchor scale for webcams & portrait uploads)
                scale = (640.0 / float(max_dim)) if max_dim > 640 else 1.0
                work_bgr = (
                    cv2.resize(bgr, (max(64, int(round(w * scale))), max(64, int(round(h * scale)))), interpolation=cv2.INTER_AREA)
                    if scale < 1.0 else bgr
                )
                if not self._ensure_loaded(work_bgr.shape[1], work_bgr.shape[0]):
                    return []
                pad_x = 0
                pad_y = 0
                raw_faces = self._run_yunet_on(work_bgr)

                # Pass 2: if original image > 640px and Pass 1 found NO clear face (only tiny distant face < 48px), retry up to 1280px
                max_pass1_px = (
                    max((min(float(r[2]), float(r[3])) for r in raw_faces), default=0.0)
                    if raw_faces is not None and len(raw_faces) > 0
                    else 0.0
                )
                if (raw_faces is None or max_pass1_px < 48.0) and max_dim > 640:
                    hi_scale = (1280.0 / float(max_dim)) if max_dim > 1280 else 1.0
                    hi_bgr = (
                        cv2.resize(bgr, (max(64, int(round(w * hi_scale))), max(64, int(round(h * hi_scale)))), interpolation=cv2.INTER_AREA)
                        if hi_scale < 1.0 else bgr
                    )
                    hi_faces = self._run_yunet_on(hi_bgr)
                    if hi_faces is not None and len(hi_faces) > 0:
                        work_bgr = hi_bgr
                        scale = hi_scale
                        raw_faces = hi_faces

                # Pass 3: close-up portrait touching frame borders -> retry once with 18% replicate padding
                if raw_faces is None:
                    wh, ww = work_bgr.shape[:2]
                    px = max(24, int(round(ww * 0.18)))
                    py = max(24, int(round(wh * 0.18)))
                    padded = cv2.copyMakeBorder(
                        work_bgr, py, py, px, px,
                        borderType=cv2.BORDER_REPLICATE,
                    )
                    raw_faces = self._run_yunet_on(padded)
                    if raw_faces is not None:
                        work_bgr = padded
                        pad_x, pad_y = px, py

                # Pass 4: low-res 640px frame with tiny distant face slightly below YuNet's anchor floor
                if raw_faces is None and max_dim <= 640:
                    up_scale = 1.5
                    up_bgr = cv2.resize(
                        bgr,
                        (max(64, int(round(w * up_scale))), max(64, int(round(h * up_scale)))),
                        interpolation=cv2.INTER_CUBIC,
                    )
                    up_faces = self._run_yunet_on(up_bgr)
                    if up_faces is not None and len(up_faces) > 0:
                        work_bgr = up_bgr
                        scale = up_scale
                        pad_x, pad_y = 0, 0
                        raw_faces = up_faces

                if raw_faces is None or len(raw_faces) == 0:
                    return []

                native_map_active = bool(use_native_crop and pad_x == 0 and pad_y == 0 and 0.0 < scale < 1.0)
                results: List[DetectedFace] = []
                for row in raw_faces:
                    bx, by, bw, bh = [float(v) for v in row[:4]]
                    score = float(row[-1])
                    if bw < 20 or bh < 20:
                        continue
                    orig_x = max(0, int(round((bx - pad_x) / scale)))
                    orig_y = max(0, int(round((by - pad_y) / scale)))
                    orig_w = max(1, int(round(bw / scale)))
                    orig_h = max(1, int(round(bh / scale)))
                    if not self._has_plausible_face_geometry(row):
                        if isinstance(rejected_out, list):
                            rejected_out.append({
                                "bbox": [orig_x, orig_y, orig_w, orig_h],
                                "det_score": round(score, 4),
                                "reason": "geometry_guard",
                            })
                        continue
                    if native_map_active:
                        row_crop = row.copy()
                        row_crop[0:14] = row[0:14] / float(scale)
                        aligned = self._align_face_roi(self._recognizer, bgr, row_crop, cv2)
                    else:
                        aligned = self._align_face_roi(self._recognizer, work_bgr, row, cv2)
                    feat = self._recognizer.feature(aligned)
                    emb = normalize_embedding(feat)
                    results.append(DetectedFace(
                        bbox=[orig_x, orig_y, orig_w, orig_h],
                        det_score=round(score, 4),
                        embedding=emb,
                        area=int(orig_w * orig_h),
                    ))

                # Primary viewer (largest / closest face) comes first
                results.sort(key=lambda f: f.area, reverse=True)
                return results[: max(1, int(max_faces))]
            except Exception as exc:
                logger.error(f"[VISION:FACE] detect_and_embed failed: {exc}")
                return []


_ENGINE_SINGLETON = LocalFaceEngine()


def get_face_engine() -> LocalFaceEngine:
    return _ENGINE_SINGLETON

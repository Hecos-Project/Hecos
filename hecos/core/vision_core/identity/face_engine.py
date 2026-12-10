"""
hecos/core/vision_core/identity/face_engine.py
Local CPU face detection & 128-D embedding extractor powered by OpenCV 4.13+
native FaceDetectorYN (YuNet) + FaceRecognizerSF (SFace).
Zero VRAM overhead, zero dlib/CMake build requirements, 100% offline.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, List, Optional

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
                score_threshold=0.72,
                nms_threshold=0.3,
                top_k=10,
            )
        else:
            self._detector.setInputSize((int(width), int(height)))

        if self._recognizer is None:
            self._recognizer = cv2.FaceRecognizerSF.create(get_model_path("sface"), "")
        return True

    def detect_and_embed(self, bgr: Any, max_faces: int = 5) -> List[DetectedFace]:
        """Detect faces in an in-memory BGR numpy frame and extract 128-D embeddings."""
        if bgr is None or getattr(bgr, "size", 0) == 0:
            return []
        with self._lock:
            try:
                h, w = bgr.shape[:2]
                if not self._ensure_loaded(w, h):
                    return []
                _ret, raw_faces = self._detector.detect(bgr)
                if raw_faces is None or len(raw_faces) == 0:
                    return []

                results: List[DetectedFace] = []
                for row in raw_faces:
                    x, y, bw, bh = [int(round(float(v))) for v in row[:4]]
                    score = float(row[-1])
                    if bw < 24 or bh < 24:
                        continue
                    aligned = self._recognizer.alignCrop(bgr, row)
                    feat = self._recognizer.feature(aligned)
                    emb = normalize_embedding(feat)
                    results.append(DetectedFace(
                        bbox=[max(0, x), max(0, y), bw, bh],
                        det_score=round(score, 4),
                        embedding=emb,
                        area=int(bw * bh),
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

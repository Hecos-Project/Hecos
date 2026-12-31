"""
hecos/core/vision_core/scene/pose_detector.py
Lightweight CPU ONNX adapter for YOLOv8n Human Pose (17 COCO keypoints + posture cues).
Zero VRAM; lazy-loaded only when enabled or explicitly tested.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np

from hecos.core.constants import DATA_DIR
from hecos.core.onnx_registry.telemetry import log_onnx

_LOCK = threading.RLock()
_SESSION: Any = None
_INPUT_NAME = "images"
_IMG_SIZE = 640

KEYPOINT_NAMES = (
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle",
)

SKELETON_EDGES = (
    (0, 1), (0, 2), (1, 3), (2, 4),
    (5, 6), (5, 7), (7, 9), (6, 8), (8, 10),
    (5, 11), (6, 12), (11, 12),
    (11, 13), (13, 15), (12, 14), (14, 16),
)


def get_pose_model_path() -> str:
    return os.path.join(DATA_DIR, "models", "vision", "yolov8n-pose.onnx")


def is_pose_model_present() -> bool:
    p = get_pose_model_path()
    return os.path.isfile(p) and os.path.getsize(p) > 500_000


def _ensure_session() -> Any:
    global _SESSION, _INPUT_NAME
    with _LOCK:
        if _SESSION is not None:
            return _SESSION
        path = get_pose_model_path()
        if not os.path.isfile(path):
            raise FileNotFoundError(f"YOLOv8n-pose ONNX not installed at {path}")
        import onnxruntime as ort
        t0 = time.monotonic()
        sess = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
        _INPUT_NAME = sess.get_inputs()[0].name
        _SESSION = sess
        log_onnx("info", f"[yolov8n_pose] Loaded CPU session in {(time.monotonic()-t0)*1000:.0f}ms")
        return _SESSION


def _letterbox(img_bgr: np.ndarray, size: int = _IMG_SIZE) -> Tuple[np.ndarray, float, float, float]:
    h, w = img_bgr.shape[:2]
    scale = min(size / max(1, w), size / max(1, h))
    nw, nh = int(round(w * scale)), int(round(h * scale))
    pad_w = (size - nw) / 2.0
    pad_h = (size - nh) / 2.0
    resized = cv2.resize(img_bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    canvas = np.full((size, size, 3), 114, dtype=np.uint8)
    top, left = int(round(pad_h)), int(round(pad_w))
    canvas[top:top + nh, left:left + nw] = resized
    return canvas, scale, pad_w, pad_h


def _classify_posture(bbox: Tuple[int, int, int, int], kps: List[Dict[str, Any]]) -> str:
    x1, y1, x2, y2 = bbox
    bw = max(1, x2 - x1)
    bh = max(1, y2 - y1)
    if bw > bh * 1.25:
        return "lying_or_fall"
    if len(kps) >= 11:
        ls, rs = kps[5], kps[6]
        lw, rw = kps[9], kps[10]
        left_up = lw["conf"] > 0.35 and ls["conf"] > 0.35 and lw["y"] < ls["y"] - 12
        right_up = rw["conf"] > 0.35 and rs["conf"] > 0.35 and rw["y"] < rs["y"] - 12
        if left_up and right_up:
            return "both_hands_up"
        if left_up or right_up:
            return "hand_raised"
    return "upright"


def detect_poses(
    frame_bgr: np.ndarray,
    conf_threshold: float = 0.35,
    iou_threshold: float = 0.45,
) -> Dict[str, Any]:
    """Detect human skeletons (17 keypoints) and simple posture labels in a BGR frame."""
    if frame_bgr is None or frame_bgr.size == 0:
        return {"ok": False, "error": "Empty image frame."}
    h0, w0 = frame_bgr.shape[:2]
    sess = _ensure_session()

    canvas, scale, pad_w, pad_h = _letterbox(frame_bgr, _IMG_SIZE)
    rgb = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    blob = np.transpose(rgb, (2, 0, 1))[np.newaxis, ...]

    t0 = time.monotonic()
    preds = np.asarray(sess.run(None, {_INPUT_NAME: blob})[0], dtype=np.float32)
    infer_ms = round((time.monotonic() - t0) * 1000.0, 1)

    if preds.ndim == 3:
        preds = preds[0]
    if preds.shape[0] == 56:
        preds = preds.T  # -> (8400, 56)

    scores = preds[:, 4]
    mask = scores >= float(conf_threshold)
    cand = preds[mask]
    cand_scores = scores[mask]

    if cand.shape[0] == 0:
        return {"ok": True, "model": "yolov8n_pose", "count": 0, "inference_ms": infer_ms, "poses": []}

    boxes_xywh: List[List[float]] = []
    for row in cand:
        cx, cy, bw, bh = float(row[0]), float(row[1]), float(row[2]), float(row[3])
        boxes_xywh.append([cx - bw / 2.0, cy - bh / 2.0, bw, bh])

    idxs = cv2.dnn.NMSBoxes(boxes_xywh, cand_scores.tolist(), float(conf_threshold), float(iou_threshold))
    poses: List[Dict[str, Any]] = []
    if len(idxs) > 0:
        for raw_i in np.array(idxs).reshape(-1):
            row = cand[int(raw_i)]
            cx, cy, bw, bh = float(row[0]), float(row[1]), float(row[2]), float(row[3])
            x1 = int(max(0, min(w0 - 1, round((cx - bw / 2.0 - pad_w) / scale))))
            y1 = int(max(0, min(h0 - 1, round((cy - bh / 2.0 - pad_h) / scale))))
            x2 = int(max(0, min(w0 - 1, round((cx + bw / 2.0 - pad_w) / scale))))
            y2 = int(max(0, min(h0 - 1, round((cy + bh / 2.0 - pad_h) / scale))))
            kps: List[Dict[str, Any]] = []
            kp_data = row[5:].reshape(17, 3)
            for ki in range(17):
                kx = int(max(0, min(w0 - 1, round((float(kp_data[ki, 0]) - pad_w) / scale))))
                ky = int(max(0, min(h0 - 1, round((float(kp_data[ki, 1]) - pad_h) / scale))))
                kc = round(float(kp_data[ki, 2]), 3)
                kps.append({"name": KEYPOINT_NAMES[ki], "x": kx, "y": ky, "conf": kc})
            posture = _classify_posture((x1, y1, x2, y2), kps)
            poses.append({
                "bbox": [x1, y1, x2, y2],
                "score": round(float(cand_scores[int(raw_i)]), 3),
                "posture": posture,
                "keypoints": kps,
            })

    return {
        "ok": True,
        "model": "yolov8n_pose",
        "count": len(poses),
        "inference_ms": infer_ms,
        "poses": poses,
    }


def draw_pose_overlay(frame_bgr: np.ndarray, poses: List[Dict[str, Any]]) -> np.ndarray:
    """Draw lightweight cyan skeleton edges and posture labels on a copy of a BGR frame."""
    out = frame_bgr.copy()
    for p in poses or []:
        kps = p.get("keypoints") or []
        for a, b in SKELETON_EDGES:
            if a < len(kps) and b < len(kps) and kps[a]["conf"] > 0.35 and kps[b]["conf"] > 0.35:
                cv2.line(out, (kps[a]["x"], kps[a]["y"]), (kps[b]["x"], kps[b]["y"]), (255, 200, 60), 2)
        for kp in kps:
            if kp["conf"] > 0.35:
                cv2.circle(out, (kp["x"], kp["y"]), 3, (80, 255, 160), -1)
        x1, y1, _x2, _y2 = p["bbox"]
        label = f"{p['posture']} ({p['score']:.2f})"
        cv2.putText(out, label, (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 220, 100), 2)
    return out


def unload_pose_model() -> None:
    global _SESSION
    with _LOCK:
        _SESSION = None

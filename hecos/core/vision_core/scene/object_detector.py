"""
hecos/core/vision_core/scene/object_detector.py
Local CPU multi-object detector powered by YOLOv8n ONNX + ONNXRuntime.
Zero VRAM, 100% offline/RAM-only, used for optional multi-target tracking
reticles across people, cups, phones, books, pets, and room objects.
"""
from __future__ import annotations

import threading
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

from hecos.core.logging import logger
from hecos.core.vision_core.identity.model_manager import (
    get_object_model_path,
    is_object_model_ready,
)

COCO_CLASSES: Tuple[str, ...] = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog",
    "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
    "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite",
    "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle",
    "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich",
    "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote",
    "keyboard", "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book",
    "clock", "vase", "scissors", "teddy bear", "hair drier", "toothbrush",
)


def _letterbox_640(bgr: Any, target: int = 640) -> Tuple[np.ndarray, float, float, float]:
    """Resize BGR frame preserving aspect ratio with symmetric padding to (target, target)."""
    import cv2

    fh, fw = bgr.shape[:2]
    scale = min(float(target) / float(max(1, fw)), float(target) / float(max(1, fh)))
    nw = max(1, int(round(fw * scale)))
    nh = max(1, int(round(fh * scale)))
    resized = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    canvas = np.full((target, target, 3), 114, dtype=np.uint8)
    pad_x = (target - nw) / 2.0
    pad_y = (target - nh) / 2.0
    x0 = int(round(pad_x))
    y0 = int(round(pad_y))
    canvas[y0:y0 + nh, x0:x0 + nw] = resized
    rgb = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    blob = np.transpose(rgb, (2, 0, 1))[None, ...]
    return np.ascontiguousarray(blob), scale, float(x0), float(y0)


def decode_yolov8_predictions(
    raw_output: Any,
    orig_w: int,
    orig_h: int,
    scale: float,
    pad_x: float,
    pad_y: float,
    *,
    conf_threshold: float = 0.42,
    iou_threshold: float = 0.45,
    allowed_classes: Optional[Sequence[str]] = None,
    max_detections: int = 20,
) -> List[Dict[str, Any]]:
    """
    Decode YOLOv8 ONNX output tensor of shape (1, 84, N) or (1, N, 84)
    into NMS-filtered normalized bounding boxes.
    """
    arr = np.asarray(raw_output, dtype=np.float32)
    if arr.ndim == 3:
        arr = arr[0]
    if arr.ndim != 2:
        return []
    # YOLOv8 exports (4 + num_classes, num_anchors) -> transpose to (num_anchors, 4 + num_classes)
    expected_dim = 4 + len(COCO_CLASSES)
    if (arr.shape[0] == expected_dim and arr.shape[1] != expected_dim) or (arr.shape[0] <= 128 and arr.shape[1] > arr.shape[0]):
        arr = arr.T
    if arr.shape[1] < 5:
        return []

    num_classes = min(len(COCO_CLASSES), arr.shape[1] - 4)
    class_scores = arr[:, 4:4 + num_classes]
    class_ids = np.argmax(class_scores, axis=1)
    confidences = class_scores[np.arange(len(arr)), class_ids]

    keep_mask = confidences >= float(conf_threshold)
    if not np.any(keep_mask):
        return []

    filtered_boxes = arr[keep_mask, :4]
    filtered_confs = confidences[keep_mask]
    filtered_cids = class_ids[keep_mask]

    allow_set: Optional[Set[str]] = None
    if allowed_classes:
        norm = {str(c).strip().lower() for c in allowed_classes if str(c).strip()}
        if norm:
            allow_set = norm

    fw = max(1.0, float(orig_w))
    fh = max(1.0, float(orig_h))
    sc = max(1e-6, float(scale))

    nms_boxes: List[List[int]] = []
    nms_scores: List[float] = []
    candidates: List[Tuple[str, float, List[int], List[float]]] = []

    for (cx, cy, bw, bh), conf, cid in zip(filtered_boxes, filtered_confs, filtered_cids):
        label = COCO_CLASSES[int(cid)]
        if allow_set is not None and label not in allow_set:
            continue
        x1 = ((float(cx) - float(bw) / 2.0) - pad_x) / sc
        y1 = ((float(cy) - float(bh) / 2.0) - pad_y) / sc
        w_px = float(bw) / sc
        h_px = float(bh) / sc
        x1 = max(0.0, min(fw - 1.0, x1))
        y1 = max(0.0, min(fh - 1.0, y1))
        w_px = max(2.0, min(fw - x1, w_px))
        h_px = max(2.0, min(fh - y1, h_px))
        ix, iy, iw, ih = int(round(x1)), int(round(y1)), int(round(w_px)), int(round(h_px))
        nms_boxes.append([ix, iy, iw, ih])
        nms_scores.append(float(conf))
        candidates.append((
            label,
            round(float(conf), 3),
            [ix, iy, iw, ih],
            [
                round(x1 / fw, 4),
                round(y1 / fh, 4),
                round(w_px / fw, 4),
                round(h_px / fh, 4),
            ],
        ))

    if not candidates:
        return []

    try:
        import cv2
        idxs = cv2.dnn.NMSBoxes(nms_boxes, nms_scores, float(conf_threshold), float(iou_threshold))
        if len(idxs) == 0:
            return []
        flat_idxs = [int(i[0]) if isinstance(i, (list, tuple, np.ndarray)) else int(i) for i in idxs]
    except Exception:
        flat_idxs = sorted(range(len(candidates)), key=lambda i: nms_scores[i], reverse=True)

    out: List[Dict[str, Any]] = []
    for idx in flat_idxs[: max(1, int(max_detections))]:
        lbl, conf, px_box, n_box = candidates[idx]
        out.append({
            "label": lbl,
            "confidence": conf,
            "bbox": px_box,
            "norm_bbox": n_box,
        })
    out.sort(key=lambda item: item["confidence"], reverse=True)
    return out


class LocalObjectDetector:
    """Thread-safe CPU ONNXRuntime multi-object detector."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._session: Any = None
        self._input_name: str = ""
        self._loaded_path: str = ""

    def _ensure_session(self) -> bool:
        if not is_object_model_ready("yolov8n"):
            return False
        path = get_object_model_path("yolov8n")
        if self._session is not None and self._loaded_path == path:
            return True
        try:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            opts.inter_op_num_threads = 1
            sess = ort.InferenceSession(path, sess_options=opts, providers=["CPUExecutionProvider"])
            self._session = sess
            self._input_name = sess.get_inputs()[0].name
            self._loaded_path = path
            logger.info(f"[VISION:OBJ] Loaded YOLOv8n ONNX detector ({path}).")
            return True
        except Exception as exc:
            logger.warning(f"[VISION:OBJ] Could not load YOLOv8n ONNX session: {exc}")
            self._session = None
            return False

    def detect(
        self,
        bgr: Any,
        *,
        conf_threshold: float = 0.42,
        allowed_classes: Optional[Sequence[str]] = None,
        max_detections: int = 16,
    ) -> List[Dict[str, Any]]:
        if bgr is None or getattr(bgr, "size", 0) == 0:
            return []
        with self._lock:
            if not self._ensure_session():
                return []
            try:
                fh, fw = bgr.shape[:2]
                blob, scale, pad_x, pad_y = _letterbox_640(bgr, 640)
                outputs = self._session.run(None, {self._input_name: blob})
                if not outputs:
                    return []
                return decode_yolov8_predictions(
                    outputs[0],
                    fw,
                    fh,
                    scale,
                    pad_x,
                    pad_y,
                    conf_threshold=float(conf_threshold),
                    allowed_classes=allowed_classes,
                    max_detections=max_detections,
                )
            except Exception as exc:
                logger.debug(f"[VISION:OBJ] Detection tick error: {exc}")
                return []


_OBJ_SINGLETON = LocalObjectDetector()


def get_object_detector() -> LocalObjectDetector:
    return _OBJ_SINGLETON

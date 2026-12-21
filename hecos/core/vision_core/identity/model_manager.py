"""
hecos/core/vision_core/identity/model_manager.py
Hermetic ONNX model manager for OpenCV Zoo YuNet (face detector, ~230 KB) and
SFace (128-D face recognizer, ~37 MB). Zero VRAM required; runs fast on CPU.
Stored strictly inside hecos/data/models/vision/.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable, Dict, Optional

from hecos.core.constants import DATA_DIR
from hecos.core.logging import logger

MODELS_META: Dict[str, Dict[str, Any]] = {
    "yunet": {
        "filename": "face_detection_yunet_2023mar.onnx",
        "label": "YuNet Face Detector (OpenCV Zoo)",
        "approx_mb": 0.23,
        "min_bytes": 100_000,
        "urls": [
            "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
            "https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        ],
    },
    "sface": {
        "filename": "face_recognition_sface_2021dec.onnx",
        "label": "SFace 128-D Face Recognizer (OpenCV Zoo)",
        "approx_mb": 36.9,
        "min_bytes": 15_000_000,
        "urls": [
            "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
            "https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        ],
    },
}

OBJECT_MODELS_META: Dict[str, Dict[str, Any]] = {
    "yolov8n": {
        "filename": "yolov8n.onnx",
        "label": "YOLOv8n Multi-Object Detector (80 COCO Classes, CPU)",
        "approx_mb": 12.2,
        "min_bytes": 8_000_000,
        "urls": [
            "https://huggingface.co/Kalray/yolov8/resolve/main/yolov8n.onnx",
        ],
    },
}

_DL_LOCK = threading.RLock()
_DL_STATE: Dict[str, Any] = {
    "downloading": False,
    "current_model": "",
    "progress_pct": 0,
    "error": "",
    "updated_at": 0.0,
}

_OBJ_DL_LOCK = threading.RLock()
_OBJ_DL_STATE: Dict[str, Any] = {
    "downloading": False,
    "current_model": "",
    "progress_pct": 0,
    "error": "",
    "updated_at": 0.0,
}


def get_vision_models_dir() -> str:
    path = os.path.join(DATA_DIR, "models", "vision")
    os.makedirs(path, exist_ok=True)
    return path


def _lookup_meta(key: str) -> Optional[Dict[str, Any]]:
    return MODELS_META.get(key) or OBJECT_MODELS_META.get(key)


def get_model_path(key: str) -> str:
    meta = _lookup_meta(key)
    if not meta:
        raise KeyError(key)
    return os.path.join(get_vision_models_dir(), meta["filename"])


def get_object_model_path(key: str = "yolov8n") -> str:
    return get_model_path(key)


def is_model_present(key: str) -> bool:
    meta = _lookup_meta(key)
    if not meta:
        return False
    p = get_model_path(key)
    try:
        return os.path.isfile(p) and os.path.getsize(p) >= int(meta["min_bytes"])
    except OSError:
        return False


def is_object_model_ready(key: str = "yolov8n") -> bool:
    return is_model_present(key)


def models_ready() -> bool:
    return is_model_present("yunet") and is_model_present("sface")


def _build_models_status(meta_map: Dict[str, Dict[str, Any]], dl_lock: threading.RLock, dl_state: Dict[str, Any], ready_flag: bool) -> Dict[str, Any]:
    details = {}
    for key, meta in meta_map.items():
        p = get_model_path(key)
        present = is_model_present(key)
        size_mb = round(os.path.getsize(p) / (1024 * 1024), 2) if present else 0.0
        details[key] = {
            "label": meta["label"],
            "filename": meta["filename"],
            "present": present,
            "size_mb": size_mb,
            "approx_mb": meta["approx_mb"],
            "path": p,
        }
    with dl_lock:
        dl = dict(dl_state)
    return {
        "ready": ready_flag,
        "models_dir": get_vision_models_dir(),
        "models": details,
        "download": dl,
    }


def get_models_status() -> Dict[str, Any]:
    return _build_models_status(MODELS_META, _DL_LOCK, _DL_STATE, models_ready())


def get_object_model_status() -> Dict[str, Any]:
    return _build_models_status(OBJECT_MODELS_META, _OBJ_DL_LOCK, _OBJ_DL_STATE, is_object_model_ready("yolov8n"))


def _download_models_group(
    meta_map: Dict[str, Dict[str, Any]],
    *,
    dl_lock: threading.RLock,
    dl_state: Dict[str, Any],
    status_fn: Callable[[], Dict[str, Any]],
    progress_cb: Optional[Callable[[str, int], None]] = None,
    timeout_sec: int = 120,
) -> Dict[str, Any]:
    with dl_lock:
        if dl_state["downloading"]:
            return {"ok": False, "error": "Download already in progress", "status": status_fn()}
        dl_state.update({
            "downloading": True,
            "current_model": "",
            "progress_pct": 0,
            "error": "",
            "updated_at": time.time(),
        })

    try:
        import requests

        for key, meta in meta_map.items():
            if is_model_present(key):
                continue

            dest = get_model_path(key)
            tmp = f"{dest}.tmp"
            with dl_lock:
                dl_state["current_model"] = meta["label"]
                dl_state["progress_pct"] = 0
                dl_state["updated_at"] = time.time()

            last_err = ""
            downloaded = False
            for url in meta["urls"]:
                try:
                    logger.info(f"[VISION:MODELS] Downloading {meta['filename']} from {url}...")
                    with requests.get(url, stream=True, timeout=timeout_sec, allow_redirects=True) as resp:
                        if resp.status_code != 200:
                            last_err = f"HTTP {resp.status_code}"
                            continue
                        total = int(resp.headers.get("content-length") or 0)
                        written = 0
                        with open(tmp, "wb") as fh:
                            for chunk in resp.iter_content(chunk_size=65536):
                                if not chunk:
                                    continue
                                fh.write(chunk)
                                written += len(chunk)
                                if total > 0:
                                    pct = min(99, int((written * 100) / total))
                                    with dl_lock:
                                        dl_state["progress_pct"] = pct
                                        dl_state["updated_at"] = time.time()
                                    if progress_cb:
                                        progress_cb(key, pct)

                    if os.path.getsize(tmp) < int(meta["min_bytes"]):
                        last_err = f"Downloaded file too small ({os.path.getsize(tmp)} bytes)"
                        try:
                            os.remove(tmp)
                        except OSError:
                            pass
                        continue

                    os.replace(tmp, dest)
                    downloaded = True
                    logger.info(f"[VISION:MODELS] Installed {meta['filename']} ({os.path.getsize(dest)} bytes).")
                    break
                except Exception as exc:
                    last_err = str(exc)
                    if os.path.exists(tmp):
                        try:
                            os.remove(tmp)
                        except OSError:
                            pass

            if not downloaded:
                raise RuntimeError(f"Failed downloading {meta['filename']}: {last_err}")

        with dl_lock:
            dl_state.update({
                "downloading": False,
                "current_model": "",
                "progress_pct": 100,
                "error": "",
                "updated_at": time.time(),
            })
        return {"ok": True, "status": status_fn()}

    except Exception as exc:
        logger.error(f"[VISION:MODELS] Download failed: {exc}")
        with dl_lock:
            dl_state.update({
                "downloading": False,
                "error": str(exc),
                "updated_at": time.time(),
            })
        return {"ok": False, "error": str(exc), "status": status_fn()}


def download_face_models(
    progress_cb: Optional[Callable[[str, int], None]] = None,
    timeout_sec: int = 120,
) -> Dict[str, Any]:
    """Download YuNet + SFace ONNX weights atomically into hecos/data/models/vision/."""
    return _download_models_group(
        MODELS_META,
        dl_lock=_DL_LOCK,
        dl_state=_DL_STATE,
        status_fn=get_models_status,
        progress_cb=progress_cb,
        timeout_sec=timeout_sec,
    )


def download_object_model(
    progress_cb: Optional[Callable[[str, int], None]] = None,
    timeout_sec: int = 180,
) -> Dict[str, Any]:
    """Download YOLOv8n COCO ONNX weights (~12 MB) into hecos/data/models/vision/."""
    return _download_models_group(
        OBJECT_MODELS_META,
        dl_lock=_OBJ_DL_LOCK,
        dl_state=_OBJ_DL_STATE,
        status_fn=get_object_model_status,
        progress_cb=progress_cb,
        timeout_sec=timeout_sec,
    )

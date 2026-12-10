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

_DL_LOCK = threading.RLock()
_DL_STATE: Dict[str, Any] = {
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


def get_model_path(key: str) -> str:
    meta = MODELS_META[key]
    return os.path.join(get_vision_models_dir(), meta["filename"])


def is_model_present(key: str) -> bool:
    meta = MODELS_META.get(key)
    if not meta:
        return False
    p = get_model_path(key)
    try:
        return os.path.isfile(p) and os.path.getsize(p) >= int(meta["min_bytes"])
    except OSError:
        return False


def models_ready() -> bool:
    return is_model_present("yunet") and is_model_present("sface")


def get_models_status() -> Dict[str, Any]:
    details = {}
    for key, meta in MODELS_META.items():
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
    with _DL_LOCK:
        dl = dict(_DL_STATE)
    return {
        "ready": models_ready(),
        "models_dir": get_vision_models_dir(),
        "models": details,
        "download": dl,
    }


def download_face_models(
    progress_cb: Optional[Callable[[str, int], None]] = None,
    timeout_sec: int = 120,
) -> Dict[str, Any]:
    """Download YuNet + SFace ONNX weights atomically into hecos/data/models/vision/."""
    with _DL_LOCK:
        if _DL_STATE["downloading"]:
            return {"ok": False, "error": "Download already in progress", "status": get_models_status()}
        _DL_STATE.update({
            "downloading": True,
            "current_model": "",
            "progress_pct": 0,
            "error": "",
            "updated_at": time.time(),
        })

    try:
        import requests

        for key, meta in MODELS_META.items():
            if is_model_present(key):
                continue

            dest = get_model_path(key)
            tmp = f"{dest}.tmp"
            with _DL_LOCK:
                _DL_STATE["current_model"] = meta["label"]
                _DL_STATE["progress_pct"] = 0
                _DL_STATE["updated_at"] = time.time()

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
                                    with _DL_LOCK:
                                        _DL_STATE["progress_pct"] = pct
                                        _DL_STATE["updated_at"] = time.time()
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

        with _DL_LOCK:
            _DL_STATE.update({
                "downloading": False,
                "current_model": "",
                "progress_pct": 100,
                "error": "",
                "updated_at": time.time(),
            })
        return {"ok": True, "status": get_models_status()}

    except Exception as exc:
        logger.error(f"[VISION:MODELS] Download failed: {exc}")
        with _DL_LOCK:
            _DL_STATE.update({
                "downloading": False,
                "error": str(exc),
                "updated_at": time.time(),
            })
        return {"ok": False, "error": str(exc), "status": get_models_status()}

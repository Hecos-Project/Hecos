"""
hecos/core/audio/perception/yamnet_classifier.py
Lightweight CPU ONNX adapter for Google AudioSet YAMNet (521 environmental sound classes).
Zero VRAM; lazy-loaded only when enabled or explicitly tested.
"""
from __future__ import annotations

import csv
import os
import threading
import time
from typing import Any, Dict, List, Optional, Union

import numpy as np

from hecos.core.constants import DATA_DIR
from hecos.core.onnx_registry.telemetry import log_onnx

_LOCK = threading.RLock()
_SESSION: Any = None
_LABELS: List[str] = []
_INPUT_NAME = "waveform"
_SAMPLE_RATE = 16000
_MIN_SAMPLES = 15600  # 0.975s patch expected by YAMNet


def get_yamnet_path() -> str:
    return os.path.join(DATA_DIR, "models", "audio", "yamnet.onnx")


def get_class_map_path() -> str:
    return os.path.join(DATA_DIR, "models", "audio", "yamnet_class_map.csv")


def is_yamnet_present() -> bool:
    p = get_yamnet_path()
    return os.path.isfile(p) and os.path.getsize(p) > 100_000


def _load_labels() -> List[str]:
    global _LABELS
    if _LABELS:
        return _LABELS
    path = get_class_map_path()
    labels: List[str] = []
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    lbl = str(row.get("display_name") or "").strip()
                    if lbl:
                        labels.append(lbl)
        except Exception as exc:
            log_onnx("warning", f"[yamnet_audio] Could not parse yamnet_class_map.csv: {exc}")
    _LABELS = labels
    return _LABELS


def _ensure_session() -> Any:
    global _SESSION, _INPUT_NAME
    with _LOCK:
        if _SESSION is not None:
            return _SESSION
        path = get_yamnet_path()
        if not os.path.isfile(path):
            raise FileNotFoundError(f"YAMNet ONNX not installed at {path}")
        import onnxruntime as ort
        t0 = time.monotonic()
        sess = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
        _INPUT_NAME = sess.get_inputs()[0].name
        _SESSION = sess
        _load_labels()
        log_onnx("info", f"[yamnet_audio] Loaded CPU session in {(time.monotonic()-t0)*1000:.0f}ms ({len(_LABELS)} classes)")
        return _SESSION


def _to_mono_float16k(samples: Union[bytes, np.ndarray], sample_rate: int) -> np.ndarray:
    if isinstance(samples, (bytes, bytearray)):
        arr = np.frombuffer(samples, dtype=np.int16).astype(np.float32) / 32768.0
    else:
        arr = np.asarray(samples)
        if arr.ndim > 1:
            arr = arr.mean(axis=1)
        if arr.dtype == np.int16:
            arr = arr.astype(np.float32) / 32768.0
        else:
            arr = arr.astype(np.float32)
            mx = float(np.max(np.abs(arr))) if arr.size else 0.0
            if mx > 1.5:
                arr = arr / mx
    arr = np.clip(arr, -1.0, 1.0)
    if sample_rate > 0 and sample_rate != _SAMPLE_RATE and arr.size > 1:
        new_len = max(1, int(round(arr.size * _SAMPLE_RATE / float(sample_rate))))
        x_old = np.linspace(0.0, 1.0, num=arr.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=new_len, endpoint=False)
        arr = np.interp(x_new, x_old, arr).astype(np.float32)
    if arr.size < _MIN_SAMPLES:
        arr = np.pad(arr, (0, _MIN_SAMPLES - arr.size), mode="constant")
    return np.ascontiguousarray(arr, dtype=np.float32)


def classify_pcm(
    samples: Union[bytes, np.ndarray],
    sample_rate: int = 16000,
    top_k: int = 5,
    min_score: float = 0.12,
) -> Dict[str, Any]:
    """Classify a mono audio snippet into top-K AudioSet sound classes."""
    wav = _to_mono_float16k(samples, sample_rate)
    sess = _ensure_session()
    labels = _load_labels()

    t0 = time.monotonic()
    outputs = sess.run(None, {_INPUT_NAME: wav})
    infer_ms = round((time.monotonic() - t0) * 1000.0, 1)

    scores_mat = np.asarray(outputs[0], dtype=np.float32)
    if scores_mat.ndim == 2 and scores_mat.shape[0] > 1:
        mean_scores = scores_mat.mean(axis=0)
        peak_scores = scores_mat.max(axis=0)
        # Blend mean + peak so brief impulsive sounds (bark, doorbell, glass, knock)
        # aren't diluted into silence inside multi-second mic captures.
        agg_scores = 0.45 * mean_scores + 0.55 * peak_scores
    else:
        agg_scores = scores_mat.reshape(-1)
    top_idx = np.argsort(agg_scores)[::-1][: max(1, int(top_k))]

    detections: List[Dict[str, Any]] = []
    for idx in top_idx:
        sc = float(agg_scores[idx])
        if sc < min_score and detections:
            continue
        lbl = labels[idx] if idx < len(labels) else f"class_{int(idx)}"
        detections.append({"class_id": int(idx), "label": lbl, "score": round(sc, 4)})

    return {
        "ok": True,
        "model": "yamnet_audio",
        "top_label": detections[0]["label"] if detections else "Silence",
        "top_score": detections[0]["score"] if detections else 0.0,
        "frames": int(scores_mat.shape[0]) if scores_mat.ndim == 2 else 1,
        "inference_ms": infer_ms,
        "detections": detections,
    }


def classify_wav_file(path: str, top_k: int = 5, min_score: float = 0.12) -> Dict[str, Any]:
    """Convenience helper to classify a local WAV file."""
    import wave
    with wave.open(path, "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())
    if sw == 2:
        arr = np.frombuffer(raw, dtype=np.int16)
    else:
        return {"ok": False, "error": f"Unsupported WAV sample width: {sw * 8}-bit (use 16-bit PCM)."}
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1).astype(np.int16)
    return classify_pcm(arr, sample_rate=sr, top_k=top_k, min_score=min_score)


def unload_yamnet() -> None:
    global _SESSION
    with _LOCK:
        _SESSION = None

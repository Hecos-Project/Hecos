"""
hecos/core/audio/perception/vad_manager.py
Optional Silero VAD ONNX (~2 MB) manager with auto-download, transparent status,
clear `[AUDIO:VAD]` logging, and automatic DSP fallback when offline or missing.
Stored strictly in `hecos/data/models/audio/silero_vad.onnx`.
"""
from __future__ import annotations

import os
import threading
import time
import urllib.request
from typing import Any, Dict, Optional

from hecos.core.constants import DATA_DIR
from hecos.core.logging import logger

SILERO_VAD_META = {
    "filename": "silero_vad.onnx",
    "label": "Silero VAD ONNX (Human Voice vs Noise, CPU)",
    "approx_mb": 2.2,
    "min_bytes": 500_000,
    "urls": [
        "https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx",
        "https://raw.githubusercontent.com/snakers4/silero-vad/master/src/silero_vad/data/silero_vad.onnx",
    ],
}

_LOCK = threading.RLock()
_SESSION: Any = None
_STATE: Dict[str, Any] = {
    "downloading": False,
    "progress_pct": 0,
    "error": "",
    "last_checked": 0.0,
    "fallback_active": False,
    "fallback_reason": "",
}
_AUTO_DL_TRIGGERED = False


def get_audio_models_dir() -> str:
    path = os.path.join(DATA_DIR, "models", "audio")
    os.makedirs(path, exist_ok=True)
    return path


def get_silero_path() -> str:
    return os.path.join(get_audio_models_dir(), SILERO_VAD_META["filename"])


def is_silero_present() -> bool:
    p = get_silero_path()
    try:
        return os.path.isfile(p) and os.path.getsize(p) >= int(SILERO_VAD_META["min_bytes"])
    except OSError:
        return False


def get_vad_status() -> Dict[str, Any]:
    with _LOCK:
        ready = is_silero_present()
        ort_ok = False
        try:
            import onnxruntime  # noqa: F401
            ort_ok = True
        except Exception:
            pass
        return {
            "label": SILERO_VAD_META["label"],
            "approx_mb": SILERO_VAD_META["approx_mb"],
            "ready": ready,
            "onnxruntime_available": ort_ok,
            "loaded": _SESSION is not None,
            "path": get_silero_path(),
            "downloading": bool(_STATE["downloading"]),
            "progress_pct": int(_STATE["progress_pct"]),
            "error": str(_STATE["error"] or ""),
            "fallback_active": bool(not ready or not ort_ok or _STATE["fallback_active"]),
            "fallback_reason": (
                "onnxruntime_missing" if not ort_ok
                else ("model_missing_using_dsp" if not ready else str(_STATE["fallback_reason"] or ""))
            ),
        }


def download_silero_vad(*, blocking: bool = False) -> Dict[str, Any]:
    """Download Silero VAD ONNX (~2 MB) to `hecos/data/models/audio/` with progress logging."""
    if is_silero_present():
        with _LOCK:
            _STATE["error"] = ""
            _STATE["fallback_active"] = False
            _STATE["fallback_reason"] = ""
        return {"ok": True, "already_ready": True, "status": get_vad_status()}

    with _LOCK:
        if _STATE["downloading"]:
            return {"ok": True, "started": False, "status": get_vad_status()}
        _STATE["downloading"] = True
        _STATE["progress_pct"] = 5
        _STATE["error"] = ""

    def _run_dl() -> Dict[str, Any]:
        dest = get_silero_path()
        tmp = dest + ".part"
        last_err = ""
        logger.info(f"[AUDIO:VAD] Downloading {SILERO_VAD_META['label']} (~{SILERO_VAD_META['approx_mb']} MB)...")
        for url in SILERO_VAD_META["urls"]:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Hecos-AudioPerception/1.0"})
                with urllib.request.urlopen(req, timeout=25) as resp:
                    total = int(resp.headers.get("Content-Length") or 0)
                    done = 0
                    with open(tmp, "wb") as out:
                        while True:
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            out.write(chunk)
                            done += len(chunk)
                            if total > 0:
                                with _LOCK:
                                    _STATE["progress_pct"] = min(98, max(5, int((done / total) * 100)))
                if os.path.getsize(tmp) >= int(SILERO_VAD_META["min_bytes"]):
                    os.replace(tmp, dest)
                    with _LOCK:
                        _STATE["downloading"] = False
                        _STATE["progress_pct"] = 100
                        _STATE["error"] = ""
                        _STATE["fallback_active"] = False
                        _STATE["fallback_reason"] = ""
                    logger.info(f"[AUDIO:VAD] Silero VAD ONNX ready at {dest} ({os.path.getsize(dest) // 1024} KB).")
                    return {"ok": True, "path": dest, "status": get_vad_status()}
                last_err = "Downloaded file smaller than expected minimum size."
            except Exception as exc:
                last_err = str(exc)
                logger.warning(f"[AUDIO:VAD] Download mirror failed ({url}): {exc}")
            finally:
                if os.path.exists(tmp):
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass

        with _LOCK:
            _STATE["downloading"] = False
            _STATE["progress_pct"] = 0
            _STATE["error"] = last_err or "download_failed"
            _STATE["fallback_active"] = True
            _STATE["fallback_reason"] = "download_failed_using_dsp"
        logger.warning(f"[AUDIO:VAD] Silero VAD unavailable ({last_err}). Falling back cleanly to CPU DSP gate.")
        return {"ok": False, "error": last_err, "status": get_vad_status()}

    if blocking:
        return _run_dl()
    threading.Thread(target=_run_dl, name="SileroVadDownloader", daemon=True).start()
    return {"ok": True, "started": True, "status": get_vad_status()}


def ensure_silero_vad_async(auto_download: bool = True) -> None:
    """Trigger one-time background auto-download if Silero VAD is missing."""
    global _AUTO_DL_TRIGGERED
    if is_silero_present() or not auto_download:
        return
    with _LOCK:
        if _AUTO_DL_TRIGGERED or _STATE["downloading"]:
            return
        _AUTO_DL_TRIGGERED = True
    download_silero_vad(blocking=False)


def _get_session() -> Optional[Any]:
    global _SESSION
    if _SESSION is not None:
        return _SESSION
    if not is_silero_present():
        return None
    with _LOCK:
        if _SESSION is not None:
            return _SESSION
        try:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1
            opts.inter_op_num_threads = 1
            _SESSION = ort.InferenceSession(get_silero_path(), sess_options=opts, providers=["CPUExecutionProvider"])
            _STATE["fallback_active"] = False
            _STATE["fallback_reason"] = ""
            logger.info("[AUDIO:VAD] Loaded Silero VAD ONNX session on CPU.")
            return _SESSION
        except Exception as exc:
            _STATE["fallback_active"] = True
            _STATE["fallback_reason"] = f"load_error:{exc}"
            logger.warning(f"[AUDIO:VAD] Failed loading Silero VAD ONNX ({exc}) — using DSP fallback.")
            return None


def score_speech_probability(pcm_f32: Any, sample_rate: int = 16000) -> Optional[float]:
    """
    Compute max/p90 human speech probability [0.0..1.0] across 512-sample windows at 16 kHz.
    Returns None if Silero VAD is not ready (caller cleanly falls back to DSP heuristics).
    """
    sess = _get_session()
    if sess is None:
        return None
    try:
        import numpy as np
        arr = np.asarray(pcm_f32, dtype=np.float32).flatten()
        if sample_rate != 16000 and arr.size > 0:
            # Fast linear resample to 16 kHz
            n_out = max(1, int(round(arr.size * (16000.0 / float(sample_rate)))))
            arr = np.interp(np.linspace(0, arr.size - 1, n_out), np.arange(arr.size), arr).astype(np.float32)
            sample_rate = 16000
        if arr.size < 512:
            return 0.0

        win = 512
        ctx_len = 64
        state = np.zeros((2, 1, 128), dtype=np.float32)
        ctx = np.zeros((1, ctx_len), dtype=np.float32)
        sr_in = np.array(sample_rate, dtype=np.int64)
        input_names = {inp.name for inp in sess.get_inputs()}

        probs = []
        # Support Silero v5 (`input` = [ctx(64) + chunk(512)], `state`, `sr`) and v4 (`input`, `h`, `c`, `sr`)
        h_v4 = np.zeros((2, 1, 64), dtype=np.float32)
        c_v4 = np.zeros((2, 1, 64), dtype=np.float32)
        for off in range(0, arr.size - win + 1, win):
            chunk = arr[off:off + win].reshape(1, win)
            if "state" in input_names:
                inp = np.concatenate([ctx, chunk], axis=1)
                out, state = sess.run(None, {"input": inp, "state": state, "sr": sr_in})
                ctx = inp[:, -ctx_len:]
            else:
                out, h_v4, c_v4 = sess.run(None, {"input": chunk, "h": h_v4, "c": c_v4, "sr": sr_in})
            probs.append(float(np.squeeze(out)))
        if not probs:
            return 0.0
        # Mean of top-3 active 32ms windows: rejects isolated 1-frame clicks while catching short phrases inside longer buffers
        top_k = sorted(probs)[-min(3, len(probs)):]
        return round(float(np.mean(top_k)), 4)
    except Exception as exc:
        logger.debug(f"[AUDIO:VAD] Inference error ({exc}), falling back to DSP.")
        return None

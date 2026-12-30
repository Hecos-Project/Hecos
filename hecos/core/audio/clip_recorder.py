"""
hecos/core/audio/clip_recorder.py
Thread-safe standalone audio-only clip recorder (WAV, 16 kHz mono 16-bit PCM).
Useful when video is unavailable/occluded or for room audio monitoring triggered
by Flows / Proactive Companion rules. Respects Incognito lock and user config.
"""
from __future__ import annotations

import os
import re
import threading
import time
import wave
from datetime import datetime
from typing import Any, Dict, List, Optional

import numpy as np

from hecos.core.events import bus as event_bus
from hecos.core.logging import logger

_SAMPLE_RATE = 16000
_CHANNELS = 1


def _resolve_output_dir(configured_dir: str = "") -> str:
    raw = str(configured_dir or "").strip()
    if raw:
        out = os.path.abspath(raw)
    else:
        here = os.path.dirname(os.path.abspath(__file__))
        hecos_root = os.path.abspath(os.path.join(here, "..", "..", ".."))
        out = os.path.join(hecos_root, "hecos", "media", "recordings", "audio")
    os.makedirs(out, exist_ok=True)
    return out


def _get_audio_clip_defaults() -> Dict[str, Any]:
    try:
        from hecos.core.audio.device_manager import get_audio_config
        ap = (get_audio_config() or {}).get("ambient_perception") or {}
        dur = int(ap.get("audio_clip_default_duration_sec") or 15)
        out_dir = str(ap.get("audio_clip_output_dir") or "")
        return {"default_duration_sec": max(2, min(600, dur)), "output_dir": out_dir}
    except Exception:
        return {"default_duration_sec": 15, "output_dir": ""}


def _is_incognito() -> bool:
    try:
        from hecos.core.vision_core.config.store import is_incognito
        return bool(is_incognito())
    except Exception:
        return False


def _safe_slug(text: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(text or "clip")).strip("_").lower()
    return clean[:48] or "clip"


class AudioClipRecorder:
    """Singleton thread-safe background WAV clip recorder using sounddevice."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._stop_ev = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._active: bool = False
        self._current_path: str = ""
        self._current_label: str = ""
        self._started_ts: float = 0.0
        self._target_duration_sec: float = 15.0
        self._last_clip_path: str = ""

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            elapsed = (time.time() - self._started_ts) if (self._active and self._started_ts) else 0.0
            return {
                "recording": self._active,
                "path": self._current_path,
                "label": self._current_label,
                "elapsed_sec": round(elapsed, 1),
                "target_duration_sec": self._target_duration_sec,
                "last_clip_path": self._last_clip_path,
            }

    def start_recording(
        self,
        duration_sec: Optional[float] = None,
        label: str = "audio_event",
        trigger: str = "manual",
        output_dir: str = "",
        device: Any = None,
    ) -> Dict[str, Any]:
        if _is_incognito():
            return {"ok": False, "error": "Recording blocked while Incognito privacy mode is active."}

        defaults = _get_audio_clip_defaults()
        eff_dur = float(duration_sec if duration_sec is not None else defaults["default_duration_sec"])
        eff_dur = max(2.0, min(600.0, eff_dur))
        target_dir = _resolve_output_dir(output_dir or defaults["output_dir"])

        with self._lock:
            if self._active:
                return {
                    "ok": True,
                    "already_recording": True,
                    "path": self._current_path,
                    "label": self._current_label,
                }
            ts_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            slug = _safe_slug(label)
            fname = f"audio_{slug}_{ts_str}.wav"
            out_path = os.path.join(target_dir, fname)

            self._stop_ev.clear()
            self._active = True
            self._current_path = out_path
            self._current_label = str(label or "audio_event")
            self._started_ts = time.time()
            self._target_duration_sec = eff_dur

            self._thread = threading.Thread(
                target=self._record_worker,
                args=(out_path, eff_dur, self._current_label, str(trigger or "manual"), device),
                name="AudioClipRecorder",
                daemon=True,
            )
            self._thread.start()

        try:
            event_bus.emit(
                "audio.recording.started",
                {
                    "path": out_path.replace("\\", "/"),
                    "filename": os.path.basename(out_path),
                    "label": self._current_label,
                    "trigger": str(trigger or "manual"),
                    "duration_sec": eff_dur,
                },
                source="AUDIO_RECORDER",
                severity="info",
                offline_safe=True,
            )
        except Exception:
            pass

        return {
            "ok": True,
            "path": out_path.replace("\\", "/"),
            "filename": os.path.basename(out_path),
            "duration_sec": eff_dur,
            "label": self._current_label,
        }

    def stop_recording(self) -> Dict[str, Any]:
        with self._lock:
            if not self._active:
                return {"ok": True, "was_recording": False, "last_clip_path": self._last_clip_path}
            self._stop_ev.set()
            thr = self._thread
            out_path = self._current_path
        if thr and thr.is_alive():
            thr.join(timeout=4.0)
        return {"ok": True, "was_recording": True, "path": out_path.replace("\\", "/")}

    def _record_worker(
        self,
        out_path: str,
        duration_sec: float,
        label: str,
        trigger: str,
        device: Any,
    ) -> None:
        chunks: List[np.ndarray] = []
        started = time.monotonic()
        err_msg = ""
        try:
            import sounddevice as sd

            def _cb(indata, frames, time_info, status):
                if not self._stop_ev.is_set():
                    chunks.append(indata.copy())

            with sd.InputStream(
                samplerate=_SAMPLE_RATE,
                channels=_CHANNELS,
                dtype="int16",
                device=device,
                callback=_cb,
            ):
                while not self._stop_ev.is_set() and (time.monotonic() - started) < duration_sec:
                    if _is_incognito():
                        err_msg = "stopped_incognito"
                        break
                    self._stop_ev.wait(0.15)

            if chunks and err_msg != "stopped_incognito":
                pcm = np.concatenate(chunks, axis=0)
                with wave.open(out_path, "wb") as wf:
                    wf.setnchannels(_CHANNELS)
                    wf.setsampwidth(2)
                    wf.setframerate(_SAMPLE_RATE)
                    wf.writeframes(pcm.tobytes())
        except Exception as exc:
            err_msg = str(exc)
            logger.error(f"[AUDIO:RECORDER] Recording error: {exc}")
        finally:
            elapsed = round(time.monotonic() - started, 2)
            size_bytes = os.path.getsize(out_path) if os.path.isfile(out_path) else 0
            with self._lock:
                self._active = False
                if size_bytes > 0:
                    self._last_clip_path = out_path.replace("\\", "/")
                self._current_path = ""
                self._thread = None

            try:
                event_bus.emit(
                    "audio.recording.stopped",
                    {
                        "path": out_path.replace("\\", "/"),
                        "filename": os.path.basename(out_path),
                        "label": label,
                        "trigger": trigger,
                        "duration_sec": elapsed,
                        "size_bytes": size_bytes,
                        "error": err_msg,
                    },
                    source="AUDIO_RECORDER",
                    severity="warning" if err_msg else "info",
                    offline_safe=True,
                )
            except Exception:
                pass

    def list_clips(self, limit: int = 20) -> List[Dict[str, Any]]:
        defaults = _get_audio_clip_defaults()
        out_dir = _resolve_output_dir(defaults["output_dir"])
        items: List[Dict[str, Any]] = []
        try:
            files = sorted(
                (f for f in os.listdir(out_dir) if f.lower().endswith(".wav")),
                key=lambda fn: os.path.getmtime(os.path.join(out_dir, fn)),
                reverse=True,
            )
            for fn in files[: max(1, int(limit))]:
                fp = os.path.join(out_dir, fn)
                items.append({
                    "filename": fn,
                    "path": fp.replace("\\", "/"),
                    "size_bytes": os.path.getsize(fp),
                    "mtime": os.path.getmtime(fp),
                })
        except Exception:
            pass
        return items


_RECORDER_SINGLETON = AudioClipRecorder()


def get_audio_clip_recorder() -> AudioClipRecorder:
    return _RECORDER_SINGLETON

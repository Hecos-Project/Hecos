"""
hecos/core/proactive/sound_cues.py
Modular output-channel engine for Proactive Companion `sound_cue` notifications.
Dynamically discovers audio assets in `hecos/assets/sounds/`, resolves sounds using
a 4-tier hierarchy (Event -> Category -> Severity -> Global Default), plays audio
non-blockingly with configurable volume, and respects Quiet Hours & Incognito.
"""
from __future__ import annotations

import os
import re
import threading
from typing import Any, Dict, List, Optional

from hecos.core.logging import logger

_SUPPORTED_EXTS = {".wav", ".mp3", ".ogg", ".flac", ".m4a"}
_MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB safety ceiling
_MUTE_TOKENS = {"none", "mute", "muted", "off", "silent"}

_HERE = os.path.dirname(os.path.abspath(__file__))
_SOUNDS_DIR = os.path.abspath(os.path.join(_HERE, "..", "..", "assets", "sounds"))
_play_lock = threading.Lock()
_active_preview_channel: Any = None
_active_preview_sound: Any = None
_active_preview_backend: str = ""
_preview_gen: int = 0
_duration_cache: Dict[str, Any] = {}  # abs_path -> (mtime, size, duration_sec)
_LONG_SOUND_THRESHOLD_SEC = 10.0


def _format_duration_label(sec: Optional[float]) -> str:
    if sec is None or sec < 0:
        return ""
    if sec < 10.0:
        return f"{sec:.1f}s"
    total = int(round(sec))
    mins, rem = divmod(total, 60)
    hrs, mins = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{rem:02d}"
    return f"{mins}:{rem:02d}"


def _probe_duration_sec(abs_path: str) -> Optional[float]:
    """Fast, cached duration probe for WAV/MP3/OGG/FLAC files."""
    try:
        st = os.stat(abs_path)
        key = (st.st_mtime_ns, st.st_size)
        cached = _duration_cache.get(abs_path)
        if cached and cached[0] == key:
            return cached[1]
    except Exception:
        return None

    dur: Optional[float] = None
    ext = os.path.splitext(abs_path)[1].lower()

    # Fast header read for WAV (no audio device needed)
    if ext == ".wav":
        try:
            import wave
            with wave.open(abs_path, "rb") as wf:
                sr = wf.getframerate()
                if sr > 0:
                    dur = round(wf.getnframes() / float(sr), 2)
        except Exception:
            pass

    # Mutagen if available (fast header-only for mp3/ogg/flac/m4a)
    if dur is None:
        try:
            from mutagen import File as MutagenFile
            mf = MutagenFile(abs_path)
            if mf is not None and getattr(mf, "info", None) and getattr(mf.info, "length", None):
                dur = round(float(mf.info.length), 2)
        except Exception:
            pass

    # Fallback: pygame.mixer.Sound.get_length() (cached on first scan)
    if dur is None:
        try:
            import pygame.mixer as mixer
            with _play_lock:
                _ensure_mixer_ready(mixer)
            dur = round(float(mixer.Sound(abs_path).get_length()), 2)
        except Exception:
            pass

    _duration_cache[abs_path] = (key, dur)
    return dur


def get_sounds_dir() -> str:
    os.makedirs(_SOUNDS_DIR, exist_ok=True)
    return _SOUNDS_DIR


def list_available_sounds() -> List[Dict[str, Any]]:
    """Return sorted descriptors for all audio files inside `hecos/assets/sounds/`."""
    sdir = get_sounds_dir()
    items: List[Dict[str, Any]] = []
    try:
        for name in sorted(os.listdir(sdir), key=lambda s: s.lower()):
            if name.startswith("."):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext not in _SUPPORTED_EXTS:
                continue
            full = os.path.join(sdir, name)
            if not os.path.isfile(full):
                continue
            pretty = os.path.splitext(name)[0].replace("_", " ").replace("-", " ").strip()
            dur_sec = _probe_duration_sec(full)
            items.append({
                "filename": name,
                "label": pretty or name,
                "ext": ext.lstrip("."),
                "size_kb": round(os.path.getsize(full) / 1024.0, 1),
                "duration_sec": dur_sec,
                "duration_label": _format_duration_label(dur_sec),
                "is_long": bool(dur_sec is not None and dur_sec > _LONG_SOUND_THRESHOLD_SEC),
            })
    except Exception as exc:
        logger.debug(f"[PROACTIVE:SOUND] list error: {exc}")
    return items


def resolve_sound_path(filename: str) -> Optional[str]:
    """Safely resolve a sound filename strictly inside `hecos/assets/sounds/`."""
    raw = str(filename or "").strip()
    if not raw or raw.lower() in _MUTE_TOKENS:
        return None
    # Strip any path components to prevent traversal
    base = os.path.basename(raw)
    if os.path.splitext(base)[1].lower() not in _SUPPORTED_EXTS:
        return None
    sdir = get_sounds_dir()
    cand = os.path.abspath(os.path.join(sdir, base))
    if not cand.startswith(sdir + os.sep) or not os.path.isfile(cand):
        return None
    return cand


def resolve_sound_for_event(
    *,
    event_sound_file: str = "",
    category: str = "",
    severity: str = "info",
    sound_cfg: Any = None,
) -> Optional[str]:
    """
    Resolve effective sound filename using 4-tier priority:
      1. Rule/Event explicit `sound_file`
      2. `category_sounds[category]`
      3. `severity_sounds[severity]`
      4. `default_sound`
    Returns None when disabled or muted (`"none"` / `"mute"`).
    """
    if sound_cfg is None:
        return None
    get = (lambda k, d=None: sound_cfg.get(k, d)) if isinstance(sound_cfg, dict) else (lambda k, d=None: getattr(sound_cfg, k, d))
    if not bool(get("enabled", True)):
        return None

    ev_s = str(event_sound_file or "").strip()
    if ev_s:
        return None if ev_s.lower() in _MUTE_TOKENS else ev_s

    cat_map = get("category_sounds") or {}
    if category and isinstance(cat_map, dict):
        cat_s = str(cat_map.get(str(category).strip().lower()) or cat_map.get(category) or "").strip()
        if cat_s:
            return None if cat_s.lower() in _MUTE_TOKENS else cat_s

    sev_map = get("severity_sounds") or {}
    if severity and isinstance(sev_map, dict):
        sev_s = str(sev_map.get(str(severity).strip().lower()) or "").strip()
        if sev_s:
            return None if sev_s.lower() in _MUTE_TOKENS else sev_s

    def_s = str(get("default_sound") or "").strip()
    if not def_s or def_s.lower() in _MUTE_TOKENS:
        return None
    return def_s


def _ensure_mixer_ready(mixer) -> None:
    """Initialize pygame.mixer with generous polyphonic channels."""
    if not mixer.get_init():
        mixer.init()
    try:
        if mixer.get_num_channels() < 32:
            mixer.set_num_channels(32)
    except Exception:
        pass


def stop_preview_sound() -> bool:
    """Immediately stop any active preview sound across pygame, sounddevice, and winsound."""
    global _active_preview_channel, _active_preview_sound, _active_preview_backend, _preview_gen
    stopped = False
    with _play_lock:
        _preview_gen += 1
        ch = _active_preview_channel
        backend = _active_preview_backend
        _active_preview_channel = None
        _active_preview_sound = None
        _active_preview_backend = ""
    if ch is not None:
        try:
            ch.stop()
            stopped = True
        except Exception:
            pass
    if backend == "pygame_music":
        try:
            import pygame.mixer as mixer
            if mixer.get_init():
                mixer.music.stop()
                stopped = True
        except Exception:
            pass
    elif backend == "sounddevice":
        try:
            import sounddevice as sd
            sd.stop()
            stopped = True
        except Exception:
            pass
    elif backend == "winsound":
        try:
            import winsound
            winsound.PlaySound(None, winsound.SND_PURGE)
            stopped = True
        except Exception:
            pass
    if stopped:
        logger.info("[PROACTIVE:SOUND] Preview sound stopped.")
    return stopped


def stop_all_sounds() -> bool:
    """Emergency stop: halt preview AND every active channel across all sound backends."""
    stopped = stop_preview_sound()
    try:
        import pygame.mixer as mixer
        if mixer.get_init():
            mixer.stop()
            mixer.music.stop()
            stopped = True
    except Exception:
        pass
    try:
        import sounddevice as sd
        sd.stop()
        stopped = True
    except Exception:
        pass
    try:
        import winsound
        winsound.PlaySound(None, winsound.SND_PURGE)
        stopped = True
    except Exception:
        pass
    return stopped


def _play_file_blocking(
    abs_path: str,
    volume: float = 0.85,
    is_preview: bool = False,
    expected_gen: Optional[int] = None,
    max_duration_sec: float = 0.0,
) -> bool:
    global _active_preview_channel, _active_preview_sound, _active_preview_backend
    vol = max(0.0, min(1.0, float(volume)))
    if vol <= 0.0:
        logger.warning(f"[PROACTIVE:SOUND] Skipped '{os.path.basename(abs_path)}' because volume={vol}.")
        return False

    cap_sec = max(0.0, float(max_duration_sec or 0.0))
    cap_ms = int(round(cap_sec * 1000.0)) if cap_sec > 0.0 else 0

    if is_preview and expected_gen is not None:
        with _play_lock:
            if expected_gen != _preview_gen:
                return False

    errors: List[str] = []

    # Strategy 1: pygame.mixer.Sound (polyphonic, mp3/wav/ogg + volume + native maxtime cap)
    try:
        import pygame.mixer as mixer
        with _play_lock:
            if is_preview and expected_gen is not None and expected_gen != _preview_gen:
                return False
            _ensure_mixer_ready(mixer)
        sfx = mixer.Sound(abs_path)
        sfx.set_volume(vol)
        ch = sfx.play(maxtime=cap_ms) if cap_ms > 0 else sfx.play()
        if ch is None:
            ch = mixer.find_channel(True)
            if ch is not None:
                if cap_ms > 0:
                    ch.play(sfx, maxtime=cap_ms)
                else:
                    ch.play(sfx)
        if ch is None:
            raise RuntimeError("No pygame mixer channel available.")
        if is_preview:
            with _play_lock:
                if expected_gen is not None and expected_gen != _preview_gen:
                    ch.stop()
                    return False
                _active_preview_channel = ch
                _active_preview_sound = sfx
                _active_preview_backend = "pygame"
            logger.info(f"[PROACTIVE:SOUND] Playing preview (pygame): {os.path.basename(abs_path)} vol={vol:.2f}")
        return True
    except Exception as exc:
        errors.append(f"pygame.Sound: {exc}")
        logger.warning(f"[PROACTIVE:SOUND] pygame Sound fallback for '{os.path.basename(abs_path)}': {exc}")

    # Strategy 2: pygame.mixer.music (handles exotic mp3/ogg encodings)
    try:
        import pygame.mixer as mixer
        with _play_lock:
            if is_preview and expected_gen is not None and expected_gen != _preview_gen:
                return False
            _ensure_mixer_ready(mixer)
            mixer.music.load(abs_path)
            mixer.music.set_volume(vol)
            mixer.music.play()
            if is_preview:
                _active_preview_channel = None
                _active_preview_sound = None
                _active_preview_backend = "pygame_music"
        if cap_sec > 0.0:
            threading.Timer(cap_sec, lambda: mixer.music.stop() if mixer.get_init() else None).start()
        if is_preview:
            logger.info(f"[PROACTIVE:SOUND] Playing preview (pygame.music): {os.path.basename(abs_path)} vol={vol:.2f}")
        return True
    except Exception as exc:
        errors.append(f"pygame.music: {exc}")
        logger.warning(f"[PROACTIVE:SOUND] pygame music fallback for '{os.path.basename(abs_path)}': {exc}")

    # Strategy 3: sounddevice (WAV)
    if abs_path.lower().endswith(".wav"):
        try:
            import wave
            import numpy as np
            import sounddevice as sd
            with wave.open(abs_path, "rb") as wf:
                raw = wf.readframes(wf.getnframes())
                sr = wf.getframerate()
                ch_cnt = wf.getnchannels()
            arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            if ch_cnt > 1:
                arr = arr.reshape(-1, ch_cnt)
            if cap_sec > 0.0:
                max_frames = int(round(cap_sec * sr))
                arr = arr[:max_frames]
            if is_preview:
                with _play_lock:
                    if expected_gen is not None and expected_gen != _preview_gen:
                        return False
                    _active_preview_channel = None
                    _active_preview_sound = None
                    _active_preview_backend = "sounddevice"
            sd.play(arr * vol, samplerate=sr)
            if is_preview:
                logger.info(f"[PROACTIVE:SOUND] Playing preview (sounddevice): {os.path.basename(abs_path)} vol={vol:.2f}")
            return True
        except Exception as exc:
            errors.append(f"sounddevice: {exc}")
            logger.warning(f"[PROACTIVE:SOUND] sounddevice fallback for '{os.path.basename(abs_path)}': {exc}")

    # Strategy 4: winsound (Windows WAV)
    if abs_path.lower().endswith(".wav"):
        try:
            import winsound
            if is_preview:
                with _play_lock:
                    if expected_gen is not None and expected_gen != _preview_gen:
                        return False
                    _active_preview_channel = None
                    _active_preview_sound = None
                    _active_preview_backend = "winsound"
            winsound.PlaySound(abs_path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            if cap_sec > 0.0:
                threading.Timer(cap_sec, lambda: winsound.PlaySound(None, winsound.SND_PURGE)).start()
            if is_preview:
                logger.info(f"[PROACTIVE:SOUND] Playing preview (winsound): {os.path.basename(abs_path)}")
            return True
        except Exception as exc:
            errors.append(f"winsound: {exc}")
            logger.warning(f"[PROACTIVE:SOUND] winsound fallback for '{os.path.basename(abs_path)}': {exc}")

    logger.error(f"[PROACTIVE:SOUND] All backends failed for '{os.path.basename(abs_path)}': {'; '.join(errors)}")
    return False


def play_preview_sound_sync(filename: str, volume: float = 0.85, max_duration_sec: float = 0.0) -> bool:
    """Stop any previous preview and trigger non-blocking playback, returning actual start status."""
    abs_path = resolve_sound_path(filename)
    if not abs_path:
        return False
    stop_preview_sound()
    with _play_lock:
        gen = _preview_gen
    return _play_file_blocking(abs_path, volume=volume, is_preview=True, expected_gen=gen, max_duration_sec=max_duration_sec)


def play_sound_file_async(
    filename: str,
    volume: float = 0.85,
    *,
    is_preview: bool = False,
    max_duration_sec: float = 0.0,
) -> bool:
    """Resolve and play an audio file on a daemon thread without blocking callers."""
    abs_path = resolve_sound_path(filename)
    if not abs_path:
        return False
    gen: Optional[int] = None
    if is_preview:
        stop_preview_sound()
        with _play_lock:
            gen = _preview_gen
    threading.Thread(
        target=_play_file_blocking,
        args=(abs_path, volume, is_preview, gen, max_duration_sec),
        name="ProactiveSoundCue",
        daemon=True,
    ).start()
    return True


def save_uploaded_sound(filename: str, raw_bytes: bytes) -> Dict[str, Any]:
    """Validate and save a user-uploaded sound file into `hecos/assets/sounds/`."""
    orig = os.path.basename(str(filename or "").strip())
    stem, ext = os.path.splitext(orig)
    ext = ext.lower()
    if ext not in {".wav", ".mp3", ".ogg"}:
        return {"ok": False, "error": "Supported formats: .wav, .mp3, .ogg"}
    if not raw_bytes or len(raw_bytes) > _MAX_UPLOAD_BYTES:
        return {"ok": False, "error": "File is empty or exceeds 10 MB limit."}
    clean_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", stem).strip("_")[:64] or "custom_sound"
    safe_name = f"{clean_stem}{ext}"
    dest = os.path.abspath(os.path.join(get_sounds_dir(), safe_name))
    with open(dest, "wb") as f:
        f.write(raw_bytes)
    return {"ok": True, "filename": safe_name, "size_kb": round(len(raw_bytes) / 1024.0, 1)}

"""
hecos/core/audio/perception/acoustic_gate.py
Zero-GPU CPU DSP + optional Silero VAD acoustic classifier & STT hallucination filter.
Classifies raw captures into:
  - `silence`         : near-zero energy
  - `loud_impulse`    : very short sharp sound (clap, bump, cough, bodily sound, click)
  - `ambient_steady`  : flat steady background noise (rain, fan, steady music hum)
  - `soft_sigh`       : breathy / low-harmonic sigh or gasp worth logging for care/context
  - `speech`          : likely human spoken voice
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

import numpy as np

from hecos.core.audio.perception.vad_manager import ensure_silero_vad_async, score_speech_probability

# Known Whisper/STT phantom outputs produced on silence, rain, music, or clicks
_HALLUCINATION_PATTERNS = (
    r"^sottotitoli\b",
    r"^grazie per aver guardato",
    r"^iscriviti al canale",
    r"^thank you for watching",
    r"^thanks for watching",
    r"^subtitles by\b",
    r"^amara\.org",
    r"^www\.",
    r"^\.+$",
    r"^\[(?:music|musica|applause|applausi|silence|silenzio|noise|rumore)\]$",
    r"^\((?:music|musica|applause|applausi|laughter|risate)\)$",
    r"^(?:mbc|cbs|bbc)\s*$",
    r"^(?:okay|ok|uh|um|eh|ah|hm|hmm|mm|mmm)\.?$",
)


def audio_data_to_pcm_float(audio_data: Any) -> tuple[np.ndarray, int]:
    """Convert `speech_recognition.AudioData` (or `(bytes, sr, width)`) to normalized float32 [-1..1]."""
    if hasattr(audio_data, "get_raw_data"):
        raw = audio_data.get_raw_data()
        sr = int(getattr(audio_data, "sample_rate", 16000) or 16000)
        sw = int(getattr(audio_data, "sample_width", 2) or 2)
    elif isinstance(audio_data, tuple) and len(audio_data) == 3:
        raw, sr, sw = audio_data
    else:
        return np.zeros(0, dtype=np.float32), 16000

    if not raw:
        return np.zeros(0, dtype=np.float32), sr
    if sw == 2:
        arr = np.frombuffer(raw[: len(raw) - (len(raw) % 2)], dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 4:
        arr = np.frombuffer(raw[: len(raw) - (len(raw) % 4)], dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    return arr, sr


def analyze_acoustics(
    audio_data: Any,
    *,
    silero_enabled: bool = True,
    silero_auto_download: bool = True,
    silero_threshold: float = 0.45,
) -> Dict[str, Any]:
    """Extract DSP + optional Silero VAD features and return a clear acoustic classification."""
    pcm, sr = audio_data_to_pcm_float(audio_data)
    if pcm.size == 0:
        return {"kind": "silence", "duration_sec": 0.0, "rms": 0.0, "vad_prob": None, "vad_used": False, "should_transcribe": False}

    dur = float(pcm.size) / float(max(1, sr))
    rms = float(np.sqrt(np.mean(pcm * pcm)))
    if rms < 0.0025 or dur < 0.12:
        return {"kind": "silence", "duration_sec": round(dur, 2), "rms": round(rms, 5), "vad_prob": None, "vad_used": False, "should_transcribe": False}

    # Frame-level energy variability (steady rain/fan has low CV; speech has high modulation CV)
    hop = max(1, int(sr * 0.04))
    n_frames = pcm.size // hop
    if n_frames >= 3:
        frames = pcm[: n_frames * hop].reshape(n_frames, hop)
        f_rms = np.sqrt(np.mean(frames * frames, axis=1))
        mean_fr = float(np.mean(f_rms))
        cv = float(np.std(f_rms) / (mean_fr + 1e-6))
    else:
        cv = 0.5

    # Speech-band energy ratio (300 - 3400 Hz) via FFT
    try:
        spec = np.abs(np.fft.rfft(pcm * np.hanning(pcm.size)))
        freqs = np.fft.rfftfreq(pcm.size, d=1.0 / float(sr))
        total_e = float(np.sum(spec) + 1e-9)
        speech_band = float(np.sum(spec[(freqs >= 300.0) & (freqs <= 3400.0)]))
        speech_ratio = speech_band / total_e
        high_band = float(np.sum(spec[freqs > 3400.0])) / total_e
    except Exception:
        speech_ratio = 0.5
        high_band = 0.2

    # Optional Silero VAD ONNX probability
    vad_prob: Optional[float] = None
    vad_used = False
    if silero_enabled:
        ensure_silero_vad_async(auto_download=silero_auto_download)
        vad_prob = score_speech_probability(pcm, sample_rate=sr)
        vad_used = vad_prob is not None

    # Classification logic
    if vad_used and vad_prob is not None:
        if vad_prob >= float(silero_threshold):
            kind = "speech"
        elif dur <= 0.70 and rms >= 0.012 and vad_prob < 0.30:
            kind = "loud_impulse"
        elif cv < 0.28 and dur >= 1.2:
            kind = "ambient_steady"
        elif 0.5 <= dur <= 2.4 and high_band >= 0.28 and vad_prob < 0.42:
            kind = "soft_sigh"
        elif dur >= 0.9 and rms >= 0.012 and cv >= 0.40 and speech_ratio >= 0.35 and vad_prob >= 0.25:
            kind = "speech"
        else:
            kind = "ambient_steady" if cv < 0.40 else "background_noise"
    else:
        # Clean DSP-only fallback when Silero VAD is still downloading or unavailable
        if dur <= 0.55 and cv >= 0.85:
            kind = "loud_impulse"
        elif cv < 0.24 and dur >= 1.2:
            kind = "ambient_steady"
        elif 0.55 <= dur <= 2.4 and high_band >= 0.36 and speech_ratio < 0.55:
            kind = "soft_sigh"
        elif speech_ratio >= 0.35 and dur >= 0.45:
            kind = "speech"
        else:
            kind = "ambient_steady"

    return {
        "kind": kind,
        "duration_sec": round(dur, 2),
        "rms": round(rms, 5),
        "energy_cv": round(cv, 3),
        "speech_band_ratio": round(speech_ratio, 3),
        "high_band_ratio": round(high_band, 3),
        "vad_prob": vad_prob,
        "vad_used": vad_used,
        "should_transcribe": kind in ("speech", "soft_sigh"),
    }


def is_stt_hallucination(text: str) -> bool:
    """Return True for typical Whisper/STT phantom outputs produced on noise or silence."""
    clean = str(text or "").strip()
    if not clean:
        return True
    low = clean.lower()
    if len(re.findall(r"[a-z0-9à-öø-ÿ]+", low)) == 0:
        return True
    for pat in _HALLUCINATION_PATTERNS:
        if re.search(pat, low, flags=re.IGNORECASE):
            return True
    # Repetitive 1-word loop hallucination (e.g. "si si si si si")
    words = re.findall(r"[a-z0-9à-öø-ÿ]+", low)
    if len(words) >= 4 and len(set(words)) == 1:
        return True
    return False

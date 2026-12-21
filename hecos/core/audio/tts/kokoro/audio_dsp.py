"""
MODULE: hecos/core/audio/tts/kokoro/audio_dsp.py
PURPOSE: Float32 loudness normalization, chunk preparation, WAV serialization, and playback helpers.
"""

import math
import os
import tempfile
import time

try:
    import sounddevice as sd
    SOUNDDEVICE_AVAILABLE = True
except ImportError:
    sd = None
    SOUNDDEVICE_AVAILABLE = False

try:
    import soundfile as sf
    SOUNDFILE_AVAILABLE = True
except ImportError:
    sf = None
    SOUNDFILE_AVAILABLE = False


def normalize_float32_audio(audio_f32, target_rms_db: float = -14.0, volume_factor: float = 1.0):
    """
    Normalizes float32 audio loudness to match broadcast / Piper / Fish-Speech levels (~ -14 to -16 dBFS RMS).
    Uses speech-active RMS detection (ignoring silence) and smooth soft-knee tanh compression
    for peaks to avoid clipping while maintaining maximum clarity and dynamic range.
    """
    if audio_f32 is None:
        return audio_f32
    import numpy as np
    if hasattr(audio_f32, "detach"):
        data = audio_f32.detach().cpu().numpy().astype(np.float32)
    else:
        data = np.asarray(audio_f32, dtype=np.float32)
    if data.size == 0:
        return data

    abs_data = np.abs(data)
    non_silent = data[abs_data > 0.01]
    if len(non_silent) == 0:
        non_silent = data

    current_rms = float(np.sqrt(np.mean(non_silent**2)))
    if current_rms <= 1e-6:
        return data

    effective_target_db = target_rms_db
    if volume_factor > 0 and volume_factor != 1.0:
        effective_target_db += 20.0 * math.log10(volume_factor)

    target_rms = 10.0 ** (effective_target_db / 20.0)
    gain = float(np.clip(target_rms / current_rms, 0.5, 12.0))

    amplified = data * gain
    thresh = 0.70
    limit = 0.98
    headroom = limit - thresh

    signs = np.sign(amplified)
    abs_amp = np.abs(amplified)
    mask = abs_amp > thresh
    compressed = abs_amp.copy()
    if np.any(mask):
        excess = abs_amp[mask] - thresh
        compressed[mask] = thresh + headroom * np.tanh(excess / headroom)

    out = signs * compressed
    return np.clip(out, -1.0, 1.0).astype(np.float32)


def prepare_audio_chunk(audio, volume: float = 1.0, normalize: bool = True):
    """Convert raw Kokoro audio tensor/array to float32 ndarray and apply loudness/volume gain."""
    import numpy as np
    if hasattr(audio, "detach"):
        arr = audio.detach().cpu().numpy().astype(np.float32)
    else:
        arr = np.asarray(audio, dtype=np.float32)

    if normalize:
        return normalize_float32_audio(arr, target_rms_db=-14.0, volume_factor=volume)
    if volume != 1.0:
        return np.clip(arr * volume, -1.0, 1.0).astype(np.float32)
    return arr


def write_wav_file(filepath: str, combined_audio, samplerate: int = 24000) -> bool:
    """Serialize float32 mono audio array to WAV via soundfile or stdlib wave fallback."""
    if SOUNDFILE_AVAILABLE and sf is not None:
        sf.write(filepath, combined_audio, samplerate)
    else:
        import struct
        import wave
        pcm16 = (combined_audio * 32767).astype("int16")
        with wave.open(filepath, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(samplerate)
            wf.writeframes(struct.pack(f"<{len(pcm16)}h", *pcm16))
    return os.path.exists(filepath)


def play_audio_chunk(arr, should_stop_fn, samplerate: int = 24000) -> None:
    """Play a single float32 chunk via sounddevice (interruptible) or winsound fallback."""
    if SOUNDDEVICE_AVAILABLE and sd is not None:
        sd.play(arr, samplerate=samplerate)
        duration = len(arr) / samplerate
        end_time = time.time() + duration
        while time.time() < end_time:
            if should_stop_fn():
                sd.stop()
                break
            time.sleep(0.05)
        return

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = tmp.name
    if SOUNDFILE_AVAILABLE and sf is not None:
        sf.write(tmp_path, arr, samplerate)
    try:
        import winsound
        winsound.PlaySound(tmp_path, winsound.SND_FILENAME)
    except Exception:
        pass
    finally:
        try:
            os.remove(tmp_path)
        except Exception:
            pass


def stop_audio_playback() -> None:
    """Immediately halt active sounddevice playback if available."""
    if SOUNDDEVICE_AVAILABLE and sd is not None:
        try:
            sd.stop()
        except Exception:
            pass

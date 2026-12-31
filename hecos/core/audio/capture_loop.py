"""
hecos/core/audio/capture_loop.py
Non-blocking, PTT-interruptible chunked phrase capture over a live PyAudio/SpeechRecognition stream.

Enables Hybrid Mode (Continuous Wake Word / Voice Aliases / Ambient Perception coexisting with
instant Push-to-Talk preemption) using ONE single microphone stream — zero extra devices,
zero mic icon flicker, and ~64ms interrupt responsiveness.
"""
from __future__ import annotations

import array
import math
import time
from collections import deque
from typing import Callable, Deque, Optional, Tuple


def pcm16_rms(raw_bytes: bytes) -> float:
    """Compute RMS amplitude on 16-bit signed PCM audio without deprecated `audioop`."""
    usable = len(raw_bytes) - (len(raw_bytes) % 2)
    if usable <= 0:
        return 0.0
    samples = array.array("h")
    samples.frombytes(raw_bytes[:usable])
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


def capture_phrase_interruptible(
    source,
    *,
    energy_threshold: float = 450.0,
    pause_threshold: float = 0.85,
    phrase_limit: float = 15.0,
    non_speaking_duration: float = 0.35,
    min_speech_sec: float = 0.12,
    check_ptt: Optional[Callable[[], bool]] = None,
    check_stop: Optional[Callable[[], bool]] = None,
    check_flush: Optional[Callable[[], bool]] = None,
    check_periodic: Optional[Callable[[], bool]] = None,
    periodic_interval_sec: float = 1.0,
    dynamic_energy: bool = True,
    max_consecutive_errors: int = 5,
    on_speech_frame: Optional[Callable[[], None]] = None,
) -> Tuple[str, Optional[bytes], int, int, float]:
    """
    Read chunks from `source.stream` until either:
      - `check_ptt()` returns True -> returns `("ptt", None, sr_rate, width, threshold)` IMMEDIATELY
      - `check_stop()` or `check_periodic()` returns True -> returns `("stop", None, sr_rate, width, threshold)`
      - a complete spoken phrase ends -> returns `("phrase", pcm_bytes, sr_rate, width, threshold)`

    Raises `IOError` if `stream.read()` fails `max_consecutive_errors` times in a row
    so the caller can cleanly tear down and reopen the microphone stream.
    """
    chunk_size = int(getattr(source, "CHUNK", 1024) or 1024)
    sample_rate = int(getattr(source, "SAMPLE_RATE", 16000) or 16000)
    sample_width = int(getattr(source, "SAMPLE_WIDTH", 2) or 2)
    seconds_per_chunk = max(0.01, float(chunk_size) / float(max(1, sample_rate)))

    threshold = max(80.0, min(5000.0, float(energy_threshold or 450.0)))
    pause_chunks = max(2, int(math.ceil(max(0.25, float(pause_threshold)) / seconds_per_chunk)))
    pre_roll_len = max(1, int(math.ceil(max(0.1, float(non_speaking_duration)) / seconds_per_chunk)))
    max_phrase_chunks = max(pause_chunks + 2, int(math.ceil(max(1.0, float(phrase_limit)) / seconds_per_chunk)))
    min_speech_chunks = max(1, int(math.ceil(max(0.05, float(min_speech_sec)) / seconds_per_chunk)))

    pre_roll: Deque[bytes] = deque(maxlen=pre_roll_len)
    frames: list[bytes] = []
    speaking = False
    speech_chunks = 0
    silent_chunks = 0
    consecutive_errors = 0
    last_periodic = time.monotonic()
    # Match PTT's 350ms release tail so pressing Enter on a short word never clips the final syllable
    flush_tail_chunks = max(2, int(math.ceil(0.35 / seconds_per_chunk)))
    flush_tail_remaining: Optional[int] = None

    # Conservative dynamic energy adaptation parameters (bounded to prevent runaway drift)
    min_dyn_thresh = max(80.0, threshold * 0.55)
    max_dyn_thresh = min(4000.0, max(threshold * 2.5, 1200.0))

    while True:
        # Check highest-priority interrupts BEFORE blocking on the next ~64ms chunk
        if check_ptt is not None and check_ptt():
            return "ptt", None, sample_rate, sample_width, threshold
        if check_stop is not None and check_stop():
            return "stop", None, sample_rate, sample_width, threshold
        if flush_tail_remaining is None and check_flush is not None and check_flush():
            if speaking and frames:
                flush_tail_remaining = flush_tail_chunks

        now_m = time.monotonic()
        if check_periodic is not None and (now_m - last_periodic) >= periodic_interval_sec:
            last_periodic = now_m
            if check_periodic():
                return "stop", None, sample_rate, sample_width, threshold

        try:
            raw = source.stream.read(chunk_size)
            consecutive_errors = 0
        except Exception as exc:
            consecutive_errors += 1
            if consecutive_errors >= max_consecutive_errors:
                raise IOError(f"Microphone stream read failed {consecutive_errors}x: {exc}") from exc
            time.sleep(0.015)
            continue

        if not raw:
            consecutive_errors += 1
            if consecutive_errors >= max_consecutive_errors:
                raise IOError("Microphone stream returned empty buffers repeatedly.")
            time.sleep(0.015)
            continue

        # Re-check PTT right after waking from stream.read() (~64ms) for snappy preemption
        if check_ptt is not None and check_ptt():
            return "ptt", None, sample_rate, sample_width, threshold
        if check_stop is not None and check_stop():
            return "stop", None, sample_rate, sample_width, threshold
        if flush_tail_remaining is None and check_flush is not None and check_flush():
            if speaking and frames:
                flush_tail_remaining = flush_tail_chunks

        rms = pcm16_rms(raw) if sample_width == 2 else 0.0
        is_loud = rms > threshold

        if not speaking:
            pre_roll.append(raw)
            if is_loud:
                speaking = True
                speech_chunks = 1
                silent_chunks = 0
                frames = list(pre_roll)
                pre_roll.clear()
                if on_speech_frame is not None:
                    on_speech_frame()
            elif dynamic_energy:
                # Slowly track steady ambient noise floor only when below threshold
                damping = 0.985
                target = max(min_dyn_thresh, min(max_dyn_thresh, rms * 1.45))
                threshold = threshold * damping + target * (1.0 - damping)
        else:
            frames.append(raw)
            if on_speech_frame is not None:
                on_speech_frame()
            if is_loud:
                speech_chunks += 1
                silent_chunks = 0
            else:
                silent_chunks += 1

            if flush_tail_remaining is not None:
                flush_tail_remaining -= 1
                if flush_tail_remaining <= 0:
                    return "phrase", b"".join(frames), sample_rate, sample_width, threshold

            if silent_chunks >= pause_chunks or len(frames) >= max_phrase_chunks:
                if speech_chunks >= min_speech_chunks:
                    return "phrase", b"".join(frames), sample_rate, sample_width, threshold
                # Too brief (cough/click/impulse) -> reset cleanly without wasting STT
                speaking = False
                speech_chunks = 0
                silent_chunks = 0
                frames = []

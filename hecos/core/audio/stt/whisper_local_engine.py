"""
MODULE: Whisper Local STT Engine - Hecos
DESCRIPTION: Offline Whisper speech-to-text supporting faster-whisper (CTranslate2)
             and built-in HuggingFace transformers + PyTorch (CUDA/CPU), with
             model size presets, quality profiles, and VRAM lifecycle controls.
"""
from __future__ import annotations

import importlib.util
import io
import os
import re
import threading
import time
import wave
from typing import Any, Dict, Optional, Tuple

from hecos.core.logging import logger

_HECOS_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
WHISPER_CACHE_DIR = os.path.join(_HECOS_ROOT, "models", "whisper")

WHISPER_HF_MODELS: Dict[str, str] = {
    "tiny": "openai/whisper-tiny",
    "base": "openai/whisper-base",
    "small": "openai/whisper-small",
    "medium": "openai/whisper-medium",
    "large-v3-turbo": "openai/whisper-large-v3-turbo",
    "large-v3": "openai/whisper-large-v3",
}

QUALITY_BEAM_MAP: Dict[str, int] = {
    "fast": 1,
    "balanced": 3,
    "accurate": 5,
}

_WHISPER_LANGUAGE_NAMES: Dict[str, str] = {
    "en": "english",
    "it": "italian",
    "es": "spanish",
    "fr": "french",
    "de": "german",
    "pt": "portuguese",
    "nl": "dutch",
    "pl": "polish",
    "ru": "russian",
    "ja": "japanese",
    "zh": "chinese",
    "hi": "hindi",
}

_load_lock = threading.Lock()
_cached_model: Any = None
_cached_processor: Any = None
_cached_spec: Optional[Tuple[str, str, str, str]] = None


def _has_package(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


_cuda_cache: Optional[Tuple[bool, str]] = None


def _cuda_info() -> Tuple[bool, str]:
    global _cuda_cache
    if _cuda_cache is not None:
        return _cuda_cache
    res = (False, "")
    try:
        import torch
        if torch.cuda.is_available():
            res = (True, torch.cuda.get_device_name(0))
    except Exception:
        pass
    _cuda_cache = res
    return res


def _resolve_device(requested: str) -> str:
    dev = (requested or "auto").strip().lower()
    if dev in ("cuda", "gpu"):
        has_cuda, _ = _cuda_info()
        return "cuda" if has_cuda else "cpu"
    if dev == "cpu":
        return "cpu"
    has_cuda, _ = _cuda_info()
    return "cuda" if has_cuda else "cpu"


def _resolve_compute_type(requested: str, device: str) -> str:
    comp = (requested or "auto").strip().lower()
    if comp in ("int8", "float16", "float32"):
        if device == "cpu" and comp == "float16":
            return "float32"
        return comp
    return "float16" if device == "cuda" else "int8"


def _resolve_backend(requested: str, auto_install: bool = True) -> str:
    pref = (requested or "auto").strip().lower()
    has_fw = _has_package("faster_whisper")
    has_tf = _has_package("transformers") and _has_package("torch")
    if pref == "faster_whisper":
        if not has_fw and auto_install:
            from hecos.setup.setup_stt import ensure_whisper_dependencies
            ensure_whisper_dependencies("faster_whisper")
            has_fw = _has_package("faster_whisper")
        if has_fw:
            return "faster_whisper"
    if pref == "transformers":
        if not has_tf and auto_install:
            from hecos.setup.setup_stt import ensure_whisper_dependencies
            ensure_whisper_dependencies("transformers")
            has_tf = _has_package("transformers") and _has_package("torch")
        if has_tf:
            return "transformers"
    if pref == "auto":
        if has_fw:
            return "faster_whisper"
        if has_tf:
            return "transformers"
        if auto_install:
            from hecos.setup.setup_stt import ensure_whisper_dependencies
            ensure_whisper_dependencies("auto")
            if _has_package("faster_whisper"):
                return "faster_whisper"
            if _has_package("transformers") and _has_package("torch"):
                return "transformers"
    raise RuntimeError("No local Whisper backend available (install faster-whisper or transformers + torch).")


def _normalize_model_size(model_size: str) -> str:
    ms = (model_size or "small").strip().lower()
    return ms if ms in WHISPER_HF_MODELS else "small"


def _audio_data_to_float32_16k(audio_data: Any) -> Tuple[Any, int]:
    """Convert SpeechRecognition AudioData to 16kHz mono float32 numpy array."""
    import numpy as np

    wav_bytes = audio_data.get_wav_data(convert_rate=16000, convert_width=2)
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        frames = wf.readframes(wf.getnframes())
        channels = wf.getnchannels()
        sr = wf.getframerate()

    samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    return samples, sr


def _ensure_loaded(whisper_cfg: Dict[str, Any]) -> Tuple[str, Any, Any, Tuple[str, str, str, str]]:
    global _cached_model, _cached_processor, _cached_spec

    backend = _resolve_backend(whisper_cfg.get("backend", "auto"))
    model_size = _normalize_model_size(whisper_cfg.get("model_size", "small"))
    device = _resolve_device(whisper_cfg.get("device", "auto"))
    compute_type = _resolve_compute_type(whisper_cfg.get("compute_type", "auto"), device)
    spec = (backend, model_size, device, compute_type)

    if _cached_spec == spec and _cached_model is not None:
        logger.debug("VOICE", f"[STT-WHISPER] Reusing cached model spec={spec}")
        return backend, _cached_model, _cached_processor, spec

    with _load_lock:
        if _cached_spec == spec and _cached_model is not None:
            return backend, _cached_model, _cached_processor, spec

        unload()
        os.makedirs(WHISPER_CACHE_DIR, exist_ok=True)
        t0 = time.monotonic()
        logger.info(
            "VOICE",
            f"[STT-WHISPER] Loading model '{model_size}' (backend={backend}, device={device}, compute={compute_type}, cache={WHISPER_CACHE_DIR})...",
        )

        try:
            if backend == "faster_whisper":
                from faster_whisper import WhisperModel
                fw_compute = compute_type
                if device == "cpu" and fw_compute == "float16":
                    fw_compute = "int8"
                _cached_model = WhisperModel(
                    model_size,
                    device=device,
                    compute_type=fw_compute,
                    download_root=WHISPER_CACHE_DIR,
                )
                _cached_processor = None
            else:
                import torch
                from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

                repo_id = WHISPER_HF_MODELS[model_size]
                torch_dtype = torch.float16 if (device == "cuda" and compute_type != "float32") else torch.float32
                logger.debug("VOICE", f"[STT-WHISPER] Loading HF processor & weights '{repo_id}' (dtype={torch_dtype})")
                processor = AutoProcessor.from_pretrained(repo_id, cache_dir=WHISPER_CACHE_DIR)
                model = AutoModelForSpeechSeq2Seq.from_pretrained(
                    repo_id,
                    cache_dir=WHISPER_CACHE_DIR,
                    torch_dtype=torch_dtype,
                    low_cpu_mem_usage=True,
                )
                model.to(device)
                model.eval()
                _cached_model = model
                _cached_processor = processor
        except Exception as exc:
            logger.error("VOICE", f"[STT-WHISPER] Failed to load model '{model_size}' ({backend}, {device}): {exc}", exc_info=True)
            raise

        _cached_spec = spec
        logger.info("VOICE", f"[STT-WHISPER] Model '{model_size}' ready in {time.monotonic() - t0:.2f}s (device={device}, compute={compute_type})")
        return backend, _cached_model, _cached_processor, spec


_WHISPER_HALLUCINATION_RE = re.compile(
    r"(?:sottotitoli(?:\s+e\s+revisione)?\s+a\s+cura\s+di(?:\s+qtss)?|subtitles\s+by|amara\.org|traducci[oó]n\s+por)",
    re.IGNORECASE,
)


def _compute_audio_levels(samples: Any) -> Tuple[float, float]:
    """Return (rms, peak) for a float32 waveform array."""
    import numpy as np

    if samples is None or len(samples) == 0:
        return 0.0, 0.0
    rms = float(np.sqrt(np.mean(np.square(samples))))
    peak = float(np.max(np.abs(samples)))
    return rms, peak


def _sanitize_whisper_output(text: str, dur_s: float, rms: float) -> str:
    """Drop punctuation-only outputs, known subtitle hallucinations, and silence phantoms."""
    cleaned = (text or "").strip()
    if not cleaned:
        return ""
    if not re.sub(r"[\W_]+", "", cleaned):
        return ""
    if _WHISPER_HALLUCINATION_RE.search(cleaned):
        return ""
    if dur_s < 0.85 and rms < 0.005:
        return ""
    return cleaned


def transcribe_with_whisper_local(
    audio_data: Any,
    locale_bcp47: str,
    whisper_cfg: Optional[Dict[str, Any]] = None,
) -> str:
    """Transcribe AudioData offline using the configured local Whisper model."""
    cfg = dict(whisper_cfg or {})
    quality = str(cfg.get("quality_profile") or "balanced").strip().lower()
    beam_size = QUALITY_BEAM_MAP.get(quality, 3)
    iso_lang = str(locale_bcp47 or "en-US").split("-")[0].strip().lower() or "en"

    samples, sr = _audio_data_to_float32_16k(audio_data)
    dur_s = len(samples) / float(sr or 16000)
    if len(samples) < 1600:
        logger.debug("VOICE", f"[STT-WHISPER] Audio too short ({len(samples)} samples / {dur_s:.2f}s) — skipping inference.")
        return ""

    rms, peak = _compute_audio_levels(samples)
    if rms < 0.0025 and peak < 0.015:
        logger.debug("VOICE", f"[STT-WHISPER] Low-energy/silence audio skipped (dur={dur_s:.2f}s, rms={rms:.5f}, peak={peak:.5f}).")
        return ""

    t0 = time.monotonic()
    backend, model, processor, spec = _ensure_loaded(cfg)
    logger.debug(
        "VOICE",
        f"[STT-WHISPER] Running inference (duration={dur_s:.2f}s, rms={rms:.4f}, lang={iso_lang}, quality={quality}, beam={beam_size}, spec={spec})",
    )

    if backend == "faster_whisper":
        segments, _ = model.transcribe(
            samples,
            language=iso_lang,
            beam_size=beam_size,
            vad_filter=True,
        )
        raw_out = " ".join((seg.text or "").strip() for seg in segments).strip()
        out = _sanitize_whisper_output(raw_out, dur_s, rms)
        logger.debug("VOICE", f"[STT-WHISPER] faster-whisper completed in {time.monotonic() - t0:.2f}s (chars={len(out)}, raw_chars={len(raw_out)})")
        return out

    import torch

    device = spec[2]
    model_dtype = next(model.parameters()).dtype
    inputs = processor(samples, sampling_rate=sr, return_tensors="pt")
    input_features = inputs.input_features.to(device=device, dtype=model_dtype)

    gen_kwargs: Dict[str, Any] = {
        "num_beams": beam_size,
        "task": "transcribe",
        "no_repeat_ngram_size": 4,
    }
    lang_name = _WHISPER_LANGUAGE_NAMES.get(iso_lang)
    if lang_name:
        gen_kwargs["language"] = lang_name

    with torch.no_grad():
        predicted_ids = model.generate(input_features, **gen_kwargs)

    decoded = processor.batch_decode(predicted_ids, skip_special_tokens=True)
    raw_out = (decoded[0] if decoded else "").strip()
    out = _sanitize_whisper_output(raw_out, dur_s, rms)
    logger.debug("VOICE", f"[STT-WHISPER] transformers completed in {time.monotonic() - t0:.2f}s (chars={len(out)}, raw_chars={len(raw_out)})")
    return out


def preload_whisper_local(whisper_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Load the configured Whisper model into memory/VRAM ahead of first speech input."""
    backend, _, _, spec = _ensure_loaded(dict(whisper_cfg or {}))
    return {
        "loaded": True,
        "backend": backend,
        "model_size": spec[1],
        "device": spec[2],
        "compute_type": spec[3],
    }


def unload() -> None:
    """Release cached Whisper model references and free CUDA VRAM if allocated."""
    global _cached_model, _cached_processor, _cached_spec
    prev_spec = _cached_spec
    was_cuda = _cached_spec is not None and _cached_spec[2] == "cuda"
    _cached_model = None
    _cached_processor = None
    _cached_spec = None
    if prev_spec is not None:
        logger.info("VOICE", f"[STT-WHISPER] Unloaded model spec={prev_spec} (free_vram={was_cuda})")
    if was_cuda:
        try:
            import gc
            import torch
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass


def get_whisper_status(model_size: str = "small") -> Dict[str, Any]:
    """Return installed Whisper backends, GPU availability, model cache, and runtime state."""
    has_cuda, gpu_name = _cuda_info()
    norm_size = _normalize_model_size(model_size)
    model_cached = False
    try:
        from hecos.setup.setup_stt import is_whisper_model_cached
        model_cached = is_whisper_model_cached(norm_size, cache_dir=WHISPER_CACHE_DIR)
    except Exception:
        pass
    return {
        "faster_whisper_installed": _has_package("faster_whisper"),
        "transformers_installed": _has_package("transformers") and _has_package("torch"),
        "cuda_available": has_cuda,
        "gpu_name": gpu_name,
        "model_size": norm_size,
        "model_cached": model_cached,
        "loaded": _cached_model is not None and _cached_spec is not None,
        "loaded_spec": (
            {
                "backend": _cached_spec[0],
                "model_size": _cached_spec[1],
                "device": _cached_spec[2],
                "compute_type": _cached_spec[3],
            }
            if _cached_spec
            else None
        ),
        "cache_dir": WHISPER_CACHE_DIR,
    }

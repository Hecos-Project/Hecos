"""
MODULE: Kokoro TTS Engine
DESCRIPTION: Implementation for Kokoro using the `kokoro` PyTorch package.
             Lazy-loads a single KPipeline at a time; evicts the previous pipeline
             before loading a different language to avoid OOM errors.

             Requires:
               pip install kokoro misaki[en] soundfile

             Italian / Spanish / French / Japanese voices additionally require
             espeak-ng to be installed as a system binary:
               https://github.com/espeak-ng/espeak-ng/releases
"""

import os
import threading
import time

from hecos.core.logging import logger
from hecos.core.audio.tts.base_engine import BaseTTSEngine
from hecos.core.audio.tts.kokoro import (
    KOKORO_VOICES,
    LANG_NAMES as _LANG_NAMES,
    MISAKI_NATIVE_LANGS as _MISAKI_NATIVE_LANGS,
    SOUNDDEVICE_AVAILABLE,
    SOUNDFILE_AVAILABLE,
    acquire_pipeline_with_fallback,
    build_runtime_status,
    ensure_kokoro_compat as _ensure_kokoro_compat,
    espeak_available as _espeak_available,
    evict_pipeline,
    get_available_voices as _get_available_voices_registry,
    get_or_load_pipeline,
    get_preset_dict,
    normalize_float32_audio,
    patch_espeak_path as _patch_espeak_path,
    play_audio_chunk,
    prepare_audio_chunk,
    resolve_alpha,
    resolve_beta,
    resolve_blend_voice,
    resolve_lang_code,
    resolve_normalize,
    resolve_sentence_silence,
    resolve_speed,
    resolve_synthesis_params,
    resolve_voice,
    resolve_voice_and_lang,
    resolve_voice_tensor,
    resolve_volume,
    stop_audio_playback,
    write_wav_file,
)

# Apply Windows eSpeak-NG PATH and Smart App Control G2P shims at import time
_patch_espeak_path()
_ensure_kokoro_compat()


class KokoroEngine(BaseTTSEngine):
    """
    Kokoro TTS engine.

    Memory policy: only ONE KPipeline lives in memory at a time.
    Switching to a different language evicts the previous pipeline,
    calls gc.collect() and (if available) torch.cuda.empty_cache()
    before allocating the new one.
    """

    def __init__(self):
        self._pipeline = None        # Active KPipeline instance
        self._pipeline_lang = None   # lang_code of the loaded pipeline
        self._loaded_voice = None    # Last voice resolved/warmed up
        self._device = "cpu"         # Active PyTorch device ('cuda' or 'cpu')
        self._is_loading = False
        self._preload_lock = threading.Lock()
        self._ram_mb = 0.0
        self._vram_mb = 0.0
        self._lock = threading.Lock()
        self._is_speaking = False
        self._stop_flag = False

        if not _espeak_available():
            logger.warning(
                "KOKORO",
                "⚠️ eSpeak-NG non è installato o non è nel PATH! "
                "Le voci italiane (es. Nicola, Sara) e altre lingue non-inglesi NON funzioneranno. "
                "Per risolvere, installalo scaricando il .msi da: https://github.com/espeak-ng/espeak-ng/releases"
            )

    @staticmethod
    def is_available() -> bool:
        # Fast spec check (~0.1ms) instead of importing kokoro/torch/spacy (~4.5s) on panel open!
        try:
            import importlib.util
            return importlib.util.find_spec("kokoro") is not None
        except Exception:
            return False

    def get_available_voices(self) -> dict:
        """Return all known Kokoro voices with cloud icon if uncached, plus custom cloned voices."""
        return _get_available_voices_registry()

    def _evict_pipeline(self):
        """Unload the current pipeline and free memory."""
        evict_pipeline(self)

    def is_loaded(self) -> bool:
        return self._pipeline is not None

    def preload(self, delay: float = 0.5, blocking: bool = False):
        """Preload the configured Kokoro KPipeline, voice tensor, and G2P warm-up pass."""
        if not self.is_available():
            return False
        if self._pipeline is not None and not self._is_loading:
            return True

        def _do_load() -> bool:
            with self._preload_lock:
                if self._pipeline is not None:
                    return True
                if delay > 0:
                    time.sleep(delay)
                voice = self._get_voice({})
                blend_voice = self._get_blend_voice({})
                alpha = self._get_alpha({})
                beta = self._get_beta({})
                lang_code = self._get_lang_code({}, voice)
                pipeline, lang_code = acquire_pipeline_with_fallback(
                    self, lang_code, voice, log_warnings=False
                )
                if not pipeline:
                    return False
                try:
                    voice_target = self._resolve_voice_tensor(pipeline, voice, blend_voice, alpha, beta)
                    self._loaded_voice = voice
                    if not self._is_speaking:
                        for _ in pipeline("Ok.", voice=voice_target, speed=1.0, split_pattern=r"\n+"):
                            break
                    logger.info(
                        "KOKORO",
                        f"✅ Kokoro preloaded & warmed up (voice='{voice}', lang='{lang_code}', device='{self._device.upper()}')."
                    )
                except Exception as wu_err:
                    logger.debug("KOKORO", f"Warm-up pass non-fatal notice: {wu_err}")
                return True

        if blocking:
            return _do_load()

        if self._is_loading:
            return None
        t = threading.Thread(target=_do_load, daemon=True, name="KokoroPreloadThread")
        t.start()
        return t

    def unload(self) -> bool:
        """Stop playback and evict the in-memory Kokoro PyTorch pipeline to free RAM/VRAM."""
        self.stop()
        with self._lock:
            self._evict_pipeline()
        return True

    def get_runtime_status(self) -> dict:
        return build_runtime_status(self)

    def _get_pipeline(self, lang_code: str):
        return get_or_load_pipeline(self, lang_code)

    # ── Voice & parameter resolution facade methods (preserved for callers/tests) ─

    def _get_preset_dict(self, overrides: dict) -> dict:
        return get_preset_dict(overrides)

    def _get_voice(self, kwargs: dict) -> str:
        return resolve_voice(kwargs)

    def _resolve_voice_and_lang(self, voice_id: str):
        return resolve_voice_and_lang(voice_id)

    def _get_speed(self, kwargs: dict) -> float:
        return resolve_speed(kwargs)

    def _get_alpha(self, kwargs: dict) -> float:
        return resolve_alpha(kwargs)

    def _get_beta(self, kwargs: dict) -> float:
        return resolve_beta(kwargs)

    def _get_blend_voice(self, kwargs: dict) -> str:
        return resolve_blend_voice(kwargs)

    def _get_lang_code(self, kwargs: dict, voice_id: str) -> str:
        return resolve_lang_code(kwargs, voice_id)

    def _resolve_voice_tensor(self, pipeline, voice_id: str, blend_voice: str = "", alpha: float = 1.0, beta: float = 1.0):
        return resolve_voice_tensor(pipeline, voice_id, blend_voice, alpha, beta)

    def _get_volume(self, kwargs: dict) -> float:
        return resolve_volume(kwargs)

    def _get_normalize(self, kwargs: dict) -> bool:
        return resolve_normalize(kwargs)

    # ── Core synthesis ────────────────────────────────────────────────────────

    def _prepare_synthesis_pipeline(self, action_name: str, kwargs: dict):
        """Resolve synthesis parameters and load pipeline with eSpeak/language fallback."""
        params = resolve_synthesis_params(kwargs)
        lang_code = params["lang_code"]
        lang_name = _LANG_NAMES.get(lang_code, lang_code)
        logger.info(
            "KOKORO",
            f"{action_name}: voice='{params['voice']}', blend='{params['blend_voice']}', "
            f"alpha={params['alpha']}, beta={params['beta']}, lang='{lang_name}' ({lang_code}), "
            f"speed={params['speed']}, volume={params['volume']}, norm={params['normalize']}"
        )
        pipeline, effective_lang = acquire_pipeline_with_fallback(
            self, lang_code, params["voice"], log_warnings=True
        )
        if not pipeline:
            return None, None, params
        params["lang_code"] = effective_lang
        voice_target = self._resolve_voice_tensor(
            pipeline,
            params["voice"],
            params["blend_voice"],
            params["alpha"],
            params["beta"],
        )
        return pipeline, voice_target, params

    def generate_wav(self, text: str, filepath: str, **kwargs) -> bool:
        if not text:
            return False

        pipeline, voice_target, p = self._prepare_synthesis_pipeline("generate_wav", kwargs)
        if not pipeline:
            return False

        try:
            import numpy as np
            os.makedirs(os.path.dirname(filepath), exist_ok=True)

            silence_samples = int(resolve_sentence_silence(kwargs) * 24000)
            silence_chunk = np.zeros(silence_samples, dtype=np.float32) if silence_samples > 0 else None

            split_pat = r"(?<=[.!?。])\s+|\n+"
            chunks = []
            for _, _, audio in pipeline(text, voice=voice_target, speed=p["speed"], split_pattern=split_pat):
                if audio is not None:
                    chunks.append(prepare_audio_chunk(audio, volume=p["volume"], normalize=p["normalize"]))
                    if silence_chunk is not None:
                        chunks.append(silence_chunk)

            if chunks and silence_chunk is not None and chunks[-1] is silence_chunk:
                chunks.pop()

            if not chunks:
                logger.warning("KOKORO", "generate_wav produced no audio chunks.")
                return False

            combined = np.concatenate(chunks)
            return write_wav_file(filepath, combined, samplerate=24000)
        except Exception as e:
            logger.error("KOKORO", f"generate_wav error: {e}")
            return False

    def generate_wav_chunked(self, text: str, filepath: str, progress_callback=None, **kwargs) -> bool:
        # Kokoro handles chunking internally via split_pattern
        return self.generate_wav(text, filepath, **kwargs)

    def speak(self, text: str, state=None, _run_id=None, _timeout=0, _start=0, session_overrides=None, **kwargs):
        if not text:
            return
        if session_overrides:
            kwargs["session_overrides"] = session_overrides

        pipeline, voice_target, p = self._prepare_synthesis_pipeline("speak", kwargs)
        if not pipeline:
            logger.warning("KOKORO", "Pipeline unavailable; skipping speak().")
            return

        self._stop_flag = False
        self._is_speaking = True
        if state:
            state.system_speaking = True

        try:
            for _, _, audio in pipeline(text, voice=voice_target, speed=p["speed"], split_pattern=r"[.!?。]\s*"):
                if self._stop_flag:
                    break
                if audio is None:
                    continue
                arr = prepare_audio_chunk(audio, volume=p["volume"], normalize=p["normalize"])
                play_audio_chunk(arr, lambda: self._stop_flag, samplerate=24000)
        except Exception as e:
            logger.error("KOKORO", f"speak() error: {e}")
        finally:
            self._is_speaking = False
            if state:
                state.system_speaking = False

    def stop(self):
        logger.debug("KOKORO", "Stopping TTS.")
        self._stop_flag = True
        self._is_speaking = False
        stop_audio_playback()


# ── Singleton ─────────────────────────────────────────────────────────────────

_engine_instance: KokoroEngine | None = None
_engine_lock = threading.Lock()


def get_engine() -> KokoroEngine:
    global _engine_instance
    if _engine_instance is None:
        with _engine_lock:
            if _engine_instance is None:
                _engine_instance = KokoroEngine()
    return _engine_instance

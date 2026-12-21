"""
MODULE: hecos/core/audio/tts/kokoro/pipeline_loader.py
PURPOSE: Lazy KPipeline construction, custom local checkpoint loading, VRAM/RAM accounting,
         pipeline eviction, and fallback language resolution.
"""

import gc
import glob
import os

from hecos.core.logging import logger
from .compat import LANG_NAMES, MISAKI_NATIVE_LANGS, ensure_kokoro_compat, espeak_available


def _load_local_kmodel_pipeline(KPipeline, lang_code: str, config_file: str, pth_file: str):
    """Instantiate a KPipeline from local config.json and .pth checkpoint files."""
    import torch
    from kokoro.model import KModel
    device = "cuda" if torch.cuda.is_available() else "cpu"
    kmodel = KModel(config=config_file, model=pth_file).to(device).eval()
    return KPipeline(lang_code=lang_code, model=kmodel)


def _instantiate_pipeline(KPipeline, lang_code: str, model_path: str):
    """Build KPipeline from custom directory, checkpoint path, HF repo ID, or default."""
    if not model_path:
        return KPipeline(lang_code=lang_code)

    logger.info("KOKORO", f"Using custom model path: {model_path}")
    if os.path.isdir(model_path):
        config_file = os.path.join(model_path, "config.json")
        pth_file = os.path.join(model_path, "kokoro-v1_0.pth")
        if not os.path.exists(pth_file):
            pths = glob.glob(os.path.join(model_path, "*.pth"))
            if pths:
                pth_file = pths[0]
        if os.path.exists(config_file) and os.path.exists(pth_file):
            return _load_local_kmodel_pipeline(KPipeline, lang_code, config_file, pth_file)
        return KPipeline(lang_code=lang_code, repo_id=model_path)

    if os.path.isfile(model_path) and model_path.endswith(".pth"):
        config_file = os.path.join(os.path.dirname(model_path), "config.json")
        if os.path.exists(config_file):
            return _load_local_kmodel_pipeline(KPipeline, lang_code, config_file, model_path)
        return KPipeline(lang_code=lang_code, repo_id=model_path)

    return KPipeline(lang_code=lang_code, repo_id=model_path)


def evict_pipeline(engine) -> None:
    """Unload the active pipeline on *engine* and reclaim RAM/VRAM."""
    if engine._pipeline is not None:
        logger.info("KOKORO", f"Evicting pipeline for lang='{engine._pipeline_lang}' to free RAM/VRAM.")
        engine._pipeline = None
        engine._pipeline_lang = None
        engine._loaded_voice = None
        engine._ram_mb = 0.0
        engine._vram_mb = 0.0
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass


def get_or_load_pipeline(engine, lang_code: str):
    """
    Return the active KPipeline for *lang_code*, evicting any prior language pipeline.
    Returns None if eSpeak-NG is missing for non-native languages or loading fails.
    """
    if engine._pipeline is not None and engine._pipeline_lang == lang_code:
        return engine._pipeline

    with engine._lock:
        if engine._pipeline is not None and engine._pipeline_lang == lang_code:
            return engine._pipeline

        if lang_code not in MISAKI_NATIVE_LANGS and not espeak_available():
            lang_name = LANG_NAMES.get(lang_code, lang_code)
            logger.error(
                "KOKORO",
                f"Voice language '{lang_name}' requires espeak-ng, which was not found. "
                f"Install it from https://github.com/espeak-ng/espeak-ng/releases "
                f"and add it to PATH, then restart Hecos."
            )
            return None

        if engine._pipeline is not None:
            evict_pipeline(engine)

        engine._is_loading = True
        try:
            ensure_kokoro_compat()
            from kokoro import KPipeline
            from hecos.core.audio.device_manager import get_audio_config
            cfg = get_audio_config()
            model_path = cfg.get("kokoro", {}).get("model_path", "").strip()

            rss_before = 0
            vram_before = 0
            try:
                import psutil
                rss_before = psutil.Process(os.getpid()).memory_info().rss
            except Exception:
                pass
            try:
                import torch
                if torch.cuda.is_available():
                    vram_before = torch.cuda.memory_allocated()
            except Exception:
                pass

            lang_name = LANG_NAMES.get(lang_code, lang_code)
            logger.info("KOKORO", f"Loading Kokoro pipeline for '{lang_name}'…")
            pipeline = _instantiate_pipeline(KPipeline, lang_code, model_path)
            engine._pipeline = pipeline
            engine._pipeline_lang = lang_code

            try:
                import torch
                if hasattr(pipeline, "model") and pipeline.model is not None:
                    p_param = next(pipeline.model.parameters(), None)
                    engine._device = str(p_param.device).split(":")[0] if p_param is not None else ("cuda" if torch.cuda.is_available() else "cpu")
                else:
                    engine._device = "cuda" if torch.cuda.is_available() else "cpu"
                if torch.cuda.is_available():
                    engine._vram_mb = max(0.0, round((torch.cuda.memory_allocated() - vram_before) / (1024 * 1024), 1))
            except Exception:
                engine._device = "cpu"

            try:
                import psutil
                rss_after = psutil.Process(os.getpid()).memory_info().rss
                engine._ram_mb = max(0.0, round((rss_after - rss_before) / (1024 * 1024), 1))
            except Exception:
                pass

            logger.info("KOKORO", f"Kokoro pipeline ready for '{lang_name}' on {engine._device.upper()}.")
            return pipeline
        except Exception as e:
            logger.error("KOKORO", f"Failed to load Kokoro pipeline (lang='{lang_code}'): {e}")
            return None
        finally:
            engine._is_loading = False


def acquire_pipeline_with_fallback(engine, lang_code: str, voice: str, log_warnings: bool = True):
    """
    Validate eSpeak-NG requirement and load pipeline for *lang_code*, falling back
    to voice prefix or 'i'/'a' if loading the requested pipeline fails.
    Returns (pipeline, effective_lang_code).
    """
    lang_name = LANG_NAMES.get(lang_code, lang_code)
    if lang_code not in MISAKI_NATIVE_LANGS and not espeak_available():
        logger.error(
            "KOKORO",
            f"Voice '{voice}' ({lang_name}) requires espeak-ng, which was NOT found on PATH. "
            f"Download it from https://github.com/espeak-ng/espeak-ng/releases , "
            f"install it and make sure it is in the system PATH, then restart Hecos."
        )
        return None, lang_code

    pipeline = engine._get_pipeline(lang_code)
    if not pipeline:
        fallback_lang = (
            voice[0]
            if (voice and voice[0] in "abefhijpz" and voice[0] != lang_code)
            else ("i" if espeak_available() else "a")
        )
        if fallback_lang != lang_code:
            if log_warnings:
                logger.warning(
                    "KOKORO",
                    f"Requested language pipeline '{lang_name}' ({lang_code}) failed to load. "
                    f"Falling back to '{fallback_lang}' ({LANG_NAMES.get(fallback_lang, fallback_lang)}) to maintain Kokoro synthesis."
                )
            lang_code = fallback_lang
            pipeline = engine._get_pipeline(lang_code)

    return pipeline, lang_code


def build_runtime_status(engine) -> dict:
    """Build UI telemetry dictionary describing current Kokoro runtime state."""
    loaded = engine._pipeline is not None
    if loaded:
        state = "online"
    elif engine._is_loading:
        state = "starting"
    else:
        state = "offline"

    voice_label = engine._loaded_voice
    if not voice_label:
        try:
            from hecos.core.audio.device_manager import get_audio_config
            voice_label = get_audio_config().get("kokoro", {}).get("voice", "af_heart")
        except Exception:
            voice_label = "af_heart"

    dev_label = engine._device.upper() if loaded else "—"
    if not loaded:
        try:
            import torch
            dev_label = "CUDA" if torch.cuda.is_available() else "CPU"
        except Exception:
            dev_label = "CPU"

    return {
        "status": state,
        "loaded": loaded,
        "installed": engine.is_available(),
        "mode": "in-process",
        "pid": os.getpid() if loaded else None,
        "port": None,
        "device": dev_label,
        "ram_mb": engine._ram_mb if loaded else 0.0,
        "vram_mb": engine._vram_mb if loaded else 0.0,
        "model": f"Kokoro-82M ({voice_label})",
    }

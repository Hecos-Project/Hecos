"""
MODULE: hecos/core/audio/tts/kokoro/config_resolver.py
PURPOSE: Parameter/preset resolution and voice embedding blending for Kokoro TTS.
"""

import os
from hecos.core.logging import logger
from .compat import KOKORO_VOICES
from .voice_manager import KokoroVoiceManager


def get_preset_dict(overrides: dict) -> dict:
    """Resolve optional kokoro preset dictionary from global audio config."""
    k_preset = overrides.get("kokoro_preset")
    if k_preset and k_preset != "default":
        try:
            from hecos.core.audio.device_manager import get_audio_config
            cfg = get_audio_config()
            return cfg.get("kokoro_presets", {}).get(k_preset) or {}
        except Exception:
            pass
    return {}


def resolve_layered_param(
    kwargs: dict,
    kw_keys: tuple[str, ...],
    preset_key: str,
    cfg_key: str,
    default,
    *,
    allow_falsy_zero: bool = True,
):
    """
    Resolve a Kokoro configuration parameter across 3 priority layers:
      1. direct kwargs
      2. session_overrides and active kokoro_preset
      3. global audio_config['kokoro'] fallback
    """
    val = None
    for k in kw_keys:
        cand = kwargs.get(k)
        if cand is not None if allow_falsy_zero else bool(cand):
            val = cand
            break

    if (val is None) if allow_falsy_zero else (not val):
        overrides = kwargs.get("session_overrides") or {}
        for k in kw_keys:
            cand = overrides.get(k)
            if cand is not None if allow_falsy_zero else bool(cand):
                val = cand
                break
        if (val is None) if allow_falsy_zero else (not val):
            cand = get_preset_dict(overrides).get(preset_key)
            if cand is not None if allow_falsy_zero else bool(cand):
                val = cand

    if (val is None) if allow_falsy_zero else (not val):
        try:
            from hecos.core.audio.device_manager import get_audio_config
            val = get_audio_config().get("kokoro", {}).get(cfg_key, default)
        except Exception:
            val = default

    return val


def resolve_clamped_float(
    kwargs: dict,
    kw_keys: tuple[str, ...],
    key_name: str,
    default: float,
    min_val: float | None = None,
    max_val: float | None = None,
    *,
    allow_falsy_zero: bool = True,
) -> float:
    """Resolve and optionally clamp a float Kokoro parameter."""
    raw = resolve_layered_param(
        kwargs, kw_keys, key_name, key_name, default, allow_falsy_zero=allow_falsy_zero
    )
    try:
        val = float(raw) if raw is not None else float(default)
        if min_val is not None and max_val is not None:
            import numpy as np
            val = float(np.clip(val, min_val, max_val))
        return val
    except (TypeError, ValueError):
        return float(default)


def resolve_voice(kwargs: dict) -> str:
    """Resolve validated voice ID from kwargs, session overrides/preset, or audio config."""
    voice = kwargs.get("tts_voice") or kwargs.get("voice") or kwargs.get("kokoro_voice")
    if not voice or voice == "default":
        overrides = kwargs.get("session_overrides") or {}
        p_dict = get_preset_dict(overrides)
        voice = overrides.get("kokoro_voice") or overrides.get("tts_voice") or p_dict.get("voice")
    if not voice or voice == "default":
        try:
            from hecos.core.audio.device_manager import get_audio_config
            voice = get_audio_config().get("kokoro", {}).get("voice", "af_heart")
        except Exception:
            voice = "af_heart"

    custom_dict = {}
    try:
        custom_dict = KokoroVoiceManager.get_custom_voice_dict()
    except Exception:
        pass

    if voice in KOKORO_VOICES or voice in custom_dict or (voice and (voice.endswith(".pt") or os.path.isabs(voice))):
        resolved = voice
    else:
        resolved = "af_heart"

    logger.info("KOKORO", f"Voice resolved: '{resolved}' (requested: '{voice}')")
    return resolved


def resolve_voice_and_lang(voice_id: str):
    """Resolve voice identifier to (voice_pack_or_name, lang_code)."""
    try:
        pack, lang = KokoroVoiceManager.resolve_voice_pack(voice_id)
        if pack is not None:
            return pack, lang or "i"
    except Exception as _rve:
        logger.debug("KOKORO", f"Voice pack resolution notice: {_rve}")

    lang_code = voice_id[0] if (voice_id and len(voice_id) > 0 and voice_id[0] in "abefhijpz") else "a"
    return voice_id, lang_code


def resolve_speed(kwargs: dict) -> float:
    return resolve_clamped_float(kwargs, ("speed", "kokoro_speed"), "speed", 1.0, allow_falsy_zero=False)


def resolve_alpha(kwargs: dict) -> float:
    return resolve_clamped_float(kwargs, ("alpha", "kokoro_alpha"), "alpha", 1.0, 0.0, 2.0)


def resolve_beta(kwargs: dict) -> float:
    return resolve_clamped_float(kwargs, ("beta", "kokoro_beta"), "beta", 1.0, 0.0, 2.0)


def resolve_blend_voice(kwargs: dict) -> str:
    blend = resolve_layered_param(kwargs, ("blend_voice", "kokoro_blend_voice"), "blend_voice", "blend_voice", "")
    return str(blend).strip() if blend else ""


def resolve_volume(kwargs: dict) -> float:
    return resolve_clamped_float(kwargs, ("volume", "kokoro_volume"), "volume", 1.0, 0.1, 3.0)


def resolve_normalize(kwargs: dict) -> bool:
    norm = resolve_layered_param(kwargs, ("normalize", "kokoro_normalize"), "normalize", "normalize", True)
    return bool(norm)


def resolve_sentence_silence(kwargs: dict) -> float:
    return resolve_clamped_float(
        kwargs, ("sentence_silence", "kokoro_silence"), "sentence_silence", 0.15, allow_falsy_zero=True
    )


def resolve_lang_code(kwargs: dict, voice_id: str) -> str:
    """Resolve G2P pipeline language code ('auto' or specific code)."""
    lang = kwargs.get("lang_code") or kwargs.get("kokoro_lang")
    if not lang:
        overrides = kwargs.get("session_overrides") or {}
        lang = overrides.get("lang_code") or overrides.get("kokoro_lang")
    if not lang:
        try:
            from hecos.core.audio.device_manager import get_audio_config
            lang = get_audio_config().get("kokoro", {}).get("lang_code", "auto")
        except Exception:
            lang = "auto"
    lang = str(lang).strip().lower()
    if lang and lang != "auto" and lang in "abefhijpz":
        return lang

    try:
        _, detected = KokoroVoiceManager.resolve_voice_pack(voice_id)
        if detected:
            return detected
    except Exception:
        pass
    return voice_id[0] if (voice_id and len(voice_id) > 0 and voice_id[0] in "abefhijpz") else "a"


def resolve_synthesis_params(kwargs: dict) -> dict:
    """Resolve all Kokoro synthesis options together for generate_wav() / speak()."""
    voice = resolve_voice(kwargs)
    return {
        "voice": voice,
        "blend_voice": resolve_blend_voice(kwargs),
        "alpha": resolve_alpha(kwargs),
        "beta": resolve_beta(kwargs),
        "speed": resolve_speed(kwargs),
        "volume": resolve_volume(kwargs),
        "normalize": resolve_normalize(kwargs),
        "lang_code": resolve_lang_code(kwargs, voice),
    }


def resolve_voice_tensor(pipeline, voice_id: str, blend_voice: str = "", alpha: float = 1.0, beta: float = 1.0):
    """
    Load primary voice tensor and blend with optional secondary voice or scale style dynamics.
    Returns a torch.FloatTensor or the fallback voice string identifier.
    """
    import numpy as np
    import torch

    def _load_one(vid):
        if not vid:
            return None
        if isinstance(vid, torch.Tensor):
            return vid
        try:
            p, _ = KokoroVoiceManager.resolve_voice_pack(vid)
            if p is not None:
                return p
        except Exception:
            pass
        if pipeline is not None:
            try:
                return pipeline.load_voice(vid)
            except Exception as err:
                logger.warning("KOKORO", f"Could not load voice '{vid}': {err}")
        return None

    pack1 = _load_one(voice_id)
    if pack1 is None:
        logger.warning("KOKORO", "Falling back to default af_heart voice tensor.")
        pack1 = _load_one("af_heart")
        if pack1 is None:
            return voice_id

    if not isinstance(pack1, torch.Tensor):
        return voice_id

    if pack1.ndim == 2:
        pack1 = pack1.unsqueeze(1)

    if blend_voice and blend_voice.strip() and blend_voice.strip() != voice_id:
        pack2 = _load_one(blend_voice.strip())
        if pack2 is not None and isinstance(pack2, torch.Tensor):
            if pack2.ndim == 2:
                pack2 = pack2.unsqueeze(1)
            a = float(np.clip(alpha, 0.0, 1.0))
            b = float(np.clip(beta, 0.0, 1.0))
            p1 = pack1.to(dtype=torch.float32, device="cpu")
            p2 = pack2.to(dtype=torch.float32, device="cpu")
            min_len = min(p1.shape[0], p2.shape[0])
            blended = torch.zeros((min_len, p1.shape[1], p1.shape[2]), dtype=torch.float32, device="cpu")
            blended[:, :, :128] = a * p1[:min_len, :, :128] + (1.0 - a) * p2[:min_len, :, :128]
            blended[:, :, 128:] = b * p1[:min_len, :, 128:] + (1.0 - b) * p2[:min_len, :, 128:]
            return blended

    if (alpha != 1.0 or beta != 1.0) and isinstance(pack1, torch.Tensor):
        scaled = pack1.clone().to(dtype=torch.float32, device="cpu")
        if alpha != 1.0:
            scaled[:, :, :128] = scaled[:, :, :128] * float(alpha)
        if beta != 1.0:
            scaled[:, :, 128:] = scaled[:, :, 128:] * float(beta)
        return scaled

    return pack1

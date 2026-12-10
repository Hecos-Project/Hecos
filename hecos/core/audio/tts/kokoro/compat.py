"""
MODULE: hecos/core/audio/tts/kokoro/compat.py
PURPOSE: eSpeak-NG discovery, Windows Smart App Control (SAC) misaki.en shim, and Kokoro voice registry.
"""

import os
import shutil
from hecos.core.logging import logger


KOKORO_VOICES = {
    "af_heart":      "Heart (Female, US)",
    "af_alloy":      "Alloy (Female, US)",
    "af_bella":      "Bella (Female, US)",
    "af_jessica":    "Jessica (Female, US)",
    "af_nicole":     "Nicole (Female, US)",
    "af_sarah":      "Sarah (Female, US)",
    "af_sky":        "Sky (Female, US)",
    "am_adam":       "Adam (Male, US)",
    "am_echo":       "Echo (Male, US)",
    "am_eric":       "Eric (Male, US)",
    "am_fenrir":     "Fenrir (Male, US)",
    "am_liam":       "Liam (Male, US)",
    "am_michael":    "Michael (Male, US)",
    "am_onyx":       "Onyx (Male, US)",
    "am_puck":       "Puck (Male, US)",
    "bf_emma":       "Emma (Female, GB)",
    "bf_isabella":   "Isabella (Female, GB)",
    "bm_george":     "George (Male, GB)",
    "bm_lewis":      "Lewis (Male, GB)",
    "if_sara":       "Sara (Female, IT)",
    "im_nicola":     "Nicola (Male, IT)",
}

# Languages that ship phonemes via misaki (no espeak-ng needed)
MISAKI_NATIVE_LANGS = {"a", "b"}  # American EN, British EN

# Friendly names for log messages
LANG_NAMES = {
    "a": "American English", "b": "British English",
    "e": "Spanish",          "f": "French",
    "h": "Hindi",            "i": "Italian",
    "p": "Portuguese (BR)",  "j": "Japanese",
    "z": "Mandarin Chinese",
}


def patch_espeak_path() -> None:
    """Ensure eSpeak NG install directory is on PATH if present on Windows."""
    espeak_dir = r"C:\Program Files\eSpeak NG"
    if os.path.isdir(espeak_dir) and espeak_dir not in os.environ.get("PATH", ""):
        os.environ["PATH"] = espeak_dir + os.pathsep + os.environ.get("PATH", "")


def espeak_available() -> bool:
    """Return True if the espeak-ng binary is reachable on PATH."""
    return shutil.which("espeak-ng") is not None


def ensure_kokoro_compat() -> None:
    """
    Guarantees Kokoro can initialize even if Windows Smart App Control (SAC) blocks
    spaCy's native extensions (e.g. span_group.pyd).
    If misaki.en is already working, leaves it untouched; otherwise installs a
    FallbackG2P shim backed by misaki.espeak.EspeakFallback.
    """
    import sys
    if "misaki.en" in sys.modules:
        m = sys.modules["misaki.en"]
        if hasattr(m, "G2P") and hasattr(m, "MToken"):
            return

    try:
        import misaki.en
        if hasattr(misaki.en, "G2P") and hasattr(misaki.en, "MToken"):
            return
    except Exception:
        pass

    try:
        import types
        try:
            from misaki.token import MToken
        except Exception:
            from dataclasses import dataclass
            from typing import Optional

            @dataclass
            class MToken:
                text: str
                tag: str = "NN"
                whitespace: str = ""
                phonemes: Optional[str] = None
                start_ts: Optional[float] = None
                end_ts: Optional[float] = None

        class FallbackG2P:
            def __init__(self, version=None, trf=False, british=False, fallback=None, unk=""):
                self.version = version
                self.british = british
                self.fallback = fallback
                self.unk = unk
                if not self.fallback:
                    try:
                        from misaki import espeak
                        self.fallback = espeak.EspeakFallback(british=self.british)
                    except Exception:
                        self.fallback = None

            def __call__(self, text, preprocess=True):
                import re
                tokens = []
                words = re.findall(r"\S+|\s+", text)
                for w in words:
                    if w.isspace():
                        if tokens:
                            tokens[-1].whitespace += w
                    else:
                        tk = MToken(text=w, tag="NN", whitespace="", phonemes=None)
                        ph, _ = self.fallback(tk) if self.fallback else (None, None)
                        tk.phonemes = ph or self.unk or ""
                        tokens.append(tk)
                res = "".join((t.phonemes or "") + t.whitespace for t in tokens)
                return res, tokens

        mock_en = types.ModuleType("misaki.en")
        mock_en.MToken = MToken
        mock_en.G2P = FallbackG2P
        sys.modules["misaki.en"] = mock_en
    except Exception:
        pass


def get_available_voices() -> dict:
    """Return all known Kokoro voices with cloud indicator if uncached, plus custom cloned voices."""
    result = {}
    tts_dir = os.path.dirname(os.path.dirname(__file__))
    try:
        from huggingface_hub import try_to_load_from_cache
        for k, v in KOKORO_VOICES.items():
            is_cached = try_to_load_from_cache("hexgrad/Kokoro-82M", f"voices/{k}.pt")
            is_local = (
                os.path.exists(f"voices/{k}.pt")
                or os.path.exists(os.path.join(tts_dir, "voices", f"{k}.pt"))
            )
            result[k] = f"{v} ☁️" if (not is_cached and not is_local) else v
    except Exception:
        result = KOKORO_VOICES.copy()

    try:
        from .voice_manager import KokoroVoiceManager
        result.update(KokoroVoiceManager.get_custom_voice_dict())
    except Exception as _cve:
        logger.debug("KOKORO", f"Notice checking custom Kokoro voices: {_cve}")

    return result

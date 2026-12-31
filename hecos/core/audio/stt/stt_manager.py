"""
MODULE: STT Manager - Hecos
DESCRIPTION: Unified Speech-to-Text router shared by desktop continuous/PTT
             listening and WebUI audio transcription endpoints.
"""
from __future__ import annotations

import io
import re
import threading
import time
from typing import Any, Dict, Optional, Tuple

from hecos.core.audio.stt.whisper_local_engine import (
    get_whisper_status,
    preload_whisper_local,
    transcribe_with_whisper_local,
    unload as unload_whisper_local,
)
from hecos.core.audio.stt_language import resolve_stt_language
from hecos.core.logging import logger

_flac_patched = False
_stt_boot_lock = threading.Lock()
_stt_boot_started = False
_stt_bootstrap_state: Dict[str, Any] = {"state": "idle", "message": "", "error": "", "model_size": ""}


class SttPrivacyBlockedError(PermissionError):
    """Raised when Cloud STT is blocked by consent or Incognito privacy settings."""

    def __init__(self, message: str, *, reason: str = "consent_disabled"):
        super().__init__(message)
        self.reason = reason


class SttNotReadyError(RuntimeError):
    """Raised when local STT model is still downloading or not yet cached/ready."""

    def __init__(self, message: str, *, state: str = "downloading", model_size: str = "small",
                 task_id: Optional[str] = None, percent: float = 0.0):
        super().__init__(message)
        self.state = state
        self.model_size = model_size
        self.task_id = task_id
        self.percent = percent

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ready": False,
            "state": self.state,
            "model_size": self.model_size,
            "task_id": self.task_id,
            "percent": round(float(self.percent or 0.0), 1),
            "message": str(self),
        }


def _ensure_flac_patch() -> None:
    """Use soundfile instead of legacy flac-win32.exe for SpeechRecognition FLAC export."""
    global _flac_patched
    if _flac_patched:
        return
    try:
        import soundfile as sf
        import speech_recognition as sr

        def _custom_get_flac_data(self, convert_rate=None, convert_width=None):
            wav_data = self.get_wav_data(convert_rate, convert_width)
            data, samplerate = sf.read(io.BytesIO(wav_data))
            flac_io = io.BytesIO()
            sf.write(flac_io, data, samplerate, format="FLAC")
            return flac_io.getvalue()

        sr.AudioData.get_flac_data = _custom_get_flac_data
        _flac_patched = True
    except Exception:
        pass


def _normalize_command_text(raw_text: str) -> str:
    clean = (raw_text or "").strip()
    return re.sub(r"^(slash\s*|barra\s*|/\s*)", "/", clean, flags=re.IGNORECASE)


def _load_audio_cfg(audio_cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if isinstance(audio_cfg, dict) and audio_cfg:
        return audio_cfg
    try:
        from hecos.core.audio.device_manager import get_audio_config
        return get_audio_config() or {}
    except Exception:
        return {}


def transcribe_audio_data(
    audio_data: Any,
    requested_lang: Optional[str] = None,
    audio_cfg: Optional[Dict[str, Any]] = None,
    system_cfg: Optional[Dict[str, Any]] = None,
    recognizer: Any = None,
    session_id: Optional[str] = None,
) -> Tuple[str, str, str]:
    """
    Transcribe in-memory SpeechRecognition AudioData via active STT engine.
    Returns (normalized_text, resolved_locale, engine_used).
    """
    ac = _load_audio_cfg(audio_cfg)
    stt_lang, stt_src = resolve_stt_language(
        requested_lang=requested_lang,
        audio_cfg=ac,
        system_cfg=system_cfg,
    )
    engine = str(ac.get("stt_engine") or "whisper_local").strip().lower()
    if engine not in ("whisper_local", "google"):
        engine = "whisper_local"

    logger.debug("VOICE", f"[STT] Engine selected='{engine}', lang='{stt_lang}', source='{stt_src}'")

    if engine == "google":
        cloud_allowed = bool(ac.get("stt_allow_cloud", False))
        allow_cloud_in_incognito = bool(ac.get("stt_allow_cloud_in_incognito", False))
        if not cloud_allowed:
            logger.warning("VOICE", "[STT] Blocked Google Cloud STT (privacy consent disabled).")
            raise SttPrivacyBlockedError(
                "Cloud STT (Google Web Speech) is blocked by privacy settings: enable 'Allow Cloud Speech Recognition (Google)' in Voice settings or switch to Whisper Local.",
                reason="consent_disabled",
            )
        incognito_active = False
        try:
            from hecos.core.privacy import privacy_manager
            incognito_active = bool(privacy_manager.is_session_incognito(session_id))
        except Exception:
            pass
        if incognito_active and not allow_cloud_in_incognito:
            logger.warning("VOICE", "[STT] Blocked Google Cloud STT (Incognito active and override disabled).")
            raise SttPrivacyBlockedError(
                "Cloud STT (Google Web Speech) is blocked in Incognito mode for privacy: enable 'Allow Cloud STT in Incognito' in Voice settings or switch to Whisper Local.",
                reason="incognito",
            )

        import speech_recognition as sr
        _ensure_flac_patch()
        rec = recognizer or sr.Recognizer()
        if not getattr(rec, "operation_timeout", None):
            rec.operation_timeout = 8.0
        logger.info("VOICE", f"[STT] Google Cloud Speech transcribing (lang={stt_lang}, src={stt_src})")
        try:
            raw_text = rec.recognize_google(audio_data, language=stt_lang, show_all=False)
        except sr.UnknownValueError:
            logger.debug("VOICE", f"[STT] Google Speech did not understand audio (lang={stt_lang}).")
            return "", stt_lang, "google"
        except (sr.RequestError, OSError, TimeoutError) as net_err:
            logger.warning("VOICE", f"[STT] Google Cloud STT unreachable (no internet?): {net_err}")
            # Auto-fallback to already-cached local Whisper when offline (never triggers download)
            whisper_cfg = ac.get("stt_whisper") if isinstance(ac.get("stt_whisper"), dict) else {}
            w_size = str(whisper_cfg.get("model_size") or "small").strip().lower() or "small"
            w_info = get_whisper_status(model_size=w_size)
            if w_info.get("model_cached") or w_info.get("loaded"):
                logger.info("VOICE", f"[STT] Offline fallback -> Local Whisper ({w_size})")
                try:
                    from hecos.modules.web_ui.server import get_state_manager
                    sm = get_state_manager()
                    if sm is not None:
                        sm.add_event("stt_notice", {
                            "level": "warning",
                            "engine": "whisper_local",
                            "message": f"Google STT offline — using local Whisper ({w_size})",
                        })
                except Exception:
                    pass
                raw_text = transcribe_with_whisper_local(audio_data, stt_lang, whisper_cfg=whisper_cfg)
                return _normalize_command_text(raw_text), stt_lang, "whisper_local"
            raise ConnectionError(f"Google STT offline (no internet connection): {net_err}") from net_err
        return _normalize_command_text(raw_text), stt_lang, "google"

    whisper_cfg = ac.get("stt_whisper") if isinstance(ac.get("stt_whisper"), dict) else {}
    logger.info("VOICE", f"[STT] Local Whisper transcribing (lang={stt_lang}, src={stt_src}, model={whisper_cfg.get('model_size', 'small')}, quality={whisper_cfg.get('quality_profile', 'balanced')})")
    raw_text = transcribe_with_whisper_local(audio_data, stt_lang, whisper_cfg=whisper_cfg)
    logger.debug("VOICE", f"[STT] Local Whisper returned {len(raw_text)} chars")
    return _normalize_command_text(raw_text), stt_lang, "whisper_local"


def transcribe_wav_file(
    wav_path: str,
    requested_lang: Optional[str] = None,
    audio_cfg: Optional[Dict[str, Any]] = None,
    system_cfg: Optional[Dict[str, Any]] = None,
    session_id: Optional[str] = None,
) -> Tuple[str, str, str]:
    """Record AudioData from a WAV file path and transcribe via active STT engine."""
    import speech_recognition as sr
    _ensure_flac_patch()
    recognizer = sr.Recognizer()
    with sr.AudioFile(wav_path) as source:
        audio_data = recognizer.record(source)
    return transcribe_audio_data(
        audio_data,
        requested_lang=requested_lang,
        audio_cfg=audio_cfg,
        system_cfg=system_cfg,
        session_id=session_id,
    )


def _get_active_stt_task_dict(model_size: str) -> Optional[Dict[str, Any]]:
    try:
        from hecos.core.progress import progress
        task = progress.get_task(f"stt_whisper_{model_size}")
        if task is not None:
            return task.to_dict()
    except Exception:
        pass
    return None


def get_stt_status(audio_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Return full STT readiness & runtime diagnostics for WebUI badges and pre-flight checks."""
    ac = _load_audio_cfg(audio_cfg)
    active_engine = str(ac.get("stt_engine") or "whisper_local").strip().lower()
    wcfg = ac.get("stt_whisper") if isinstance(ac.get("stt_whisper"), dict) else {}
    model_size = str(wcfg.get("model_size") or "small").strip().lower() or "small"
    whisper_info = get_whisper_status(model_size=model_size)
    norm_size = whisper_info.get("model_size") or model_size
    active_task = _get_active_stt_task_dict(norm_size)
    task_running = bool(active_task and active_task.get("state") in ("pending", "running"))
    boot_running = _stt_bootstrap_state.get("state") == "running" and (
        not _stt_bootstrap_state.get("model_size") or _stt_bootstrap_state.get("model_size") == norm_size
    )
    is_downloading = task_running or (boot_running and not bool(whisper_info.get("model_cached")))
    is_ready = True if active_engine == "google" else (
        not is_downloading and (bool(whisper_info.get("loaded")) or bool(whisper_info.get("model_cached")))
    )
    incognito_active = False
    try:
        from hecos.core.privacy import privacy_manager
        incognito_active = bool(privacy_manager.is_incognito())
    except Exception:
        pass
    cloud_allowed = bool(ac.get("stt_allow_cloud", False))
    cloud_allowed_in_incognito = bool(ac.get("stt_allow_cloud_in_incognito", False))
    return {
        "ok": True,
        "ready": is_ready,
        "downloading": is_downloading,
        "active_engine": active_engine,
        "autostart": bool(wcfg.get("autostart", True)),
        "cloud_allowed": cloud_allowed,
        "cloud_allowed_in_incognito": cloud_allowed_in_incognito,
        "incognito_active": incognito_active,
        "cloud_effective_allowed": cloud_allowed and (not incognito_active or cloud_allowed_in_incognito),
        "google_available": True,
        "whisper_local_available": whisper_info["faster_whisper_installed"] or whisper_info["transformers_installed"],
        "whisper": whisper_info,
        "bootstrap": dict(_stt_bootstrap_state),
        "task": active_task,
    }


def check_stt_ready(
    audio_cfg: Optional[Dict[str, Any]] = None,
    auto_trigger_download: bool = False,
) -> Dict[str, Any]:
    """
    Fast non-blocking check whether active STT engine can transcribe right now.
    If local Whisper is downloading or not yet cached on disk, returns ready=False
    (and optionally triggers background download when not already running).
    """
    status = get_stt_status(audio_cfg)
    if status["ready"]:
        return status

    w_info = status.get("whisper") or {}
    model_size = str(w_info.get("model_size") or "small")
    task = status.get("task") or {}
    pct = float(task.get("percent") or 0.0)
    task_id = task.get("id") or f"stt_whisper_{model_size}"

    if not status["downloading"] and auto_trigger_download:
        ac = _load_audio_cfg(audio_cfg)
        wcfg = ac.get("stt_whisper") if isinstance(ac.get("stt_whisper"), dict) else {}
        threading.Thread(
            target=preload_local_stt,
            args=(dict(wcfg),),
            daemon=True,
            name=f"hecos-stt-ondemand-{model_size}",
        ).start()
        return {
            "ready": False,
            "state": "starting_download",
            "model_size": model_size,
            "task_id": task_id,
            "percent": 0.0,
            "message": f"Whisper model '{model_size}' is not downloaded yet. Starting download in background...",
        }

    state = "downloading" if status["downloading"] else "not_cached"
    pct_str = f" ({pct:.0f}%)" if pct > 0 else ""
    msg = (
        f"Whisper model '{model_size}' is currently downloading/loading{pct_str}. Please wait until it completes."
        if status["downloading"]
        else f"Whisper model '{model_size}' is not downloaded yet."
    )
    return {
        "ready": False,
        "state": state,
        "model_size": model_size,
        "task_id": task_id,
        "percent": round(pct, 1),
        "message": msg,
    }


def preload_local_stt(whisper_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Install dependencies if missing, download configured Whisper model, and load into memory."""
    if whisper_cfg is None:
        ac = _load_audio_cfg(None)
        whisper_cfg = ac.get("stt_whisper") if isinstance(ac.get("stt_whisper"), dict) else {}
    model_size = str((whisper_cfg or {}).get("model_size") or "small").strip().lower() or "small"
    try:
        from hecos.setup.setup_stt import download_whisper_stt_engine
        _stt_bootstrap_state.update({
            "state": "running",
            "model_size": model_size,
            "message": f"Preparing Whisper '{model_size}'...",
            "error": "",
        })
        res = download_whisper_stt_engine(whisper_cfg, preload_to_memory=True)
        _stt_bootstrap_state.update({"state": "ready", "model_size": model_size, "message": "", "error": ""})
        return res
    except Exception as exc:
        _stt_bootstrap_state.update({"state": "error", "model_size": model_size, "message": "", "error": str(exc)})
        raise


def preload_configured_stt(delay: float = 3.0, force: bool = False) -> None:
    """
    Boot / config-change background orchestrator for Whisper Local STT.
    When `stt_engine == 'whisper_local'` and `stt_whisper.autostart` is True,
    installs any missing dependencies, downloads the configured model (`small` by default)
    on first boot, and loads it into memory/VRAM without blocking startup.
    """
    global _stt_boot_started
    with _stt_boot_lock:
        if _stt_boot_started and not force:
            return
        _stt_boot_started = True

    def _worker():
        if delay > 0:
            time.sleep(delay)
        try:
            ac = _load_audio_cfg(None)
            engine = str(ac.get("stt_engine") or "whisper_local").strip().lower()
            if engine != "whisper_local":
                return
            wcfg = ac.get("stt_whisper") if isinstance(ac.get("stt_whisper"), dict) else {}
            if not bool(wcfg.get("autostart", True)):
                return
            logger.info("VOICE", f"[STT-BOOT] Preparing local Whisper model '{wcfg.get('model_size', 'small')}' in background...")
            preload_local_stt(wcfg)
            logger.info("VOICE", f"[STT-BOOT] Local Whisper '{wcfg.get('model_size', 'small')}' is ready.")
        except Exception as exc:
            logger.warning("VOICE", f"[STT-BOOT] Local Whisper background setup notice: {exc}", exc_info=True)

    threading.Thread(target=_worker, daemon=True, name="hecos-stt-bootstrap").start()


def unload_local_stt() -> None:
    unload_whisper_local()
    _stt_bootstrap_state.update({"state": "idle", "message": "", "error": ""})

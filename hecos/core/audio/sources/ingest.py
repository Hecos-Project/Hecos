"""
hecos/core/audio/sources/ingest.py
Unified ingest pipeline routing audio OR pre-transcribed text from ANY source
(Phone/Browser Web Satellite, Smartwatch shortcut, ESP32, Webhook, BT device)
through the shared AudioPerceptionService (Wake Words, Alert Keywords, Echo Guard, Journal).
"""
from __future__ import annotations

import hmac
import os
import shutil
import subprocess
import tempfile
from typing import Any, Dict, Optional, Tuple

from hecos.core.audio.sources.registry import _sanitize_source_id, get_sources_registry
from hecos.core.logging import logger


def _verify_token(policy: Dict[str, Any], provided_token: str) -> bool:
    expected = str(policy.get("token") or "").strip()
    if not expected:
        return True
    if not provided_token:
        return False
    return hmac.compare_digest(expected, str(provided_token).strip())


def _build_scoped_audio_cfg(base_cfg: Dict[str, Any], policy: Dict[str, Any]) -> Dict[str, Any]:
    """Apply per-device permissions (wake word, alerts, vision sharing) without mutating global config."""
    scoped = dict(base_cfg or {})
    ap = dict(scoped.get("ambient_perception") or {})
    if not policy.get("allow_wake_word", True):
        ap["wake_words_enabled"] = False
    if not policy.get("allow_alerts", True):
        # Empty custom CSV isn't enough because presets auto-resolve; use explicit sentinel flag
        ap["disable_alerts"] = True
    if not policy.get("share_with_vision", True):
        ap["share_with_vision"] = False
    scoped["ambient_perception"] = ap
    return scoped


def _emit_voice_detected(text: str, source_id: str, source_label: str) -> None:
    """Push `voice_detected` SSE with `standalone: True` so Chat UI dispatches to the AI backend."""
    try:
        from hecos.modules.web_ui.server import get_state_manager
        sm = get_state_manager()
        if sm is not None:
            sm.add_event("voice_detected", {
                "text": text,
                "source_id": source_id,
                "source_label": source_label,
                "standalone": True,
            })
    except Exception as exc:
        logger.debug(f"[AUDIO:SOURCES] Failed emitting voice_detected SSE: {exc}")


def _ensure_wav_for_stt(src_path: str, suffix: str) -> Tuple[str, Optional[str]]:
    """
    Ensure audio file is WAV/FLAC/AIFF readable by `speech_recognition.AudioFile`.
    Returns `(path_to_read, extra_tmp_path_to_cleanup)`.
    """
    ext = str(suffix or ".wav").lower()
    if ext in (".wav", ".flac", ".aiff", ".aif"):
        return src_path, None

    # First try soundfile (handles OGG/Vorbis/Opus/etc. without external binaries)
    try:
        import soundfile as sf  # type: ignore
        data, sr_rate = sf.read(src_path, dtype="int16")
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as out_f:
            out_path = out_f.name
        sf.write(out_path, data, sr_rate, subtype="PCM_16", format="WAV")
        return out_path, out_path
    except Exception:
        pass

    # Fallback to ffmpeg if available on PATH (handles M4A/MP3/WebM)
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as out_f:
            out_path = out_f.name
        try:
            proc = subprocess.run(
                [ffmpeg_bin, "-y", "-i", src_path, "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", out_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=20,
                check=False,
            )
            if proc.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 44:
                return out_path, out_path
            try:
                os.remove(out_path)
            except OSError:
                pass
        except Exception:
            try:
                if os.path.exists(out_path):
                    os.remove(out_path)
            except OSError:
                pass

    raise ValueError(
        f"Unsupported audio format '{ext}' for STT — send WAV/FLAC/AIFF or install ffmpeg."
    )


def ingest_source_capture(
    *,
    source_id: str,
    source_label: str = "",
    source_kind: str = "web_satellite",
    transcript: str = "",
    wav_bytes: Optional[bytes] = None,
    wav_suffix: str = ".wav",
    language: str = "",
    token: str = "",
    is_ptt: bool = False,
    emit_chat_sse: bool = True,
) -> Dict[str, Any]:
    """
    Validate permissions, transcribe audio if needed, and route through AudioPerceptionService.
    Returns structured decision payload including `decision`, `text`, `transcript`, `reason`, `source_id`.
    """
    reg = get_sources_registry()
    sid = _sanitize_source_id(source_id or "remote_device")
    policy = reg.get_device_policy(sid)
    eff_label = str(source_label or policy.get("name") or sid).strip()[:64]

    if not policy.get("enabled", True):
        return {"ok": False, "error": f"Audio source '{sid}' is disabled.", "status_code": 403}
    if not _verify_token(policy, token):
        return {"ok": False, "error": f"Invalid or missing token for source '{sid}'.", "status_code": 401}
    if reg.is_disconnect_pending(sid):
        reg.heartbeat(sid, name=eff_label, kind=str(policy.get("kind") or source_kind))
        return {"ok": True, "source_id": sid, "disconnect": True, "decision": "ignore", "reason": "remote_disconnect", "transcript": "", "text": ""}

    reg.mark_seen(sid, name=eff_label, kind=str(policy.get("kind") or source_kind), is_event=False)

    from hecos.core.audio.device_manager import get_audio_config
    from hecos.core.audio.perception import get_audio_perception

    base_cfg = dict(get_audio_config() or {})
    scoped_cfg = _build_scoped_audio_cfg(base_cfg, policy)
    ap_svc = get_audio_perception()

    clean_text = str(transcript or "").strip()
    ac_info: Optional[Dict[str, Any]] = None
    stt_lang = language or ""
    stt_engine = "text_ingest"

    if wav_bytes and not clean_text:
        tmp_path = ""
        converted_path: Optional[str] = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=wav_suffix or ".wav") as tf:
                tf.write(wav_bytes)
                tmp_path = tf.name

            stt_path, converted_path = _ensure_wav_for_stt(tmp_path, wav_suffix or ".wav")

            from hecos.core.audio.stt import transcribe_wav_file
            clean_text, stt_lang, stt_engine = transcribe_wav_file(
                stt_path,
                requested_lang=language or None,
                audio_cfg=scoped_cfg,
            )
            ac_info = {
                "kind": "speech",
                "vad_prob": None,
                "vad_used": False,
                "rms": 0.0,
                "duration_sec": 0.0,
                "source_id": sid,
                "source_label": eff_label,
            }
        except ValueError as ve:
            return {"ok": False, "error": str(ve), "status_code": 415}
        except PermissionError as pe:
            return {"ok": False, "error": str(pe), "status_code": 403}
        except Exception as exc:
            logger.warning(f"[AUDIO:SOURCES] STT error on source '{sid}': {exc}")
            return {"ok": False, "error": str(exc), "status_code": 500}
        finally:
            for p in (converted_path, tmp_path):
                if p and os.path.exists(p):
                    try:
                        os.remove(p)
                    except OSError:
                        pass
    else:
        ac_info = {
            "kind": "speech",
            "vad_prob": None,
            "vad_used": False,
            "rms": 0.0,
            "duration_sec": 0.0,
            "source_id": sid,
            "source_label": eff_label,
        }

    if not clean_text:
        return {
            "ok": True,
            "source_id": sid,
            "source_label": eff_label,
            "decision": "ignore",
            "reason": "empty_transcript",
            "transcript": "",
            "text": "",
            "engine": stt_engine,
        }

    verdict = ap_svc.route_capture(
        transcript=clean_text,
        acoustics=ac_info,
        is_ptt=is_ptt,
        audio_cfg=scoped_cfg,
    )
    reg.mark_seen(sid, name=eff_label, kind=str(policy.get("kind") or source_kind), is_event=True)

    reply_text = str(verdict.get("text") or "").strip()
    if emit_chat_sse and verdict.get("decision") == "chat_reply" and reply_text:
        _emit_voice_detected(reply_text, sid, eff_label)

    logger.info(
        f"[AUDIO:SOURCES] Ingest '{eff_label}' ({sid}) -> {verdict.get('decision')} "
        f"({verdict.get('reason')}) text={clean_text!r}"
    )
    return {
        "ok": True,
        "source_id": sid,
        "source_label": eff_label,
        "language": stt_lang,
        "engine": stt_engine,
        **verdict,
    }

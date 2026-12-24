"""
hecos/core/audio/sources/output_router.py
Audio Output Routing for remote satellites (Phone / Tablet / Browser / Webhook):
  - 'both'      (default for remote satellites): plays on BOTH satellite AND Server speakers
  - 'satellite'                                : plays ONLY on the satellite
  - 'server'    (default for local server mics): plays ONLY on Server speakers
  - 'silent'                                   : no spoken output (text/toast/presenter only)

Reuses TTSManager.generate_wav() (which already uses TTSCache) and stores short-lived
clips in memory (TTL 120s, max 40 items) so zero stray files accumulate on disk.
"""
from __future__ import annotations

import os
import tempfile
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger

VALID_AUDIO_OUTPUTS = ("both", "satellite", "server", "silent")
DEFAULT_REMOTE_AUDIO_OUTPUT = "both"

_SOUNDS_DIR = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "assets", "sounds")
)
_CLIP_TTL_SEC = 120.0
_MAX_CLIPS = 40

_clips_lock = threading.RLock()
# clip_id -> (wav_bytes, expires_at_ts, mime_type)
_clips: Dict[str, Tuple[bytes, float, str]] = {}


def normalize_audio_output(raw: Any, *, default: str = DEFAULT_REMOTE_AUDIO_OUTPUT) -> str:
    val = str(raw or "").strip().lower()
    return val if val in VALID_AUDIO_OUTPUTS else default


def _prune_clips(now_ts: float) -> None:
    expired = [cid for cid, (_, exp, _) in _clips.items() if exp <= now_ts]
    for cid in expired:
        _clips.pop(cid, None)
    while len(_clips) > _MAX_CLIPS:
        oldest = min(_clips.items(), key=lambda kv: kv[1][1])[0]
        _clips.pop(oldest, None)


def store_clip_bytes(wav_bytes: bytes, mime_type: str = "audio/wav") -> str:
    """Store synthesized audio bytes briefly in RAM and return the public clip ID."""
    clip_id = uuid.uuid4().hex[:16]
    now = time.time()
    with _clips_lock:
        _prune_clips(now)
        _clips[clip_id] = (wav_bytes, now + _CLIP_TTL_SEC, mime_type)
    return clip_id


def get_clip(clip_id: str) -> Optional[Tuple[bytes, str]]:
    """Fetch a stored temporary audio clip if it has not expired."""
    cid = str(clip_id or "").strip()
    if not cid:
        return None
    now = time.time()
    with _clips_lock:
        _prune_clips(now)
        item = _clips.get(cid)
        if not item:
            return None
        data, exp, mime = item
        if exp <= now:
            _clips.pop(cid, None)
            return None
        return data, mime


def get_chime_path(filename: str) -> Optional[str]:
    clean = os.path.basename(str(filename or "").strip())
    if not clean or not clean.lower().endswith(".wav"):
        return None
    full = os.path.normpath(os.path.join(_SOUNDS_DIR, clean))
    if not full.startswith(_SOUNDS_DIR) or not os.path.isfile(full):
        return None
    return full


def get_chime_url(filename: str) -> str:
    clean = os.path.basename(str(filename or "").strip())
    if not get_chime_path(clean):
        return ""
    return f"/api/audio/sources/chime/{clean}"


def synthesize_clip_url(text: str, *, session_overrides: Optional[Dict[str, Any]] = None) -> Tuple[str, str]:
    """
    Generate a WAV clip via TTSManager.generate_wav() (cache-accelerated!) and return
    `(clip_id, relative_audio_url)`. Automatically retries with system default (e.g. Piper)
    if a preset-specific voice engine fails.
    """
    clean_text = str(text or "").strip()
    if not clean_text:
        return "", ""
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tf:
            tmp_path = tf.name
        from hecos.core.audio.tts_manager import TTSManager
        ok = False
        if session_overrides:
            try:
                ok = TTSManager.generate_wav(clean_text, tmp_path, session_overrides=session_overrides)
            except Exception as _pe:
                logger.warning(f"[AUDIO:ROUTER] Preset voice synthesis failed ({_pe}) — falling back to system default.")
                ok = False
        if not ok or not os.path.exists(tmp_path) or os.path.getsize(tmp_path) <= 44:
            ok = TTSManager.generate_wav(clean_text, tmp_path)
        if not ok or not os.path.exists(tmp_path) or os.path.getsize(tmp_path) <= 44:
            return "", ""
        with open(tmp_path, "rb") as rf:
            raw = rf.read()
        clip_id = store_clip_bytes(raw, "audio/wav")
        return clip_id, f"/api/audio/sources/tts/{clip_id}"
    except Exception as exc:
        logger.warning(f"[AUDIO:ROUTER] synthesize_clip_url failed: {exc}")
        return "", ""
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _is_voice_tts_enabled() -> bool:
    try:
        from hecos.core.audio.device_manager import get_audio_config
        return bool((get_audio_config() or {}).get("voice_status", True))
    except Exception:
        return True


def _play_chime_on_server_async(chime_name: str) -> None:
    full = get_chime_path(chime_name)
    if not full:
        return

    def _run() -> None:
        try:
            import winsound
            winsound.PlaySound(full, winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception as exc:
            logger.debug(f"[AUDIO:ROUTER] Server chime skipped: {exc}")

    threading.Thread(target=_run, daemon=True, name="hecos-srv-chime").start()


def _speak_on_server_async(text: str, *, session_overrides: Optional[Dict[str, Any]] = None) -> None:
    clean = str(text or "").strip()
    if not clean:
        return

    def _run() -> None:
        try:
            from hecos.core.audio import voice
            if session_overrides:
                try:
                    voice.speak(clean, session_overrides=session_overrides)
                    return
                except Exception as _pe:
                    logger.warning(f"[AUDIO:ROUTER] Preset server TTS failed ({_pe}) — falling back to system default.")
            voice.speak(clean)
        except Exception as exc:
            logger.warning(f"[AUDIO:ROUTER] Server TTS error: {exc}")

    threading.Thread(target=_run, daemon=True, name="hecos-srv-tts").start()


def emit_satellite_audio_event(
    *,
    target_source_id: str,
    audio_url: str = "",
    chime_url: str = "",
    text: str = "",
    source_label: str = "",
    clip_id: str = "",
    origin: str = "alias",
) -> bool:
    """Push `satellite_audio_play` SSE so the matching remote browser/phone plays audio."""
    if not audio_url and not chime_url:
        return False
    try:
        from hecos.modules.web_ui.server import get_state_manager
        sm = get_state_manager()
        if sm is None:
            return False
        sm.add_event(
            "satellite_audio_play",
            {
                "target_source_id": str(target_source_id or "*"),
                "audio_url": str(audio_url or ""),
                "chime_url": str(chime_url or ""),
                "clip_id": str(clip_id or ""),
                "text": str(text or "")[:240],
                "source_label": str(source_label or ""),
                "origin": str(origin or "alias"),
                "ts": time.time(),
            },
        )
        return True
    except Exception as exc:
        logger.debug(f"[AUDIO:ROUTER] SSE emit failed: {exc}")
        return False


def get_online_satellite_targets(modes: Tuple[str, ...] = ("satellite", "both")) -> List[str]:
    """Return IDs of currently online remote satellites whose `audio_output` matches `modes`."""
    try:
        from hecos.core.audio.sources.registry import get_sources_registry
        reg = get_sources_registry()
        st = reg.get_status()
        targets: List[str] = []
        for d in st.get("remote_devices") or []:
            if not d.get("online"):
                continue
            sid = str(d.get("id") or "")
            if not sid or sid.startswith("local:"):
                continue
            if normalize_audio_output(d.get("audio_output"), default=DEFAULT_REMOTE_AUDIO_OUTPUT) in modes:
                targets.append(sid)
        return targets
    except Exception:
        return []


def resolve_target_audio_output(source_id: str) -> str:
    """Return effective output routing mode for `source_id` ('server' for local PC mics)."""
    sid = str(source_id or "local:default").strip()
    if not sid or sid.startswith("local:") or sid == "default":
        return "server"
    try:
        from hecos.core.audio.sources.registry import get_sources_registry
        policy = get_sources_registry().get_device_policy(sid)
        return normalize_audio_output(policy.get("audio_output"), default=DEFAULT_REMOTE_AUDIO_OUTPUT)
    except Exception:
        return DEFAULT_REMOTE_AUDIO_OUTPUT


def route_spoken_reply(
    text: str,
    *,
    target_source_id: str = "local:default",
    source_label: str = "",
    chime_name: str = "",
    force_speak: bool = False,
    origin: str = "alias",
    voice_preset: str = "active",
    session_overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Route a spoken reply (and optional chime) according to the originating device's
    `audio_output` policy: 'both' (default remote), 'satellite', 'server', or 'silent'.
    """
    clean_text = str(text or "").strip()
    sid = str(target_source_id or "local:default").strip()
    is_remote = bool(sid and not sid.startswith("local:") and sid != "default" and sid != "webui_test")
    mode = resolve_target_audio_output(sid) if is_remote else ("server" if sid != "webui_test" else "both")

    if not force_speak and not _is_voice_tts_enabled():
        return {"audio_output": mode, "audio_url": "", "chime_url": "", "clip_id": "", "played_on": [], "tts_muted": True}

    if mode == "silent":
        return {"audio_output": mode, "audio_url": "", "chime_url": "", "clip_id": "", "played_on": []}

    # If the local Server mic won the STT race ahead of an online satellite in the same room,
    # still deliver audio to any online satellite set to 'both' or 'satellite'!
    mirror_sat_ids: List[str] = []
    if not is_remote and sid != "webui_test":
        mirror_sat_ids = get_online_satellite_targets(("satellite", "both"))
        # If an online satellite explicitly requests 'satellite' only and no 'both' satellite exists,
        # keep playback focused on that satellite instead of speaking on the Server unexpectedly.
        if mirror_sat_ids:
            sat_modes = {resolve_target_audio_output(mid) for mid in mirror_sat_ids}
            if sat_modes == {"satellite"}:
                mode = "satellite"
            else:
                mode = "both"

    played_on: List[str] = []
    chime_url = get_chime_url(chime_name) if chime_name else ""
    clip_id = ""
    audio_url = ""

    # Resolve Global Preset voice overrides (e.g. Serena) unless caller passed explicit overrides.
    # Falls back cleanly to {} (audio.yaml / Piper default).
    eff_overrides = session_overrides
    voice_label = "explicit"
    if eff_overrides is None:
        try:
            from hecos.core.audio.sources.voice_resolver import resolve_voice_overrides
            eff_overrides, voice_label = resolve_voice_overrides(voice_preset)
        except Exception:
            eff_overrides, voice_label = {}, "system_default"

    # Server speakers playback
    if mode in ("server", "both"):
        if chime_name:
            _play_chime_on_server_async(chime_name)
        if clean_text:
            _speak_on_server_async(clean_text, session_overrides=eff_overrides or None)
        played_on.append("server")

    # Satellite playback (Phone / Tablet / Browser)
    target_sat_ids = [sid] if (is_remote and mode in ("satellite", "both")) else (mirror_sat_ids if mode in ("satellite", "both") else [])
    if target_sat_ids:
        # Record spoken reply in Echo Guard immediately so satellite/server don't self-trigger
        try:
            from hecos.core.audio.perception import get_audio_perception
            get_audio_perception().record_tts_text(clean_text)
        except Exception:
            pass
        if clean_text:
            clip_id, audio_url = synthesize_clip_url(clean_text, session_overrides=eff_overrides or None)
        emitted_any = False
        for tsid in target_sat_ids:
            if emit_satellite_audio_event(
                target_source_id=tsid,
                audio_url=audio_url,
                chime_url=chime_url,
                clip_id=clip_id,
                text=clean_text,
                source_label=source_label,
                origin=origin,
            ):
                emitted_any = True
        if emitted_any:
            played_on.append("satellite")
        logger.info(
            f"[AUDIO:ROUTER] Routed '{origin}' reply (mode={mode}, voice='{voice_label}', src={sid}) -> targets={target_sat_ids} "
            f"played_on={played_on} audio_url={audio_url or 'none'} chime_url={chime_url or 'none'}"
        )
    else:
        logger.info(
            f"[AUDIO:ROUTER] Routed '{origin}' reply (mode={mode}, voice='{voice_label}', src={sid}) -> played_on={played_on}"
        )

    return {
        "audio_output": mode,
        "voice_label": voice_label,
        "audio_url": audio_url,
        "chime_url": chime_url,
        "clip_id": clip_id,
        "played_on": played_on,
    }

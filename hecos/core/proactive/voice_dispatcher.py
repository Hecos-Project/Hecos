"""
hecos/core/proactive/voice_dispatcher.py
Dedicated voice synthesis and playback subsystem for Hecos Proactive Companion.
Synthesizes WAV speech ONCE via TTSManager (honoring active/dedicated Global Preset
voice overrides), enforces Incognito RAM-only storage, and routes playback to
Browser WebUI, Host PC Speakers, or Both.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import deque
from typing import Any, Deque, Dict, Optional

from hecos.core.constants import AUDIO_DIR
from hecos.core.logging import logger


def is_incognito() -> bool:
    try:
        from hecos.core.privacy import privacy_manager
        return bool(privacy_manager.is_incognito())
    except Exception:
        return False


def is_global_voice_enabled() -> bool:
    """Return True if the global sidebar/system Voice Output master toggle (`voice_status`) is ON.
    Matches normal chat (`routes_chat_tts.py`): when Voice Output is OFF, Proactive Companion
    must never synthesize or play TTS."""
    try:
        from hecos.modules.web_ui.server import get_state_manager
        sm = get_state_manager()
        if sm is not None and getattr(sm, "voice_status", None) is not None:
            return bool(sm.voice_status)
    except Exception:
        pass
    try:
        from hecos.core.audio.device_manager import get_audio_config
        acfg = get_audio_config()
        if isinstance(acfg, dict) and "voice_status" in acfg:
            return bool(acfg.get("voice_status", True))
    except Exception:
        pass
    return True


def extract_voice_session_overrides(merged_cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Build a TTSManager-compatible session_overrides dict from merged preset config."""
    ai = (merged_cfg or {}).get("ai", {}) or {}
    overrides: Dict[str, Any] = {}
    if ai.get("tts_engine"):
        overrides["tts_engine"] = ai["tts_engine"]
    if ai.get("tts_voice"):
        overrides["tts_voice"] = ai["tts_voice"]
    v_ov = ai.get("voice_overrides")
    if isinstance(v_ov, dict):
        overrides.update(v_ov)
    return overrides


class ProactiveVoiceDispatcher:
    """Handles TTS WAV synthesis, Incognito RAM clips, and sequential interruptible host speaker output."""

    _playback_lock = threading.Lock()
    _playback_cond = threading.Condition(_playback_lock)
    _playback_epoch: int = 0
    _active_procs: set = set()
    _active_workers: int = 0
    _pc_queue: Deque[Dict[str, Any]] = deque(maxlen=6)
    _pc_worker_started: bool = False

    @classmethod
    def is_playing(cls) -> bool:
        with cls._playback_lock:
            return cls._active_workers > 0 or len(cls._pc_queue) > 0

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._ram_audio_blobs: Dict[str, bytes] = {}

    def pop_ram_audio(self, clip_id: str) -> Optional[bytes]:
        """Return and remove an Incognito RAM-only WAV clip."""
        with self._lock:
            return self._ram_audio_blobs.pop(clip_id, None)

    @staticmethod
    def _set_backend_speaking(
        speaking: bool,
        *,
        session_id: str = "",
        persona_name: str = "",
        source: str = "companion",
    ) -> None:
        try:
            from hecos.modules.web_ui.server import get_state_manager
            sm = get_state_manager()
            if sm is None:
                return
            if speaking:
                sm.system_speaking = True
                if session_id:
                    sm.speaking_session_id = session_id
                if persona_name:
                    sm.speaking_persona = persona_name
                sm.speaking_source = source
            else:
                sm.system_speaking = False
                sm.speaking_session_id = None
                sm.speaking_persona = ""
                sm.speaking_source = ""
        except Exception:
            pass

    @classmethod
    def stop_active_playback(cls) -> int:
        """Stop any in-progress or queued Proactive Companion host speaker playback."""
        with cls._playback_cond:
            cls._playback_epoch += 1
            epoch = cls._playback_epoch
            cls._pc_queue.clear()
            procs = list(cls._active_procs)
            cls._active_procs.clear()
            cls._active_workers = 0
            cls._playback_cond.notify_all()
        ProactiveVoiceDispatcher._set_backend_speaking(False)
        try:
            import sounddevice as sd
            sd.stop()
        except Exception:
            pass
        if sys.platform == "win32":
            try:
                import winsound
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
        for proc in procs:
            try:
                proc.terminate()
            except Exception:
                pass
        return epoch

    @classmethod
    def _play_single_clip_sync(cls, item: Dict[str, Any]) -> None:
        """Play one queued WAV clip synchronously (interruptible via _playback_epoch)."""
        target_epoch = item["epoch"]
        file_path = item.get("file_path", "")
        wav_bytes = item.get("wav_bytes", b"")
        session_id = item.get("session_id", "")
        persona_name = item.get("persona_name", "")

        if target_epoch != cls._playback_epoch:
            return

        with cls._playback_lock:
            cls._active_workers = 1
        cls._set_backend_speaking(True, session_id=session_id, persona_name=persona_name, source="companion")
        try:
            try:
                import io
                import wave
                import numpy as np
                import sounddevice as sd

                src_ctx = wave.open(io.BytesIO(wav_bytes), "rb") if wav_bytes else wave.open(file_path, "rb")
                with src_ctx as wf:
                    sr = wf.getframerate()
                    ch = wf.getnchannels()
                    sw = wf.getsampwidth()
                    raw = wf.readframes(wf.getnframes())
                if not raw or target_epoch != cls._playback_epoch:
                    return
                dtype_map = {1: np.uint8, 2: np.int16, 4: np.int32}
                arr = np.frombuffer(raw, dtype=dtype_map.get(sw, np.int16))
                if ch > 1:
                    arr = arr.reshape(-1, ch)
                sd.play(arr, sr, blocking=False)
                while target_epoch == cls._playback_epoch:
                    try:
                        stream = sd.get_stream()
                        if stream is None or not stream.active:
                            break
                    except Exception:
                        break
                    time.sleep(0.08)
                if target_epoch != cls._playback_epoch:
                    try:
                        sd.stop()
                    except Exception:
                        pass
                return
            except Exception:
                pass

            if target_epoch != cls._playback_epoch:
                return

            try:
                if sys.platform == "win32":
                    import winsound
                    if file_path:
                        winsound.PlaySound(file_path, winsound.SND_FILENAME)
                    elif wav_bytes:
                        winsound.PlaySound(wav_bytes, winsound.SND_MEMORY)
                else:
                    cmd = None
                    if sys.platform == "darwin":
                        cmd = ["afplay", file_path]
                    else:
                        for tool in ("paplay", "aplay", "ffplay", "cvlc"):
                            if subprocess.run(["which", tool], capture_output=True).returncode == 0:
                                if tool == "ffplay":
                                    cmd = [tool, "-nodisp", "-autoexit", "-loglevel", "quiet", file_path]
                                elif tool == "cvlc":
                                    cmd = [tool, "--play-and-exit", file_path]
                                else:
                                    cmd = [tool, file_path]
                                break
                    if cmd and file_path:
                        proc = subprocess.Popen(cmd)
                        with cls._playback_lock:
                            cls._active_procs.add(proc)
                        try:
                            while proc.poll() is None:
                                if target_epoch != cls._playback_epoch:
                                    proc.terminate()
                                    break
                                time.sleep(0.08)
                        finally:
                            with cls._playback_lock:
                                cls._active_procs.discard(proc)
            except Exception as exc:
                logger.warning(f"[PROACTIVE:VOICE] Host speaker playback failed: {exc}")
        finally:
            more_queued = False
            with cls._playback_lock:
                cls._active_workers = 0
                more_queued = len(cls._pc_queue) > 0
            if not more_queued:
                cls._set_backend_speaking(False)
                try:
                    from hecos.core.audio.perception import get_audio_perception
                    get_audio_perception().mark_tts_finished()
                except Exception:
                    pass

    @classmethod
    def _is_user_ptt_active(cls) -> bool:
        try:
            from hecos.core.audio import ptt_bus
            return bool(ptt_bus.is_ptt_active())
        except Exception:
            return False

    @classmethod
    def _pc_worker_loop(cls) -> None:
        while True:
            with cls._playback_cond:
                while not cls._pc_queue:
                    cls._playback_cond.wait()
                item = cls._pc_queue.popleft()
            # Defer host-speaker playback while user is actively speaking into PTT
            was_ptt = False
            while item["epoch"] == cls._playback_epoch and cls._is_user_ptt_active():
                was_ptt = True
                time.sleep(0.15)
            # Small post-release grace period so STT finishes cleanly before speakers speak
            if was_ptt and item["epoch"] == cls._playback_epoch:
                time.sleep(1.2)
            if item["epoch"] != cls._playback_epoch:
                continue
            try:
                cls._play_single_clip_sync(item)
            except Exception as exc:
                logger.warning(f"[PROACTIVE:VOICE] Queue worker error: {exc}")
            # Brief natural breath between consecutive proactive clips
            if item["epoch"] == cls._playback_epoch:
                with cls._playback_lock:
                    has_more = len(cls._pc_queue) > 0
                if has_more:
                    time.sleep(0.22)

    @classmethod
    def _play_wav_interruptible(
        cls,
        *,
        file_path: str = "",
        wav_bytes: bytes = b"",
        epoch: Optional[int] = None,
        session_id: str = "",
        persona_name: str = "",
    ) -> None:
        """Enqueue WAV audio onto the sequential, Stop/ESC-interruptible PC speaker worker."""
        if not wav_bytes and (not file_path or not os.path.isfile(file_path)):
            return

        with cls._playback_cond:
            target_epoch = cls._playback_epoch if epoch is None else epoch
            if target_epoch != cls._playback_epoch:
                return
            cls._pc_queue.append({
                "file_path": file_path,
                "wav_bytes": wav_bytes,
                "epoch": target_epoch,
                "session_id": session_id,
                "persona_name": persona_name,
            })
            if not cls._pc_worker_started:
                cls._pc_worker_started = True
                threading.Thread(
                    target=cls._pc_worker_loop,
                    daemon=True,
                    name="ProactiveLocalAudioQueue",
                ).start()
            cls._playback_cond.notify_all()

    @staticmethod
    def play_wav_on_pc_speakers(file_path: str) -> None:
        """Play a WAV file directly on host OS speakers (interruptible via Stop/ESC)."""
        ProactiveVoiceDispatcher._play_wav_interruptible(file_path=file_path)

    @staticmethod
    def has_active_webui_clients() -> bool:
        """Return True if at least one browser SSE subscriber is currently attached."""
        try:
            from hecos.modules.web_ui.server import get_state_manager
            sm = get_state_manager()
            if sm is None:
                return False
            listeners = getattr(sm, "_listeners", None) or getattr(sm, "listeners", None)
            if isinstance(listeners, (list, set, dict)):
                return len(listeners) > 0
            return True
        except Exception:
            return False

    @staticmethod
    def _prune_old_clips(out_dir: str, keep_latest: int = 30) -> None:
        try:
            files = [os.path.join(out_dir, f) for f in os.listdir(out_dir) if f.endswith(".wav")]
            if len(files) <= keep_latest:
                return
            files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
            for old in files[keep_latest:]:
                try:
                    os.remove(old)
                except OSError:
                    pass
        except Exception:
            pass

    def synthesize_and_route(
        self,
        text: str,
        merged_cfg: Dict[str, Any],
        *,
        voice_output: str = "auto",
        is_interactive_test: bool = False,
        dry_run: bool = False,
        session_id: str = "",
        persona_name: str = "",
        force_speak: bool = False,
    ) -> tuple[str, bool]:
        """Synthesize speech ONCE and route playback. Returns (audio_url, auto_play_browser)."""
        if dry_run or not text:
            return "", False
        if not force_speak and not is_global_voice_enabled():
            logger.info("[PROACTIVE:VOICE] TTS skipped: global Voice Output (voice_status) is OFF.")
            return "", False

        overrides = extract_voice_session_overrides(merged_cfg)
        mode = str(voice_output or "auto").strip().lower()
        if mode not in ("auto", "browser", "pc_speakers", "both"):
            mode = "auto"

        want_pc_speakers = mode in ("pc_speakers", "both") or (
            mode == "auto" and not is_interactive_test and not self.has_active_webui_clients()
        )
        auto_play_browser = mode in ("browser", "both") or (mode == "auto" and not want_pc_speakers)

        audio_url = ""
        t_tts = time.perf_counter()
        incognito = is_incognito()
        logger.info(
            f"[PROACTIVE:VOICE] Synthesizing TTS (mode='{mode}', pc_speakers={want_pc_speakers}, "
            f"browser={auto_play_browser}, engine_override='{overrides.get('tts_engine') or '(default)'}', "
            f"incognito={incognito})"
        )

        try:
            from hecos.core.audio.tts_manager import TTSManager

            play_epoch = self.__class__._playback_epoch
            clip_id = f"cmp_{uuid.uuid4().hex[:10]}"
            if incognito:
                fd, tmp_wav = tempfile.mkstemp(prefix="hecos_cmp_", suffix=".wav")
                os.close(fd)
                try:
                    ok = TTSManager.generate_wav(text, tmp_wav, session_overrides=overrides or None, bypass_cache=True)
                    if play_epoch != self.__class__._playback_epoch:
                        logger.info("[PROACTIVE:VOICE] Synthesis cancelled by global Stop/ESC before playback.")
                        return "", False
                    if ok and os.path.isfile(tmp_wav):
                        with open(tmp_wav, "rb") as fh:
                            raw_bytes = fh.read()
                        with self._lock:
                            if len(self._ram_audio_blobs) > 12:
                                self._ram_audio_blobs.pop(next(iter(self._ram_audio_blobs)))
                            self._ram_audio_blobs[clip_id] = raw_bytes
                        audio_url = f"/api/ext/companion/audio/{clip_id}"
                        logger.info(
                            f"[PROACTIVE:VOICE] Incognito RAM WAV ready in {int((time.perf_counter()-t_tts)*1000)}ms "
                            f"({len(raw_bytes)} bytes) -> {audio_url}"
                        )
                        if want_pc_speakers:
                            self.__class__._play_wav_interruptible(
                                wav_bytes=raw_bytes,
                                epoch=play_epoch,
                                session_id=session_id,
                                persona_name=persona_name,
                            )
                finally:
                    if os.path.exists(tmp_wav):
                        try:
                            os.remove(tmp_wav)
                        except OSError:
                            pass
            else:
                out_dir = os.path.join(AUDIO_DIR, "companion")
                os.makedirs(out_dir, exist_ok=True)
                wav_path = os.path.join(out_dir, f"{clip_id}.wav")
                ok = TTSManager.generate_wav(text, wav_path, session_overrides=overrides or None)
                if play_epoch != self.__class__._playback_epoch:
                    logger.info("[PROACTIVE:VOICE] Synthesis cancelled by global Stop/ESC before playback.")
                    return "", False
                if ok and os.path.isfile(wav_path):
                    audio_url = f"/api/ext/companion/audio/{clip_id}"
                    wav_size = os.path.getsize(wav_path)
                    logger.info(
                        f"[PROACTIVE:VOICE] WAV ready in {int((time.perf_counter()-t_tts)*1000)}ms "
                        f"({wav_size} bytes, engine='{getattr(TTSManager, '_last_used_engine', 'unknown')}') -> {audio_url}"
                    )
                    self._prune_old_clips(out_dir, keep_latest=30)
                    if want_pc_speakers:
                        self.__class__._play_wav_interruptible(
                            file_path=wav_path,
                            epoch=play_epoch,
                            session_id=session_id,
                            persona_name=persona_name,
                        )
                elif want_pc_speakers and play_epoch == self.__class__._playback_epoch:
                    logger.warning("[PROACTIVE:VOICE] generate_wav failed; falling back to TTSManager.speak()")
                    threading.Thread(
                        target=lambda: TTSManager.speak(text, session_overrides=overrides or None),
                        daemon=True,
                        name="ProactiveLocalTTS",
                    ).start()
                else:
                    logger.warning("[PROACTIVE:VOICE] TTSManager.generate_wav returned False.")
        except Exception as exc:
            logger.error(f"[PROACTIVE:VOICE] Voice synthesis error: {exc}")

        return audio_url, bool(audio_url and auto_play_browser)

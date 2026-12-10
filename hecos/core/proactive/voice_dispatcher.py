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
from typing import Any, Dict, Optional

from hecos.core.constants import AUDIO_DIR
from hecos.core.logging import logger


def is_incognito() -> bool:
    try:
        from hecos.core.privacy import privacy_manager
        return bool(privacy_manager.is_incognito())
    except Exception:
        return False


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
    """Handles TTS WAV synthesis, Incognito RAM clips, and host speaker output."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._ram_audio_blobs: Dict[str, bytes] = {}

    def pop_ram_audio(self, clip_id: str) -> Optional[bytes]:
        """Return and remove an Incognito RAM-only WAV clip."""
        with self._lock:
            return self._ram_audio_blobs.pop(clip_id, None)

    @staticmethod
    def play_wav_on_pc_speakers(file_path: str) -> None:
        """Play a WAV file directly on host OS speakers in a non-blocking daemon thread."""
        if not file_path or not os.path.isfile(file_path):
            return

        def _worker():
            try:
                if sys.platform == "win32":
                    import winsound
                    winsound.PlaySound(file_path, winsound.SND_FILENAME)
                elif sys.platform == "darwin":
                    subprocess.run(["afplay", file_path], check=False)
                else:
                    for cmd in ("paplay", "aplay", "ffplay", "cvlc"):
                        if subprocess.run(["which", cmd], capture_output=True).returncode == 0:
                            if cmd == "ffplay":
                                subprocess.run([cmd, "-nodisp", "-autoexit", "-loglevel", "quiet", file_path], check=False)
                            elif cmd == "cvlc":
                                subprocess.run([cmd, "--play-and-exit", file_path], check=False)
                            else:
                                subprocess.run([cmd, file_path], check=False)
                            break
            except Exception as exc:
                logger.warning(f"[PROACTIVE:VOICE] Host speaker playback failed: {exc}")

        threading.Thread(target=_worker, daemon=True, name="ProactiveLocalAudio").start()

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
    ) -> tuple[str, bool]:
        """Synthesize speech ONCE and route playback. Returns (audio_url, auto_play_browser)."""
        if dry_run or not text:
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

            clip_id = f"cmp_{uuid.uuid4().hex[:10]}"
            if incognito:
                fd, tmp_wav = tempfile.mkstemp(prefix="hecos_cmp_", suffix=".wav")
                os.close(fd)
                try:
                    ok = TTSManager.generate_wav(text, tmp_wav, session_overrides=overrides or None, bypass_cache=True)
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
                        if want_pc_speakers and sys.platform == "win32":
                            def _play_mem(data_bytes=raw_bytes):
                                try:
                                    import winsound
                                    winsound.PlaySound(data_bytes, winsound.SND_MEMORY)
                                except Exception:
                                    pass
                            threading.Thread(target=_play_mem, daemon=True, name="ProactiveMemAudio").start()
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
                if ok and os.path.isfile(wav_path):
                    audio_url = f"/api/ext/companion/audio/{clip_id}"
                    wav_size = os.path.getsize(wav_path)
                    logger.info(
                        f"[PROACTIVE:VOICE] WAV ready in {int((time.perf_counter()-t_tts)*1000)}ms "
                        f"({wav_size} bytes, engine='{getattr(TTSManager, '_last_used_engine', 'unknown')}') -> {audio_url}"
                    )
                    self._prune_old_clips(out_dir, keep_latest=30)
                    if want_pc_speakers:
                        self.play_wav_on_pc_speakers(wav_path)
                elif want_pc_speakers:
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

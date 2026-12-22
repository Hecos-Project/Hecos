"""
MODULE: Piper TTS Daemon (JSON IPC Edition)
DESCRIPTION: Runs a permanent `piper.exe --json-input` subprocess in the background.
             Accepts JSON requests via stdin for both WebUI WAV synthesis and PC speaker
             streaming, avoiding reloading the ONNX model on every message.
"""
import os
import sys
import json
import time
import atexit
import subprocess
import threading
import wave
import uuid

from hecos.core.logging import logger
from hecos.core.audio.tts.base_engine import BaseTTSEngine
from hecos.core.audio.tts.process_registry import (
    register_tts_process,
    unregister_tts_process,
    reap_orphan_tts_processes,
    kill_process_tree_safe,
)

try:
    import sounddevice as sd
    SOUNDDEVICE_AVAILABLE = True
except ImportError:
    SOUNDDEVICE_AVAILABLE = False


from hecos.core.audio.tts.piper_daemon import (
    _PiperDaemonMixin,
    _get_project_root,
    _get_sample_rate,
)


class PiperEngine(BaseTTSEngine, _PiperDaemonMixin):
    def __init__(self):
        self._proc = None
        self._sample_rate = 22050
        self._lock = threading.Lock()
        self._ipc_lock = threading.Lock()
        self._cli_semaphore = threading.Semaphore(2)
        self._preload_lock = threading.Lock()
        self._is_preloading = False

        self._is_speaking = False
        self._stop_flag = False

        # Events and syncing
        self._synth_complete_event = threading.Event()
        self._ready_event = threading.Event()   # Fired when model finishes loading
        self._stderr_thread = None

        # Audio Config
        self._length_scale = 1.0
        self._noise_scale = 0.667
        self._noise_w = 0.8
        self._sentence_silence = 0.2
        self._daemon_model = None
        self._daemon_length_scale = None
        self._daemon_noise_scale = None
        self._daemon_noise_w = None
        self._daemon_sentence_silence = None

        atexit.register(self._atexit_stop)

    def _atexit_stop(self):
        try:
            self.unload()
        except Exception:
            pass

    def is_loaded(self) -> bool:
        return bool(self._proc is not None and self._proc.poll() is None and self._ready_event.is_set())

    def preload(self, delay: float = 1.0, blocking: bool = False):
        if self.is_loaded():
            return None
        if blocking:
            if delay > 0:
                time.sleep(delay)
            self._ensure_running()
            if self._proc is not None and self._proc.poll() is None:
                self._ready_event.wait(timeout=20.0)
            return None

        with self._preload_lock:
            if self._is_preloading:
                return None
            self._is_preloading = True

        def _bg():
            try:
                if delay > 0:
                    time.sleep(delay)
                self._ensure_running()
            finally:
                with self._preload_lock:
                    self._is_preloading = False

        t = threading.Thread(target=_bg, daemon=True, name="PiperDaemonPreload")
        t.start()
        return t

    def unload(self) -> bool:
        """Stops the persistent Piper IPC daemon process and frees its RAM."""
        self.stop()
        with self._lock:
            proc = self._proc
            self._proc = None
            self._ready_event.clear()
            self._daemon_model = None

        if proc is not None:
            pid = proc.pid
            logger.info("PIPER_DAEMON", f"Stopping Piper IPC daemon (PID {pid})...")
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            kill_process_tree_safe(pid)
            unregister_tts_process("piper", pid)
        return True

    def get_runtime_status(self) -> dict:
        params = self._resolve_piper_params(None)
        installed = os.path.isfile(params["piper_path"]) and os.path.isfile(params["model_path"])
        proc = self._proc
        alive = bool(proc is not None and proc.poll() is None)
        pid = proc.pid if alive else None
        ram_mb = 0.0
        if pid:
            try:
                import psutil
                if psutil.pid_exists(pid):
                    ram_mb = round(psutil.Process(pid).memory_info().rss / (1024 * 1024), 1)
            except Exception:
                pass

        if alive and self._ready_event.is_set():
            state = "online"
        elif alive or self._is_preloading:
            state = "starting"
        else:
            state = "offline"

        model_label = os.path.basename(self._daemon_model or params["model_path"])
        return {
            "status": state,
            "loaded": state == "online",
            "installed": installed,
            "mode": "daemon",
            "pid": pid,
            "port": None,
            "device": "CPU (ONNX)",
            "ram_mb": ram_mb,
            "vram_mb": 0.0,
            "model": model_label,
        }


    def generate_wav(self, text: str, filepath: str, session_overrides=None, **kwargs) -> bool:
        """
        Synthesizes audio to a WAV file. Uses the persistent in-RAM IPC daemon when
        parameters match global settings, falling back to capped CLI subprocesses for overrides.
        """
        if not text:
            return False

        clean = text.replace('"', "").replace('\n', " ").strip()
        if not clean:
            return False

        overrides = session_overrides or kwargs.get("session_overrides") or {}
        params = self._resolve_piper_params(overrides)

        piper_bin = params["piper_path"]
        model_file = params["model_path"]

        if not os.path.isfile(piper_bin) or not os.path.isfile(model_file):
            logger.error("PIPER_DAEMON", f"Missing piper binary ({piper_bin}) or model ({model_file})")
            return False

        os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)

        # Fast path: route through warm persistent IPC daemon
        if self._can_use_daemon_for(params):
            if self._synthesize_via_daemon(clean, filepath, timeout=params["timeout"], volume=params.get("volume", 1.0)):
                return True

        # Fallback path: one-shot CLI (capped by semaphore to prevent process storms)
        cmd = [
            piper_bin,
            "-m", model_file,
            "-f", filepath,
            "--length_scale", str(params["length_scale"]),
            "--noise_scale", str(params["noise_scale"]),
            "--noise_w", str(params["noise_w"]),
            "--sentence_silence", str(params["sentence_silence"]),
        ]

        logger.info(
            "PIPER_DAEMON",
            f"CLI synth (override): model={os.path.basename(model_file)}, len_scale={params['length_scale']}, "
            f"noise={params['noise_scale']}, noisew={params['noise_w']}, silence={params['sentence_silence']}"
        )

        kwargs_proc = {
            "stdin": subprocess.PIPE,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.PIPE,
            "cwd": os.path.dirname(piper_bin),
        }
        if sys.platform == "win32":
            kwargs_proc["creationflags"] = 0x08000000  # CREATE_NO_WINDOW

        with self._cli_semaphore:
            proc = None
            try:
                proc = subprocess.Popen(cmd, **kwargs_proc)
                _, err = proc.communicate(input=clean.encode("utf-8"), timeout=params["timeout"])
                if proc.returncode != 0:
                    err_msg = err.decode("utf-8", errors="ignore") if err else "Unknown error"
                    logger.error("PIPER_DAEMON", f"Piper CLI synthesis failed (RC={proc.returncode}): {err_msg}")
                    root = _get_project_root()
                    fallback_m = os.path.join(root, "bin", "piper", "it_IT-paola-medium.onnx")
                    if model_file != fallback_m and os.path.isfile(fallback_m):
                        logger.warning("PIPER_DAEMON", f"Retrying with fallback model: {fallback_m}")
                        cmd[2] = fallback_m
                        proc = subprocess.Popen(cmd, **kwargs_proc)
                        _, err = proc.communicate(input=clean.encode("utf-8"), timeout=params["timeout"])
                success = os.path.isfile(filepath) and os.path.getsize(filepath) > 44
                if success and params.get("volume") and abs(params["volume"] - 1.0) >= 0.01:
                    self._adjust_volume(filepath, params["volume"])
                return success
            except subprocess.TimeoutExpired:
                if proc:
                    proc.kill()
                logger.error("PIPER_DAEMON", f"Piper CLI synthesis timed out after {params['timeout']}s")
                return False
            except Exception as exc:
                logger.error("PIPER_DAEMON", f"Piper CLI synthesis error: {exc}")
                return False

    def generate_wav_chunked(self, text: str, filepath: str, progress_callback=None, on_chunk_ready=None, session_overrides=None, **kwargs) -> bool:
        """
        Generates WAV audio respecting speed and acoustic overrides, reporting progress and chunk events.
        """
        if not text:
            return False

        overrides = session_overrides or kwargs.get("session_overrides") or {}

        if progress_callback:
            try:
                progress_callback(0, 1)
            except Exception:
                pass

        success = self.generate_wav(text, filepath, session_overrides=overrides, **kwargs)

        if success:
            if progress_callback:
                try:
                    progress_callback(1, 1)
                except Exception:
                    pass
            if on_chunk_ready and os.path.exists(filepath):
                try:
                    with open(filepath, "rb") as _f:
                        _cb = _f.read()
                    on_chunk_ready(0, 1, filepath, _cb)
                except Exception:
                    pass
        return success

    def speak(self, text: str, state=None, _run_id=None, _timeout=0, _start=0, session_overrides=None, **kwargs):
        """
        Main PC TTS. Splits text into phrases, generates temp wav files
        respecting session_overrides (voice model, speed, noise, volume),
        and streams playback natively.
        """
        if not text:
            return

        overrides = session_overrides or kwargs.get("session_overrides") or {}
        params = self._resolve_piper_params(overrides)
        needs_daemon = self._can_use_daemon_for(params)

        if needs_daemon:
            self._ensure_running()
            if self._proc is None or self._proc.poll() is not None:
                needs_daemon = False

        clean = text.replace('"', "").replace("\n", " ").strip()
        if not clean:
            return

        from hecos.core.audio.device_manager import get_audio_config
        audio_cfg = get_audio_config()

        import re
        raw = re.split(r'(?<=[.!?…])\s+|(?<=[—\-]{2})\s*', clean)
        sentences = [r.strip() for r in raw if r.strip()]
        if not sentences:
            return

        logger.info(
            "PIPER_DAEMON",
            f"speak() starting: {len(sentences)} chunk(s), model={os.path.basename(params['model_path'])}, "
            f"mode={'daemon' if needs_daemon else 'cli_override'}",
        )

        self._is_speaking = True
        self._stop_flag = False
        if state:
            state.system_speaking = True

        def _should_stop():
            if self._stop_flag:
                return True
            if _run_id:
                try:
                    from hecos.modules.flows.engine import is_run_aborted
                    if is_run_aborted(_run_id):
                        return True
                except Exception:
                    pass
            if _timeout and _timeout > 0 and (time.time() - _start) > _timeout:
                return True
            return False

        if needs_daemon and not self._ready_event.wait(timeout=30.0):
            logger.warning("PIPER_DAEMON", "Piper daemon not ready within 30s — falling back to CLI override.")

        root = _get_project_root()
        temp_dir = os.path.join(root, "hecos", "media", "audio", "temp_tts")
        os.makedirs(temp_dir, exist_ok=True)

        try:
            for s in sentences:
                if _should_stop():
                    break

                uid = uuid.uuid4().hex[:8]
                tmp_wav = os.path.join(temp_dir, f"chunk_{uid}.wav")

                synthesized = self.generate_wav(s, tmp_wav, session_overrides=overrides)
                if _should_stop():
                    try:
                        if os.path.exists(tmp_wav):
                            os.remove(tmp_wav)
                    except Exception:
                        pass
                    break

                if not synthesized:
                    logger.error("PIPER_DAEMON", "Timeout or failure waiting for TTS chunk synthesis.")
                    continue

                if SOUNDDEVICE_AVAILABLE and os.path.exists(tmp_wav) and os.path.getsize(tmp_wav) > 44:
                    try:
                        with wave.open(tmp_wav, "rb") as wf:
                            frames = wf.readframes(wf.getnframes())
                            import numpy as np
                            pcm = np.frombuffer(frames, dtype="int16")
                            vol = float(audio_cfg.get("volume", 1.0) or 1.0)
                            pcm_f = pcm.astype("float32") / 32768.0
                            if abs(vol - 1.0) >= 0.01:
                                pcm_f = np.clip(pcm_f * vol, -1.0, 1.0)
                            sd.play(pcm_f, samplerate=wf.getframerate())
                            duration = len(pcm) / wf.getframerate()
                            end_time = time.time() + duration
                            while time.time() < end_time:
                                if _should_stop():
                                    sd.stop()
                                    break
                                time.sleep(0.05)
                    except EOFError:
                        logger.error("PIPER_DAEMON", "EOFError: generated wav file is empty or corrupted.")
                    except Exception as e:
                        import traceback
                        logger.error("PIPER_DAEMON", f"Playback chunk error: {repr(e)}\n{traceback.format_exc()}")
                elif not os.path.exists(tmp_wav) or os.path.getsize(tmp_wav) <= 44:
                    logger.error("PIPER_DAEMON", "Generated wav file is missing or too small (empty).")

                try:
                    if os.path.exists(tmp_wav):
                        os.remove(tmp_wav)
                except Exception:
                    pass

        except Exception as e:
            logger.error("PIPER_DAEMON", f"speak error: {e}")
        finally:
            self._is_speaking = False
            if state:
                state.system_speaking = False

    def stop(self):
        logger.debug("PIPER_DAEMON", "Stopping TTS.")
        self._stop_flag = True
        self._is_speaking = False
        if SOUNDDEVICE_AVAILABLE:
            try:
                sd.stop()
            except Exception:
                pass
        try:
            import winsound as ws
            ws.PlaySound(None, ws.SND_PURGE)
        except Exception:
            pass

    def get_available_voices(self) -> dict:
        """
        Returns available Piper voices based on downloaded .onnx models.
        """
        root = _get_project_root()
        piper_dir = os.path.join(root, "bin", "piper")
        if not os.path.exists(piper_dir):
            return {}

        import glob
        models = glob.glob(os.path.join(piper_dir, "*.onnx"))
        voices = {}
        for m in models:
            basename = os.path.basename(m)
            voice_id = basename.replace(".onnx", "")
            voices[voice_id] = voice_id
        return voices


_engine_instance: PiperEngine | None = None
_engine_lock = threading.Lock()


def get_engine() -> PiperEngine:
    global _engine_instance
    if _engine_instance is None:
        with _engine_lock:
            if _engine_instance is None:
                _engine_instance = PiperEngine()
    return _engine_instance

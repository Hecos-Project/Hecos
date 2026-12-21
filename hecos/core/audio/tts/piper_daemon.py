"""
MODULE: Piper TTS Daemon IPC Helpers
DESCRIPTION: Subprocess management, voice model resolution, volume scaling,
             and JSON IPC synthesis mixin for PiperEngine.
"""
import json
import os
import subprocess
import sys
import threading
import wave

from hecos.core.logging import logger
from hecos.core.audio.tts.process_registry import (
    kill_process_tree_safe,
    reap_orphan_tts_processes,
    register_tts_process,
    unregister_tts_process,
)


def _get_project_root():
    current_file = os.path.abspath(__file__)
    return os.path.normpath(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(current_file)))))
    )


def _get_sample_rate(model_path: str) -> int:
    json_path = model_path + ".json"
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d.get("audio", {}).get("sample_rate", 22050)
    except Exception:
        return 22050


class _PiperDaemonMixin:
    """Mixin handling Piper daemon process lifecycle and stdin JSON synthesis."""

    def _ensure_running(self):
        with self._lock:
            try:
                params = self._resolve_piper_params(None)
                piper_path = params["piper_path"]
                model_path = params["model_path"]

                if not os.path.isfile(piper_path):
                    logger.warning("PIPER_DAEMON", f"Piper executable not found at {piper_path}. TTS daemon will not start.")
                    self._proc = None
                    return

                if not os.path.isfile(model_path):
                    logger.warning("PIPER_DAEMON", f"Piper ONNX model not found at {model_path}. TTS daemon will not start.")
                    self._proc = None
                    return

                from hecos.core.ext_deps import require
                if not require("vc_redist"):
                    logger.warning("PIPER_DAEMON", "VC Redist missing. Piper TTS daemon will not start.")
                    self._proc = None
                    return

                self._sample_rate = _get_sample_rate(model_path)
                self._length_scale = params["length_scale"]
                self._noise_scale = params["noise_scale"]
                self._noise_w = params["noise_w"]
                self._sentence_silence = params["sentence_silence"]

                norm_model = os.path.normcase(os.path.abspath(model_path))
                norm_daemon_model = os.path.normcase(os.path.abspath(self._daemon_model)) if self._daemon_model else None

                if self._proc is not None and self._proc.poll() is None:
                    if (
                        norm_daemon_model == norm_model
                        and self._daemon_length_scale == self._length_scale
                        and self._daemon_noise_scale == self._noise_scale
                        and self._daemon_noise_w == self._noise_w
                        and self._daemon_sentence_silence == self._sentence_silence
                    ):
                        return
                    logger.info("PIPER_DAEMON", "Piper settings changed — recycling IPC daemon...")
                    old_pid = self._proc.pid
                    kill_process_tree_safe(old_pid)
                    unregister_tts_process("piper", old_pid)
                    self._proc = None

                # Ensure no orphaned piper --json-input process is lingering
                reap_orphan_tts_processes("piper")

                logger.info(
                    "PIPER_DAEMON",
                    f"Booting background JSON IPC Daemon (model={os.path.basename(model_path)}, len_scale={self._length_scale})..."
                )

                cmd = [
                    piper_path, "-m", model_path,
                    "--length_scale", str(self._length_scale),
                    "--noise_scale", str(self._noise_scale),
                    "--noise_w", str(self._noise_w),
                    "--sentence_silence", str(self._sentence_silence),
                    "--json-input", "--debug"
                ]

                kwargs = {
                    "stdin": subprocess.PIPE,
                    "stderr": subprocess.PIPE,
                    "stdout": subprocess.DEVNULL,
                    "cwd": os.path.dirname(piper_path),
                }
                if sys.platform == "win32":
                    kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW

                self._ready_event.clear()
                proc = subprocess.Popen(cmd, **kwargs)
                self._proc = proc
                register_tts_process("piper", proc.pid, name="piper.exe")

                self._daemon_model = model_path
                self._daemon_length_scale = self._length_scale
                self._daemon_noise_scale = self._noise_scale
                self._daemon_noise_w = self._noise_w
                self._daemon_sentence_silence = self._sentence_silence

                self._stderr_thread = threading.Thread(
                    target=self._read_stderr_loop, args=(proc,), daemon=True, name="PiperStderrReader"
                )
                self._stderr_thread.start()

                logger.info("PIPER_DAEMON", f"Eternal JSON Daemon booted (PID {proc.pid}) — waiting for model load...")

            except Exception as e:
                logger.error("PIPER_DAEMON", f"Failed to start JSON daemon: {e}")
                self._proc = None

    def _read_stderr_loop(self, proc):
        """Monitors Piper stderr. Sets ready/synth events at the right moments."""
        while proc and proc.poll() is None:
            try:
                line = proc.stderr.readline()
                if not line:
                    break
                txt = line.decode("utf-8", errors="ignore")
                if "Initialized piper" in txt:
                    self._ready_event.set()
                    logger.info("PIPER_DAEMON", "Eternal JSON Daemon ready.")
                elif "Real-time factor" in txt:
                    self._synth_complete_event.set()
            except Exception:
                break

    @staticmethod
    def _resolve_piper_params(session_overrides=None):
        """Resolves binary path, model path, length_scale, noise and sentence silence."""
        from hecos.core.audio.device_manager import get_audio_config
        audio_cfg = get_audio_config()
        root = _get_project_root()
        overrides = session_overrides or {}

        default_piper = os.path.join(root, "bin", "piper", "piper.exe")
        default_model = os.path.join(root, "bin", "piper", "it_IT-paola-medium.onnx")

        piper_path = overrides.get("piper_path") or audio_cfg.get("piper_path", default_piper)
        if not os.path.isfile(piper_path):
            piper_path = default_piper
        piper_dir = os.path.dirname(piper_path) if piper_path else os.path.join(root, "bin", "piper")
        bin_piper_dir = os.path.join(root, "bin", "piper")

        def _resolve_onnx_candidate(cand):
            if not cand:
                return None
            raw = str(cand).strip()
            if not raw or raw.lower() in ("default", "unknown", "none"):
                return None
            if os.path.isfile(raw):
                return raw
            if not raw.lower().endswith(".onnx") and os.path.isfile(raw + ".onnx"):
                return raw + ".onnx"
            base = os.path.basename(raw)
            names = [base] if base.lower().endswith(".onnx") else [base, f"{base}.onnx"]
            for directory in (piper_dir, bin_piper_dir):
                if not directory:
                    continue
                for fname in names:
                    joined = os.path.join(directory, fname)
                    if os.path.isfile(joined):
                        return joined
            return None

        model_candidate = (
            overrides.get("onnx_model")
            or overrides.get("piper_model")
            or overrides.get("tts_voice")
            or audio_cfg.get("onnx_model", default_model)
        )
        model_path = _resolve_onnx_candidate(model_candidate) or _resolve_onnx_candidate(audio_cfg.get("onnx_model")) or default_model

        def _get_num(*keys, default=0.0):
            for k in keys:
                if k in overrides and overrides[k] is not None:
                    try:
                        return float(overrides[k])
                    except (ValueError, TypeError):
                        pass
            for k in keys:
                if k in audio_cfg and audio_cfg[k] is not None:
                    try:
                        return float(audio_cfg[k])
                    except (ValueError, TypeError):
                        pass
            return default

        speed = _get_num("speed", "piper_speed", default=1.0)
        if speed <= 0:
            speed = 1.0
        length_scale = round(1.0 / speed, 3)

        noise_scale = round(_get_num("noise_scale", "noise", "piper_noise_scale", "piper_noise", default=0.667), 3)
        noise_w = round(_get_num("noise_w", "noisew", "piper_noise_w", "piper_noisew", default=0.8), 3)
        sentence_silence = round(_get_num("sentence_silence", "silence", "piper_sentence_silence", "piper_silence", default=0.2), 3)
        volume = round(_get_num("volume", "piper_volume", default=1.0), 2)

        timeout = _get_num("piper_timeout", default=180.0)

        return {
            "piper_path": piper_path,
            "model_path": model_path,
            "speed": speed,
            "length_scale": length_scale,
            "noise_scale": noise_scale,
            "noise_w": noise_w,
            "sentence_silence": sentence_silence,
            "volume": volume,
            "timeout": timeout,
        }

    @staticmethod
    def _adjust_volume(filepath: str, volume: float) -> bool:
        """Scales WAV volume with soft-knee limiting to prevent digital clipping."""
        if not filepath or not os.path.isfile(filepath):
            return False
        if abs(volume - 1.0) < 0.01:
            return True
        try:
            import numpy as np
            with wave.open(filepath, "rb") as w:
                params = w.getparams()
                frames = w.readframes(params.nframes)
            if params.sampwidth == 2:
                data = np.frombuffer(frames, dtype=np.int16).astype(np.float32)
                amplified = data * volume
                if volume > 1.0:
                    thresh = 24000.0
                    limit = 32000.0
                    headroom = limit - thresh
                    signs = np.sign(amplified)
                    abs_amp = np.abs(amplified)
                    mask = abs_amp > thresh
                    res = np.where(mask, thresh + headroom * np.tanh((abs_amp - thresh) / headroom), abs_amp)
                    clamped = np.clip(signs * res, -32767, 32767).astype(np.int16)
                else:
                    clamped = np.clip(amplified, -32767, 32767).astype(np.int16)

                with wave.open(filepath, "wb") as w:
                    w.setparams(params)
                    w.writeframes(clamped.tobytes())
                return True
            return False
        except Exception as e:
            logger.warning("PIPER_DAEMON", f"Volume adjustment error for {filepath}: {e}")
            return False

    def _can_use_daemon_for(self, params: dict) -> bool:
        """Returns True if requested parameters match global config so the warm IPC daemon can serve it."""
        base = self._resolve_piper_params(None)
        return (
            os.path.normcase(os.path.abspath(params["model_path"]))
            == os.path.normcase(os.path.abspath(base["model_path"]))
            and params["length_scale"] == base["length_scale"]
            and params["noise_scale"] == base["noise_scale"]
            and params["noise_w"] == base["noise_w"]
            and params["sentence_silence"] == base["sentence_silence"]
        )

    def _synthesize_via_daemon(self, clean_text: str, filepath: str, timeout: float = 30.0, volume: float = 1.0) -> bool:
        """Synthesizes WAV using the warm persistent `piper.exe --json-input` daemon."""
        abs_out = os.path.abspath(filepath)
        os.makedirs(os.path.dirname(abs_out), exist_ok=True)

        with self._ipc_lock:
            self._ensure_running()
            if self._proc is None or self._proc.poll() is not None:
                return False
            if not self._ready_event.wait(timeout=25.0):
                logger.warning("PIPER_DAEMON", "Daemon did not become ready within 25s; falling back to CLI.")
                return False

            try:
                if os.path.exists(abs_out):
                    os.remove(abs_out)
            except Exception:
                pass

            req = {"text": clean_text, "output_file": abs_out}
            self._synth_complete_event.clear()
            try:
                self._proc.stdin.write((json.dumps(req) + "\n").encode("utf-8"))
                self._proc.stdin.flush()
            except Exception as exc:
                logger.warning("PIPER_DAEMON", f"IPC write error ({exc}); recycling daemon...")
                return False

            waited = self._synth_complete_event.wait(timeout=min(max(timeout, 10.0), 120.0))
            if not waited:
                logger.warning("PIPER_DAEMON", "IPC synthesis wait timed out; falling back to CLI.")
                return False

        success = os.path.isfile(abs_out) and os.path.getsize(abs_out) > 44
        if success and volume and abs(volume - 1.0) >= 0.01:
            self._adjust_volume(abs_out, volume)
        return success

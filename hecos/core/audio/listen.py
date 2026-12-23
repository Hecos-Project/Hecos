"""
MODULE: Listen (STT) - Hecos
DESCRIPTION: Microphone input and speech recognition.
             Uses the input device selected by device_manager when available.
             PTT state is now managed by ptt_bus — this module only reads it.
"""

import array
import math
import speech_recognition as sr
from . import voice
from hecos.core.logging import logger
import time

# Importing soundfile ensures SpeechRecognition uses it for audio conversion
# instead of falling back to the legacy flac-win32.exe which is blocked on Windows 11.
# Monkey-patch speech_recognition to use soundfile for FLAC conversion.
# This prevents it from falling back to the legacy flac-win32.exe which is blocked on Windows 11.
try:
    import soundfile as sf
    import io
    def _custom_get_flac_data(self, convert_rate=None, convert_width=None):
        wav_data = self.get_wav_data(convert_rate, convert_width)
        wav_io = io.BytesIO(wav_data)
        data, samplerate = sf.read(wav_io)
        flac_io = io.BytesIO()
        sf.write(flac_io, data, samplerate, format='FLAC')
        return flac_io.getvalue()
    sr.AudioData.get_flac_data = _custom_get_flac_data
except ImportError:
    pass  # graceful fallback: SpeechRecognition will try the flac binary

try:
    import keyboard
except ImportError:
    keyboard = None


# Global persistent recognizer to maintain threshold learning
_recognizer = sr.Recognizer()
_recognizer.dynamic_energy_threshold = True
_recognizer.energy_threshold = 450
_is_calibrated = False
_persistent_source = None


def _is_accidental_ptt_tap(hold_seconds: float, source_name: str) -> bool:
    """Return True when a hold-style hotkey (e.g. Ctrl+Shift+R reload) was too brief to be speech."""
    return source_name in ("keyboard_hotkey", "custom_key") and hold_seconds < 0.25


def _pcm16_rms(raw_bytes: bytes) -> float:
    """Compute RMS amplitude on 16-bit signed PCM audio without audioop."""
    usable = len(raw_bytes) - (len(raw_bytes) % 2)
    if usable <= 0:
        return 0.0
    samples = array.array("h")
    samples.frombytes(raw_bytes[:usable])
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


def listen(state=None):
    global _is_calibrated, _recognizer, _persistent_source

    try:
        from hecos.core.audio.device_manager import get_audio_config
        conf = get_audio_config()
    except Exception:
        conf = {}

    try:
        from hecos.core.audio.perception import get_audio_perception
        _ap = get_audio_perception()
    except Exception:
        _ap = None

    is_ptt_early = state.push_to_talk if state else conf.get("push_to_talk", False)
    _echo_mode = _ap.get_echo_mode(conf if conf else None) if _ap is not None else "mute_while_speaking"
    _mute_on_tts = bool(is_ptt_early or _echo_mode == "mute_while_speaking")

    # In mute_while_speaking (or PTT), hard-pause mic capture while TTS is speaking / in echo tail.
    # In smart_barge_in continuous mode, keep the mic open so the user can interrupt or comment,
    # and let SemanticEchoGuard filter Hecos's own speaker output after STT.
    if _mute_on_tts:
        if (state and state.system_speaking) or voice.is_speaking:
            return ""
        if _ap is not None and _ap.is_in_post_tts_cooldown(conf if conf else None):
            return ""

    # If the microphone is MUTED from the UI, completely close the audio stream 
    # so the Windows 11 Privacy Icon disappears completely from the taskbar.
    if state and not state.listening_status:
        if _persistent_source is not None:
            try:
                _persistent_source.__exit__(None, None, None)
            except Exception:
                pass
            _persistent_source = None
        return ""

    # Update recognizer settings from config if needed
    _recognizer.energy_threshold = conf.get("energy_threshold", 450)

    # Resolve user-selected local microphone (PC/USB/Webcam/Bluetooth HFP); falls back to OS default
    _sel_idx, _sel_src_id, _sel_src_label = None, "local:default", "System Default Mic"
    try:
        from hecos.core.audio.sources import get_sources_registry
        _sel_idx, _sel_src_id, _sel_src_label = get_sources_registry().resolve_active_local_device_index(conf if conf else None)
    except Exception:
        pass

    # If user changed selected microphone, cleanly reopen the persistent stream
    if _persistent_source is not None and getattr(_persistent_source, "_hecos_src_id", None) != _sel_src_id:
        try:
            _persistent_source.__exit__(None, None, None)
        except Exception:
            pass
        _persistent_source = None

    try:
        if _persistent_source is None:
            try:
                _persistent_source = sr.Microphone(device_index=_sel_idx) if _sel_idx is not None else sr.Microphone()
            except Exception:
                _persistent_source = sr.Microphone()
                _sel_src_id, _sel_src_label = "local:default", "System Default Mic (fallback)"
            _persistent_source._hecos_src_id = _sel_src_id
            _persistent_source.__enter__()
            _is_calibrated = False
            logger.info("LISTEN", f"Opened microphone source: {_sel_src_label} (index={_sel_idx}).")
        
        source = _persistent_source
        
        # We use a try-finally equivalent by catching exceptions if the source dies
        try:
            # Calibrate once per session or on first run
            if not _is_calibrated:
                logger.debug("LISTEN", "First run: calibrating for ambient noise (0.5s)...")
                _recognizer.adjust_for_ambient_noise(source, duration=0.5)
                _is_calibrated = True

            # Small delay to avoid hearing the echo of the system's own voice (only in mute mode / PTT)
            if _mute_on_tts and ((state and state.system_speaking) or voice.is_speaking):
                return ""

            is_ptt = state.push_to_talk if state else conf.get("push_to_talk", False)
            tts_active_during_capture = bool((state and state.system_speaking) or voice.is_speaking)

            if not is_ptt:
                # ── CONTINUOUS LISTENING MODE ─────────────────────────────
                logger.debug("LISTEN", f"Continuous listening active (Threshold: {int(_recognizer.energy_threshold)}, echo={_echo_mode})...")
                while True:
                    if _mute_on_tts and ((state and state.system_speaking) or voice.is_speaking):
                        return ""
                    if state and (not state.listening_status or state.push_to_talk):
                        return ""
                    if (state and state.system_speaking) or voice.is_speaking:
                        tts_active_during_capture = True
                        
                    try:
                        audio = _recognizer.listen(
                            source,
                            timeout=conf.get("silence_timeout", 5),
                            phrase_time_limit=conf.get("phrase_limit", 15)
                        )
                        if (state and state.system_speaking) or voice.is_speaking:
                            tts_active_during_capture = True
                        logger.debug("LISTEN", "Phrase captured. Processing...")
                        break
                    except sr.WaitTimeoutError:
                        # Instead of returning to threads.py (which sleeps 0.2s and causes Windows to flicker the mic icon),
                        # we immediately loop and listen again, keeping the audio stream constantly fed.
                        continue
            else:
                # ── PTT MODE ─────────────────────────────────────────────
                # The ptt_bus manages all input sources (keyboard, media keys,
                # webhook, custom key). Here we just read ptt_bus.ptt_active.
                from hecos.core.audio import ptt_bus

                # Wait for PTT to activate (from any source)
                while not ptt_bus.ptt_active:
                    # DRAIN THE AUDIO STREAM to prevent PyAudio IOError (Input Overflow)
                    # We rely on stream.read() to block (approx 64ms per CHUNK), inherently throttling the loop.
                    # This prevents Windows 11 from detecting the audio session as "Inactive" which causes flickering.
                    try:
                        source.stream.read(source.CHUNK, exception_on_overflow=False)
                    except Exception:
                        time.sleep(0.01)
                        pass
                        
                    if (state and state.system_speaking) or voice.is_speaking:
                        return ""
                    if state and (not state.listening_status or not state.push_to_talk):
                        return ""

                # Signal PTT START to WebUI (Handled by ptt_bus)
                ptt_source = ptt_bus.get_last_source()
                logger.info("VOICE", f"[PTT] Recording started. Source: {ptt_source} | Device: OS Default")

                # Capture audio while PTT remains active
                audio_data = bytearray()
                ptt_hold_start = time.monotonic()
                while ptt_bus.ptt_active:
                    try:
                        buffer = source.stream.read(source.CHUNK)
                        audio_data.extend(buffer)
                    except Exception as e:
                        logger.error(f"[LISTEN] PTT capture error: {e}")
                        return ""
                    if state and not state.listening_status:
                        break
                ptt_hold_duration = time.monotonic() - ptt_hold_start

                if _is_accidental_ptt_tap(ptt_hold_duration, ptt_source):
                    logger.info(
                        "VOICE",
                        f"[PTT] Ignored brief {ptt_source} tap ({ptt_hold_duration:.2f}s < 0.25s) — likely OS/browser shortcut.",
                    )
                    return ""

                # Keep listening for a short 350ms tail to prevent word truncation on fast release
                if not (state and not state.listening_status):
                    grace_end = time.time() + 0.35
                    while time.time() < grace_end:
                        try:
                            buffer = source.stream.read(source.CHUNK)
                            audio_data.extend(buffer)
                        except Exception:
                            pass

                # Signal PTT END to WebUI (Handled by ptt_bus)

                captured_bytes = len(audio_data)
                logger.info("VOICE", f"[PTT] Capture complete. Bytes: {captured_bytes} | Hold: {ptt_hold_duration:.2f}s | SampleRate: {source.SAMPLE_RATE} | Width: {source.SAMPLE_WIDTH}")

                min_bytes = max(4000, int((source.SAMPLE_RATE or 16000) * (source.SAMPLE_WIDTH or 2) * 0.40))
                if captured_bytes < min_bytes:  # Too short to be a phrase
                    logger.info("VOICE", f"[PTT] Cancelled: audio too short ({captured_bytes} < {min_bytes} bytes).")
                    return ""

                if source.SAMPLE_WIDTH == 2:
                    rms = _pcm16_rms(bytes(audio_data))
                    if rms < 60.0:
                        logger.info("VOICE", f"[PTT] Cancelled: near-silence audio (rms={rms:.1f}).")
                        return ""

                logger.info("VOICE", "[PTT] Sending audio to STT...")
                audio = sr.AudioData(bytes(audio_data), source.SAMPLE_RATE, source.SAMPLE_WIDTH)

            # If system started speaking WHILE listening, discard only in mute_while_speaking / PTT mode
            if _mute_on_tts and ((state and state.system_speaking) or voice.is_speaking):
                return ""

            # Stage 1: Acoustic & Silero VAD Gate (pre-STT) in continuous listening mode
            ac_info = None
            if not is_ptt and _ap is not None:
                ac_info = _ap.evaluate_raw_audio(audio, audio_cfg=conf if conf else None)
                ac_info["source_id"] = _sel_src_id
                ac_info["source_label"] = _sel_src_label
                ac_info["tts_active_during_capture"] = bool(
                    tts_active_during_capture or (state and state.system_speaking) or voice.is_speaking
                )
                if not ac_info.get("should_transcribe", True):
                    return ""
                if ac_info.get("kind") == "soft_sigh":
                    routed = _ap.route_capture(transcript="", acoustics=ac_info, is_ptt=False, audio_cfg=conf if conf else None)
                    return routed.get("text", "")

            try:
                from hecos.core.audio.stt import transcribe_audio_data
                clean_text, stt_lang, stt_engine = transcribe_audio_data(
                    audio,
                    audio_cfg=conf if conf else None,
                    recognizer=_recognizer,
                )
                if not clean_text:
                    logger.info("VOICE", f"[STT] No speech detected (engine={stt_engine}, lang={stt_lang}).")
                    return ""
                logger.info("VOICE", f"[STT] Transcribed ({stt_engine}, {stt_lang}): '{clean_text}'")
                if _ap is not None:
                    routed = _ap.route_capture(
                        transcript=clean_text,
                        acoustics=ac_info,
                        is_ptt=is_ptt,
                        audio_cfg=conf if conf else None,
                    )
                    return routed.get("text", "")
                return clean_text
            except sr.UnknownValueError:
                logger.info("VOICE", "[PTT] STT: speech not understood.")
                return ""
            except (sr.RequestError, ConnectionError, PermissionError) as stt_err:
                logger.warning("VOICE", f"[PTT] STT unavailable (offline/network): {stt_err}")
                try:
                    if state is not None and hasattr(state, "add_event"):
                        state.add_event("stt_error", {
                            "message": str(stt_err),
                            "offline": isinstance(stt_err, (sr.RequestError, ConnectionError)),
                        })
                except Exception:
                    pass
                return ""
                
        except Exception as inner_e:
            # If the stream died (e.g. device disconnected), reset the source
            logger.warning(f"[LISTEN-DEBUG] Destroying mic due to inner exception: {inner_e}")
            _persistent_source.__exit__(None, None, None)
            _persistent_source = None
            raise inner_e

    except Exception as e:
        if "device" not in str(e).lower() and "UnknownValueError" not in str(e):
            logger.error(f"[LISTEN] Recognition error: {e}")
            logger.warning("[LISTEN-DEBUG] Destroying mic due to outer exception!")
            _persistent_source = None
        elif "device" in str(e).lower():
            # Throttle the loop if no microphone is connected to prevent CPU spam
            time.sleep(2.0)
        return ""


"""
MODULE: Listen (STT) - Hecos
DESCRIPTION: Microphone input and speech recognition.
             Uses the input device selected by device_manager when available.
             PTT state is now managed by ptt_bus — this module only reads it.
"""

import array
import math
import threading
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
_failed_device_cooldown = {}  # requested_src_id -> retry_after_monotonic
_DEVICE_RETRY_COOLDOWN_SEC = 30.0
_manual_flush_event = threading.Event()


def request_flush_phrase() -> None:
    """Signal the continuous/hybrid listener to immediately finalize & submit captured speech."""
    _manual_flush_event.set()


def _consume_manual_flush() -> bool:
    if _manual_flush_event.is_set():
        _manual_flush_event.clear()
        return True
    return False


from hecos.core.audio.capture_loop import capture_phrase_interruptible, pcm16_rms as _pcm16_rms


def _is_accidental_ptt_tap(hold_seconds: float, source_name: str) -> bool:
    """Return True when a hold-style hotkey (e.g. Ctrl+Shift+R reload) was too brief to be speech."""
    return source_name in ("keyboard_hotkey", "custom_key") and hold_seconds < 0.25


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
    _ambient_enabled = bool((conf.get("ambient_perception") or {}).get("enabled", True))
    _hybrid_mode = bool(is_ptt_early and _ambient_enabled)
    _strict_ptt = bool(is_ptt_early and not _ambient_enabled)
    _echo_mode = _ap.get_echo_mode(conf if conf else None) if _ap is not None else "mute_while_speaking"
    # In Hybrid mode (PTT + Ambient Perception ON), keep mic open for Wake Word / Aliases / Barge-in
    # (unless echo_mode is mute_while_speaking). Strict PTT (Ambient OFF) stays quiet until hotkey!
    _mute_on_tts = bool(_strict_ptt or _echo_mode == "mute_while_speaking")

    # Never block explicit PTT if user is already holding the hotkey to barge in
    _ptt_held_now = False
    try:
        from hecos.core.audio import ptt_bus as _ptt_early
        _ptt_held_now = bool(_ptt_early.ptt_active)
    except Exception:
        _ptt_held_now = False

    if _mute_on_tts and not _ptt_held_now:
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
    _req_src_id = "default"
    try:
        from hecos.core.audio.sources import get_sources_registry
        _reg = get_sources_registry()
        _req_src_id = _reg.get_active_local_device_id(conf if conf else None)
        _sel_idx, _sel_src_id, _sel_src_label = _reg.resolve_active_local_device_index(conf if conf else None)
    except Exception:
        _reg = None

    # Clear cooldowns for other devices so switching back retries immediately
    if _failed_device_cooldown and _req_src_id not in _failed_device_cooldown:
        _failed_device_cooldown.clear()

    # If user changed selected microphone, cleanly reopen the persistent stream
    if _persistent_source is not None and getattr(_persistent_source, "_hecos_requested_src_id", None) != _req_src_id:
        try:
            _persistent_source.__exit__(None, None, None)
        except Exception:
            pass
        _persistent_source = None

    # If the requested device recently failed to open, stay on OS default during cooldown
    # instead of failing & recalibrating on every loop iteration.
    _in_cooldown = False
    if _sel_idx is not None and _req_src_id in _failed_device_cooldown:
        if time.monotonic() < _failed_device_cooldown[_req_src_id]:
            _in_cooldown = True
            _sel_idx = None
            _sel_src_id = "local:default"
            _sel_src_label = f"System Default Mic (fallback from {_req_src_id})"
        else:
            _failed_device_cooldown.pop(_req_src_id, None)

    try:
        if _persistent_source is None:
            _opened_fallback = False
            _open_err = None
            if _sel_idx is not None:
                try:
                    _cand = sr.Microphone(device_index=_sel_idx)
                    _cand.__enter__()
                    _persistent_source = _cand
                except Exception as _mic_err:
                    _open_err = _mic_err
                    _opened_fallback = True
                    _failed_device_cooldown[_req_src_id] = time.monotonic() + _DEVICE_RETRY_COOLDOWN_SEC
                    _orig_label = _sel_src_label
                    _sel_idx = None
                    _sel_src_id = "local:default"
                    _sel_src_label = "System Default Mic (fallback)"
                    logger.warning(
                        "LISTEN",
                        f"Failed to open selected mic '{_orig_label}' ({_mic_err}). Falling back to OS default for {int(_DEVICE_RETRY_COOLDOWN_SEC)}s.",
                    )
                    try:
                        if state is not None and hasattr(state, "add_event"):
                            state.add_event("stt_notice", {
                                "message": f"Mic '{_orig_label}' unavailable ({_mic_err}) — using OS default microphone.",
                                "offline": False,
                            })
                    except Exception:
                        pass
            if _persistent_source is None:
                _persistent_source = sr.Microphone()
                _persistent_source.__enter__()
            _persistent_source._hecos_src_id = _sel_src_id
            _persistent_source._hecos_requested_src_id = _req_src_id
            _is_calibrated = False
            if not _opened_fallback:
                logger.info("LISTEN", f"Opened microphone source: {_sel_src_label} (index={_sel_idx}).")
        
        source = _persistent_source
        
        # We use a try-finally equivalent by catching exceptions if the source dies
        try:
            # Calibrate once per session or on first run
            if not _is_calibrated:
                logger.debug("LISTEN", "First run: calibrating for ambient noise (0.5s)...")
                _recognizer.adjust_for_ambient_noise(source, duration=0.5)
                _is_calibrated = True

            # Small delay to avoid hearing the echo of the system's own voice (only in mute mode / strict PTT)
            if _mute_on_tts and not _ptt_held_now and ((state and state.system_speaking) or voice.is_speaking):
                return ""

            is_ptt_cfg = state.push_to_talk if state else conf.get("push_to_talk", False)
            # Determine effective mode:
            #   - Hands-free:  PTT OFF
            #   - Hybrid:      PTT ON + Ambient Perception ON (Wake Words/Aliases + instant Ctrl+Shift!)
            #   - Strict PTT:  PTT ON + Ambient Perception OFF (privacy: silent drain until hotkey)
            use_strict_ptt = bool(is_ptt_cfg and not _ambient_enabled)
            captured_via_ptt = False
            tts_active_during_capture = bool((state and state.system_speaking) or voice.is_speaking)
            audio = None

            from hecos.core.audio import ptt_bus

            def _dev_changed() -> bool:
                if _reg is None:
                    return False
                try:
                    _cur_req = _reg.get_active_local_device_id()
                    if _cur_req != _req_src_id:
                        logger.info("LISTEN", f"Local mic selection changed ('{_req_src_id}' -> '{_cur_req}'), reopening stream.")
                        return True
                except Exception:
                    pass
                return False

            def _should_stop_continuous() -> bool:
                if state and not state.listening_status:
                    return True
                if _mute_on_tts and ((state and state.system_speaking) or voice.is_speaking):
                    return True
                if state and bool(state.push_to_talk) != bool(is_ptt_cfg):
                    return True
                return False

            def _mark_tts_seen() -> None:
                nonlocal tts_active_during_capture
                if (state and state.system_speaking) or voice.is_speaking:
                    tts_active_during_capture = True

            if not use_strict_ptt:
                # ── CONTINUOUS OR HYBRID MODE (interruptible ~64ms chunks) ──
                _mode_tag = "hybrid" if _hybrid_mode else "continuous"
                logger.debug(
                    "LISTEN",
                    f"Listening active (mode={_mode_tag}, Threshold: {int(_recognizer.energy_threshold)}, echo={_echo_mode})...",
                )
                cap_kind, cap_pcm, cap_sr, cap_w, new_thresh = capture_phrase_interruptible(
                    source,
                    energy_threshold=float(_recognizer.energy_threshold or 450.0),
                    pause_threshold=float(conf.get("pause_threshold", 0.85) or 0.85),
                    phrase_limit=float(conf.get("phrase_limit", 15) or 15),
                    check_ptt=(lambda: bool(ptt_bus.ptt_active)) if is_ptt_cfg else None,
                    check_stop=_should_stop_continuous,
                    check_flush=_consume_manual_flush,
                    check_periodic=_dev_changed,
                    periodic_interval_sec=1.0,
                    dynamic_energy=bool(_recognizer.dynamic_energy_threshold),
                    on_speech_frame=_mark_tts_seen,
                )
                _recognizer.energy_threshold = new_thresh
                if cap_kind == "stop":
                    return ""
                if cap_kind == "phrase" and cap_pcm:
                    if (state and state.system_speaking) or voice.is_speaking:
                        tts_active_during_capture = True
                    audio = sr.AudioData(cap_pcm, cap_sr, cap_w)
                    logger.debug("LISTEN", f"Phrase captured ({_mode_tag}, {len(cap_pcm)} bytes). Processing...")
                elif cap_kind == "ptt":
                    captured_via_ptt = True
                    logger.debug("LISTEN", "Hybrid mode: PTT pressed — preempting continuous listening immediately.")

            if use_strict_ptt or captured_via_ptt:
                # ── PTT CAPTURE (strict wait OR instant handoff from Hybrid) ──
                if not captured_via_ptt:
                    _last_dev_chk = time.monotonic()
                    while not ptt_bus.ptt_active:
                        # Drain audio stream (~64ms/chunk) so Windows never flickers the mic icon
                        try:
                            source.stream.read(source.CHUNK)
                        except Exception:
                            time.sleep(0.01)
                        if (state and state.system_speaking) or voice.is_speaking:
                            return ""
                        if state and (not state.listening_status or not state.push_to_talk):
                            return ""
                        if _reg is not None and (time.monotonic() - _last_dev_chk) >= 1.0:
                            _last_dev_chk = time.monotonic()
                            if _dev_changed():
                                return ""

                captured_via_ptt = True
                ptt_source = ptt_bus.get_last_source()
                logger.info("VOICE", f"[PTT] Recording started. Source: {ptt_source} | Device: {_sel_src_label}")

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

                # Short 350ms tail to prevent word truncation on fast release
                if not (state and not state.listening_status):
                    grace_end = time.time() + 0.35
                    while time.time() < grace_end:
                        try:
                            buffer = source.stream.read(source.CHUNK, exception_on_overflow=False)
                            audio_data.extend(buffer)
                        except Exception:
                            pass

                captured_bytes = len(audio_data)
                logger.info("VOICE", f"[PTT] Capture complete. Bytes: {captured_bytes} | Hold: {ptt_hold_duration:.2f}s | SampleRate: {source.SAMPLE_RATE} | Width: {source.SAMPLE_WIDTH}")

                min_bytes = max(4000, int((source.SAMPLE_RATE or 16000) * (source.SAMPLE_WIDTH or 2) * 0.40))
                if captured_bytes < min_bytes:
                    logger.info("VOICE", f"[PTT] Cancelled: audio too short ({captured_bytes} < {min_bytes} bytes).")
                    return ""

                if source.SAMPLE_WIDTH == 2:
                    rms = _pcm16_rms(bytes(audio_data))
                    if rms < 60.0:
                        logger.info("VOICE", f"[PTT] Cancelled: near-silence audio (rms={rms:.1f}).")
                        return ""

                logger.info("VOICE", "[PTT] Sending audio to STT...")
                audio = sr.AudioData(bytes(audio_data), source.SAMPLE_RATE, source.SAMPLE_WIDTH)

            if audio is None:
                return ""

            # Effective PTT flag for downstream stages (Hybrid ambient phrases go through Stage 1/2!)
            is_ptt = captured_via_ptt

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


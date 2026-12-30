"""
hecos/core/system/panic_control.py
Unified Emergency Panic Stop & Automation Freeze controller for Hecos.
- `silence_all_audio()` immediately cuts TTS, pygame mixer channels/music,
  sounddevice, winsound, and Proactive sound_cues across the entire process.
- `trigger_panic_stop()` silences all audio, aborts all active Flows + timers,
  pauses Proactive Companion, and engages `AUTOMATION FREEZE` so event-driven
  or scheduled Flows cannot auto-restart until explicitly resumed.
"""
from __future__ import annotations

import threading
from typing import Any, Dict, List

from hecos.core.logging import logger

_lock = threading.RLock()
_automation_frozen: bool = False


def is_automation_frozen() -> bool:
    """Return True when global Panic Automation Freeze is engaged."""
    with _lock:
        return _automation_frozen


def set_automation_frozen(frozen: bool) -> bool:
    global _automation_frozen
    with _lock:
        _automation_frozen = bool(frozen)
        return _automation_frozen


def silence_all_audio() -> Dict[str, Any]:
    """Immediately stop ALL active audio playback across TTS, SFX, alarms, and previews."""
    stopped: List[str] = []

    # 1. TTS engines (Piper, Kokoro, XTTS, Fish Speech, WebUI state)
    try:
        from hecos.core.audio.tts_manager import TTSManager
        TTSManager.stop()
        stopped.append("tts")
    except Exception:
        pass

    # 2. Proactive Companion sound_cues (previews + event cues)
    try:
        from hecos.core.proactive.sound_cues import stop_all_sounds
        if stop_all_sounds():
            stopped.append("sound_cues")
    except Exception:
        pass

    # 3. Direct pygame.mixer (all 32 polyphonic channels + music)
    try:
        import pygame.mixer as mixer
        if mixer.get_init():
            mixer.stop()
            mixer.music.stop()
            stopped.append("pygame")
    except Exception:
        pass

    # 4. sounddevice
    try:
        import sounddevice as sd
        sd.stop()
        stopped.append("sounddevice")
    except Exception:
        pass

    # 5. Windows winsound
    try:
        import winsound
        winsound.PlaySound(None, winsound.SND_PURGE)
        stopped.append("winsound")
    except Exception:
        pass

    # 6. Clear WebUI speaking state
    try:
        import sys
        sm = getattr(sys, "hecos_state_manager", None)
        if sm is not None:
            sm.system_speaking = False
            sm.speaking_session_id = None
            sm.speaking_persona = ""
            sm.speaking_source = ""
    except Exception:
        pass

    logger.info(f"[PANIC] Silenced all audio backends: {stopped}")
    return {"ok": True, "stopped_audio": stopped}


def trigger_panic_stop() -> Dict[str, Any]:
    """
    Emergency Panic Stop:
      1. Engage Automation Freeze (blocks bus_bridge & scheduler auto-restarts)
      2. Silence ALL audio (TTS + alarms + SFX + previews)
      3. Abort all running Flows + cancel pending timers
      4. Pause Proactive Companion session (DND)
    """
    set_automation_frozen(True)
    audio_res = silence_all_audio()

    aborted_flows: List[Dict[str, Any]] = []
    try:
        from hecos.modules.flows.core_logic.engine.event_bus import abort_all_runs
        aborted_flows = abort_all_runs() or []
    except Exception as exc:
        logger.debug(f"[PANIC] Flows abort_all_runs skipped: {exc}")

    companion_paused = False
    try:
        from hecos.core.proactive import get_proactive_engine
        eng = get_proactive_engine()
        cfg = eng.set_session_paused(True)
        companion_paused = bool(cfg.session_paused)
    except Exception as exc:
        logger.debug(f"[PANIC] Proactive Companion pause skipped: {exc}")

    # Re-silence audio after aborting flows in case an aborted node emitted a sound
    silence_all_audio()

    logger.warning(
        f"[PANIC] EMERGENCY STOP & FREEZE ENGAGED — aborted_flows={len(aborted_flows)}, "
        f"companion_paused={companion_paused}, audio={audio_res.get('stopped_audio')}"
    )
    return {
        "ok": True,
        "frozen": True,
        "aborted_flows": aborted_flows,
        "aborted_count": len(aborted_flows),
        "companion_paused": companion_paused,
        "stopped_audio": audio_res.get("stopped_audio", []),
    }


def resume_from_panic() -> Dict[str, Any]:
    """Release Automation Freeze and resume Proactive Companion session."""
    set_automation_frozen(False)
    companion_paused = False
    try:
        from hecos.core.proactive import get_proactive_engine
        eng = get_proactive_engine()
        cfg = eng.set_session_paused(False)
        companion_paused = bool(cfg.session_paused)
    except Exception as exc:
        logger.debug(f"[PANIC] Proactive Companion resume skipped: {exc}")

    logger.info("[PANIC] Automation Freeze RELEASED — Flows & Proactive Companion resumed.")
    return {
        "ok": True,
        "frozen": False,
        "companion_paused": companion_paused,
    }


def get_panic_status() -> Dict[str, Any]:
    active_flows = 0
    try:
        from hecos.modules.flows.core_logic.engine.event_bus import get_all_active_runs
        active_flows = len(get_all_active_runs() or {})
    except Exception:
        pass

    companion_paused = False
    try:
        from hecos.core.proactive import load_companion_config
        companion_paused = bool(load_companion_config().session_paused)
    except Exception:
        pass

    return {
        "ok": True,
        "frozen": is_automation_frozen(),
        "active_flows": active_flows,
        "companion_paused": companion_paused,
    }

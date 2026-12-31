"""
Hecos Web UI - Audio Controls Routes
Endpoints for speaking states, microphone listening toggle, TTS toggle, PTT, playback stop, and audio history.
"""

import os
import glob
import threading
from flask import request, jsonify, render_template
from flask_login import login_required


def register_audio_controls_routes(app, cfg_mgr, root_dir, logger, get_sm=None):
    """Registers audio playback, speaking status, toggles and history endpoints."""
    def _sm():
        return get_sm() if callable(get_sm) else get_sm

    _speaking_timer = None

    @app.route("/api/audio/listen/flush", methods=["POST"])
    def flush_listening_phrase():
        """Manually signal the continuous/hybrid mic loop to finish & transcribe captured speech now."""
        try:
            from hecos.core.audio.listen import request_flush_phrase
            request_flush_phrase()
            logger.info("[WebUI] Manual Wake Word phrase flush requested.")
            return jsonify({"ok": True})
        except Exception as exc:
            logger.error(f"[WebUI] flush_listening_phrase error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/speaking/start", methods=["POST"])
    def speaking_start():
        nonlocal _speaking_timer
        data = request.get_json(silent=True) or {}
        sm = _sm()
        if sm:
            sm.system_speaking = True
            sid = str(data.get("session_id") or "").strip()
            if sid:
                sm.speaking_session_id = sid
            elif not getattr(sm, "speaking_session_id", None):
                try:
                    from hecos.core.proactive.chat_bridge import _resolve_active_session_id
                    sm.speaking_session_id = _resolve_active_session_id() or None
                except Exception:
                    pass
            persona_lbl = str(data.get("persona_name") or "").strip()
            if persona_lbl:
                sm.speaking_persona = persona_lbl
            src_lbl = str(data.get("source") or "").strip()
            if src_lbl:
                sm.speaking_source = src_lbl
            spoken_text = str(data.get("text") or "").strip()
            if spoken_text:
                try:
                    from hecos.core.audio.perception import get_audio_perception
                    get_audio_perception().record_tts_text(spoken_text)
                except Exception:
                    pass
            logger.debug(
                f"[WebUI] Audio speaking started (session={getattr(sm, 'speaking_session_id', None)}, "
                f"source={getattr(sm, 'speaking_source', 'chat')})."
            )
            if _speaking_timer:
                try:
                    _speaking_timer.cancel()
                except Exception:
                    pass

            def _auto_reset():
                if sm:
                    sm.system_speaking = False
                    sm.speaking_session_id = None
                    sm.speaking_persona = ""
                    sm.speaking_source = ""
                    logger.debug("[WebUI] Auto-reset system_speaking to False after safety timeout.")

            _speaking_timer = threading.Timer(90.0, _auto_reset)
            _speaking_timer.daemon = True
            _speaking_timer.start()
        return jsonify({"ok": True})

    @app.route("/api/audio/speaking/stop", methods=["POST"])
    def speaking_stop():
        nonlocal _speaking_timer
        if _speaking_timer:
            try:
                _speaking_timer.cancel()
            except Exception:
                pass
            _speaking_timer = None
        sm = _sm()
        if sm:
            try:
                from hecos.core.proactive.voice_dispatcher import ProactiveVoiceDispatcher
                if ProactiveVoiceDispatcher.is_playing():
                    return jsonify({"ok": True, "still_playing_backend": True})
            except Exception:
                pass
            sm.system_speaking = False
            sm.speaking_session_id = None
            sm.speaking_persona = ""
            sm.speaking_source = ""
            try:
                from hecos.core.audio.perception import get_audio_perception
                get_audio_perception().mark_tts_finished()
            except Exception:
                pass
            logger.debug("[WebUI] Audio speaking stopped on browser, resuming system mic.")
        return jsonify({"ok": True})

    @app.route("/api/audio/toggle/mic", methods=["POST"])
    def toggle_mic():
        """Toggle listening_status (MIC continuous listening).
        If MIC is turned OFF, also force PTT off to prevent a silent PTT state."""
        try:
            from hecos.core.audio.device_manager import get_audio_config, _save_audio_config
            acfg = get_audio_config()
            new_mic = not acfg.get("listening_status", True)

            sm = _sm()
            if sm is not None:
                sm.listening_status = new_mic

            acfg["listening_status"] = new_mic

            # Auto-disable PTT when MIC is turned OFF
            forced_ptt_off = False
            if not new_mic and acfg.get("push_to_talk", False):
                acfg["push_to_talk"] = False
                forced_ptt_off = True
                if sm is not None:
                    sm.push_to_talk = False
                logger.info("[WebUI] PTT auto-disabled because MIC was turned OFF.")

            if _save_audio_config(acfg):
                logger.info(f"[WebUI] MIC toggled to {new_mic} and saved.")
            else:
                logger.error("[WebUI] Failed to save MIC toggle.")

            try:
                from hecos.core.audio import ptt_bus
                ptt_bus.update_cache()
            except Exception:
                pass

            try:
                from hecos.core.processing import processore
                processore.configure(cfg_mgr.config)
            except Exception:
                pass

            return jsonify({
                "ok": True,
                "listening_status": new_mic,
                "push_to_talk": acfg.get("push_to_talk", False),
                "ptt_forced_off": forced_ptt_off
            })
        except Exception as exc:
            logger.error(f"[WebUI] toggle_mic error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/toggle/tts", methods=["POST"])
    def toggle_tts():
        """Toggle voice_status - mirrors F6 on the console and WebUI."""
        try:
            from hecos.core.audio.device_manager import get_audio_config, _save_audio_config
            acfg = get_audio_config()
            new_val = not acfg.get("voice_status", True)

            sm = _sm()
            if sm is not None:
                sm.voice_status = new_val

            acfg["voice_status"] = new_val
            if _save_audio_config(acfg):
                logger.info(f"[WebUI] TTS toggled to {new_val} and saved.")
            else:
                logger.error("[WebUI] Failed to save TTS toggle.")
            if not new_val:
                stopped_via_manager = False
                try:
                    from hecos.core.audio.tts_manager import TTSManager
                    TTSManager.stop()
                    stopped_via_manager = True
                except Exception:
                    pass
                if not stopped_via_manager:
                    try:
                        from hecos.core.proactive.voice_dispatcher import ProactiveVoiceDispatcher
                        ProactiveVoiceDispatcher.stop_active_playback()
                    except Exception:
                        pass
            try:
                from hecos.core.processing import processore
                processore.configure(cfg_mgr.config)
            except Exception:
                pass
            return jsonify({"ok": True, "voice_status": new_val})
        except Exception as exc:
            logger.error(f"[WebUI] toggle_tts error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/toggle/ptt", methods=["POST"])
    def toggle_ptt():
        """Toggle push_to_talk flag.
        PTT can only be ENABLED if listening_status (continuous MIC) is also ON."""
        try:
            sm = _sm()
            from hecos.core.audio.device_manager import get_audio_config, _save_audio_config
            acfg = get_audio_config()
            current_ptt = acfg.get("push_to_talk", False)
            new_val = not current_ptt

            # Guard: PTT cannot be enabled if MIC is OFF
            if new_val and not acfg.get("listening_status", True):
                return jsonify({
                    "ok": False,
                    "error": "Enable MIC (continuous listening) before activating PTT.",
                    "push_to_talk": False
                }), 400

            acfg["push_to_talk"] = new_val
            if _save_audio_config(acfg):
                logger.info(f"[WebUI] PTT toggled to {new_val} and saved.")
            else:
                logger.error("[WebUI] Failed to save PTT toggle.")
            if sm is not None:
                sm.push_to_talk = new_val
            try:
                from hecos.core.audio import ptt_bus
                ptt_bus.update_cache()
            except Exception:
                pass
            return jsonify({"ok": True, "push_to_talk": new_val})
        except Exception as exc:
            logger.error(f"[WebUI] toggle_ptt error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/stop", methods=["POST"])
    def audio_stop():
        """Stop any active TTS, SFX, alarm, or sound preview playback."""
        try:
            from hecos.core.system.panic_control import silence_all_audio
            res = silence_all_audio()
            sm = _sm()
            if sm:
                sm.system_speaking = False
                sm.speaking_session_id = None
                sm.speaking_persona = ""
                sm.speaking_source = ""
            return jsonify({"ok": True, "stopped_audio": res.get("stopped_audio", [])})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/audio/history/info", methods=["GET"])
    def audio_history_info():
        """Returns count and total size of WAV files in media/audio/history/."""
        try:
            from hecos.modules.web_ui.routes_chat_tts import HISTORY_DIR
            files = glob.glob(os.path.join(HISTORY_DIR, "*.wav"))
            total_bytes = sum(os.path.getsize(f) for f in files if os.path.exists(f))
            size_mb = round(total_bytes / (1024 * 1024), 2)
            return jsonify({"ok": True, "count": len(files), "size_mb": size_mb})
        except Exception as e:
            logger.error(f"[WebUI] audio_history_info error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/audio/history/clear", methods=["POST"])
    def audio_history_clear():
        """Deletes all WAV files in media/audio/history/."""
        try:
            from hecos.modules.web_ui.routes_chat_tts import HISTORY_DIR
            files = glob.glob(os.path.join(HISTORY_DIR, "*.wav"))
            deleted = 0
            for f in files:
                try:
                    os.remove(f)
                    deleted += 1
                except Exception:
                    pass
            logger.info(f"[WebUI] audio_history_clear: deleted {deleted} file(s).")
            return jsonify({"ok": True, "deleted": deleted})
        except Exception as e:
            logger.error(f"[WebUI] audio_history_clear error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/system/panic_status", methods=["GET"])
    @login_required
    def api_system_panic_status():
        try:
            from hecos.core.system.panic_control import get_panic_status
            return jsonify(get_panic_status())
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/system/panic_stop", methods=["POST"])
    @login_required
    def api_system_panic_stop():
        try:
            from hecos.core.system.panic_control import trigger_panic_stop
            return jsonify(trigger_panic_stop())
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/system/panic_resume", methods=["POST"])
    @login_required
    def api_system_panic_resume():
        try:
            from hecos.core.system.panic_control import resume_from_panic
            return jsonify(resume_from_panic())
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/quick_controls", methods=["GET"])
    @login_required
    def quick_controls_popout_page():
        """Standalone detachable Quick Controls remote for secondary monitors."""
        try:
            from hecos import __version__ as _ver
        except Exception:
            _ver = "0.59"
        return render_template("quick_controls_popout.html", version=_ver)


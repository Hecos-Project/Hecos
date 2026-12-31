"""
Hecos Web UI - Audio Settings, Filters and Cache Routes
Endpoints for audio configuration, active TTS presets, regex filters, available voices, and audio cache management.
"""

from flask import request, jsonify


def register_audio_settings_routes(app, cfg_mgr, root_dir, logger, get_sm=None):
    """Registers audio settings, filters, voices and cache stats endpoints."""
    def _sm():
        return get_sm() if callable(get_sm) else get_sm

    @app.route("/api/audio/config", methods=["GET", "POST"])
    def manage_audio_config():
        """Gets or updates advanced audio settings in config_audio.json."""
        from hecos.core.audio.device_manager import get_audio_config, _save_audio_config

        if request.method == "GET":
            try:
                return jsonify({"ok": True, "config": get_audio_config()})
            except Exception as exc:
                return jsonify({"ok": False, "error": str(exc)}), 500

        if request.method == "POST":
            try:
                data = request.get_json(force=True) or {}
                cfg = get_audio_config()
                prev_active = cfg.get("active_engine", "piper")
                prev_piper_auto = bool(cfg.get("piper_autostart", True))
                prev_stt_engine = cfg.get("stt_engine", "whisper_local")
                prev_whisper = dict(cfg.get("stt_whisper") or {})
                allow_empty_presets = bool(data.get("_allow_empty_presets"))
                preset_dict_keys = {
                    "kokoro_presets", "kokoro_inference_presets",
                    "xtts_presets", "xtts_inference_presets",
                    "fish_speech_presets", "fish_speech_inference_presets",
                    "piper_presets", "piper_inference_presets"
                }
                for k in [
                    "active_engine", "kokoro", "kokoro_presets", "kokoro_inference_presets",
                    "xtts", "xtts_presets", "xtts_inference_presets", "fish_speech",
                    "fish_speech_presets", "fish_speech_inference_presets", "voice_status",
                    "listening_status", "stt_engine", "stt_allow_cloud", "stt_allow_cloud_in_incognito", "stt_language", "stt_whisper", "ambient_perception", "audio_sources", "piper_autostart", "piper_path", "onnx_model", "speed", "noise_scale",
                    "noise_w", "sentence_silence", "volume", "piper_timeout", "energy_threshold",
                    "silence_timeout", "phrase_limit", "tts_history_max_files", "push_to_talk",
                    "ptt_hotkey", "ptt_sources", "custom_ptt_key",
                    "piper_current_preset", "piper_presets", "piper_current_inference_preset", "piper_inference_presets"
                ]:
                    if k in data:
                        if k == "stt_language":
                            cfg[k] = str(data[k] or "auto").strip() or "auto"
                            continue
                        if k == "stt_engine":
                            eng = str(data[k] or "whisper_local").strip().lower()
                            cfg[k] = eng if eng in ("whisper_local", "google") else "whisper_local"
                            continue
                        if k in ("stt_allow_cloud", "stt_allow_cloud_in_incognito"):
                            cfg[k] = bool(data[k])
                            continue
                        if k == "stt_whisper" and isinstance(data[k], dict):
                            merged = dict(cfg.get("stt_whisper") or {})
                            merged.update(data[k])
                            cfg[k] = merged
                            continue
                        if k == "ambient_perception" and isinstance(data[k], dict):
                            merged = dict(cfg.get("ambient_perception") or {})
                            merged.update(data[k])
                            cfg[k] = merged
                            continue
                        if k == "audio_sources" and isinstance(data[k], dict):
                            merged = dict(cfg.get("audio_sources") or {})
                            merged.update(data[k])
                            cfg[k] = merged
                            continue
                        if (k in preset_dict_keys and isinstance(data[k], dict) and
                                len(data[k]) == 0 and len(cfg.get(k) or {}) > 0 and not allow_empty_presets):
                            logger.warning(f"[WebUI] Prevented accidental empty overwrite of '{k}' in audio.yaml.")
                            continue
                        cfg[k] = data[k]

                # Auto-disable PTT when System Listening (F4) is turned OFF
                if "listening_status" in data and not bool(cfg.get("listening_status", True)):
                    if cfg.get("push_to_talk", False):
                        cfg["push_to_talk"] = False

                _save_audio_config(cfg)

                # Coordinate TTS runtime lifecycle on engine switch or autostart toggle
                try:
                    from hecos.core.audio.tts_manager import handle_active_engine_switch, get_piper
                    new_active = cfg.get("active_engine", "piper")
                    if new_active != prev_active:
                        handle_active_engine_switch(prev_active, new_active, cfg)
                    if not prev_piper_auto and bool(cfg.get("piper_autostart", True)):
                        get_piper().preload(delay=0.1, blocking=False)
                except Exception as _tle:
                    logger.warning(f"[WebUI] TTS lifecycle sync on config save notice: {_tle}")

                # Coordinate STT runtime lifecycle on engine/model change
                try:
                    new_stt_engine = cfg.get("stt_engine", "whisper_local")
                    new_whisper = dict(cfg.get("stt_whisper") or {})
                    if prev_stt_engine == "whisper_local" and new_stt_engine != "whisper_local":
                        from hecos.core.audio.stt import unload_local_stt
                        unload_local_stt()
                    elif new_stt_engine == "whisper_local" and bool(new_whisper.get("autostart", True)):
                        model_changed = new_whisper.get("model_size") != prev_whisper.get("model_size")
                        backend_changed = new_whisper.get("backend") != prev_whisper.get("backend")
                        auto_enabled = (not prev_whisper.get("autostart", True)) and bool(new_whisper.get("autostart", True))
                        if prev_stt_engine != "whisper_local" or model_changed or backend_changed or auto_enabled:
                            from hecos.core.audio.stt import preload_configured_stt
                            preload_configured_stt(delay=0.2, force=True)
                except Exception as _sle:
                    logger.warning(f"[WebUI] STT lifecycle sync on config save notice: {_sle}")

                # Sync with running StateManager
                sm = _sm()
                if sm:
                    if "listening_status" in data:
                        sm.listening_status = bool(cfg.get("listening_status", False))
                        if not sm.listening_status:
                            sm.push_to_talk = False
                    if "voice_status" in data:
                        sm.voice_status = bool(cfg.get("voice_status", False))
                    if "push_to_talk" in data and sm.listening_status:
                        sm.push_to_talk = bool(data["push_to_talk"])

                if data.get("voice_status") is False:
                    try:
                        from hecos.core.audio.tts_manager import TTSManager
                        TTSManager.stop()
                    except Exception:
                        pass
                    try:
                        from hecos.core.proactive.voice_dispatcher import ProactiveVoiceDispatcher
                        ProactiveVoiceDispatcher.stop_active_playback()
                    except Exception:
                        pass

                try:
                    from hecos.core.audio import ptt_bus
                    ptt_bus.update_cache()
                except Exception:
                    pass

                # If voice capabilities changed, we must update the processor
                if any(k in data for k in ["voice_status", "listening_status"]):
                    try:
                        from hecos.core.processing import processore
                        processore.configure(cfg_mgr.config)
                    except Exception:
                        pass

                return jsonify({"ok": True})
            except Exception as exc:
                logger.error(f"[WebUI] manage_audio_config POST error: {exc}")
                return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/filters", methods=["GET", "POST"])
    def manage_tts_filters():
        """Gets or updates TTS filters config."""
        try:
            from hecos.core.audio.tts_filter.config import get_filter_config, save_filter_config
            if request.method == "GET":
                return jsonify({"ok": True, "config": get_filter_config()})
            elif request.method == "POST":
                data = request.get_json(force=True) or {}
                if save_filter_config(data):
                    return jsonify({"ok": True})
                else:
                    return jsonify({"ok": False, "error": "Failed to save filters"}), 500
        except Exception as exc:
            logger.error(f"[WebUI] manage_tts_filters error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route('/api/audio/voices', methods=['GET'])
    def get_audio_voices():
        """Returns available voices for all or a specific TTS engine."""
        engine = request.args.get('engine', 'all')
        try:
            from hecos.core.audio.tts_manager import TTSManager
            if engine == 'all':
                return jsonify({
                    "piper": TTSManager.get_available_voices("piper"),
                    "kokoro": TTSManager.get_available_voices("kokoro"),
                    "xtts2": TTSManager.get_available_voices("xtts2"),
                    "fish_speech": TTSManager.get_available_voices("fish_speech")
                })
            else:
                return jsonify(TTSManager.get_available_voices(engine))
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route('/api/audio/cache/stats', methods=['GET'])
    def tts_cache_stats():
        """Returns statistics of the TTS persistent audio cache."""
        try:
            from hecos.core.audio.tts_cache import TTSCache
            stats = TTSCache.get_instance().get_stats()
            return jsonify({"ok": True, "stats": stats})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route('/api/audio/cache/clear', methods=['POST'])
    def tts_cache_clear():
        """Clears all cached TTS audio files."""
        try:
            from hecos.core.audio.tts_cache import TTSCache
            deleted = TTSCache.get_instance().clear()
            logger.info(f"[WebUI] User cleared TTS cache ({deleted} files deleted).")
            return jsonify({"ok": True, "deleted_count": deleted})
        except Exception as exc:
            logger.error(f"[WebUI] tts_cache_clear error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/stt-status", methods=["GET"])
    def stt_engine_status():
        """Returns Speech-to-Text engines availability, CUDA info, and loaded Whisper model state."""
        try:
            from hecos.core.audio.device_manager import get_audio_config
            from hecos.core.audio.stt import get_stt_status
            return jsonify(get_stt_status(get_audio_config()))
        except Exception as exc:
            logger.error(f"[WebUI] stt_engine_status error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/stt/runtime", methods=["POST"])
    def stt_engine_runtime():
        """Preload, restart, or unload the local Whisper STT model from RAM/VRAM."""
        try:
            data = request.get_json(force=True) or {}
            action = str(data.get("action") or "unload").strip().lower()
            if action in ("start", "load"):
                action = "preload"
            elif action == "stop":
                action = "unload"

            from hecos.core.audio.device_manager import get_audio_config
            from hecos.core.audio.stt import get_stt_status, preload_local_stt, unload_local_stt

            if action in ("preload", "restart"):
                wcfg = data.get("stt_whisper") if isinstance(data.get("stt_whisper"), dict) else None
                if action == "restart":
                    unload_local_stt()
                if data.get("async"):
                    import threading
                    threading.Thread(
                        target=preload_local_stt,
                        args=(wcfg,),
                        daemon=True,
                        name="hecos-stt-preload",
                    ).start()
                    verb = "restart" if action == "restart" else "load"
                    return jsonify({
                        "ok": True,
                        "status": get_stt_status(get_audio_config()),
                        "started": True,
                        "message": f"Whisper STT {verb} started in background.",
                    })
                res = preload_local_stt(wcfg)
                return jsonify({
                    "ok": True,
                    "runtime": res,
                    "status": get_stt_status(get_audio_config()),
                    "message": f"Whisper STT '{res.get('model_size', '')}' loaded on {res.get('device', 'cpu')}.",
                })
            if action == "unload":
                unload_local_stt()
                return jsonify({
                    "ok": True,
                    "status": get_stt_status(get_audio_config()),
                    "message": "Whisper STT model unloaded and RAM/VRAM freed.",
                })
            return jsonify({"ok": False, "error": f"Unknown STT runtime action: {action}"}), 400
        except Exception as exc:
            logger.error(f"[WebUI] stt_engine_runtime error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    # ── Shared Audio Perception Core (Ambient Filter, Silero VAD & Live Debug) ──

    @app.route("/api/audio/perception/status", methods=["GET"])
    def get_audio_perception_status():
        try:
            from hecos.core.audio.perception import get_audio_perception
            inc_raw = str(request.args.get("include_journal", "1")).strip().lower()
            inc_journal = inc_raw not in ("0", "false", "no")
            try:
                j_limit = int(request.args.get("limit", "300"))
            except Exception:
                j_limit = 300
            return jsonify(get_audio_perception().get_status(include_journal=inc_journal, journal_limit=j_limit))
        except Exception as exc:
            logger.error(f"[WebUI] perception/status error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/perception/vad-download", methods=["POST"])
    def download_audio_perception_vad():
        try:
            from hecos.core.audio.perception import download_silero_vad
            return jsonify(download_silero_vad(blocking=False))
        except Exception as exc:
            logger.error(f"[WebUI] perception/vad-download error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/perception/clear", methods=["POST"])
    def clear_audio_perception_context():
        try:
            from hecos.core.audio.perception import get_audio_perception
            get_audio_perception().clear_context()
            return jsonify({"ok": True, "status": get_audio_perception().get_status()})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/perception/journal/retention", methods=["POST"])
    def set_audio_perception_journal_retention():
        """Update Audio Perception Journal retention and immediately prune older records."""
        try:
            from hecos.core.audio.device_manager import get_audio_config, _save_audio_config
            from hecos.core.audio.perception import get_audio_perception
            from hecos.core.audio.perception.journal import VALID_PERCEPTION_RETENTIONS

            data = request.get_json(silent=True) or {}
            retention = str(data.get("retention") or "").strip().lower()
            if retention not in VALID_PERCEPTION_RETENTIONS:
                return jsonify({"ok": False, "error": f"Invalid retention '{retention}'"}), 400

            cfg = get_audio_config() or {}
            ap = dict(cfg.get("ambient_perception") or {})
            ap["journal_retention"] = retention
            cfg["ambient_perception"] = ap
            _save_audio_config(cfg)

            svc = get_audio_perception()
            purged = svc.journal.apply_retention(retention)
            status = svc.get_status()
            return jsonify({"ok": True, "retention": retention, "purged": purged, "status": status})
        except Exception as exc:
            logger.error(f"[WebUI] perception/journal/retention error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/perception/journal/clear", methods=["POST"])
    def clear_audio_perception_journal():
        """Permanently delete all stored Audio Perception Journal logs."""
        try:
            from hecos.core.audio.perception import get_audio_perception
            svc = get_audio_perception()
            svc.clear_journal()
            return jsonify({"ok": True, "status": svc.get_status()})
        except Exception as exc:
            logger.error(f"[WebUI] perception/journal/clear error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    # ── Instant Zero-LLM Voice Aliases ──

    @app.route("/api/audio/perception/aliases/save", methods=["POST"])
    def save_audio_voice_aliases():
        """Persist `voice_aliases_enabled` and `voice_aliases` list (or reset to defaults)."""
        try:
            from hecos.core.audio.device_manager import get_audio_config, _save_audio_config
            from hecos.core.audio.perception import get_audio_perception
            from hecos.core.audio.perception.voice_aliases import default_voice_aliases, sanitize_alias_list

            data = request.get_json(silent=True) or {}
            cfg = get_audio_config() or {}
            ap = dict(cfg.get("ambient_perception") or {})
            if "voice_aliases_enabled" in data:
                ap["voice_aliases_enabled"] = bool(data.get("voice_aliases_enabled"))
            if "voice_alias_preset" in data:
                ap["voice_alias_preset"] = str(data.get("voice_alias_preset") or "active").strip() or "active"
            if data.get("reset_defaults"):
                ap["voice_aliases"] = default_voice_aliases()
            elif "voice_aliases" in data:
                ap["voice_aliases"] = sanitize_alias_list(data.get("voice_aliases"))
            cfg["ambient_perception"] = ap
            _save_audio_config(cfg)
            return jsonify({"ok": True, "status": get_audio_perception().get_status()})
        except Exception as exc:
            logger.error(f"[WebUI] perception/aliases/save error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/audio/perception/aliases/test", methods=["POST"])
    def test_audio_voice_alias():
        """Trigger a single voice alias immediately from the WebUI for live testing."""
        try:
            from hecos.core.audio.device_manager import get_audio_config
            from hecos.core.audio.perception.voice_aliases import execute_voice_alias, sanitize_alias_entry
            data = request.get_json(silent=True) or {}
            clean = sanitize_alias_entry(data.get("alias") or data)
            if not clean or not clean.get("value"):
                return jsonify({"ok": False, "error": "Alias value is required."}), 400
            clean["matched_trigger"] = (str(clean.get("triggers") or "test").split(",")[0]).strip() or "test"
            ap_cfg = (get_audio_config() or {}).get("ambient_perception") or {}
            vp = str(data.get("voice_preset") or ap_cfg.get("voice_alias_preset") or "active")
            res = execute_voice_alias(
                clean,
                transcript=clean["matched_trigger"],
                source_id="webui_test",
                source_label="UI Test",
                voice_preset=vp,
            )
            if res.get("action_type") == "command" and res.get("command"):
                from hecos.modules.web_ui.server import get_state_manager
                sm = get_state_manager()
                if sm is not None:
                    sm.add_event("voice_detected", {"text": res["command"], "standalone": True, "source_id": "webui_test"})
            return jsonify(res)
        except Exception as exc:
            logger.error(f"[WebUI] perception/aliases/test error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500


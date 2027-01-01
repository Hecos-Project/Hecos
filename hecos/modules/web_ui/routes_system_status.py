"""

routes_system_status.py

────────────────────────────────────────────────────────────────────────────

Hecos WebUI — System Status API

Registers: GET /hecos/status

────────────────────────────────────────────────────────────────────────────

"""

import os

import yaml

import urllib.parse

from datetime import datetime

from flask import jsonify, request





def init_system_status_routes(app, cfg_mgr, root_dir, logger, get_sm, cpu_cache, get_vram_usage):

    """Register the /hecos/status endpoint."""



    def _sm():

        return get_sm() if callable(get_sm) else get_sm



    @app.route("/hecos/status", methods=["GET"])

    def get_status():

        try:

            import psutil

            cfg     = cfg_mgr.config

            backend = cfg.get("backend", {}).get("type", "?")

            if   backend == "cloud":  model = cfg.get("backend", {}).get("cloud",  {}).get("model", "?")

            elif backend == "ollama": model = cfg.get("backend", {}).get("ollama", {}).get("model", "?")

            elif backend == "kobold": model = cfg.get("backend", {}).get("kobold", {}).get("model", "?")

            elif backend == "llama_cpp": model = cfg.get("backend", {}).get("llama_cpp", {}).get("model", "?")

            elif backend == "hybrid":

                # Show the currently-active source, not just "hybrid"

                active_source = cfg.get("backend", {}).get("active_model_source", "cloud")

                backend = active_source  # override so sidebar shows "CLOUD" or "OLLAMA"

                if   active_source == "cloud":     model = cfg.get("backend", {}).get("cloud",  {}).get("model", "?")

                elif active_source == "ollama":    model = cfg.get("backend", {}).get("ollama", {}).get("model", "?")

                elif active_source == "kobold":    model = cfg.get("backend", {}).get("kobold", {}).get("model", "?")

                elif active_source == "llama_cpp": model = cfg.get("backend", {}).get("llama_cpp", {}).get("model", "?")

                else:

                    # Fallback: prefer cloud then ollama

                    cloud_m  = cfg.get("backend", {}).get("cloud",  {}).get("model", "")

                    ollama_m = cfg.get("backend", {}).get("ollama", {}).get("model", "")

                    model = cloud_m or ollama_m or "?"

            else: model = "?"







            sm = _sm()

            last_tool = None

            tokens_p = 0

            tokens_c = 0

            last_model_live = None



            ptt_on = False

            if sm is not None:

                mic_on          = sm.listening_status

                tts_on          = sm.voice_status

                ptt_on          = sm.push_to_talk

                last_tool       = sm.last_tool

                tokens_p        = sm.last_tokens_prompt

                tokens_c        = sm.last_tokens_completion

                last_model_live = sm.last_model

            else:

                from hecos.core.audio.device_manager import get_audio_config

                acfg   = get_audio_config()

                mic_on = acfg.get("listening_status", False)

                tts_on = acfg.get("voice_status", False)

                ptt_on = acfg.get("push_to_talk", False)



            # Enforce PTT dependency: PTT cannot be ON if MIC is OFF

            if not mic_on:

                ptt_on = False



            active_model = model

            mic_status   = "ON" if mic_on else "OFF"

            tts_status   = "ON" if tts_on else "OFF"

            ptt_status   = "ON" if ptt_on else "OFF"



            config_path = cfg_mgr.yaml_path

            mtime = os.path.getmtime(config_path) if os.path.exists(config_path) else 0

            ts    = datetime.fromtimestamp(mtime).strftime("%H:%M:%S") if mtime else "?"



            persona = cfg.get("ai", {}).get("active_personality", "Hecos_System_Soul")



            # If a global preset is active, use its persona instead of system.yaml

            # (system.yaml may lag behind the in-memory preset activation)

            active_preset_id = cfg.get("ai", {}).get("active_global_preset")
            active_preset_name = ""
            _active_tts_engine = None
            _active_tts_voice = None
            _active_soul_voice = None

            if active_preset_id:

                try:

                    from hecos.core.global_presets import get_soul

                    active_soul = get_soul(active_preset_id)

                    if active_soul:

                        active_preset_name = str(getattr(active_soul.meta, "name", "") or active_preset_id)

                        if active_soul.persona and active_soul.persona.soul_file:

                            persona = active_soul.persona.soul_file

                        if active_soul.model and active_soul.model.backend_type:

                            backend = active_soul.model.backend_type

                            if active_soul.model.model_name:

                                active_model = active_soul.model.model_name

                        if active_soul.voice and getattr(active_soul.voice, "tts_engine", None):

                            _active_soul_voice = active_soul.voice
                            _active_tts_engine = active_soul.voice.tts_engine
                            _active_tts_voice = getattr(active_soul.voice, "tts_voice", None)

                except Exception:

                    pass  # Fall back to system.yaml value



            if persona.endswith(".yaml"):

                persona = persona[:-5]



            # Telemetry is now stateless - the endpoint provides the data,

            # and the frontend widget decides what to display based on its autonomous config.

            

            from hecos.core.persona.persona_media import PersonaMediaManager

            avatar_info = PersonaMediaManager.resolve_avatar(persona)

            avatar_path = avatar_info.get("url", "/assets/Hecos_Logo_SQR_NBG_LogoOnly.png")



            # Resolve Payload Control / Tool Mode (global -> active preset -> optional session override)

            pctrl = dict(cfg.get("payload_control", {}) or {})

            if active_preset_id:

                try:

                    from hecos.core.global_presets import get_soul

                    active_soul = get_soul(active_preset_id)

                    soul_pc = (getattr(active_soul, "payload", None) or getattr(active_soul, "payload_control", None)) if active_soul else None

                    if soul_pc:

                        soul_dict = soul_pc.model_dump(exclude_none=True) if hasattr(soul_pc, "model_dump") else dict(soul_pc)

                        pctrl.update(soul_dict)

                except Exception:

                    pass



            # Apply Persistent Quick Controls HOLD override (quick_controls_payload.json)
            try:
                from hecos.core.constants import CONFIG_DATA_DIR
                qc_lock_path = os.path.join(CONFIG_DATA_DIR, "quick_controls_payload.json")
                if os.path.exists(qc_lock_path):
                    import json as _qc_json
                    with open(qc_lock_path, "r", encoding="utf-8") as _qcf:
                        _qc_d = _qc_json.load(_qcf)
                    if isinstance(_qc_d, dict) and _qc_d.get("persistent") is True and isinstance(_qc_d.get("overrides"), dict):
                        pctrl.update(_qc_d["overrides"])
            except Exception:
                pass

            sid = request.args.get("session_id")

            if sid:

                try:

                    from hecos.memory.session_config_db import get_session_config

                    sess_ov = get_session_config(sid) or {}

                    sess_pc = sess_ov.get("payload_control")

                    if isinstance(sess_pc, dict):

                        pctrl.update(sess_pc)

                except Exception:

                    pass



            disable_tools = cfg.get("disable_tools", False)

            send_tools = bool(pctrl.get("send_tools", True))

            send_slash = bool(pctrl.get("send_slash_commands", True))

            tool_selection_mode = str(pctrl.get("tool_selection_mode") or "all").strip().lower()

            if tool_selection_mode != "custom":

                tool_selection_mode = "all"

            selected_tools_list = pctrl.get("selected_tools") or []

            if disable_tools:

                tool_mode = "disabled"

            elif send_tools:

                tool_mode = "custom" if tool_selection_mode == "custom" else "native"

            elif send_slash:

                tool_mode = "direct"

            else:

                tool_mode = "off"



            cpu_val = cpu_cache.get("value", 0)

            ram_val = psutil.virtual_memory().percent

            vram_val = get_vram_usage()



            pending_restart_list = []

            try:

                from hecos.modules.web_ui.routes_packages_helpers import get_pending_restart_ids

                pending_restart_list = sorted(get_pending_restart_ids())

            except Exception:

                pass



            try:
                from hecos.core.llm.payload_tracker import classify_backend_metadata, classify_audio_backend_metadata
                _b_meta = classify_backend_metadata(backend, active_model)
            except Exception:
                _b_meta = {"backend_mode": "", "provider": "", "backend_label": backend}
                classify_audio_backend_metadata = None

            _backend_health = None
            try:
                from hecos.core.llm.backend_health import check_active_backend_health
                _backend_health = check_active_backend_health(cfg, backend, active_model, _b_meta)
            except Exception as _bh_exc:
                _backend_health = {
                    "online": False,
                    "backend_type": str(backend or "").lower(),
                    "backend_mode": _b_meta.get("backend_mode", ""),
                    "provider": _b_meta.get("provider", ""),
                    "label": _b_meta.get("backend_label", backend),
                    "model": str(active_model or ""),
                    "endpoint": "",
                    "detail": f"Check error: {str(_bh_exc)[:80]}",
                }

            _audio_meta = {}
            try:
                from hecos.core.audio.device_manager import get_audio_config as _get_acfg
                _acfg_live = dict(_get_acfg() or {})
                # Resolve engine-specific preset voice fallbacks from active Global Preset when tts_voice is unset
                if _active_soul_voice is not None and _active_tts_engine:
                    _eng_l = str(_active_tts_engine).strip().lower()
                    if not _active_tts_voice:
                        if _eng_l == "piper":
                            _pp_name = getattr(_active_soul_voice, "piper_preset", None)
                            _pp = (_acfg_live.get("piper_presets") or {}).get(_pp_name) if _pp_name else None
                            if isinstance(_pp, dict) and _pp.get("onnx_model"):
                                _active_tts_voice = _pp["onnx_model"]
                        elif _eng_l == "kokoro":
                            _active_tts_voice = getattr(_active_soul_voice, "kokoro_voice", None)
                            if not _active_tts_voice:
                                _kp_name = getattr(_active_soul_voice, "kokoro_preset", None)
                                _kp = (_acfg_live.get("kokoro_presets") or {}).get(_kp_name) if _kp_name else None
                                if isinstance(_kp, dict) and _kp.get("voice"):
                                    _active_tts_voice = _kp["voice"]
                        elif _eng_l in ("xtts", "xtts2"):
                            _active_tts_voice = getattr(_active_soul_voice, "xtts_speaker_wav", None)
                        elif _eng_l in ("fish", "fish_speech"):
                            _active_tts_voice = (
                                getattr(_active_soul_voice, "fish_reference_audio", None)
                                or getattr(_active_soul_voice, "fish_reference_id", None)
                            )
                    if _eng_l in ("fish", "fish_speech") and getattr(_active_soul_voice, "fish_api_url", None):
                        _fs_copy = dict(_acfg_live.get("fish_speech") or {})
                        _fs_copy["api_url"] = _active_soul_voice.fish_api_url
                        _acfg_live["fish_speech"] = _fs_copy
                if classify_audio_backend_metadata is not None:
                    _audio_meta = classify_audio_backend_metadata(
                        audio_cfg=_acfg_live,
                        tts_engine=_active_tts_engine,
                        tts_voice=_active_tts_voice,
                    )
            except Exception:
                _audio_meta = {}

            _ctx_info = {"approx_tokens": 0, "num_ctx": 0, "usage_pct": 0.0}
            try:
                from hecos.core.llm.payload_tracker import LAST_PAYLOAD_INFO
                _ctx_info = {
                    "approx_tokens": int(LAST_PAYLOAD_INFO.get("approx_tokens") or 0),
                    "num_ctx": int(LAST_PAYLOAD_INFO.get("num_ctx") or 0),
                    "usage_pct": float(LAST_PAYLOAD_INFO.get("usage_pct") or 0.0),
                }
            except Exception:
                pass
            last_command = str(getattr(sm, "last_command", "") or "") if sm is not None else ""

            return jsonify({

                "backend":       backend.upper(),

                "backend_mode":  _b_meta["backend_mode"],

                "provider":      _b_meta["provider"],

                "backend_label": _b_meta["backend_label"],

                "backend_health": _backend_health,

                "audio_backend": _audio_meta,

                "model":         active_model,

                "persona":    persona,

                "avatar":     avatar_path,

                "avatar_size": cfg.get("ai", {}).get("avatar_size", "medium"),

                "avatar_animate": cfg.get("ai", {}).get("avatar_animate", True),

                "mic":        mic_status,

                "tts":        tts_status,

                "ptt":        ptt_status,

                "cpu":        cpu_val,

                "ram":        ram_val,

                "vram":       vram_val,

                "config":     f"last save {ts}",

                "last_tool":  last_tool,

                "last_command": last_command,

                "active_preset_id": active_preset_id or "",

                "active_preset_name": active_preset_name or active_preset_id or "",

                "context_usage": _ctx_info,

                "tokens_p":   tokens_p,

                "tokens_c":   tokens_c,

                "show_reasoning":      cfg.get("routing_engine", {}).get("show_reasoning", True),

                "reasoning_collapsed": cfg.get("routing_engine", {}).get("reasoning_collapsed", True),

                "tool_mode":            tool_mode,

                "send_tools":           send_tools,

                "send_slash_commands":  send_slash,

                "tool_selection_mode":  tool_selection_mode,

                "selected_tools_count": len(selected_tools_list),

                "disable_tools":        disable_tools,

                "system_speaking":      bool(getattr(sm, "system_speaking", False)) if sm is not None else False,

                "speaking_session_id":  getattr(sm, "speaking_session_id", None) if (sm is not None and getattr(sm, "system_speaking", False)) else None,

                "speaking_persona":     getattr(sm, "speaking_persona", "") if (sm is not None and getattr(sm, "system_speaking", False)) else "",

                "speaking_source":      getattr(sm, "speaking_source", "") if (sm is not None and getattr(sm, "system_speaking", False)) else "",

                "pending_restart":     bool(pending_restart_list),

                "pending_restart_packages": pending_restart_list,

            })

        except Exception as exc:

            _ctx_info = {"approx_tokens": 0, "num_ctx": 0, "usage_pct": 0.0}
            try:
                from hecos.core.llm.payload_tracker import LAST_PAYLOAD_INFO
                _ctx_info = {
                    "approx_tokens": int(LAST_PAYLOAD_INFO.get("approx_tokens") or 0),
                    "num_ctx": int(LAST_PAYLOAD_INFO.get("num_ctx") or 0),
                    "usage_pct": float(LAST_PAYLOAD_INFO.get("usage_pct") or 0.0),
                }
            except Exception:
                pass
            last_command = str(getattr(sm, "last_command", "") or "") if sm is not None else ""

            return jsonify({"error": str(exc)}), 500

    @app.route("/api/mermaid/status", methods=["GET"])
    def get_mermaid_status():
        try:
            from hecos.core.package_manager import is_mermaid_enabled
            enabled = is_mermaid_enabled()
        except Exception:
            enabled = False
        return jsonify({"ok": True, "enabled": enabled, "version": "11.17.2"})


"""
hecos/modules/web_ui/routes_config_api.py
REST API endpoints for configuration management (save/load/options).
"""
import os
import glob
import time
from flask import request, jsonify
from hecos.core.logging import logger

# ── Server-side options cache ─────────────────────────────────────────────────
# Avoids expensive YAML reload + filesystem glob + personality sync on every
# tab click or /hecos/options request. Invalidated on config save or after TTL.
_OPTIONS_CACHE: dict = {}
_OPTIONS_CACHE_TS: float = 0.0
_OPTIONS_CACHE_TTL: float = 60.0  # seconds


def _invalidate_options_cache():
    """Call this after a config save to force a fresh build on next request."""
    global _OPTIONS_CACHE_TS
    _OPTIONS_CACHE_TS = 0.0


def _build_options_dict(cfg_mgr, fast=False):
    """Build the zoptions dict containing model lists, Piper voices, personalities.
    Results are cached in memory for _OPTIONS_CACHE_TTL seconds to avoid
    repeated disk I/O and filesystem scans on every tab click.
    """
    global _OPTIONS_CACHE, _OPTIONS_CACHE_TS

    now = time.monotonic()
    if _OPTIONS_CACHE and (now - _OPTIONS_CACHE_TS) < _OPTIONS_CACHE_TTL:
        return _OPTIONS_CACHE

    cfg = cfg_mgr.config

    hecos_root  = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    piper_path_dir = os.path.join(hecos_root, 'bin', 'piper')
    try:
        onnx_files = [os.path.basename(f) for f in glob.glob(os.path.join(piper_path_dir, "*.onnx"))]
        if not onnx_files:
            onnx_files = ["it_IT-aurora-medium.onnx"]
    except Exception:
        onnx_files = ["it_IT-aurora-medium.onnx"]

    categorized   = {}
    ollama_models = []
    categorized = {}
    ollama_models = []
    try:
        from hecos.app.model_manager import ModelManager
        mm = ModelManager(cfg_mgr)
        categorized   = mm.get_available_models(fast_mode=True)
        ollama_models = categorized.get("Ollama (Local)", [])
    except Exception as _mm_e:
        import traceback as _tb
        logger.error(f"[WebUI] ModelManager failed in _build_options_dict: {_mm_e}\n{_tb.format_exc()}")

    try:
        cfg_mgr.sync_available_personalities()
        personalita = list(cfg_mgr.config.get("ai", {}).get("available_personalities", {}).values())
    except Exception as _p_e:
        logger.error(f"[WebUI] sync_available_personalities failed: {_p_e}")
        personalita = []

    cloud_models_flat = []
    cloud_by_provider = {}
    for cat, models in categorized.items():
        if "Cloud" in cat:
            cloud_models_flat.extend(models)
            provider = cat.replace("Cloud (", "").replace(")", "").lower()
            cloud_by_provider[provider] = models

    result = {
        "piper_voices":  onnx_files,
        "piper_dir":     piper_path_dir,
        "ollama_models": ollama_models,
        "llamacpp_models": categorized.get("LlamaCPP (Local)", []),
        "personalities": personalita,
        "cloud_models":  cloud_by_provider,
        "all_cloud":     cloud_models_flat,
    }

    _OPTIONS_CACHE    = result
    _OPTIONS_CACHE_TS = now
    return result


def register_config_api_routes(app, cfg_mgr, get_sm=None):
    """Register REST endpoints for configuration."""

    @app.route("/hecos/config", methods=["GET"])
    def get_config():
        """Returns the in-memory YAML configuration.

        Auto-reloads from disk if newly-added schema fields are missing from
        the in-memory config (happens when system.yaml is patched while the
        server is already running without a full restart).
        """
        try:
            cfg = cfg_mgr.config
            # Auto-heal: reload from YAML if new Ollama lifecycle fields are absent
            ollama_cfg = cfg.get("backend", {}).get("ollama", {})
            if "auto_start_server" not in ollama_cfg or "warmup_model" not in ollama_cfg:
                logger.info("[Config] New schema fields absent from memory - reloading config from disk.")
                cfg = cfg_mgr.reload()
            return jsonify(cfg)
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    @app.route("/api/config/reload", methods=["POST"])
    def reload_config():
        """Force a config reload from disk without restarting Hecos.
        Useful after patching YAML files while the server is running.
        """
        try:
            cfg = cfg_mgr.reload()
            _invalidate_options_cache()
            try:
                from hecos.modules.web_ui.routes_config_ui import clear_config_ui_cache
                clear_config_ui_cache()
            except Exception:
                pass
            logger.info("[Config] In-memory config reloaded from disk via API.")
            return jsonify({"ok": True, "message": "Config reloaded from disk."})
        except Exception as exc:
            logger.error(f"[Config] Reload failed: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/hecos/config", methods=["POST"])
    def post_config():
        """Saves configuration updates to disk and applies changes."""
        try:
            data = request.json
            if data is None:
                return jsonify({"ok": False, "error": "No JSON provided"}), 400

            # Guard: ensure sensitive credentials are never injected into system.yaml
            if isinstance(data, dict) and "hpm" in data and isinstance(data["hpm"], dict):
                from hecos.core.package_manager.repo_auth import strip_repo_secrets
                strip_repo_secrets(data["hpm"])

            prev_wui = dict((cfg_mgr.config.get("plugins") or {}).get("WEB_UI") or {})
            prev_presenter_enabled = bool(((cfg_mgr.config.get("plugins") or {}).get("PRESENTER") or {}).get("enabled", True))
            prev_vision_enabled = bool(((cfg_mgr.config.get("plugins") or {}).get("VISION") or {}).get("enabled", True))

            success = cfg_mgr.update_from_webui(data)
            if success:
                try:
                    from hecos.modules.web_ui.routes_config_ui import clear_config_ui_cache
                    clear_config_ui_cache()
                except Exception:
                    pass

                # Live-push Chat Interface updates (Welcome Mode / DCC / Export settings) via SSE
                try:
                    new_wui = (cfg_mgr.config.get("plugins") or {}).get("WEB_UI") or {}
                    chat_ui_keys = (
                        "chatui_welcome_mode",
                        "chatui_cursor_style",
                        "dcc_new_first",
                        "dcc_new_highlight_hours",
                        "chatui_show_msg_save_btn",
                        "chatui_show_topbar_server_pill",
                        "chatui_show_topbar_backend_pill",
                        "chatui_show_topbar_tools_pill",
                        "chatui_show_topbar_companion_pill",
                        "chatui_show_topbar_vision_pill",
                        "chatui_export_default_format",
                        "chatui_export_quick_save",
                        "chatui_export_include_meta",
                        "chatui_export_include_trace",
                        "chatui_export_include_thinking",
                        "chatui_export_default_dir",
                    )
                    if any(prev_wui.get(k) != new_wui.get(k) for k in chat_ui_keys):
                        sm_live = get_sm() if callable(get_sm) else get_sm
                        if sm_live and hasattr(sm_live, "add_event"):
                            sm_live.add_event("chat_ui_config_updated", {
                                "chatui_welcome_mode": new_wui.get("chatui_welcome_mode", "hybrid"),
                                "chatui_cursor_style": new_wui.get("chatui_cursor_style", "console"),
                                "dcc_new_first": bool(new_wui.get("dcc_new_first", True)),
                                "dcc_new_highlight_hours": int(new_wui.get("dcc_new_highlight_hours", 72)),
                                "chatui_show_msg_save_btn": bool(new_wui.get("chatui_show_msg_save_btn", True)),
                                "chatui_show_topbar_server_pill": bool(new_wui.get("chatui_show_topbar_server_pill", True)),
                                "chatui_show_topbar_backend_pill": bool(new_wui.get("chatui_show_topbar_backend_pill", True)),
                                "chatui_show_topbar_tools_pill": bool(new_wui.get("chatui_show_topbar_tools_pill", True)),
                                "chatui_show_topbar_companion_pill": bool(new_wui.get("chatui_show_topbar_companion_pill", True)),
                                "chatui_show_topbar_vision_pill": bool(new_wui.get("chatui_show_topbar_vision_pill", True)),
                                "chatui_export_default_format": str(new_wui.get("chatui_export_default_format", "md")),
                                "chatui_export_quick_save": bool(new_wui.get("chatui_export_quick_save", False)),
                                "chatui_export_include_meta": bool(new_wui.get("chatui_export_include_meta", True)),
                                "chatui_export_include_trace": bool(new_wui.get("chatui_export_include_trace", True)),
                                "chatui_export_include_thinking": bool(new_wui.get("chatui_export_include_thinking", False)),
                                "chatui_export_default_dir": str(new_wui.get("chatui_export_default_dir", "") or ""),
                                "persisted": True,
                            })
                except Exception as _sse_e:
                    logger.debug(f"[WebUI] chat_ui_config_updated SSE push error: {_sse_e}")

                # Live-sync Presenter Built-in Module enable/disable from Module Manager
                try:
                    new_presenter_enabled = bool(((cfg_mgr.config.get("plugins") or {}).get("PRESENTER") or {}).get("enabled", True))
                    if new_presenter_enabled != prev_presenter_enabled:
                        from hecos.modules.web_ui.extensions.presenter.config.store import load_presenter_config, save_presenter_config
                        from hecos.modules.web_ui.extensions.presenter.config.schema import should_engine_run
                        from hecos.modules.web_ui.extensions.presenter.engine import get_engine
                        from hecos.modules.web_ui.extensions.presenter.engine_commentary import unload_presenter_model_if_dedicated
                        from hecos.modules.web_ui.extensions.presenter.main import _serialize_config

                        p_cfg = load_presenter_config(cfg_mgr.config)
                        p_cfg.enabled = new_presenter_enabled
                        save_presenter_config(p_cfg)

                        if should_engine_run(p_cfg):
                            get_engine().start()
                            logger.info(f"[Presenter] Module ENABLED via Module Manager (chat_mode={p_cfg.chat_mode}).")
                        else:
                            get_engine().stop()
                            unload_presenter_model_if_dedicated(p_cfg)
                            logger.info("[Presenter] Module DISABLED via Module Manager — engine stopped.")

                        sm_live = get_sm() if callable(get_sm) else get_sm
                        if sm_live and hasattr(sm_live, "add_event"):
                            sm_live.add_event("presenter_config_updated", {"config": _serialize_config(p_cfg)})
                except Exception as _pr_e:
                    logger.warning(f"[WebUI] Presenter built-in toggle sync error: {_pr_e}")

                # Live-sync Multimodal Perception (VISION) Built-in Module enable/disable from Module Manager
                try:
                    new_vision_enabled = bool(((cfg_mgr.config.get("plugins") or {}).get("VISION") or {}).get("enabled", True))
                    if new_vision_enabled != prev_vision_enabled:
                        from hecos.core.vision_core import get_vision_core, update_vision_core_sections
                        update_vision_core_sections({"enabled": new_vision_enabled})
                        svc = get_vision_core()
                        if new_vision_enabled:
                            svc.sync_from_config()
                            logger.info("[Vision] Multimodal Perception ENABLED via Module Manager.")
                        else:
                            svc.stop()
                            logger.info("[Vision] Multimodal Perception DISABLED via Module Manager — engine stopped & relay cleared.")
                except Exception as _vis_e:
                    logger.warning(f"[WebUI] Vision built-in toggle sync error: {_vis_e}")
                # Auto-fix: if binary_path is a directory, resolve the actual exe inside it
                try:
                    import os as _os
                    _odata = data.get("backend", {}).get("ollama", {}) if isinstance(data, dict) else {}
                    _raw_bin = _odata.get("binary_path", "").strip()
                    if _raw_bin and _os.path.isdir(_raw_bin):
                        from hecos.core.llm.ollama_lifecycle import find_ollama_executable
                        _resolved = find_ollama_executable(_raw_bin)
                        if _resolved and _resolved != _raw_bin:
                            cfg_mgr.config.setdefault("backend", {}).setdefault("ollama", {})["binary_path"] = _resolved
                            cfg_mgr.save_config()
                            logger.info(f"[WebUI] Auto-fixed ollama binary_path: {_raw_bin!r} -> {_resolved!r}")
                except Exception as _fix_e:
                    logger.debug(f"[WebUI] binary_path auto-fix: {_fix_e}")

                # If auto_start_server or warmup_model is enabled, ensure Ollama & model residency match config
                try:
                    if isinstance(data, dict) and "backend" in data:
                        from hecos.core.llm.ollama_lifecycle import OllamaLifecycleManager, is_ollama_running
                        ollama_cfg_now = cfg_mgr.config.get("backend", {}).get("ollama", {})
                        our_url = ollama_cfg_now.get("url", "http://localhost:11434")
                        mgr = OllamaLifecycleManager.get_instance()
                        running_now = is_ollama_running(our_url, timeout=2)
                        if not running_now and ollama_cfg_now.get("auto_start_server"):
                            mgr.maybe_auto_start_server(cfg_mgr.config)
                            if ollama_cfg_now.get("warmup_model"):
                                mgr.maybe_warmup_model(cfg_mgr.config, delay=4.5)
                        elif running_now and ollama_cfg_now.get("warmup_model"):
                            mgr.maybe_warmup_model(cfg_mgr.config, delay=0.5)
                except Exception as _start_e:
                    logger.debug(f"[WebUI] Ollama live start/warmup check error: {_start_e}")

                def _bg_sync(cfg_snapshot):
                    try:
                        from hecos.core.system import module_loader
                        from hecos.core.processing import filtri
                        module_loader.update_capability_registry(cfg_snapshot, debug_log=False)
                        filtri.reset_cache()
                        logger.debug("[WebUI] Background processor sync completed.")
                    except Exception as e:
                        logger.debug(f"[WebUI] Processor background sync error: {e}")

                import threading
                import copy
                threading.Thread(target=_bg_sync, args=(copy.deepcopy(cfg_mgr.config),), daemon=True).start()

                _invalidate_options_cache()

                return jsonify({"ok": True})
            return jsonify({"ok": False, "error": "Save failed"}), 500
        except Exception as exc:
            logger.error(f"[WebUI] POST /config error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/hecos/options", methods=["GET"])
    def get_options():
        """Returns cached options for dropdowns."""
        return jsonify(_build_options_dict(cfg_mgr, fast=True))

    @app.route("/hecos/config/clear-cli-history", methods=["POST"])
    def clear_cli_history():
        """Clears the terminal CLI input history."""
        try:
            from hecos.ui import terminal_input
            terminal_input._cli_history = []
            terminal_input._cli_history_idx = -1
            terminal_input._cli_history_draft = ""
            hist_path = os.path.join(cfg_mgr.data_dir, "cli_history.json")
            if os.path.exists(hist_path):
                os.remove(hist_path)
            return jsonify({"ok": True})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/hecos/api/vram/status", methods=["GET"])
    def vram_status():
        """Returns current VRAM state and the adaptive context profile that would be selected."""
        try:
            from hecos.core.llm.adaptive import get_vram_status
            ollama_cfg = cfg_mgr.config.get("backend", {}).get("ollama", {})
            data = get_vram_status(ollama_cfg)
            return jsonify(data)
        except Exception as exc:
            logger.debug(f"[WebUI] vram_status error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/hecos/backend/ollama/status", methods=["GET"])
    def ollama_server_status():
        """Returns whether Ollama is currently running and responsive, plus binary detection info."""
        try:
            from hecos.core.llm.ollama_lifecycle import is_ollama_running, find_ollama_executable
            ollama_cfg = cfg_mgr.config.get("backend", {}).get("ollama", {})
            ollama_url = ollama_cfg.get("url", "http://localhost:11434")
            user_bin = ollama_cfg.get("binary_path", "")
            detected = find_ollama_executable(user_bin)
            running = is_ollama_running(ollama_url, timeout=1)
            return jsonify({
                "ok": True,
                "running": running,
                "url": ollama_url,
                "binary_path": user_bin,
                "detected_binary": detected or ""
            })
        except Exception as e:
            return jsonify({"ok": False, "running": False, "error": str(e)})

    @app.route("/hecos/backend/ollama/warmup", methods=["POST"])
    def warmup_ollama_model():
        """Triggers an immediate model pre-warm into GPU VRAM."""
        try:
            import copy
            from hecos.core.llm.ollama_lifecycle import (
                OllamaLifecycleManager,
                is_ollama_running,
                resolve_effective_ollama_target,
            )
            data = request.json or {}
            explicit_model = (data.get("model") or "").strip()
            mgr = OllamaLifecycleManager.get_instance()
            cfg_clone = copy.deepcopy(cfg_mgr.config)
            _, eff_model, eff_ollama = resolve_effective_ollama_target(cfg_clone)
            target_model = explicit_model or eff_model or eff_ollama.get("model", "")
            cfg_clone.setdefault("backend", {}).setdefault("ollama", {})["warmup_model"] = True

            # If Ollama is not running, launch it first and give it 4.0s to bind
            ollama_url = eff_ollama.get("url", "http://localhost:11434")
            delay = 0.0
            if not is_ollama_running(ollama_url, timeout=2):
                cfg_clone["backend"]["ollama"]["auto_start_server"] = True
                mgr.maybe_auto_start_server(cfg_clone)
                delay = 4.0

            mgr.maybe_warmup_model(cfg_clone, delay=delay, force_model=target_model or None)
            return jsonify({"ok": True, "model": target_model, "message": "Pre-warming initiated", "started_server": delay > 0})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/hecos/backend/ollama/start", methods=["POST"])
    def start_ollama_server():
        """Manually launches Ollama in background if not running."""
        try:
            from hecos.core.llm.ollama_lifecycle import OllamaLifecycleManager, is_ollama_running, find_ollama_executable
            data = request.json or {}
            ollama_url = cfg_mgr.config.get("backend", {}).get("ollama", {}).get("url", "http://localhost:11434")
            if is_ollama_running(ollama_url):
                return jsonify({"ok": True, "already_running": True, "message": "Ollama is already running"})

            user_bin = data.get("binary_path") or cfg_mgr.config.get("backend", {}).get("ollama", {}).get("binary_path", "")
            resolved_exe = find_ollama_executable(user_bin)
            if not resolved_exe:
                return jsonify({"ok": False, "error": "Ollama executable not found. Please set the path manually."}), 404

            mgr = OllamaLifecycleManager.get_instance()
            cfg_clone = dict(cfg_mgr.config)
            cfg_clone.setdefault("backend", {}).setdefault("ollama", {})["auto_start_server"] = True
            if user_bin:
                cfg_clone["backend"]["ollama"]["binary_path"] = user_bin
            mgr.maybe_auto_start_server(cfg_clone)
            return jsonify({
                "ok": True,
                "already_running": False,
                "executable": resolved_exe,
                "message": f"Ollama launch initiated ({resolved_exe})"
            })
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/hecos/backend/ollama/stop", methods=["POST"])
    def stop_ollama_server():
        """Manually stops Ollama: unloads all models from VRAM then kills the process tree.
        Returns immediately (non-blocking) — the actual stop runs in a background thread
        so the Flask server stays responsive and the browser does not time out.
        """
        try:
            from hecos.core.llm.ollama_lifecycle import OllamaLifecycleManager, is_ollama_running
            import threading

            ollama_cfg = cfg_mgr.config.get("backend", {}).get("ollama", {})
            ollama_url = ollama_cfg.get("url", "http://localhost:11434")

            # Quick pre-check — don't bother if already offline
            if not is_ollama_running(ollama_url, timeout=2):
                return jsonify({"ok": True, "message": "Ollama was not running.", "was_running": False})

            mgr = OllamaLifecycleManager.get_instance()

            def _stop_bg():
                try:
                    mgr.unload_all_models(ollama_url, timeout=8)
                    mgr.stop_server()
                    logger.info("[WebUI] Ollama stopped and VRAM freed (background).")
                except Exception as _e:
                    logger.error(f"[WebUI] Background Ollama stop error: {_e}")

            # Fire-and-forget: respond instantly, stop runs in the background
            threading.Thread(target=_stop_bg, daemon=True, name="OllamaStopBg").start()

            return jsonify({"ok": True, "message": "Ollama stop initiated. VRAM will be freed shortly.", "was_running": True})
        except Exception as e:
            logger.error(f"[WebUI] stop_ollama_server error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

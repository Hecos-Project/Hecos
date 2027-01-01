import os
from flask import send_from_directory, request, jsonify, render_template, make_response
from hecos.core.logging import logger
from .config.store import load_presenter_config
from .config.schema import should_engine_run


def _serialize_config(cfg) -> dict:
    d = cfg.model_dump()
    d["chat_mode"] = cfg.chat_mode
    d["search_mode"] = cfg.search_mode
    return d


def _apply_context_mode(cfg, context: str, mode: str) -> None:
    mode = str(mode or "").strip().lower()
    if mode not in ("off", "notifications", "comments", "both"):
        return
    is_search = context in ("netsearch", "search")
    want_notif = mode in ("notifications", "both")
    want_comm = mode in ("comments", "both")
    if is_search:
        cfg.search_notifications_enabled = want_notif
        cfg.commentary_on_search = want_comm
    else:
        cfg.notifications_enabled = want_notif
        cfg.commentary_on_messages = want_comm
    if want_comm:
        cfg.live_commentary = True


def _broadcast_config_update(cfg) -> None:
    try:
        from hecos.modules.web_ui.server import get_state_manager
        sm = get_state_manager()
        if sm is not None:
            sm.add_event("presenter_config_updated", {"config": _serialize_config(cfg)})
    except Exception as e:
        logger.debug(f"[Presenter] Config SSE broadcast skipped: {e}")


def init_routes(app, root_dir: str = None):
    logger.info("[Presenter] Initializing routes...")
    cfg = load_presenter_config()

    # One-time migration from the old monolithic presenter_feed.jsonl
    try:
        from .feed import migrate_legacy_feed
        migrate_legacy_feed()
    except Exception as _mig_err:
        logger.warning(f"[Presenter] Legacy feed migration skipped: {_mig_err}")

    if not should_engine_run(cfg):
        logger.info("[Presenter] Module is OFF across all channels (notifications & commentary). Not starting engine.")
    else:
        from .engine import get_engine
        get_engine().start()
        try:
            from .log_bridge import install_presenter_log_bridge
            install_presenter_log_bridge()
        except Exception as _lb_err:
            logger.debug(f"[Presenter] Log bridge setup skipped: {_lb_err}")
        logger.info(f"[Presenter] Engine started (chat_mode={cfg.chat_mode}, search_mode={cfg.search_mode}).")
    
    _static_dir = os.path.join(os.path.dirname(__file__), "static")
    @app.route("/ext/presenter/static/<path:filename>")
    def presenter_static(filename):
        return send_from_directory(_static_dir, filename)

    @app.route("/presenter-window", methods=["GET"])
    def presenter_popout_window():
        """Standalone pop-out Presenter window synchronized live with Chat via SSE + BroadcastChannel."""
        chat_id = (request.args.get("chat_id") or "").strip()
        translations = {}
        try:
            from hecos.core.i18n.translator import get_translator
            translations = get_translator().get_translations() or {}
        except Exception:
            translations = {}

        ver_tag = ""
        try:
            ver_tag = str(app.jinja_env.globals.get("version") or "")
            if not ver_tag:
                from hecos.core.system.version import get_version
                ver_tag = str(get_version() or "1")
        except Exception:
            ver_tag = "1"

        zcfg = {}
        try:
            from hecos.core.llm.brain import load_config
            zcfg = load_config() or {}
        except Exception:
            zcfg = {}

        resp = make_response(render_template(
            "presenter_window.html",
            zconfig=zcfg,
            translations=translations,
            version=ver_tag,
            chat_id=chat_id,
        ))
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        resp.headers["Pragma"] = "no-cache"
        return resp

    @app.route("/api/ext/presenter/config", methods=["GET"])
    def get_presenter_config():
        from .config.store import load_presenter_config
        cfg = load_presenter_config()
        return jsonify({"ok": True, "config": _serialize_config(cfg)})

    @app.route("/api/ext/presenter/config", methods=["POST"])
    def post_presenter_config():
        try:
            from .config.store import load_presenter_config, save_presenter_config, is_builtin_presenter_enabled
            
            data = request.json or {}
            cfg = load_presenter_config()
            
            # Note: `enabled` is governed solely by Module Manager -> Built-in Modules (`plugins.PRESENTER.enabled`).
            cfg.enabled = is_builtin_presenter_enabled()
            if 'notifications_enabled' in data: cfg.notifications_enabled = bool(data['notifications_enabled'])
            if 'search_notifications_enabled' in data: cfg.search_notifications_enabled = bool(data['search_notifications_enabled'])
            if 'allow_commands' in data: cfg.allow_commands = bool(data['allow_commands'])
            if 'panel_default' in data: cfg.panel_default = data['panel_default']
            if 'feed_style' in data and data['feed_style'] in ('console', 'cards'):
                cfg.feed_style = data['feed_style']
            if 'token_style' in data and data['token_style'] in ('terminal', 'subtle', 'chips'):
                cfg.token_style = data['token_style']
            if 'live_commentary' in data: cfg.live_commentary = bool(data['live_commentary'])
            if 'commentary_on_messages' in data: cfg.commentary_on_messages = bool(data['commentary_on_messages'])
            if 'commentary_on_search' in data: cfg.commentary_on_search = bool(data['commentary_on_search'])
            if 'verbosity' in data: cfg.verbosity = data['verbosity']
            if 'briefing_on_new_chat' in data: cfg.briefing_on_new_chat = bool(data['briefing_on_new_chat'])
            if 'install_guide_announcements' in data: cfg.install_guide_announcements = bool(data['install_guide_announcements'])
            if 'tip_of_day_enabled' in data: cfg.tip_of_day_enabled = bool(data['tip_of_day_enabled'])
            if 'tip_of_day_interval_hours' in data:
                try:
                    cfg.tip_of_day_interval_hours = max(1, min(168, int(data['tip_of_day_interval_hours'])))
                except (TypeError, ValueError):
                    pass

            # Optional convenience mode fields (only applied when explicit booleans are not sent)
            if 'chat_mode' in data and 'notifications_enabled' not in data and 'commentary_on_messages' not in data:
                if data['chat_mode'] in ('off', 'notifications', 'comments', 'both'):
                    _apply_context_mode(cfg, 'chat', data['chat_mode'])
            if 'search_mode' in data and 'search_notifications_enabled' not in data and 'commentary_on_search' not in data:
                if data['search_mode'] in ('off', 'notifications', 'comments', 'both'):
                    _apply_context_mode(cfg, 'netsearch', data['search_mode'])
            # Re-assert Module Manager authority after mode helpers
            cfg.enabled = is_builtin_presenter_enabled()
            
            if 'voice' in data and isinstance(data['voice'], dict):
                v = data['voice']
                if 'preset_id' in v: cfg.voice.preset_id = v['preset_id']
                if 'max_tokens' in v: cfg.voice.max_tokens = v['max_tokens']

            if 'ui' in data and isinstance(data['ui'], dict):
                u = data['ui']
                if 'save_ui' in u:
                    cfg.ui.save_ui = bool(u['save_ui'])
                if 'max_lines' in u:
                    try:
                        cfg.ui.max_lines = max(1, min(500, int(u['max_lines'])))
                    except (TypeError, ValueError):
                        pass
                if 'height_px' in u:
                    try:
                        raw_h = int(round(float(u['height_px'] or 0)))
                        cfg.ui.height_px = max(0, min(2000, raw_h))
                    except (TypeError, ValueError):
                        pass
                
            save_presenter_config(cfg)
            
            from .engine import get_engine
            if should_engine_run(cfg):
                get_engine().start()
            else:
                get_engine().stop()

            # Free VRAM immediately if commentary was turned off and Presenter uses a dedicated local model
            if not cfg.enabled or not (cfg.commentary_on_messages or cfg.commentary_on_search):
                from .engine_commentary import unload_presenter_model_if_dedicated
                unload_presenter_model_if_dedicated(cfg)

            _broadcast_config_update(cfg)
            return jsonify({"ok": True, "config": _serialize_config(cfg)})
        except Exception as e:
            logger.error(f"[Presenter] Error saving config: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/ext/presenter/toggle_context", methods=["POST"])
    def toggle_presenter_context():
        try:
            from .config.store import load_presenter_config, save_presenter_config, is_builtin_presenter_enabled
            from .engine import get_engine

            if not is_builtin_presenter_enabled():
                return jsonify({
                    "ok": False,
                    "error": "Presenter module is disabled in Module Manager (Built-in Modules).",
                    "global_enabled": False,
                }), 403

            data = request.json or {}
            context = str(data.get("context", "chat")).lower()
            mode = data.get("mode")

            cfg = load_presenter_config()

            if mode is not None:
                mode_str = str(mode).strip().lower()
                if mode_str not in ("off", "notifications", "comments", "both"):
                    return jsonify({"ok": False, "error": f"Invalid mode: {mode_str}"}), 400
                _apply_context_mode(cfg, context, mode_str)
                logger.info(f"[Presenter] Context mode update: context={context}, mode={mode_str}")
            else:
                enabled = bool(data.get("enabled", True))
                if context in ("netsearch", "search"):
                    cfg.commentary_on_search = enabled
                    logger.info(f"[Presenter] Context toggle: NetSearch commentary set to {enabled}")
                else:
                    cfg.commentary_on_messages = enabled
                    logger.info(f"[Presenter] Context toggle: Chat commentary set to {enabled}")

            cfg.enabled = is_builtin_presenter_enabled()
            save_presenter_config(cfg)

            if should_engine_run(cfg):
                get_engine().start()
            else:
                get_engine().stop()

            # Free VRAM immediately if commentary was turned off and Presenter uses a dedicated local model
            if not cfg.enabled or not (cfg.commentary_on_messages or cfg.commentary_on_search):
                from .engine_commentary import unload_presenter_model_if_dedicated
                unload_presenter_model_if_dedicated(cfg)

            _broadcast_config_update(cfg)

            active_mode = cfg.search_mode if context in ("netsearch", "search") else cfg.chat_mode
            return jsonify({
                "ok": True,
                "context": context,
                "mode": active_mode,
                "chat_mode": cfg.chat_mode,
                "search_mode": cfg.search_mode,
                "enabled": active_mode != "off",
                "notifications_enabled": cfg.notifications_enabled,
                "search_notifications_enabled": cfg.search_notifications_enabled,
                "commentary_on_search": cfg.commentary_on_search,
                "commentary_on_messages": cfg.commentary_on_messages,
                "global_enabled": cfg.enabled,
                "config": _serialize_config(cfg),
            })
        except Exception as e:
            logger.error(f"[Presenter] Error in toggle_presenter_context: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/ext/presenter/test", methods=["POST"])
    def test_presenter():
        """Manual trigger for testing."""
        try:
            from .engine import get_engine
            from .feed import add_feed_entry
            from hecos.core.events import emit

            engine = get_engine()
            cfg = engine.cfg
            session_id = (request.json or {}).get("session_id")

            logger.info(f"[Presenter] TEST: enabled={cfg.enabled}, live_commentary={cfg.live_commentary}, preset_id={cfg.voice.preset_id}")
            logger.info(f"[Presenter] TEST: engine._running={engine._running}")

            add_feed_entry("test", "This is a direct test message from the Presenter.",
                           session_id=session_id, persist=cfg.feed.persist)
            emit("persona_switched", {"new_persona": "Test Persona"})
            logger.info("[Presenter] TEST: persona_switched event emitted.")

            return jsonify({"ok": True, "message": "Test triggered. Check chat for output.", "config": {
                "enabled": cfg.enabled,
                "live_commentary": cfg.live_commentary,
                "preset_id": cfg.voice.preset_id,
                "running": engine._running,
            }})
        except Exception as e:
            logger.error(f"[Presenter] TEST error: {e}")
            import traceback
            return jsonify({"ok": False, "error": str(e), "traceback": traceback.format_exc()}), 500

    @app.route("/api/ext/presenter/tip-of-day", methods=["POST"])
    def trigger_presenter_tip_of_day():
        """Emit an official Tip of the Day from installed & enabled modules (or check if due)."""
        try:
            import sys as _sys
            from .tips_engine import emit_tip_of_day
            data = request.json or {}
            check_due = bool(data.get("check_due", False))
            session_id = data.get("session_id")
            hecos_src = os.path.join(root_dir, "hecos") if root_dir and os.path.isdir(os.path.join(root_dir, "hecos")) else (root_dir or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")))
            cfg_mgr = getattr(_sys, "hecos_config_manager", None)
            res = emit_tip_of_day(hecos_src, cfg_mgr=cfg_mgr, session_id=session_id, check_due=check_due)
            return jsonify(res)
        except Exception as e:
            logger.error(f"[Presenter] Tip of the Day error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    from .routes_playbook import register_presenter_playbook_routes
    register_presenter_playbook_routes(app, root_dir=root_dir)

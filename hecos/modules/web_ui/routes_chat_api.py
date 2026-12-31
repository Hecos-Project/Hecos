"""
routes_chat_api.py
────────────────────────────────────────────────────────────────────────────
Hecos WebUI — Core Chat API Routes
Registers:
  GET  /                     → redirect to /home
  GET  /home                 → Hecos-Home (chat.html)
  GET  /chat                 → legacy alias for Hecos-Home (chat.html)
  POST /api/chat             → start inference session, return session_id
  GET  /api/stream/<sid>     → SSE stream of tokens
  GET  /api/history          → session message history
  GET  /api/audio            → last TTS WAV for browser playback
"""
import json
import logging
import os
import queue
import threading
import uuid
from flask import jsonify, request, Response, stream_with_context, render_template, redirect, make_response, send_file

from hecos.modules.web_ui.routes_chat_inference import _sessions, _sessions_lock, _run_inference
from hecos.modules.web_ui.routes_chat_tts import get_last_audio_path, get_audio_history_path
from hecos.modules.web_ui.routes_chat_turn_handlers import (
    maybe_autostart_playbook_keyword,
    resolve_chat_ui_context,
    try_deliver_flow_input,
    try_dispatch_direct_tts,
    try_dispatch_playbook_cmd,
)

_chat_log = logging.getLogger("HecosChatRoutes")


def init_chat_api_routes(app, cfg_mgr, logger):

    @app.route("/")
    def root_redirect():
        return redirect("/home")

    @app.route("/home")
    @app.route("/chat")
    def chat_ui():
        from flask_login import current_user
        from hecos.core.auth.auth_manager import auth_mgr
        from hecos.core.i18n.translator import get_translator
        from hecos.core.system.extension_loader import get_sidebar_widgets
        try:
            profile = auth_mgr.get_profile(current_user.username) if current_user.is_authenticated else None
            translations = get_translator().get_translations()
            ctx = resolve_chat_ui_context(cfg_mgr)

            resp = make_response(render_template(
                "chat.html",
                profile=profile,
                zconfig=ctx["zcfg_for_chat"],
                translations=translations,
                sidebar_widgets=get_sidebar_widgets(config=cfg_mgr.config),
                active_persona=ctx["active_persona"],
                active_avatar_url=ctx["active_avatar_url"],
                active_avatar_type=ctx["active_avatar_type"],
                active_preset_name=ctx["active_preset_name"],
                mermaid_enabled=ctx["mermaid_enabled"],
            ))
            resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            resp.headers["Pragma"] = "no-cache"
            return resp
        except Exception as e:
            return f"<h1>chat.html non trovato</h1><p>{e}</p>", 500

    @app.route("/api/chat", methods=["POST"])
    def api_chat():
        from flask_login import current_user
        from hecos.core.agent.turn_control import register_turn
        from hecos.core.privacy import privacy_manager
        from hecos.modules.web_ui.server import get_state_manager

        data = request.get_json(force=True) or {}
        user_msg = data.get("message", "").strip()
        history = data.get("history", [])
        images = data.get("images", [])
        tab_id = data.get("tab_id") or ""
        turn_options = {
            "plan_only": bool(data.get("plan_only")),
            "revise_plan_id": str(data.get("revise_plan_id") or "").strip(),
            "execute_plan_id": str(data.get("execute_plan_id") or "").strip(),
            "execute_step_index": int(data.get("execute_step_index") or 0),
            "coder_preset_id": str(data.get("coder_preset_id") or "").strip(),
            "fast_code": bool(data.get("fast_code")),
        }

        if not user_msg and not images:
            return jsonify({"ok": False, "error": "Empty message"}), 400

        uid = current_user.username if current_user.is_authenticated else "admin"
        urole = current_user.role if current_user.is_authenticated else "admin"

        sm = get_state_manager()
        if sm and user_msg and hasattr(sm, "record_chat_message"):
            sm.record_chat_message(user_msg)

        try:
            from hecos.modules.input_history import history_mgr
            history_mgr.push(user_msg, user=uid)
        except ImportError:
            pass
        except Exception as e:
            _chat_log.warning(f"[Chat] Failed to push input history: {e}")

        if try_deliver_flow_input(user_msg):
            return jsonify({"ok": True, "intercepted": True, "session_id": None})

        direct_sid = try_dispatch_direct_tts(data, user_msg, history, uid, tab_id, cfg_mgr)
        if direct_sid is not None:
            return jsonify({"ok": True, "session_id": direct_sid})

        pb_sid = try_dispatch_playbook_cmd(data, user_msg, history, uid)
        if pb_sid is not None:
            return jsonify({"ok": True, "session_id": pb_sid})

        sid = data.get("session_id") or privacy_manager.get_session_id() or str(uuid.uuid4())

        sm = get_state_manager()
        if sm:
            sm.webui_stop_requested = False

        turn_id, cancel_event = register_turn(sid)

        maybe_autostart_playbook_keyword(sid, user_msg)

        sess = {
            "queue": queue.Queue(),
            "history": list(history),
            "done": False,
            "user_id": uid,
            "turn_id": turn_id,
            "cancel_event": cancel_event,
        }
        with _sessions_lock:
            _sessions[sid] = sess

        threading.Thread(
            target=_run_inference,
            args=(sess, sid, user_msg, history, cfg_mgr, images, uid, urole, tab_id, None, turn_options),
            daemon=True,
        ).start()
        return jsonify({"ok": True, "session_id": sid})

    @app.route("/api/chat/deposit", methods=["POST"])
    def api_chat_deposit():
        from flask_login import current_user
        from hecos.core.privacy import privacy_manager
        from hecos.memory.brain_interface import save_message
        from hecos.memory import session_manager

        data = request.get_json(force=True) or {}
        msg = data.get("message", "").strip()
        if not msg:
            return jsonify({"ok": False, "error": "Empty message"}), 400

        uid = current_user.username if current_user.is_authenticated else "admin"
        sid = data.get("session_id") or privacy_manager.get_session_id()
        if not sid:
            sid = session_manager.create_session(title=None, privacy_mode="normal")

        tab_id = data.get("tab_id")
        save_message("user", msg, config=cfg_mgr.config if cfg_mgr else None, user_id=uid, session_id=sid, broadcast_sse=True, sender_tab_id=tab_id)
        _chat_log.info(f"[Chat] File/Attachment deposited in chat for user='{uid}', session='{sid}' (no LLM inference).")
        return jsonify({"ok": True, "session_id": sid})

    @app.route("/api/chat/session/config", methods=["GET", "POST"])
    def api_session_config():
        from hecos.memory.session_config_db import get_session_config, set_session_config

        session_id = request.args.get("session_id")
        if not session_id and request.method == "POST":
            data = request.get_json(force=True) or {}
            session_id = data.get("session_id")

        if not session_id:
            return jsonify({"ok": False, "error": "Missing session_id"}), 400

        if request.method == "GET":
            return jsonify({"ok": True, "config": get_session_config(session_id)})

        data = request.get_json(force=True) or {}
        overrides = data.get("config", {})
        if not isinstance(overrides, dict):
            overrides = {}

        old_overrides = get_session_config(session_id) or {}
        if "active_global_preset" not in overrides and "active_global_preset" in old_overrides:
            overrides["active_global_preset"] = old_overrides["active_global_preset"]

        old_p = old_overrides.get("ai", {}).get("active_personality")
        new_p = overrides.get("ai", {}).get("active_personality")

        set_session_config(session_id, overrides)

        if new_p and new_p != old_p:
            from hecos.core.events import emit
            emit("persona_switched", {"new_persona": new_p.replace(".yaml", "").replace("_", " ")})

        return jsonify({"ok": True})

    @app.route("/api/chat/options")
    def api_chat_options():
        from hecos.core.llm.hybrid_model_manager import get_hybrid_models

        personas = []
        try:
            personas = cfg_mgr.sync_available_personalities()
        except Exception as e:
            logger.warning(f"[chat/options] Failed to load personas: {e}")

        models = get_hybrid_models(cfg_mgr.config, config_manager=cfg_mgr, fast_mode=True)
        return jsonify({"ok": True, "models": models, "personas": personas})

    @app.route("/api/stream/<session_id>")
    def api_stream(session_id):
        sess = _sessions.get(session_id)
        if not sess:
            def err():
                yield "data: " + json.dumps({"type": "error", "text": "Session not found"}) + "\n\n"
            return Response(stream_with_context(err()), mimetype="text/event-stream")

        def generate():
            from hecos.modules.web_ui.server import get_state_manager
            from hecos.core.agent.turn_control import (
                cancel_session_turns,
                cancel_turn,
                is_turn_superseded,
            )
            sm = get_state_manager()
            ev_cancel = sess.get("cancel_event")
            turn_id = sess.get("turn_id")
            while True:
                if turn_id and is_turn_superseded(session_id, turn_id):
                    # A newer turn already took over this session_id; close this stale SSE
                    # cleanly without cancelling the active turn.
                    yield "data: " + json.dumps({"type": "superseded"}) + "\n\n"
                    break
                stop_req = bool(sm and getattr(sm, "webui_stop_requested", False))
                ev_set = bool(ev_cancel is not None and ev_cancel.is_set())
                if ev_set or stop_req:
                    if turn_id and is_turn_superseded(session_id, turn_id):
                        yield "data: " + json.dumps({"type": "superseded"}) + "\n\n"
                        break
                    if ev_cancel is not None:
                        ev_cancel.set()
                    if stop_req:
                        cancel_session_turns(session_id, by_user=True)
                    elif turn_id:
                        cancel_turn(turn_id, by_user=True)
                    yield "data: " + json.dumps({"type": "error", "text": "⛔ Generation aborted."}) + "\n\n"
                    break
                try:
                    ev = sess["queue"].get(timeout=0.5)
                    yield "data: " + json.dumps(ev) + "\n\n"
                    if ev.get("type") in ("error", "done"):
                        break
                except queue.Empty:
                    if sess.get("done") and sess["queue"].empty():
                        yield "data: " + json.dumps({"type": "done", "text": ""}) + "\n\n"
                        break
                    yield "data: " + json.dumps({"type": "heartbeat"}) + "\n\n"

            with _sessions_lock:
                if _sessions.get(session_id) is sess:
                    _sessions.pop(session_id, None)

        return Response(
            stream_with_context(generate()),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Access-Control-Allow-Origin": "*",
            },
        )

    @app.route("/api/history")
    def api_history():
        from flask_login import current_user
        from hecos.memory.brain_interface import get_history
        from hecos.core.privacy import privacy_manager

        uid = current_user.username if current_user.is_authenticated else "admin"
        sid = privacy_manager.get_session_id()
        hist = get_history(user_id=uid, session_id=sid)
        out = []
        for row in hist:
            role, msg = row[0], row[1]
            persona = row[2] if len(row) > 2 else None
            m_info = row[3] if len(row) > 3 else None
            out.append({"role": role, "content": msg, "persona_name": persona, "model_info": m_info})
        return jsonify(out)

    @app.route("/api/audio")
    def api_audio():
        audio_id = request.args.get("id", "").strip()
        if audio_id:
            path = get_audio_history_path(audio_id)
            if path:
                _chat_log.debug(f"[Audio] GET /api/audio?id={audio_id} → {path}")
                return send_file(path, mimetype="audio/wav", download_name=f"{audio_id}.wav")
            _chat_log.warning(f"[Audio] GET /api/audio?id={audio_id} — file not found in history.")
            return jsonify({"error": "Audio file not found in history"}), 404

        path = get_last_audio_path()
        _chat_log.debug(f"[Audio] GET /api/audio requested. Last path: {path}")
        if path and os.path.exists(path):
            return send_file(path, mimetype="audio/wav", download_name="hecos_response.wav")
        _chat_log.warning(f"[Audio] GET /api/audio failed. Path not found or empty: {path}")
        return jsonify({"error": "No audio available"}), 404

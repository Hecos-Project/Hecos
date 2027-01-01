"""
hecos/modules/web_ui/routes_copilot.py
Thin Flask routes exposing the pure-Python `hecos.core.copilot` engine
to the unified Copilot Dock (docked, floating, and standalone /copilot pop-out).
"""
from __future__ import annotations

import json
import queue
import threading
from flask import Response, jsonify, render_template, request, stream_with_context
from flask_login import login_required


def init_copilot_routes(app, logger):
    """Register /copilot pop-out page and /api/copilot/* endpoints."""
    if "api_copilot_dock_presets" in app.view_functions:
        return

    from hecos.core.copilot import get_copilot_service
    svc = get_copilot_service()

    @app.route("/copilot")
    @login_required
    def copilot_popout_page():
        ctx = str(request.args.get("context") or "").strip().lower()
        all_cfg = svc.get_config()
        if not ctx:
            ctx = str(all_cfg.get("active_context") or "general").strip().lower()
        version = getattr(app, "config", {}).get("HECOS_VERSION", "1.0")
        return render_template(
            "copilot_popout.html",
            initial_context=ctx,
            version=version,
        )

    @app.route("/api/copilot/contexts", methods=["GET"])
    @login_required
    def api_copilot_dock_contexts():
        all_cfg = svc.get_config()
        return jsonify({
            "ok": True,
            "active_context": all_cfg.get("active_context", "general"),
            "floating": all_cfg.get("floating", {}),
            "contexts": svc.list_contexts(),
        })

    @app.route("/api/copilot/presets", methods=["GET"])
    @login_required
    def api_copilot_dock_presets():
        return jsonify(svc.get_presets())

    @app.route("/api/copilot/config", methods=["GET", "POST"])
    @login_required
    def api_copilot_dock_config():
        if request.method == "GET":
            return jsonify({"ok": True, **svc.get_config()})
        data = request.get_json(silent=True) or {}
        ctx_id = str(data.get("context_id") or "general").strip().lower()
        updated = svc.update_config(ctx_id, data)
        return jsonify({"ok": True, "context_id": ctx_id, "config": updated, "state": svc.get_config()})

    # ── Persistent per-context Session History ────────────────────────────────
    @app.route("/api/copilot/history", methods=["GET"])
    @login_required
    def api_copilot_history_list():
        from hecos.core.copilot.history_store import list_sessions
        ctx_id = str(request.args.get("context_id") or "general").strip().lower()
        return jsonify({"ok": True, **list_sessions(ctx_id)})

    @app.route("/api/copilot/history/new", methods=["POST"])
    @login_required
    def api_copilot_history_new():
        from hecos.core.copilot.history_store import create_session, list_sessions
        data = request.get_json(silent=True) or {}
        ctx_id = str(data.get("context_id") or "general").strip().lower()
        sess = create_session(ctx_id, title=str(data.get("title") or ""))
        return jsonify({"ok": True, "session": sess, **list_sessions(ctx_id)})

    @app.route("/api/copilot/history/<session_id>", methods=["GET", "POST", "DELETE"])
    @login_required
    def api_copilot_history_item(session_id: str):
        from hecos.core.copilot.history_store import (
            delete_session,
            get_session,
            list_sessions,
            save_session_messages,
        )
        if request.method == "GET":
            ctx_id = str(request.args.get("context_id") or "general").strip().lower()
            sess = get_session(ctx_id, session_id, activate=True)
            if not sess:
                return jsonify({"ok": False, "error": "Session not found"}), 404
            return jsonify({"ok": True, "session": sess})
        if request.method == "DELETE":
            ctx_id = str(request.args.get("context_id") or "general").strip().lower()
            return jsonify({"ok": True, **delete_session(ctx_id, session_id)})
        data = request.get_json(silent=True) or {}
        ctx_id = str(data.get("context_id") or "general").strip().lower()
        messages = data.get("messages") if isinstance(data.get("messages"), list) else []
        sess = save_session_messages(ctx_id, session_id, messages)
        return jsonify({"ok": True, "session": sess, **list_sessions(ctx_id)})

    @app.route("/api/copilot/chat", methods=["POST"])
    @login_required
    def api_copilot_dock_chat():
        data = request.get_json(silent=True) or {}
        message = str(data.get("message") or "").strip()
        if not message:
            return jsonify({"ok": False, "error": "Empty message"}), 400

        ctx_id = str(data.get("context_id") or "general").strip().lower()
        preset_id = str(data.get("preset_id") or "").strip()
        history = data.get("history") if isinstance(data.get("history"), list) else []
        extra_ctx = str(data.get("extra_context") or "").strip()
        want_stream = data.get("stream", True) is not False

        if not want_stream:
            res = svc.run_turn(
                context_id=ctx_id,
                message=message,
                history=history,
                preset_id=preset_id or None,
                extra_system_context=extra_ctx,
            )
            return jsonify(res), (200 if res.get("ok") else 400)

        ev_q: "queue.Queue[tuple[str, dict] | None]" = queue.Queue()

        def _worker():
            try:
                ev_q.put(("status", {"text": "Thinking..."}))
                res = svc.run_turn(
                    context_id=ctx_id,
                    message=message,
                    history=history,
                    preset_id=preset_id or None,
                    extra_system_context=extra_ctx,
                    on_status=lambda txt: ev_q.put(("status", {"text": txt})),
                )
                if not res.get("ok"):
                    ev_q.put(("error", {"error": res.get("error") or "Copilot error"}))
                else:
                    ev_q.put(("meta", {
                        "persona_name": res.get("persona_name", ""),
                        "model": res.get("model", ""),
                        "backend_type": res.get("backend_type", ""),
                        "preset_id": res.get("preset_id", ""),
                    }))
                    ev_q.put(("token", {"text": res.get("reply", "")}))
                    ev_q.put(("done", {"reply": res.get("reply", "")}))
            except Exception as exc:
                logger.error(f"[CopilotDock] Chat error ({ctx_id}): {exc}")
                ev_q.put(("error", {"error": str(exc)}))
            finally:
                ev_q.put(None)

        threading.Thread(target=_worker, daemon=True, name=f"copilot-{ctx_id}").start()

        def _gen():
            while True:
                item = ev_q.get()
                if item is None:
                    break
                ev_name, payload = item
                yield f"event: {ev_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

        return Response(
            stream_with_context(_gen()),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

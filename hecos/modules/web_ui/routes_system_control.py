"""
routes_system_control.py
────────────────────────────────────────────────────────────────────────────
Hecos WebUI — System / Generation Control APIs
Registers:
  GET  /api/system/payload
  POST /api/system/stop
  GET  /api/events          (SSE)
────────────────────────────────────────────────────────────────────────────
"""
import json
import time
from flask import jsonify, request, Response, stream_with_context


def init_system_control_routes(app, logger, get_sm):

    def _sm():
        return get_sm() if callable(get_sm) else get_sm

    @app.route("/api/system/payload", methods=["GET"])
    def get_system_payload():
        """Returns the last chat LLM payload sizes for context usage optimization."""
        try:
            from hecos.core.llm.client import LAST_PAYLOAD_INFO
            return jsonify({"ok": True, "payload": LAST_PAYLOAD_INFO})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/system/payload_controls", methods=["GET", "POST"])
    def system_payload_controls():
        """Read or toggle AI & Payload switches from Quick Controls (Session-only or Persistent)."""
        import json, os, sys
        allowed_keys = (
            "send_tools",
            "send_slash_commands",
            "send_personality",
            "send_memory",
            "enable_thinking",
        )
        try:
            from hecos.config.session_config_manager import merge_session_config
            from hecos.core.constants import CONFIG_DATA_DIR
            from hecos.memory.session_config_db import get_session_config, set_session_config
            from hecos.core.llm.payload_tracker import LAST_PAYLOAD_INFO

            qc_path = os.path.join(CONFIG_DATA_DIR, "quick_controls_payload.json")

            def _read_qc_lock() -> dict:
                if os.path.exists(qc_path):
                    try:
                        with open(qc_path, "r", encoding="utf-8") as f:
                            d = json.load(f)
                        if isinstance(d, dict):
                            return {
                                "persistent": bool(d.get("persistent", True)),
                                "overrides": {
                                    k: bool(v)
                                    for k, v in (d.get("overrides") or {}).items()
                                    if k in allowed_keys
                                },
                            }
                    except Exception:
                        pass
                return {"persistent": True, "overrides": {}}

            def _write_qc_lock(data: dict) -> None:
                os.makedirs(CONFIG_DATA_DIR, exist_ok=True)
                tmp = qc_path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
                os.replace(tmp, qc_path)

            cfg_mgr = getattr(sys, "hecos_config_manager", None)
            base_cfg = (cfg_mgr.config if cfg_mgr else {}) or {}
            qc_lock = _read_qc_lock()

            if request.method == "POST":
                body = request.get_json(silent=True) or {}
                sid = str(body.get("session_id") or "").strip() or None
                has_persist = "persistent" in body
                updates = {k: bool(body[k]) for k in allowed_keys if k in body}
                if not has_persist and not updates:
                    return jsonify({"ok": False, "error": "No valid payload control keys provided"}), 400

                if has_persist:
                    next_persist = bool(body["persistent"])
                    qc_lock["persistent"] = next_persist
                    if next_persist:
                        # Snapshot current effective switches so what the user sees stays locked
                        cur_eff = merge_session_config(base_cfg, sid) if sid else base_cfg
                        cur_pc = (cur_eff.get("payload_control") or {}) if isinstance(cur_eff, dict) else {}
                        snap = {k: bool(cur_pc.get(k, True)) for k in allowed_keys}
                        snap.update(updates)
                        qc_lock["overrides"] = snap
                    _write_qc_lock(qc_lock)

                if updates:
                    if qc_lock["persistent"]:
                        qc_lock.setdefault("overrides", {}).update(updates)
                        _write_qc_lock(qc_lock)
                        if sid:
                            # Remove conflicting stale session override so the persistent lock stays clean
                            existing = dict(get_session_config(sid) or {})
                            if isinstance(existing.get("payload_control"), dict):
                                for k in updates:
                                    existing["payload_control"].pop(k, None)
                            if isinstance(existing.get("payload"), dict):
                                for k in updates:
                                    existing["payload"].pop(k, None)
                            set_session_config(sid, existing)
                    elif sid:
                        existing = dict(get_session_config(sid) or {})
                        p_ov = dict(existing.get("payload_control") or {})
                        p_ov.update(updates)
                        existing["payload_control"] = p_ov
                        p_leg = dict(existing.get("payload") or {})
                        p_leg.update(updates)
                        existing["payload"] = p_leg
                        set_session_config(sid, existing)
                    elif cfg_mgr:
                        cfg_mgr.update_from_webui({"payload_control": updates})
            else:
                sid = str(request.args.get("session_id") or "").strip() or None

            eff_cfg = merge_session_config(base_cfg, sid) if sid else base_cfg
            pctrl = (eff_cfg.get("payload_control") or {}) if isinstance(eff_cfg, dict) else {}
            controls = {
                "send_tools": bool(pctrl.get("send_tools", True)),
                "send_slash_commands": bool(pctrl.get("send_slash_commands", True)),
                "send_personality": bool(pctrl.get("send_personality", True)),
                "send_memory": bool(pctrl.get("send_memory", True)),
                "enable_thinking": bool(pctrl.get("enable_thinking", True)),
            }
            return jsonify({
                "ok": True,
                "session_id": sid,
                "persistent": bool(qc_lock.get("persistent", True)),
                "controls": controls,
                "active_global_preset_name": str(eff_cfg.get("active_global_preset_name") or eff_cfg.get("active_global_preset") or ""),
                "approx_tokens": int(LAST_PAYLOAD_INFO.get("approx_tokens") or 0),
                "num_ctx": int(LAST_PAYLOAD_INFO.get("num_ctx") or 0),
                "usage_pct": float(LAST_PAYLOAD_INFO.get("usage_pct") or 0.0),
            })
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/system/stop", methods=["POST"])
    def system_stop():
        """Interrupts any ongoing backend generation (Console/Voice input)."""
        try:
            from hecos.core.agent.turn_control import cancel_all_turns

            sm = _sm()
            if sm:
                sm.webui_stop_requested = True
            cancelled_count = cancel_all_turns(by_user=True)
            logger.info(f"[WebUI] User requested generation stop (cancelled {cancelled_count} active turn(s)).")
            return jsonify({"ok": True, "message": "Stop requested.", "cancelled_turns": cancelled_count})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/events")
    def stream_events():
        """SSE endpoint: pushes state-manager events to the browser."""
        def generate():
            sm_live = _sm()
            if not sm_live:
                return

            # Check in a dedicated queue for this SSE connection
            q = sm_live.check_in()
            try:
                while True:
                    import queue
                    try:
                        # Blocking wait for the next event, max 1 second to allow graceful shutdown checks
                        ev = q.get(timeout=1.0)
                        out_ev = {"type": ev.get("type")}
                        data   = ev.get("data")
                        if isinstance(data, dict):
                            out_ev.update(data)
                        elif data is not None:
                            out_ev["data"] = data
                        yield f"data: {json.dumps(out_ev)}\n\n"
                    except queue.Empty:
                        # Yield a keep-alive comment to prevent browser from terminating idle connection
                        yield ": keep-alive\n\n"
            except GeneratorExit:
                # Browser disconnected
                pass
            finally:
                sm_live.check_out(q)

        return Response(stream_with_context(generate()), mimetype="text/event-stream")

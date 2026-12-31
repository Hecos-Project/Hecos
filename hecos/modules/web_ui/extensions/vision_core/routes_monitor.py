"""
hecos/modules/web_ui/extensions/vision_core/routes_monitor.py
REST & SSE endpoints for Optical Telemetry HUD Monitor and widget commands.
Ignored-zone and Laser Tripwire CRUD live in routes_zones.py and routes_tripwires.py.
"""
from __future__ import annotations

import json
from flask import Response, jsonify, request, stream_with_context
from flask_login import login_required

from hecos.core.vision_core.monitor import get_vision_monitor
from hecos.modules.web_ui.extensions.vision_core.routes_tripwires import (
    init_vision_tripwire_routes,
    serialize_tripwires,
    tripwire_status_dict,
)
from hecos.modules.web_ui.extensions.vision_core.routes_zones import (
    init_vision_zone_routes,
    serialize_ignored_zones,
)


def _enrich_snapshot(snap: dict, cfg_obj) -> dict:
    snap["vision_enabled"] = bool(cfg_obj.enabled)
    snap["shutter_open"] = bool(cfg_obj.optical_privacy.shutter_open)
    snap["live_enabled"] = bool(cfg_obj.live_vision.enabled)
    snap["reactivity_profile"] = str(getattr(cfg_obj.live_vision, "reactivity_profile", "balanced") or "balanced")
    snap["ignored_zones"] = serialize_ignored_zones(cfg_obj)
    snap["tripwires"] = serialize_tripwires(cfg_obj)
    snap["tripwire_status"] = tripwire_status_dict(cfg_obj)
    return snap


def init_vision_monitor_routes(app) -> None:
    import hecos.modules.web_ui.extensions.vision_core.main as _vc_main

    @app.route("/api/ext/vision_core/monitor/snapshot", methods=["GET"])
    @login_required
    def api_vision_core_monitor_snapshot():
        try:
            svc = _vc_main.get_vision_core()
            cfg = svc.get_config()
            since_seq = int(request.args.get("since_seq", 0) or 0)
            raw_cmd_seq = request.args.get("since_cmd_seq")
            since_cmd_seq = int(raw_cmd_seq) if raw_cmd_seq not in (None, "") else None
            hud_cfg = cfg.optical_hud.model_dump(mode="json")
            snap = get_vision_monitor().get_snapshot(
                since_seq=since_seq,
                since_cmd_seq=since_cmd_seq,
                max_events=max(80, int(hud_cfg.get("max_log_lines", 80) or 80)),
                hud_cfg=hud_cfg,
            )
            return jsonify(_enrich_snapshot(snap, cfg))
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/monitor/clear", methods=["POST"])
    @login_required
    def api_vision_core_monitor_clear():
        try:
            get_vision_monitor().clear()
            return jsonify({"ok": True})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/monitor/stream", methods=["GET"])
    @login_required
    def api_vision_core_monitor_stream():
        svc = _vc_main.get_vision_core()
        mon = get_vision_monitor()
        try:
            start_seq = int(request.args.get("since_seq", 0) or 0)
        except Exception:
            start_seq = 0

        def _gen():
            last_sent = max(0, start_seq - 1)
            last_cmd_seq = mon.get_cmd_seq()
            cfg = svc.get_config()
            hud_cfg = cfg.optical_hud.model_dump(mode="json")
            init_snap = mon.get_snapshot(
                since_seq=0,
                since_cmd_seq=last_cmd_seq,
                max_events=max(80, int(hud_cfg.get("max_log_lines", 80) or 80)),
                hud_cfg=hud_cfg,
            )
            _enrich_snapshot(init_snap, cfg)
            last_sent = int(init_snap.get("seq", 0))
            last_cmd_seq = int(init_snap.get("cmd_seq", last_cmd_seq))
            last_tw_cd = (
                (init_snap.get("tripwire_status") or {}).get("cooldown_until", 0),
                (init_snap.get("tripwire_status") or {}).get("rule_cooldown_until", 0),
            )
            yield f"data: {json.dumps(init_snap)}\n\n"

            while True:
                # Poll faster briefly when a tripwire is armed so rule_cooldown_until updates immediately
                has_tw = bool((cfg.camera_hub.tripwires if cfg and cfg.camera_hub else None))
                cur_seq = mon.wait_for_update(last_sent, timeout_sec=1.5 if has_tw else 10.0)
                if cur_seq > last_sent:
                    cfg_now = svc.get_config()
                    hud_now = cfg_now.optical_hud.model_dump(mode="json")
                    delta = mon.get_snapshot(
                        since_seq=last_sent,
                        since_cmd_seq=last_cmd_seq,
                        max_events=max(80, int(hud_now.get("max_log_lines", 80) or 80)),
                        hud_cfg=hud_now,
                    )
                    _enrich_snapshot(delta, cfg_now)
                    last_sent = int(delta.get("seq", cur_seq))
                    last_cmd_seq = int(delta.get("cmd_seq", last_cmd_seq))
                    last_tw_cd = (
                        (delta.get("tripwire_status") or {}).get("cooldown_until", 0),
                        (delta.get("tripwire_status") or {}).get("rule_cooldown_until", 0),
                    )
                    yield f"data: {json.dumps(delta)}\n\n"
                else:
                    if has_tw:
                        cfg_now = svc.get_config()
                        tw_st = tripwire_status_dict(cfg_now)
                        cur_tw_cd = (float(tw_st.get("cooldown_until", 0) or 0), float(tw_st.get("rule_cooldown_until", 0) or 0))
                        prev_tw_cd = (float(last_tw_cd[0] or 0), float(last_tw_cd[1] or 0))
                        changed = (
                            ((cur_tw_cd[0] > 0) != (prev_tw_cd[0] > 0))
                            or ((cur_tw_cd[1] > 0) != (prev_tw_cd[1] > 0))
                            or abs(cur_tw_cd[0] - prev_tw_cd[0]) > 0.4
                            or abs(cur_tw_cd[1] - prev_tw_cd[1]) > 0.4
                        )
                        if changed:
                            last_tw_cd = cur_tw_cd
                            hud_now = cfg_now.optical_hud.model_dump(mode="json")
                            delta = mon.get_snapshot(
                                since_seq=last_sent,
                                since_cmd_seq=last_cmd_seq,
                                max_events=max(80, int(hud_now.get("max_log_lines", 80) or 80)),
                                hud_cfg=hud_now,
                            )
                            _enrich_snapshot(delta, cfg_now)
                            yield f"data: {json.dumps(delta)}\n\n"
                            continue
                    yield ": keepalive\n\n"

        return Response(
            stream_with_context(_gen()),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.route("/api/ext/vision_core/widget-command", methods=["POST"])
    @login_required
    def api_vision_core_widget_command():
        try:
            body = request.get_json(silent=True) or {}
            action = str(body.get("action") or "").strip()
            if not action:
                return jsonify({"ok": False, "error": "action is required"}), 400
            params = body.get("params") if isinstance(body.get("params"), dict) else {}
            target = str(body.get("target") or "").strip()
            timeout_sec = float(body.get("timeout_sec", 1.6) or 1.6)
            res = get_vision_monitor().enqueue_widget_command(
                action=action,
                params=params,
                target=target,
                timeout_sec=min(5.0, max(0.0, timeout_sec)),
            )
            return jsonify(res)
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/widget-command/ack", methods=["POST"])
    @login_required
    def api_vision_core_widget_command_ack():
        try:
            body = request.get_json(silent=True) or {}
            cmd_id = str(body.get("cmd_id") or "").strip()
            recorded = get_vision_monitor().record_widget_command_ack(
                cmd_id,
                ok=bool(body.get("ok", True)),
                message=str(body.get("message") or ""),
                data=body.get("data") if isinstance(body.get("data"), dict) else None,
                state=body.get("state") if isinstance(body.get("state"), dict) else None,
                widget_instance=str(body.get("widget_instance") or ""),
            )
            return jsonify({"ok": True, "matched": recorded})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/widget-state", methods=["GET", "POST"])
    @login_required
    def api_vision_core_widget_state():
        mon = get_vision_monitor()
        if request.method == "POST":
            body = request.get_json(silent=True) or {}
            inst = str(body.get("widget_instance") or body.get("instance") or "").strip()
            state = body.get("state") if isinstance(body.get("state"), dict) else {}
            if inst and state:
                mon.update_widget_state(inst, state)
            return jsonify({"ok": True})
        return jsonify({"ok": True, "widget_states": mon.get_widget_states()})

    # Delegate focused sub-routers
    init_vision_zone_routes(app)
    init_vision_tripwire_routes(app)

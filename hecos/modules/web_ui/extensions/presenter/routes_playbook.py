"""
hecos/modules/web_ui/extensions/presenter/routes_playbook.py
Briefing diagnostics, live playbook simulation status, feed reader, and simulation
control endpoints extracted from presenter/main.py.
"""
import os
from flask import jsonify, request
from hecos.core.logging import logger
from .config.store import is_builtin_presenter_enabled, load_presenter_config


def _unwrap_role_label(raw_val, default: str) -> str:
    if isinstance(raw_val, dict):
        return raw_val.get("role") or raw_val.get("name") or default
    return raw_val or default


def _apply_effective_roles(sim_state: dict, raw_u: str, raw_c: str, coach_role: str | None = None) -> tuple[str, str]:
    is_swapped = sim_state.get("swapped", False)
    eff_u = raw_c if is_swapped else raw_u
    eff_c = raw_u if is_swapped else raw_c
    sim_state["user_role"] = eff_u
    sim_state["chat_role"] = eff_c
    sim_state["raw_user_role"] = raw_u
    sim_state["raw_chat_role"] = raw_c
    if coach_role is not None:
        sim_state["coach_role"] = coach_role
    return eff_u, eff_c


def _load_briefing_config() -> dict:
    try:
        from hecos.core.llm.brain import load_config
        return load_config() or {}
    except Exception as e:
        logger.warning(f"[Presenter] Briefing: could not load config via brain: {e}")
        try:
            import sys
            cfg_mgr = getattr(sys, "hecos_config_manager", None)
            return cfg_mgr.config if cfg_mgr else {}
        except Exception:
            return {}


def _append_infra_briefing_items(config: dict, items: list) -> None:
    try:
        port = config.get("plugins", {}).get("WEB_UI", {}).get("port", 7070)
        items.append({"type": "system_info", "text": f"Hecos active on port {port}"})
    except Exception as e:
        logger.debug(f"[Presenter] Briefing port error: {e}")

    try:
        backend_type = config.get("backend", {}).get("type", "ollama")
        eff_bt = backend_type
        if eff_bt == "hybrid":
            eff_bt = config.get("backend", {}).get("active_model_source", "ollama")
        model = config.get("backend", {}).get(eff_bt, {}).get("model", "unknown")
        # Follow active Global Preset override when set
        active_preset_id = (config.get("ai") or {}).get("active_global_preset")
        if active_preset_id:
            try:
                from hecos.core.global_presets import get_soul
                soul = get_soul(active_preset_id)
                if soul and soul.model:
                    if soul.model.backend_type:
                        eff_bt = soul.model.backend_type
                    if soul.model.model_name:
                        model = soul.model.model_name
            except Exception:
                pass

        from hecos.core.llm.payload_tracker import classify_backend_metadata
        from hecos.core.llm.backend_health import check_active_backend_health
        b_meta = classify_backend_metadata(eff_bt, model)
        bh = check_active_backend_health(config, eff_bt, model, b_meta)
        b_label = bh.get("label") or b_meta.get("backend_label") or eff_bt
        items.append({"type": "system_status", "text": f"Backend: {b_label} · Model: {model}"})
        if bh.get("online"):
            ep = f" ({bh['endpoint']})" if bh.get("endpoint") else ""
            items.append({"type": "system_status", "text": f"AI Backend online{ep} — {bh.get('detail') or 'Ready'}"})
        else:
            ep = f" on {bh['endpoint']}" if bh.get("endpoint") else ""
            items.append({"type": "system_warning", "text": f"AI Backend offline{ep} — {bh.get('detail') or 'Check backend configuration'}"})
    except Exception as e:
        logger.debug(f"[Presenter] Briefing backend health error: {e}")

    try:
        import socket
        cdp_port = int(config.get("plugins", {}).get("CDP", {}).get("port", 9222))
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            open_cdp = s.connect_ex(("127.0.0.1", cdp_port)) == 0
        if open_cdp:
            items.append({"type": "system_status", "text": f"TCP Protocol: Active — Port {cdp_port} connected (CDP Mode)"})
        else:
            items.append({"type": "system_warning", "text": "TCP/CDP Mode inactive. Browser automations disabled."})
    except Exception as e:
        logger.debug(f"[Presenter] Briefing CDP error: {e}")


def _append_persona_and_playbook_briefing(config: dict, items: list) -> None:
    try:
        persona = config.get("ai", {}).get("active_personality", "")
        if persona and persona not in ("", "default"):
            persona_name = persona.replace(".yaml", "").replace("_", " ").title()
            items.append({"type": "system_info", "text": f"Active Global Soul: {persona_name}"})
    except Exception as e:
        logger.debug(f"[Presenter] Briefing persona error: {e}")

    try:
        p_cfg = load_presenter_config()
        if p_cfg.voice.preset_id:
            from hecos.core.global_presets.manager import get_soul
            soul = get_soul(p_cfg.voice.preset_id)
            if soul:
                items.append({"type": "system_info", "text": f"Presenter Global Preset: {soul.meta.name}"})
                p_soul = soul.persona.soul_file if (soul.persona and soul.persona.soul_file) else ""
                if p_soul:
                    p_soul_name = p_soul.replace(".yaml", "").replace("_", " ").title()
                    items.append({"type": "system_info", "text": f"Presenter Soul: {p_soul_name}"})
    except Exception as e:
        logger.debug(f"[Presenter] Briefing preset error: {e}")

    try:
        from hecos.modules.playbooks.playbooks import storage as pb_storage
        all_pbs = pb_storage.list_playbooks()
        if all_pbs:
            active_pbs = [p for p in all_pbs if p.get("meta", {}).get("enabled")]
            if active_pbs:
                for pb in active_pbs:
                    meta = pb.get("meta", {})
                    pb_name = meta.get("name", "Untitled Playbook")
                    pb_mode = (meta.get("mode") or pb.get("mode") or "training").capitalize()
                    tabs = pb.get("tabs", [])
                    enabled_tabs = [t for t in tabs if t.get("enabled", True)]
                    items.append({
                        "type": "system_status",
                        "text": f"Playbook active: <strong>{pb_name}</strong> ({pb_mode} mode) — {len(enabled_tabs)} of {len(tabs)} tabs enabled",
                    })
                    if enabled_tabs:
                        targets_str = "  •  ".join(
                            f"{t.get('name', 'Tab')} [{(t.get('target') or 'presenter').upper()}]"
                            for t in enabled_tabs
                        )
                        items.append({"type": "system_info", "text": f"Playbook Targets: {targets_str}"})
            else:
                items.append({
                    "type": "system_info",
                    "text": f"Playbooks: {len(all_pbs)} installed, currently inactive (none enabled)",
                })
    except Exception as e:
        logger.debug(f"[Presenter] Briefing Playbooks error: {e}")


def register_presenter_playbook_routes(app, root_dir: str | None = None) -> None:
    """Register briefing, playbook status, feed, and simulation action endpoints."""

    @app.route("/api/ext/presenter/briefing", methods=["GET"])
    def get_briefing():
        if not is_builtin_presenter_enabled():
            return jsonify({"ok": True, "disabled": True, "items": []})

        items = []
        config = _load_briefing_config()
        _append_infra_briefing_items(config, items)
        _append_persona_and_playbook_briefing(config, items)

        hdcs_key_display = "Ctrl + Space"
        try:
            from flask_login import current_user
            from hecos.modules.web_ui.routes_shortcuts import _load_user_shortcuts
            username = current_user.username if hasattr(current_user, "username") else "admin"
            actual_root = root_dir or os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))))
            user_shortcuts = _load_user_shortcuts(actual_root, username)
            hdcs_key = user_shortcuts["bindings"].get("ui.open_hdcs", "ctrl+space")
            hdcs_key_display = hdcs_key.replace("+", " + ").title()
        except Exception as e:
            logger.debug(f"[Presenter] Could not load shortcut for tip: {e}")

        items.append({"type": "tip", "text": f"Type / in chat or press {hdcs_key_display} to open the Command Palette (HDCS)"})
        logger.info(f"[Presenter] Briefing generated {len(items)} items")
        return jsonify({"ok": True, "items": items})

    @app.route("/api/ext/presenter/playbook_status", methods=["GET"])
    def get_playbook_status():
        try:
            from hecos.modules.playbooks.playbooks import storage as pb_storage
            all_pbs = pb_storage.list_playbooks()
            active_pbs = [p for p in all_pbs if p.get("meta", {}).get("enabled")]

            active_info = None
            if active_pbs:
                first = active_pbs[0]
                meta = first.get("meta", {})
                tabs = first.get("tabs", [])
                enabled_tabs = [t for t in tabs if t.get("enabled", True)]
                active_info = {
                    "id": meta.get("id"),
                    "name": meta.get("name", "Untitled Playbook"),
                    "icon": meta.get("icon", "fa-book-open"),
                    "mode": meta.get("mode") or first.get("mode") or "training",
                    "total_tabs": len(tabs),
                    "enabled_tabs": len(enabled_tabs),
                    "tabs": [
                        {"id": t.get("id"), "name": t.get("name"), "target": t.get("target", "presenter"), "enabled": t.get("enabled", True)}
                        for t in tabs
                    ],
                }

            chat_id = request.args.get("chat_id", "default")
            sim_state = pb_storage.get_simulation_state(chat_id)
            if active_info and active_info.get("id"):
                active_pb = next((p for p in active_pbs if p.get("meta", {}).get("id") == active_info["id"]), None)
                if active_pb:
                    m = active_pb.get("mission", {})
                    active_info["mission"] = m
                    raw_u = _unwrap_role_label(m.get("user_role"), "User")
                    raw_c = _unwrap_role_label(m.get("chat_role"), "Interlocutor")
                    coach_role = _unwrap_role_label(m.get("coach_role"), "Coach")
                    eff_u, eff_c = _apply_effective_roles(sim_state, raw_u, raw_c, coach_role)
                    sim_state["swapped"] = sim_state.get("swapped", False)
                    active_info["effective_user_role"] = eff_u
                    active_info["effective_chat_role"] = eff_c
                    active_info["coach_role"] = coach_role

            return jsonify({
                "ok": True,
                "installed": len(all_pbs) > 0,
                "total_installed": len(all_pbs),
                "has_active": active_info is not None,
                "active_playbook": active_info,
                "simulation": sim_state,
            })
        except ImportError:
            return jsonify({"ok": True, "installed": False, "has_active": False, "active_playbook": None, "simulation": {"status": "idle"}})
        except Exception as e:
            logger.error(f"[Presenter] Playbook status error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/ext/presenter/feed", methods=["GET"])
    def get_feed():
        try:
            from .feed import get_feed_entries
            session_id = request.args.get("chat_id") or None
            limit = request.args.get("limit", 30, type=int)
            return jsonify({"ok": True, "entries": get_feed_entries(session_id=session_id, limit=limit)})
        except Exception as e:
            logger.error(f"[Presenter] Feed read error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/ext/presenter/simulation/<action>", methods=["GET", "POST"])
    def presenter_simulation_action(action):
        try:
            from hecos.modules.playbooks.playbooks import storage as pb_storage
            from .feed import add_feed_entry

            data = request.get_json(silent=True) or {}
            chat_id = data.get("chat_id") or request.args.get("chat_id") or "default"
            active_pbs = [p for p in pb_storage.list_playbooks() if p.get("meta", {}).get("enabled")]
            active_pb = active_pbs[0] if active_pbs else None
            pb_id = data.get("playbook_id") or (active_pb.get("meta", {}).get("id") if active_pb else None)

            if action in ("start", "run", "play"):
                if not active_pb:
                    return jsonify({"ok": False, "error": "No active playbook found"}), 400
                sim_state = pb_storage.start_simulation(chat_id, pb_id)
                m = active_pb.get("mission", {})
                coach_role = m.get("coach_role", "Coach")
                eff_u, eff_c = _apply_effective_roles(sim_state, m.get("user_role", "User"), m.get("chat_role", "Interlocutor"), coach_role)
                swap_txt = " (⇄ SWAPPED)" if sim_state.get("swapped") else ""
                add_feed_entry("playbook_event", f"▶ Simulation STARTED{swap_txt} — User: {eff_u} · Chat: {eff_c} · Coach: {coach_role}", session_id=chat_id)
                tabs_str = " • ".join(f"{t.get('name')} [{(t.get('target') or 'presenter').upper()}]" for t in active_pb.get("tabs", []) if t.get("enabled", True))
                if tabs_str:
                    add_feed_entry("playbook_event", f"🎯 Playbook Targets: {tabs_str}", session_id=chat_id)
                return jsonify({"ok": True, "action": action, "simulation": sim_state})

            if action in ("stop", "end", "quit"):
                sim_state = pb_storage.stop_simulation(chat_id)
                add_feed_entry("playbook_event", "⏹ Simulation STOPPED — Playbook returned to idle knowledge mode.", session_id=chat_id)
                return jsonify({"ok": True, "action": action, "simulation": sim_state})

            if action in ("pause", "freeze"):
                sim_state = pb_storage.pause_simulation(chat_id)
                add_feed_entry("playbook_event", "⏸ Simulation PAUSED.", session_id=chat_id)
                return jsonify({"ok": True, "action": action, "simulation": sim_state})

            if action in ("swap", "invert"):
                sim_state = pb_storage.swap_roles(chat_id)
                pb = pb_storage.get_playbook(sim_state.get("playbook_id", "")) if sim_state.get("playbook_id") else active_pb
                m = pb.get("mission", {}) if pb else {}
                u_role, c_role = _apply_effective_roles(
                    sim_state,
                    _unwrap_role_label(m.get("user_role"), "User"),
                    _unwrap_role_label(m.get("chat_role"), "Interlocutor"),
                )
                sim_state["swapped"] = sim_state.get("swapped", False)
                add_feed_entry("playbook_event", f"⇄ Roles SWAPPED — You: '{u_role}' · Chat AI: '{c_role}'", session_id=chat_id)
                return jsonify({"ok": True, "action": action, "simulation": sim_state})

            if action == "roles":
                user_role = data.get("user_role")
                chat_role = data.get("chat_role")
                coach_role = data.get("coach_role")
                target_pid = pb_id or (active_pb.get("meta", {}).get("id") if active_pb else None)
                if target_pid:
                    mission_update = {}
                    if user_role is not None: mission_update["user_role"] = user_role
                    if chat_role is not None: mission_update["chat_role"] = chat_role
                    if coach_role is not None: mission_update["coach_role"] = coach_role
                    pb_storage.update_playbook(target_pid, mission=mission_update)
                    active_pb = pb_storage.get_playbook(target_pid)

                sim_state = pb_storage.get_simulation_state(chat_id)
                m = active_pb.get("mission", {}) if active_pb else {}
                eff_user, eff_chat = _apply_effective_roles(
                    sim_state,
                    _unwrap_role_label(m.get("user_role"), user_role or "User"),
                    _unwrap_role_label(m.get("chat_role"), chat_role or "Interlocutor"),
                    coach_role,
                )
                add_feed_entry("playbook_event", f"🎭 Roles UPDATED — You: '{eff_user}' · Chat AI: '{eff_chat}'", session_id=chat_id)
                return jsonify({"ok": True, "action": "roles", "simulation": sim_state})

            if action == "check":
                violations = pb_storage.check_forbidden_terms(data.get("message", ""), pb_id)
                return jsonify({"ok": True, "violations": violations, "has_violations": len(violations) > 0})

            if action == "status":
                return jsonify({"ok": True, "simulation": pb_storage.get_simulation_state(chat_id)})

            return jsonify({"ok": False, "error": f"Unknown action: {action}"}), 400
        except Exception as e:
            logger.error(f"[Presenter] Simulation action error ({action}): {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

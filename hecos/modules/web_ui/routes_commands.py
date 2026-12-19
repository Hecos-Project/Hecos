"""
WEB_UI Plugin — Slash Commands Routes
Provides endpoints for the frontend Command Palette to list, search, and run commands.
"""

from flask import request, jsonify
from flask_login import login_required, current_user
import logging

_log = logging.getLogger("HecosWebUICommands")


def init_commands_routes(app, config_manager, logger, get_state_manager):

    @app.route('/api/commands/list', methods=['GET'])
    @login_required
    def api_commands_list():
        """Returns registered commands (active only by default; pass ?include_disabled=1 for admin UI)."""
        try:
            from hecos.core.commands.registry import get_registry
            registry = get_registry(config=config_manager.config)
            include_disabled = request.args.get('include_disabled', '').lower() in ('1', 'true', 'yes')
            cmds = registry.get_all(include_disabled=include_disabled)

            # Filter out admin commands if current user is not admin
            role = getattr(current_user, "role", "user")
            if role != "admin":
                cmds = [c for c in cmds if c.get("requires_auth", "any") != "admin"]

            # Sanitize: Remove non-serializable fields like '_handler'
            safe_cmds = []
            for c in cmds:
                safe_cmd = {k: v for k, v in c.items() if not callable(v) and k != "_handler"}
                safe_cmds.append(safe_cmd)

            return jsonify({"ok": True, "commands": safe_cmds, "stats": registry.stats()})
        except Exception as e:
            _log.error(f"[API Commands] Error listing: {e}", exc_info=True)
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route('/api/commands/search', methods=['GET'])
    @login_required
    def api_commands_search():
        """Full-text search on commands."""
        try:
            q = request.args.get('q', '').strip()
            include_disabled = request.args.get('include_disabled', '').lower() in ('1', 'true', 'yes')
            from hecos.core.commands.registry import get_registry
            registry = get_registry(config=config_manager.config)
            
            if not q:
                cmds = registry.get_all(include_disabled=include_disabled)
            else:
                cmds = registry.search(q, include_disabled=include_disabled)

            # Filter out admin commands if current user is not admin
            role = getattr(current_user, "role", "user")
            if role != "admin":
                cmds = [c for c in cmds if c.get("requires_auth", "any") != "admin"]

            # Sanitize: Remove non-serializable fields like '_handler'
            safe_cmds = []
            for c in cmds:
                safe_cmd = {k: v for k, v in c.items() if not callable(v) and k != "_handler"}
                safe_cmds.append(safe_cmd)

            return jsonify({"ok": True, "commands": safe_cmds})
        except Exception as e:
            _log.error(f"[API Commands] Error searching: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route('/api/commands/config', methods=['GET'])
    @login_required
    def api_commands_get_config():
        """Return HDCS configuration and registry summary stats."""
        try:
            from hecos.core.commands.registry import get_registry, get_hdcs_config
            registry = get_registry(config=config_manager.config)
            hdcs_cfg = get_hdcs_config(config_manager.config)
            return jsonify({"ok": True, "config": hdcs_cfg, "stats": registry.stats()})
        except Exception as e:
            _log.error(f"[API Commands] Error reading config: {e}", exc_info=True)
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route('/api/commands/config', methods=['POST'])
    @login_required
    def api_commands_set_config():
        """Update HDCS configuration (save_to_memory, disabled_commands, custom_aliases) and apply live."""
        try:
            from hecos.core.commands.registry import get_registry, get_hdcs_config
            incoming = request.get_json(silent=True) or {}
            if not isinstance(incoming, dict):
                return jsonify({"ok": False, "error": "Invalid JSON payload"}), 400

            current_cfg = get_hdcs_config(config_manager.config)
            if "save_to_memory" in incoming:
                current_cfg["save_to_memory"] = bool(incoming["save_to_memory"])
            if "disabled_commands" in incoming:
                if not isinstance(incoming["disabled_commands"], list):
                    return jsonify({"ok": False, "error": "disabled_commands must be a list"}), 400
                current_cfg["disabled_commands"] = sorted({
                    str(x).strip() for x in incoming["disabled_commands"] if str(x).strip()
                })
            if "custom_aliases" in incoming:
                if not isinstance(incoming["custom_aliases"], dict):
                    return jsonify({"ok": False, "error": "custom_aliases must be an object"}), 400
                cleaned_aliases = {}
                for k, v in incoming["custom_aliases"].items():
                    ak = str(k or "").strip().lower()
                    tv = str(v or "").strip()
                    if not ak or not tv:
                        continue
                    if not ak.startswith("/"):
                        ak = "/" + ak
                    if " " in ak:
                        return jsonify({"ok": False, "error": f"Custom alias '{ak}' cannot contain spaces"}), 400
                    cleaned_aliases[ak] = tv
                current_cfg["custom_aliases"] = cleaned_aliases

            config_manager.config["hdcs"] = current_cfg
            if hasattr(config_manager, "save"):
                config_manager.save()

            registry = get_registry(config=config_manager.config)
            registry.apply_hdcs_config(config_manager.config)
            return jsonify({
                "ok": True,
                "config": get_hdcs_config(config_manager.config),
                "stats": registry.stats(),
            })
        except Exception as e:
            _log.error(f"[API Commands] Error saving config: {e}", exc_info=True)
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route('/api/commands/reload', methods=['POST'])
    @login_required
    def api_commands_reload():
        """Reload HDCS command registry (builtins + plugin discovery + hdcs config)."""
        try:
            from hecos.core.commands.registry import get_registry
            registry = get_registry(config=config_manager.config, reload=True)
            return jsonify({"ok": True, "stats": registry.stats()})
        except Exception as e:
            _log.error(f"[API Commands] Error reloading registry: {e}", exc_info=True)
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route('/api/commands/run', methods=['POST'])
    @login_required
    def api_commands_run():
        """
        Execute a command directly.
        Expected JSON: {"cmd": "/img foto di gatto", "context": "chat"|"flows"}
        """
        try:
            data = request.json or {}
            raw_input = data.get("cmd", "").strip()
            page_context = data.get("context", "chat")

            if not raw_input:
                return jsonify({"ok": False, "error": "No command provided"}), 400

            # Prepare execution context
            role = getattr(current_user, "role", "user")
            user_id = getattr(current_user, "id", "admin")
            session_id = data.get("session_id")
            sender_tab_id = request.headers.get("X-Tab-ID")

            from hecos.core.commands.executor import get_executor
            executor = get_executor()

            result = executor.execute(
                raw_input=raw_input,
                config=config_manager.config,
                config_manager=config_manager,
                current_user_role=role,
                current_user_id=user_id,
                session_id=session_id,
                sender_tab_id=sender_tab_id,
                page_context=page_context
            )

            # NOTE: Rendering is handled by cmd_execute.js in the frontend (direct DOM injection).
            # We intentionally do NOT fire sm.add_event("system_response") here to avoid
            # double-rendering when the command also goes through the loop.py chat path.

            return jsonify(result)
        except Exception as e:
            _log.error(f"[API Commands] Error running {raw_input}: {e}", exc_info=True)
            return jsonify({"ok": False, "error": str(e)}), 500

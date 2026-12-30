"""
hecos/modules/web_ui/extensions/companion/routes_runtime.py
Flask REST endpoints for Proactive Companion runtime operations:
Live Journal, Test runner, Startup Check-in, LAN ARP device trust, and WAV audio clips.
"""
from __future__ import annotations

import io
import os
import re
from datetime import datetime
from flask import Response, jsonify, request, send_file
from flask_login import login_required

from hecos.core.constants import AUDIO_DIR
from hecos.core.logging import logger
from hecos.core.proactive import (
    CompanionConfig,
    get_proactive_engine,
    load_companion_config,
    save_companion_config,
)

_SAFE_CLIP_RE = re.compile(r"^cmp_[a-f0-9]{6,24}$")


def init_runtime_routes(app) -> None:
    """Mount Journal, Test, Startup Check-in, LAN Discovery, and Audio Clip routes."""

    @app.route("/api/ext/companion/journal", methods=["GET"])
    @login_required
    def api_companion_journal():
        try:
            limit = int(request.args.get("limit", "2000"))
            cfg = load_companion_config()
            eng = get_proactive_engine()
            entries = eng.journal.get_recent(limit=limit, retention=cfg.journal_retention)
            return jsonify({
                "ok": True,
                "retention": cfg.journal_retention,
                "entries": entries,
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET journal error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/journal/retention", methods=["POST"])
    @login_required
    def api_companion_journal_retention():
        """Update journal retention policy and immediately prune older records if narrowed."""
        try:
            data = request.get_json(silent=True) or {}
            retention = str(data.get("retention") or "").strip().lower()
            curr = load_companion_config()
            validated = CompanionConfig.model_validate({
                **curr.model_dump(mode="json"),
                "journal_retention": retention,
            })
            if not save_companion_config(validated):
                return jsonify({"ok": False, "error": "Failed saving journal retention"}), 500

            eng = get_proactive_engine()
            purged = eng.journal.apply_retention(validated.journal_retention)
            entries = eng.journal.get_recent(limit=2000, retention=validated.journal_retention)
            return jsonify({
                "ok": True,
                "retention": validated.journal_retention,
                "purged": purged,
                "entries": entries,
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST journal/retention error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/ext/companion/journal/clear", methods=["POST"])
    @login_required
    def api_companion_journal_clear():
        try:
            eng = get_proactive_engine()
            eng.journal.clear()
            return jsonify({"ok": True})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST journal/clear error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/journal/query", methods=["GET"])
    @login_required
    def api_companion_journal_query():
        try:
            cfg = load_companion_config()
            eng = get_proactive_engine()
            entries = eng.journal.query_entries(
                date_from=request.args.get("from"),
                date_to=request.args.get("to"),
                severity=request.args.get("severity"),
                status=request.args.get("status"),
                q=request.args.get("q"),
                limit=int(request.args.get("limit", "2000") or 2000),
                retention=cfg.journal_retention,
            )
            return jsonify({
                "ok": True,
                "retention": cfg.journal_retention,
                "count": len(entries),
                "entries": entries,
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET journal/query error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/journal/export", methods=["GET"])
    @login_required
    def api_companion_journal_export():
        """Export filtered official audit log as printable HTML, Excel-safe CSV, or JSON with SHA-256."""
        try:
            from hecos.core.proactive.journal_export import (
                render_journal_csv,
                render_journal_html,
                render_journal_json,
            )

            fmt = str(request.args.get("format") or "html").strip().lower()
            download = str(request.args.get("download") or "").strip().lower() in ("1", "true", "yes")
            filters = {
                "date_from": (request.args.get("from") or "").strip(),
                "date_to": (request.args.get("to") or "").strip(),
                "severity": (request.args.get("severity") or "").strip(),
                "status": (request.args.get("status") or "").strip(),
                "q": (request.args.get("q") or "").strip(),
            }
            cfg = load_companion_config()
            eng = get_proactive_engine()
            entries = eng.journal.query_entries(
                date_from=filters["date_from"],
                date_to=filters["date_to"],
                severity=filters["severity"],
                status=filters["status"],
                q=filters["q"],
                limit=20000,
                retention=cfg.journal_retention,
            )
            stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
            if fmt == "json":
                body = render_journal_json(entries, retention=cfg.journal_retention, filters=filters)
                return Response(
                    body,
                    mimetype="application/json; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="hecos_audit_log_{stamp}.json"'},
                )
            if fmt == "csv":
                body = render_journal_csv(entries)
                return Response(
                    body,
                    mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="hecos_audit_log_{stamp}.csv"'},
                )
            body = render_journal_html(entries, retention=cfg.journal_retention, filters=filters)
            disp = f'attachment; filename="hecos_audit_report_{stamp}.html"' if download else "inline"
            return Response(
                body,
                mimetype="text/html; charset=utf-8",
                headers={"Content-Disposition": disp},
            )
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET journal/export error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/test", methods=["POST"])
    @login_required
    def api_companion_test():
        try:
            data = request.get_json(silent=True) or {}
            event_type = str(data.get("event_type") or "net.connectivity.restored").strip()
            payload = data.get("payload") if isinstance(data.get("payload"), dict) else None
            dry_run = bool(data.get("dry_run", False))
            ignore_rule_disabled = bool(data.get("ignore_rule_disabled", True))
            simulate_offline = data.get("simulate_offline")
            if simulate_offline is not None:
                simulate_offline = bool(simulate_offline)

            logger.info(
                f"[PROACTIVE:API] POST /api/ext/companion/test event='{event_type}' "
                f"offline={simulate_offline} ignore_rule_disabled={ignore_rule_disabled}"
            )
            eng = get_proactive_engine()
            result = eng.trigger_test_event(
                event_type=event_type,
                payload=payload,
                dry_run=dry_run,
                simulate_offline=simulate_offline,
                ignore_rule_disabled=ignore_rule_disabled,
            )
            result["status"] = eng.get_status()
            return jsonify(result)
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST test error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/startup-checkin", methods=["POST"])
    @login_required
    def api_companion_startup_checkin():
        try:
            eng = get_proactive_engine()
            result = eng.trigger_startup_checkin(from_browser=True)
            return jsonify(result)
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST startup-checkin error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/lan/devices", methods=["GET"])
    @login_required
    def api_companion_lan_devices():
        try:
            eng = get_proactive_engine()
            wd = eng.get_sensor("sys_net_watchdog")
            force_refresh = str(request.args.get("refresh") or "").strip().lower() in ("1", "true", "yes")
            if wd and force_refresh and hasattr(wd, "refresh_device_names"):
                devices = wd.refresh_device_names(force=True)
            else:
                devices = wd.get_known_devices() if (wd and hasattr(wd, "get_known_devices")) else []
            cfg = load_companion_config()
            return jsonify({
                "ok": True,
                "devices": devices,
                "trusted_macs": cfg.network_watchdog.trusted_macs,
                "device_names": cfg.network_watchdog.device_names,
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET lan/devices error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/lan/rename", methods=["POST"])
    @login_required
    def api_companion_lan_rename():
        try:
            data = request.get_json(silent=True) or {}
            mac = str(data.get("mac") or "").strip().lower().replace("-", ":")
            name = str(data.get("name") or "").strip()[:80]
            if not mac:
                return jsonify({"ok": False, "error": "Missing MAC address"}), 400
            cfg = load_companion_config()
            if name:
                cfg.network_watchdog.device_names[mac] = name
            else:
                cfg.network_watchdog.device_names.pop(mac, None)
            if not save_companion_config(cfg):
                return jsonify({"ok": False, "error": "Failed saving device name"}), 500
            eng = get_proactive_engine()
            eng.sync_sensors_with_config(cfg)
            return jsonify({
                "ok": True,
                "mac": mac,
                "name": name,
                "device_names": cfg.network_watchdog.device_names,
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST lan/rename error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/lan/trust", methods=["POST"])
    @login_required
    def api_companion_lan_trust():
        try:
            data = request.get_json(silent=True) or {}
            mac = str(data.get("mac") or "").strip().lower().replace("-", ":")
            if not mac:
                return jsonify({"ok": False, "error": "Missing MAC address"}), 400
            cfg = load_companion_config()
            if mac not in [m.lower() for m in cfg.network_watchdog.trusted_macs]:
                cfg.network_watchdog.trusted_macs.append(mac)
                save_companion_config(cfg)
            eng = get_proactive_engine()
            eng.sync_sensors_with_config(cfg)
            return jsonify({"ok": True, "trusted_macs": cfg.network_watchdog.trusted_macs})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST lan/trust error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/activity", methods=["GET"])
    @login_required
    def api_companion_activity():
        try:
            from hecos.core.proactive.live_activity import get_live_activity_tracker
            afterglow = int(request.args.get("afterglow_ms", "4500"))
            limit = int(request.args.get("limit", "60"))
            return jsonify(get_live_activity_tracker().get_snapshot(afterglow_ms=afterglow, limit=limit))
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET activity error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/activity/clear", methods=["POST"])
    @login_required
    def api_companion_activity_clear():
        try:
            from hecos.core.proactive.live_activity import get_live_activity_tracker
            get_live_activity_tracker().clear_feed()
            return jsonify({"ok": True})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST activity/clear error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/external/options", methods=["GET"])
    @login_required
    def api_companion_external_options():
        try:
            from hecos.core.proactive.external_dispatcher import list_external_options
            return jsonify({"ok": True, **list_external_options()})
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET external/options error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/external/overview", methods=["GET"])
    @login_required
    def api_companion_external_overview():
        try:
            from hecos.core.proactive.external.overview import build_messaging_overview
            return jsonify({"ok": True, **build_messaging_overview()})
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET external/overview error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/external/antispam/status", methods=["GET"])
    @login_required
    def api_companion_external_antispam_status():
        try:
            from hecos.core.proactive.external.rate_guard import get_external_rate_guard
            cfg = load_companion_config()
            anti_cfg = getattr(getattr(cfg, "external_notifications", None), "anti_spam", None)
            return jsonify({"ok": True, **get_external_rate_guard().get_status(anti_cfg)})
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET external/antispam/status error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/external/antispam/reset", methods=["POST"])
    @login_required
    def api_companion_external_antispam_reset():
        try:
            from hecos.core.proactive.external.rate_guard import get_external_rate_guard
            data = request.get_json(silent=True) or {}
            ch = str(data.get("channel") or "").strip() or None
            guard = get_external_rate_guard()
            guard.reset(channel=ch)
            cfg = load_companion_config()
            anti_cfg = getattr(getattr(cfg, "external_notifications", None), "anti_spam", None)
            return jsonify({"ok": True, **guard.get_status(anti_cfg)})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST external/antispam/reset error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/quick_state", methods=["GET"])
    @login_required
    def api_companion_quick_state():
        try:
            cfg = load_companion_config()
            eng = get_proactive_engine()
            st = eng.get_status()
            return jsonify({
                "ok": True,
                "enabled": bool(st.get("enabled", cfg.enabled)),
                "session_paused": bool(st.get("session_paused", cfg.session_paused)),
                "quiet_hours_enabled": bool(st.get("quiet_hours_enabled", True)),
                "quiet_hours_active": bool(st.get("quiet_hours_active", False)),
                "quiet_hours_override": st.get("quiet_hours_override"),
                "quiet_hours_window": st.get("quiet_hours_window") or "",
                "external_enabled": bool(getattr(getattr(cfg, "external_notifications", None), "enabled", True)),
                "sound_cues_enabled": bool(getattr(getattr(cfg, "sound_cues", None), "enabled", True)),
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET quick_state error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/night_mode", methods=["POST"])
    @login_required
    def api_companion_night_mode():
        try:
            data = request.get_json(silent=True) or {}
            action = str(data.get("action") or "toggle").strip().lower()
            dur_raw = data.get("duration_minutes")
            dur = int(dur_raw) if dur_raw is not None and str(dur_raw).strip() != "" else None
            eng = get_proactive_engine()
            if action == "toggle":
                curr = eng.get_status()
                currently_active = bool(curr.get("quiet_hours_enabled", True) and curr.get("quiet_hours_active", False))
                status = eng.set_night_mode_temporary(not currently_active, duration_minutes=dur)
            elif action == "on":
                status = eng.set_night_mode_temporary(True, duration_minutes=dur)
            elif action == "off":
                status = eng.set_night_mode_temporary(False, duration_minutes=dur)
            elif action in ("reset", "auto"):
                status = eng.set_night_mode_temporary(None)
            else:
                return jsonify({"ok": False, "error": f"Unknown night_mode action: {action}"}), 400
            return jsonify({"ok": True, "action": action, "status": status})
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST night_mode error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/quick_toggle", methods=["POST"])
    @login_required
    def api_companion_quick_toggle():
        try:
            from hecos.core.proactive import CompanionConfig, save_companion_config
            data = request.get_json(silent=True) or {}
            cfg = load_companion_config()
            raw = cfg.model_dump(mode="json")
            changed = False
            if "external_enabled" in data:
                ext_d = dict(raw.get("external_notifications") or {})
                ext_d["enabled"] = bool(data["external_enabled"])
                raw["external_notifications"] = ext_d
                changed = True
            if "sound_cues_enabled" in data:
                snd_d = dict(raw.get("sound_cues") or {})
                snd_d["enabled"] = bool(data["sound_cues_enabled"])
                raw["sound_cues"] = snd_d
                changed = True
            if changed:
                validated = CompanionConfig.model_validate(raw)
                if not save_companion_config(validated):
                    return jsonify({"ok": False, "error": "Failed saving companion.yaml"}), 500
                cfg = validated
            eng = get_proactive_engine()
            eng._broadcast_status(cfg)
            return jsonify({
                "ok": True,
                "external_enabled": bool(cfg.external_notifications.enabled),
                "sound_cues_enabled": bool(cfg.sound_cues.enabled),
                "status": eng.get_status(),
            })
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST quick_toggle error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/external/test", methods=["POST"])
    @login_required
    def api_companion_external_test():
        try:
            from datetime import datetime
            from hecos.core.proactive.external_dispatcher import dispatch_external_notification
            data = request.get_json(silent=True) or {}
            dest_list = data.get("destinations") if isinstance(data.get("destinations"), list) else None
            tpl_id = str(data.get("template_id") or "").strip()
            msg = str(data.get("message") or "Hecos Proactive Companion external notification test.").strip()
            subj = str(data.get("subject") or "Hecos Test Notification").strip()
            res = dispatch_external_notification(
                {
                    "event_type": "companion.external.test",
                    "severity": "important",
                    "subject": subj,
                    "text": msg,
                    "afk_seen": False,
                    "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
                },
                override_destinations=dest_list,
                override_template_id=tpl_id,
                force_send=True,
            )
            return jsonify(res)
        except Exception as exc:
            logger.error(f"[Ext:Companion] POST external/test error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/companion/audio/<clip_id>", methods=["GET"])
    @login_required
    def api_companion_audio(clip_id):
        try:
            if not _SAFE_CLIP_RE.match(str(clip_id or "")):
                return jsonify({"ok": False, "error": "Invalid audio clip ID"}), 400

            eng = get_proactive_engine()
            ram_bytes = eng.outbox.get_ram_audio(clip_id)
            if ram_bytes is not None:
                logger.debug(f"[PROACTIVE:API] Serving Incognito RAM WAV '{clip_id}' ({len(ram_bytes)} bytes)")
                return send_file(io.BytesIO(ram_bytes), mimetype="audio/wav", as_attachment=False)

            clip_path = os.path.join(AUDIO_DIR, "companion", f"{clip_id}.wav")
            if os.path.isfile(clip_path):
                logger.debug(f"[PROACTIVE:API] Serving WAV '{clip_id}' ({os.path.getsize(clip_path)} bytes)")
                return send_file(clip_path, mimetype="audio/wav", as_attachment=False)

            return jsonify({"ok": False, "error": "Audio clip not found"}), 404
        except Exception as exc:
            logger.error(f"[Ext:Companion] GET audio error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

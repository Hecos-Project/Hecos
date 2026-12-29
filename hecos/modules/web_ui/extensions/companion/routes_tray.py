"""
hecos/modules/web_ui/extensions/companion/routes_tray.py
Loopback-only JSON feed exposing buffered `os_tray` proactive notifications to Hecos-Tray.
Refuses any non-loopback or reverse-proxied request (403 Forbidden).
"""
from __future__ import annotations

from flask import jsonify, request

from hecos.core.proactive.tray_queue import get_pending_tray_notifications

_LOOPBACK_ADDRS = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}


def _is_direct_loopback() -> bool:
    # Never trust proxied requests on this local-only endpoint
    if request.headers.get("X-Forwarded-For") or request.headers.get("Forwarded"):
        return False
    addr = str(request.remote_addr or "").strip()
    return addr in _LOOPBACK_ADDRS


def init_tray_routes(app) -> None:
    """Mount loopback-only Hecos-Tray notification polling endpoint."""

    @app.route("/api/ext/companion/tray/pending", methods=["GET"])
    def api_companion_tray_pending():
        if not _is_direct_loopback():
            return jsonify({"ok": False, "error": "Loopback access only."}), 403

        after_raw = request.args.get("after", "0")
        try:
            after_seq = int(after_raw)
        except (TypeError, ValueError):
            after_seq = 0

        data = get_pending_tray_notifications(after_seq=after_seq)
        return jsonify({"ok": True, "seq": data["seq"], "items": data["items"]})

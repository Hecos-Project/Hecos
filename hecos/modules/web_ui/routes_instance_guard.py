"""
routes_instance_guard.py
────────────────────────────────────────────────────────────────────────────
Hecos WebUI — Single-Window / Single-Browser Instance Guard API Routes

Registers:
  POST /api/session/guard/checkin
  POST /api/session/guard/claim
  POST /api/session/guard/release
────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import secrets
from flask import jsonify, make_response, request
from flask_login import current_user

from hecos.modules.web_ui import instance_guard

_COOKIE_NAME = "hecos_client_id"
_COOKIE_MAX_AGE = 60 * 60 * 24 * 30  # 30 days


def _get_or_create_client_id() -> tuple[str, bool]:
    cid = (request.cookies.get(_COOKIE_NAME) or "").strip()
    if cid and len(cid) >= 16:
        return cid, False
    return secrets.token_urlsafe(24), True


def _attach_cookie(resp, cid: str, is_new: bool, cfg: dict):
    if not is_new:
        return resp
    https_on = bool((cfg or {}).get("plugins", {}).get("WEB_UI", {}).get("https_enabled", False))
    resp.set_cookie(
        _COOKIE_NAME,
        cid,
        max_age=_COOKIE_MAX_AGE,
        httponly=True,
        samesite="Lax",
        secure=https_on and request.is_secure,
        path="/",
    )
    return resp


def _current_username() -> str:
    try:
        if current_user and current_user.is_authenticated:
            return str(getattr(current_user, "username", "") or "")
    except Exception:
        pass
    return ""


def _client_ip(cfg: dict | None = None) -> str:
    from hecos.modules.web_ui.security_guards import get_client_ip
    webui_cfg = (cfg or {}).get("plugins", {}).get("WEB_UI", {}) or {}
    return get_client_ip(request, webui_cfg)


def init_instance_guard_routes(app, cfg_mgr, logger, get_sm=None):
    def _sm():
        return get_sm() if callable(get_sm) else get_sm

    @app.route("/api/session/guard/checkin", methods=["POST"])
    def session_guard_checkin():
        try:
            data = request.get_json(silent=True) or {}
            cid, is_new = _get_or_create_client_id()
            cfg = cfg_mgr.config or {}

            result = instance_guard.checkin(
                cfg=cfg,
                cid=cid,
                tab_id=str(data.get("tab_id") or "")[:64],
                page=str(data.get("page") or "webui")[:32],
                user_agent=request.headers.get("User-Agent", ""),
                user=_current_username(),
                host=request.host or "",
                ip=_client_ip(cfg),
                visibility=str(data.get("visibility") or "visible")[:16],
                claim=False,
            )
            resp = make_response(jsonify(result))
            resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            return _attach_cookie(resp, cid, is_new, cfg)
        except Exception as exc:
            logger.debug(f"[InstanceGuard] checkin error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/session/guard/claim", methods=["POST"])
    def session_guard_claim():
        try:
            data = request.get_json(silent=True) or {}
            cid, is_new = _get_or_create_client_id()
            cfg = cfg_mgr.config or {}

            result = instance_guard.checkin(
                cfg=cfg,
                cid=cid,
                tab_id=str(data.get("tab_id") or "")[:64],
                page=str(data.get("page") or "webui")[:32],
                user_agent=request.headers.get("User-Agent", ""),
                user=_current_username(),
                host=request.host or "",
                ip=_client_ip(cfg),
                visibility=str(data.get("visibility") or "visible")[:16],
                claim=True,
            )

            evicted_tags = result.get("evicted_client_tags") or []
            if not evicted_tags and result.get("evicted_client_tag"):
                evicted_tags = [result["evicted_client_tag"]]
            if evicted_tags:
                sm = _sm()
                if sm and hasattr(sm, "add_event"):
                    self_info = result.get("self_info") or {}
                    for etag in evicted_tags:
                        try:
                            sm.add_event("session_evicted", {
                                "target_client_tag": etag,
                                "by_browser": self_info.get("browser_label", "Browser"),
                                "by_device": self_info.get("device_label", ""),
                                "by_page": self_info.get("page", "webui"),
                                "by_user": self_info.get("user", ""),
                                "by_host": self_info.get("host", ""),
                                "by_ip": self_info.get("ip", ""),
                            })
                        except Exception as ev_err:
                            logger.debug(f"[InstanceGuard] SSE eviction broadcast warning: {ev_err}")

            resp = make_response(jsonify(result))
            resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            return _attach_cookie(resp, cid, is_new, cfg)
        except Exception as exc:
            logger.error(f"[InstanceGuard] claim error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/session/guard/release", methods=["POST"])
    def session_guard_release():
        try:
            cid = (request.cookies.get(_COOKIE_NAME) or "").strip()
            if cid:
                data = request.get_json(silent=True)
                if data is None:
                    # Handle sendBeacon text/plain JSON payloads
                    import json as _json
                    try:
                        data = _json.loads((request.get_data(as_text=True) or "{}"))
                    except Exception:
                        data = {}
                tab_id = str((data or {}).get("tab_id") or "")[:64]
                instance_guard.release_tab(cid, tab_id)
            return jsonify({"ok": True})
        except Exception as exc:
            logger.debug(f"[InstanceGuard] release error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

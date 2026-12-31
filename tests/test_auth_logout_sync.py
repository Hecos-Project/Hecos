"""
tests/test_auth_logout_sync.py
Verification for cross-tab Logout synchronization (closing/locking Chat & other tabs
when user logs out from Central Hub) and BrowserFrameRelay RAM cleanup on logout.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from flask import Flask
from flask_login import LoginManager, UserMixin, login_user

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.core.vision_core.camera.browser_relay import get_browser_relay
from hecos.modules.web_ui.routes_auth import init_auth_routes


class _DummyUser(UserMixin):
    def __init__(self, uid="1", username="admin"):
        self.id = uid
        self.username = username
        self.role = "admin"


def test_logout_redirects_with_logged_out_flag_and_clears_browser_relay():
    tpl_dir = os.path.join(_REPO_ROOT, "hecos", "modules", "web_ui", "templates")
    app = Flask(__name__, template_folder=tpl_dir)
    app.secret_key = "test-logout-secret"
    lm = LoginManager()
    lm.init_app(app)
    dummy = _DummyUser()
    lm.user_loader(lambda uid: dummy if uid == "1" else None)

    @app.route("/chat")
    def chat_ui():
        return "chat"

    dummy_cfg = type("Cfg", (), {"config": {"language": "en"}})()
    dummy_log = type("Log", (), {"info": lambda *a: None, "warning": lambda *a: None})()
    init_auth_routes(app, dummy_cfg, dummy_log)

    @app.route("/__test_login")
    def _do_login():
        login_user(dummy, remember=True)
        return "ok"

    relay = get_browser_relay()
    relay.push_frame(b"\xff\xd8\xff\xd9", source_label="Chat Webcam")
    assert relay.get_status()["active"] is True

    client = app.test_client()
    r_in = client.get("/__test_login")
    assert r_in.status_code == 200
    assert any("remember_token=" in h for h in r_in.headers.getlist("Set-Cookie"))

    resp = client.get("/logout", follow_redirects=False)
    assert resp.status_code == 302
    assert "/login?logged_out=1" in (resp.headers.get("Location") or "")
    assert "no-store" in (resp.headers.get("Cache-Control") or "")
    assert relay.get_status()["active"] is False

    # Follow redirect to /login?logged_out=1 — must STAY on login page (not auto-relogin via remember_token!)
    r_login = client.get(resp.headers["Location"], follow_redirects=False)
    assert r_login.status_code == 200


def test_auth_guard_wired_in_chat_hub_and_login_templates():
    web_ui = Path(_REPO_ROOT, "hecos", "modules", "web_ui")
    guard_js = (web_ui / "static" / "js" / "hecos_auth_guard.js").read_text(encoding="utf-8")
    assert "hecos_auth_sync" in guard_js
    assert "hecos_auth_logout_ts" in guard_js
    assert "window.close()" in guard_js
    assert "window.location.replace('/login')" in guard_js
    assert "webcamFeed.stop" in guard_js

    for rel in [
        "templates/chat.html",
        "templates/control_room.html",
        "templates/login.html",
        "templates/workspace.html",
        "templates/search.html",
        "templates/modules/core/_core_scripts.html",
    ]:
        txt = (web_ui / rel).read_text(encoding="utf-8")
        assert "hecos_auth_guard.js" in txt, f"Missing hecos_auth_guard.js in {rel}"

    hdr = (web_ui / "templates/modules/core/_core_header.html").read_text(encoding="utf-8")
    assert "HecosAuthGuard.openAppTab" in hdr
    assert "HecosAuthGuard.broadcastLogout" in hdr

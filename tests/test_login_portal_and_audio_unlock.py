"""
tests/test_login_portal_and_audio_unlock.py
Verifies:
- Neural Link overlay is removed from chat.html and replaced by click-anywhere audio_autoplay_unlock.js
- Redesigned /login portal renders Logo, Version, Codename, Theme tokens, and Root CA link
- /api/security/download-ca is accessible pre-auth from /login and serves only the public Root CA
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from types import SimpleNamespace

from flask import Flask
from flask_login import LoginManager

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.core.system.version import PROJECT_CODENAME, VERSION
from hecos.modules.web_ui.routes_auth import init_auth_routes
from hecos.modules.web_ui.routes_security import init_security_routes


def test_neural_link_removed_and_autoplay_unlock_wired():
    chat_tpl = Path(_REPO_ROOT, "hecos", "modules", "web_ui", "templates", "chat.html").read_text(encoding="utf-8")
    assert "neural_link.html" not in chat_tpl
    assert "neural_link_logic.js" not in chat_tpl
    assert "audio_autoplay_unlock.js" in chat_tpl

    unlock_js = Path(_REPO_ROOT, "hecos", "modules", "web_ui", "static", "js", "audio_autoplay_unlock.js").read_text(encoding="utf-8")
    assert "unlockAudioContext" in unlock_js
    assert "showToast" in unlock_js
    assert "pointerdown" in unlock_js


def test_login_portal_renders_version_codename_logo_and_preauth_ca_download():
    tpl_dir = os.path.join(_REPO_ROOT, "hecos", "modules", "web_ui", "templates")
    app = Flask("login_portal_test", template_folder=tpl_dir)
    app.secret_key = "test-login-secret"
    lm = LoginManager(app)
    lm.login_view = "login_page"

    @lm.user_loader
    def _load(uid):
        return None

    cfg_mgr = SimpleNamespace(config={"language": "it"})
    logger = logging.getLogger("test_login_portal")
    init_auth_routes(app, cfg_mgr, logger)
    init_security_routes(app, logger)
    app.add_url_rule("/chat", endpoint="chat_ui", view_func=lambda: "chat")

    client = app.test_client()
    resp = client.get("/login")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "Hecos_Logo_SQR_NBG_LogoOnly.png" in html
    assert f"v{VERSION}" in html
    assert PROJECT_CODENAME in html
    assert "/assets/css/core/variables.css" in html
    assert "/api/security/download-ca" in html
    assert "hecos_auth_guard.js" in html
    assert "vision_face_login.js" in html

    # Pre-auth Root CA endpoint works without login and serves public X.509 cert only
    ca_resp = client.get("/api/security/download-ca")
    ca_path = os.path.join(_REPO_ROOT, "hecos", "certs", "ca", "rootCA.pem")
    if os.path.exists(ca_path):
        assert ca_resp.status_code == 200
        body = ca_resp.get_data()
        assert b"BEGIN CERTIFICATE" in body
        assert b"PRIVATE KEY" not in body
    else:
        assert ca_resp.status_code == 404

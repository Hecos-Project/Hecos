"""Regression & Playwright UI tests for Lists Manager v2.2.1 widget (Mic Dictation + Voice Settings + Layout)."""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import jinja2
import pytest
from flask import Flask


_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

_LIVE_LISTS = _REPO_ROOT / "hecos" / "hpm" / "lists"
_LIVE_EXT = _REPO_ROOT / "hecos" / "modules" / "web_ui" / "extensions" / "lists_widget"
_SRC_LISTS = Path(r"C:\Hecos-Packages\sources\apps\lists_src")
_PKG_OUT = Path(r"C:\Hecos-Packages\packages\apps\lists-2.2.1.hpkg")


def test_lists_widget_sync_modular_split_and_hpkg():
    if _SRC_LISTS.exists():
        for rel in (
            "hpkg_manifest.toml",
            "lists_widget/main.py",
            "lists_widget/static/css/lists_widget.css",
            "lists_widget/static/js/lists_widget.js",
            "lists_widget/static/js/lists_widget_mic.js",
            "lists_widget/templates/lists_widget_widget.html",
            "lists_config/config_manager.py",
            "api.py",
            "templates/config/config_lists.html",
        ):
            assert (_LIVE_LISTS / rel).read_bytes() == (_SRC_LISTS / rel).read_bytes(), f"Mismatch in {rel}"

        assert len((_SRC_LISTS / "lists_widget" / "templates" / "lists_widget_widget.html").read_text(encoding="utf-8").splitlines()) <= 180
        assert _PKG_OUT.exists()
        with zipfile.ZipFile(_PKG_OUT, "r") as zf:
            manifest_txt = zf.read("hpkg_manifest.toml").decode("utf-8")
            assert 'version = "2.2.1"' in manifest_txt
            names = set(zf.namelist())
            assert "lists_widget/static/css/lists_widget.css" in names
            assert "lists_widget/static/js/lists_widget.js" in names
            assert "lists_widget/static/js/lists_widget_mic.js" in names

        en_keys = set(json.loads((_SRC_LISTS / "locales" / "en.json").read_text(encoding="utf-8")).keys())
        for lang in ("en", "it", "es"):
            loc_keys = set(json.loads((_SRC_LISTS / "locales" / f"{lang}.json").read_text(encoding="utf-8")).keys())
            assert loc_keys == en_keys

    from hecos.hpm.lists.lists_widget.main import init_routes
    from hecos.hpm.lists.api import lists_cfg_bp

    app = Flask(__name__)
    init_routes(app)
    app.register_blueprint(lists_cfg_bp)
    client = app.test_client()
    assert client.get("/ext/lists_widget/static/css/lists_widget.css").status_code == 200
    assert client.get("/ext/lists_widget/static/js/lists_widget.js").status_code == 200
    assert client.get("/ext/lists_widget/static/js/lists_widget_mic.js").status_code == 200

    # Verify ListsConfig includes voice dictation options
    from hecos.hpm.lists.lists_config.config_manager import ListsConfig
    cfg = ListsConfig()
    assert cfg.voice_auto_add is False
    assert cfg.voice_split_items is True
    assert cfg.voice_language == "auto"

    cfg_get = client.get("/hecos/api/plugins/lists/config").get_json()
    assert cfg_get["ok"] is True
    assert "voice_auto_add" in cfg_get["config"]


def test_playwright_lists_widget_inverted_add_bar_and_fullscreen_expand():
    playwright = pytest.importorskip("playwright.sync_api")

    tpl_dir = _LIVE_EXT / "templates"
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(tpl_dir)), autoescape=True)
    en_i18n = json.loads((_LIVE_LISTS / "locales" / "en.json").read_text(encoding="utf-8"))
    env.globals["t"] = lambda key: en_i18n.get(key, key)
    widget_html = env.get_template("lists_widget_widget.html").render(version="2.2.1", in_control_room=True)
    # Regression guard: Jinja macro autoescaping must NOT leak "&amp;" into window.LW_I18N JSON strings
    fallback_env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(tpl_dir)), autoescape=True)
    fallback_env.globals["t"] = lambda key: key
    fb_html = fallback_env.get_template("lists_widget_widget.html").render(version="2.2.1", in_control_room=True)
    assert "&amp; transcribe" not in fb_html

    css_text = (_LIVE_EXT / "static" / "css" / "lists_widget.css").read_text(encoding="utf-8")
    js_text = (_LIVE_EXT / "static" / "js" / "lists_widget.js").read_text(encoding="utf-8")
    js_mic = (_LIVE_EXT / "static" / "js" / "lists_widget_mic.js").read_text(encoding="utf-8")
    audio_bus_js = (_REPO_ROOT / "hecos" / "modules" / "web_ui" / "static" / "js" / "audio_bus.js").read_text(encoding="utf-8")
    audio_enc_js = (_REPO_ROOT / "hecos" / "modules" / "web_ui" / "static" / "js" / "audio_encoder.js").read_text(encoding="utf-8")

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))

        try:
            html_shell = f"""
                <!DOCTYPE html>
                <html style="height:100%;">
                <head>
                  <meta charset="utf-8">
                  <style>
                    :root {{ --bg2: #141726; --bg3: #1c2033; --text: #e2e8f0; --muted: #8b95a8; --accent: #6c8cff; --accent-rgb: 108,140,255; --border: #252b46; }}
                    html, body, #main-wrapper {{ height: 100%; margin: 0; padding: 0; background: #141726; color: #e2e8f0; }}
                    input[type="text"] {{ padding: 8px 12px !important; font-size: 13px !important; }}
                  </style>
                </head>
                <body>
                  <div id="main-wrapper">{widget_html}</div>
                </body>
                </html>
            """

            state = {
                "lists": [{"id": "l1", "name": "Groceries", "pending_count": 2, "created_at": "2026-12-17T08:00:00Z"}],
                "items": {
                    "l1": [
                        {"id": "i1", "text": "Milk", "status": "pending", "priority": 1, "label": "food"},
                        {"id": "i2", "text": "Bread", "status": "pending", "priority": 0, "label": ""},
                    ]
                },
                "cfg": {
                    "voice_auto_add": False,
                    "voice_split_items": True,
                    "voice_language": "auto",
                },
            }

            def _route_handler(route):
                url = route.request.url
                if not url.startswith("http://127.0.0.1:9886/"):
                    route.abort()
                    return
                path = url.replace("http://127.0.0.1:9886", "").split("?")[0]
                if path == "/":
                    route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html_shell)
                elif path == "/ext/lists_widget/static/css/lists_widget.css":
                    route.fulfill(status=200, content_type="text/css; charset=utf-8", body=css_text)
                elif path == "/ext/lists_widget/static/js/lists_widget.js":
                    route.fulfill(status=200, content_type="application/javascript; charset=utf-8", body=js_text)
                elif path == "/ext/lists_widget/static/js/lists_widget_mic.js":
                    route.fulfill(status=200, content_type="application/javascript; charset=utf-8", body=js_mic)
                elif path == "/static/js/audio_bus.js":
                    route.fulfill(status=200, content_type="application/javascript; charset=utf-8", body=audio_bus_js)
                elif path == "/static/js/audio_encoder.js":
                    route.fulfill(status=200, content_type="application/javascript; charset=utf-8", body=audio_enc_js)
                elif path == "/hecos/api/plugins/lists/config":
                    if route.request.method == "POST":
                        state["cfg"].update(json.loads(route.request.post_data or "{}"))
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "config": state["cfg"]}))
                elif path == "/api/lists" and route.request.method == "GET":
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "lists": state["lists"]}))
                elif path == "/api/lists" and route.request.method == "POST":
                    body = json.loads(route.request.post_data or "{}")
                    nid = f"l{len(state['lists']) + 1}"
                    nl = {"id": nid, "name": body["name"], "pending_count": 0}
                    state["lists"].append(nl)
                    state["items"][nid] = []
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "list": nl}))
                elif path == "/api/lists/categories":
                    route.fulfill(status=200, content_type="application/json", body='{"categories": [{"id": "c1", "name": "food"}]}')
                elif path.startswith("/api/lists/") and path.endswith("/items"):
                    lid = path.split("/")[3]
                    if route.request.method == "POST":
                        body = json.loads(route.request.post_data or "{}")
                        item = {"id": f"ix{len(state['items'].get(lid, [])) + 1}", "text": body["text"], "status": "pending", "priority": body.get("priority", 0), "label": body.get("label") or ""}
                        state["items"].setdefault(lid, []).append(item)
                        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "item": item}))
                    else:
                        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "items": state["items"].get(lid, [])}))
                else:
                    route.fulfill(status=404, body="{}")

            page.route("**/*", _route_handler)
            page.goto("http://127.0.0.1:9886/")

            page.wait_for_function("() => document.querySelectorAll('.lw-row').length === 2")

            # Verify fullscreen expansion fills full viewport (not stuck at half screen!)
            metrics = page.evaluate("""() => {
                const lw = document.getElementById('lists-widget').getBoundingClientRect();
                const app = document.getElementById('lw-app').getBoundingClientRect();
                const addInput = document.getElementById('lw-add-input').getBoundingClientRect();
                const prioSel = document.getElementById('lw-add-priority').getBoundingClientRect();
                const labelInp = document.getElementById('lw-add-label').getBoundingClientRect();
                const newBox = document.getElementById('lw-new-list-box').getBoundingClientRect();
                const footer = document.querySelector('.lw-footer').getBoundingClientRect();
                return { lwH: lw.height, appH: app.height, addW: addInput.width, prioW: prioSel.width, labelW: labelInp.width, newBoxW: newBox.width, footerBottom: footer.bottom };
            }""")
            assert metrics["lwH"] >= 780
            assert metrics["appH"] >= 620, f"Widget did not expand to full height: {metrics}"
            assert metrics["footerBottom"] >= 760, f"Footer stuck mid-screen: {metrics}"
            assert metrics["prioW"] >= 110 and metrics["labelW"] >= 200, f"Priority/Label too cramped in fullscreen: {metrics}"
            assert metrics["addW"] > 600 and metrics["addW"] > metrics["newBoxW"] * 2.5, f"Add item bar not prominent: {metrics}"

            # Wide / fullscreen (>=620px) shows full labels P0 (Normal) / P1 (High) / P2 (Urgent)
            wide_opts = page.evaluate("() => Array.from(document.querySelectorAll('#lw-add-priority option')).map(o => o.textContent)")
            assert wide_opts == ["P0 (Normal)", "P1 (High)", "P2 (Urgent)"]

            # Narrow 1-column viewport (<620px) switches back to compact P0 / P1 / P2 so nothing gets clipped
            page.set_viewport_size({"width": 380, "height": 520})
            page.wait_for_function("() => document.querySelector('#lw-add-priority option')?.textContent === 'P0'")
            narrow_opts = page.evaluate("() => Array.from(document.querySelectorAll('#lw-add-priority option')).map(o => o.textContent)")
            assert narrow_opts == ["P0", "P1", "P2"]
            page.set_viewport_size({"width": 1280, "height": 800})
            page.wait_for_function("() => document.querySelector('#lw-add-priority option')?.textContent === 'P0 (Normal)'")

            # Test adding an item via the primary bottom bar
            page.fill("#lw-add-input", "Olive Oil")
            page.click("#lw-add-btn")
            page.wait_for_function("() => document.querySelectorAll('.lw-row').length === 3")

            # Test compact New List button in left nav column
            page.click("#lw-new-list-toggle")
            page.fill("#lw-new-list-input", "Hardware")
            page.click("#lw-new-list-save")
            page.wait_for_function("() => document.querySelectorAll('.lw-nav-item').length === 2")

            # Test dragging Labels / Categories resizer UP to expand and DOWN to collapse
            res_box = page.locator("#lw-labels-resizer").bounding_box()
            assert res_box is not None
            cx = res_box["x"] + res_box["width"] / 2
            cy = res_box["y"] + res_box["height"] / 2
            page.mouse.move(cx, cy)
            page.mouse.down()
            page.mouse.move(cx, cy - 110, steps=6)
            page.mouse.up()
            page.wait_for_function("() => document.getElementById('lw-labels-pills')?.classList.contains('open')")
            pills_h = page.evaluate("() => document.getElementById('lw-labels-pills').getBoundingClientRect().height")
            assert pills_h >= 85, f"Labels panel did not expand when dragged up: {pills_h}"

            res_box2 = page.locator("#lw-labels-resizer").bounding_box()
            cx2 = res_box2["x"] + res_box2["width"] / 2
            cy2 = res_box2["y"] + res_box2["height"] / 2
            page.mouse.move(cx2, cy2)
            page.mouse.down()
            page.mouse.move(cx2, cy2 + 120, steps=6)
            page.mouse.up()
            page.wait_for_function("() => !document.getElementById('lw-labels-pills')?.classList.contains('open')")

            # Test Mic button & Voice Dictation config modes
            assert page.locator("#lw-mic-btn").is_visible()
            page.evaluate("() => window._lwMic._setState('listening')")
            mic_title = page.get_attribute("#lw-mic-btn", "title") or ""
            assert "&amp;" not in mic_title and "& transcribe" in mic_title
            page.evaluate("() => window._lwMic._setState('idle')")
            # Mode 1 (default): review in input box
            page.evaluate("() => window._lwMic.handleTranscribedText('Fresh Tomatoes')")
            page.wait_for_function("() => document.getElementById('lw-add-input')?.value === 'Fresh Tomatoes'")

            # Mode 2: voice_auto_add = true + comma split -> immediately appends 2 items to active list
            page.evaluate("""async () => {
                document.getElementById('lw-add-input').value = '';
                await fetch('/hecos/api/plugins/lists/config', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ voice_auto_add: true, voice_split_items: true })
                });
                await window._lwMic.handleTranscribedText('Espresso, Biscuits');
            }""")
            page.wait_for_function("() => document.querySelectorAll('.lw-row').length >= 2")
            row_texts = page.evaluate("() => Array.from(document.querySelectorAll('.lw-row-text')).map(el => el.textContent)")
            assert "Espresso" in row_texts and "Biscuits" in row_texts
            assert errors == []
        finally:
            browser.close()

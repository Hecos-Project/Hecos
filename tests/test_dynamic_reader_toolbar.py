"""
Regression tests for dynamic Document Reader toolbar button visibility.
Ensures the Reader button is NOT present when 'document_reader' is uninstalled
or disabled, and appears dynamically when installed & enabled (both via Jinja
server-side render and live SSE handler hooks).
"""
from __future__ import annotations

from pathlib import Path
import jinja2


_REPO_ROOT = Path(__file__).resolve().parent.parent
_TPL_ROOT = _REPO_ROOT / "hecos" / "modules" / "web_ui" / "templates"


def _render_toolbar(*, installed: bool, zconfig=None) -> str:
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(_TPL_ROOT)))
    env.globals["t"] = lambda key: key
    env.globals["is_hpm_installed"] = lambda pkg_id: (installed if pkg_id == "document_reader" else False)
    tpl = env.get_template("modules/chat_input_toolbar.html")
    return tpl.render(zconfig=zconfig)


def test_reader_button_absent_when_document_reader_not_installed():
    html = _render_toolbar(installed=False, zconfig={"plugins": {}})
    assert 'id="btn-toolbar-reader"' not in html
    assert "docReaderOpenFilePicker" not in html


def test_reader_button_absent_when_zconfig_is_none():
    html = _render_toolbar(installed=False, zconfig=None)
    assert 'id="btn-toolbar-reader"' not in html
    assert "docReaderOpenFilePicker" not in html


def test_reader_button_absent_when_plugin_disabled_in_config():
    html = _render_toolbar(
        installed=True,
        zconfig={"plugins": {"DOCUMENT_READER": {"enabled": False}}},
    )
    assert 'id="btn-toolbar-reader"' not in html
    assert "docReaderOpenFilePicker" not in html


def test_reader_button_present_when_installed_and_enabled():
    html = _render_toolbar(installed=True, zconfig={"plugins": {}})
    assert 'id="btn-toolbar-reader"' in html
    assert "docReaderOpenFilePicker" in html
    assert "fa-book-reader" in html


def test_live_sse_sync_hooks_exist_in_js():
    toolbar_js = (_REPO_ROOT / "hecos" / "modules" / "web_ui" / "static" / "js" / "chat_input_toolbar.js").read_text(encoding="utf-8")
    events_js = (_REPO_ROOT / "hecos" / "modules" / "web_ui" / "static" / "js" / "chat_events.js").read_text(encoding="utf-8")
    assert "window.syncDocumentReaderToolbarBtn" in toolbar_js
    assert "btn-toolbar-reader" in toolbar_js
    assert "document_reader_chat.js" in toolbar_js
    assert "syncDocumentReaderToolbarBtn" in events_js
    assert "hpm:package_installed" in events_js
    assert "hpm:installed" in events_js
    assert "hpm:package_uninstalled" in events_js
    assert "hpm:package_removed" in events_js
    assert "hpm:package_status_changed" in events_js

"""Regression & integration tests for Store multi-select and sequential batch installation."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from flask import Flask


_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
_JS_ROOT = _REPO_ROOT / "hecos" / "modules" / "web_ui" / "static" / "js"
_TPL_ROOT = _REPO_ROOT / "hecos" / "modules" / "web_ui" / "templates"


def test_config_packages_loads_store_batch_before_store_api():
    html = (_TPL_ROOT / "modules" / "config_packages.html").read_text(encoding="utf-8")
    batch_idx = html.find("/static/js/packages_panel_store_batch.js")
    api_idx = html.find("/static/js/packages_panel_store_api.js")
    ui_idx = html.find("/static/js/packages_panel_store_ui.js")
    modal_idx = html.find("/static/js/packages_panel_store_modal.js")
    assert batch_idx != -1
    assert batch_idx < api_idx < ui_idx < modal_idx


def _build_store_test_app(monkeypatch, *, already_installed: bool):
    from hecos.modules.web_ui import routes_packages_store as store_mod
    from hecos.modules.web_ui import routes_packages_install as install_mod

    state = {"installed": {"pkg_test"} if already_installed else set(), "caches_invalidated": 0}

    class FakeRegistry:
        def get(self, pkg_id):
            if pkg_id in state["installed"]:
                return {
                    "id": pkg_id,
                    "name": "Test Package",
                    "type": "plugin",
                    "install_path": f"/tmp/{pkg_id}",
                    "manifest_snapshot": {"config_panel": {"tab_id": f"{pkg_id}_tab"}},
                }
            return None

    class FakeInstaller:
        _event_callback = None

        def install_file(self, hpkg_path, require_signature=True, skip_dep_check=False):
            state["installed"].add("pkg_test")
            return SimpleNamespace(
                success=True,
                error=None,
                dep_report=SimpleNamespace(pip_installed=[], pip_failures=[], missing_packages=[]),
            )

    monkeypatch.setattr(
        store_mod,
        "_get_hpm_components",
        lambda _src: (FakeRegistry(), FakeInstaller(), None),
    )
    monkeypatch.setattr(
        store_mod,
        "_download_hpkg",
        lambda url, dest_dir, gh_token=None, on_progress=None: str(Path(dest_dir) / "pkg.hpkg"),
    )
    monkeypatch.setattr(store_mod, "_refresh_jinja_loader", lambda app: None)
    monkeypatch.setattr(store_mod, "_hpm_event_broadcast", lambda evt, data: None)
    monkeypatch.setattr(store_mod, "add_to_pending_restart", lambda pid: None)
    monkeypatch.setattr(
        install_mod,
        "_invalidate_all_caches",
        lambda: state.__setitem__("caches_invalidated", state["caches_invalidated"] + 1),
    )

    app = Flask(__name__)
    app.config["LOGIN_DISABLED"] = True
    app.secret_key = "test-secret"
    store_mod.register_store_routes(app, str(_REPO_ROOT / "hecos"), None, SimpleNamespace(
        info=lambda *a, **k: None,
        warning=lambda *a, **k: None,
        error=lambda *a, **k: None,
        debug=lambda *a, **k: None,
    ))
    return app, state


def _parse_sse_events(raw_bytes: bytes) -> list[tuple[str, dict]]:
    events = []
    cur_event = None
    for raw_line in raw_bytes.decode("utf-8").splitlines():
        if raw_line.startswith("event: "):
            cur_event = raw_line[7:].strip()
        elif raw_line.startswith("data: ") and cur_event:
            events.append((cur_event, json.loads(raw_line[6:])))
            cur_event = None
    return events


@pytest.mark.parametrize("already_installed", [False, True])
def test_store_install_sse_emits_is_update_and_invalidates_caches(monkeypatch, already_installed):
    app, state = _build_store_test_app(monkeypatch, already_installed=already_installed)
    client = app.test_client()
    resp = client.post(
        "/api/hpm/store/install",
        json={"id": "pkg_test", "download_url": "https://example.com/pkg_test.hpkg"},
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.data)
    done_events = [payload for evt, payload in events if evt == "done"]
    assert len(done_events) == 1
    assert done_events[0]["is_update"] is already_installed
    assert done_events[0]["config_panel"] == "pkg_test_tab"
    assert state["caches_invalidated"] == 1


def test_store_batch_ui_and_queue_in_headless_browser():
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright

    store_scripts = [
        (_JS_ROOT / "packages_panel_store_batch.js").read_text(encoding="utf-8"),
        (_JS_ROOT / "packages_panel_store_api.js").read_text(encoding="utf-8"),
        (_JS_ROOT / "packages_panel_store_ui.js").read_text(encoding="utf-8"),
        (_JS_ROOT / "packages_panel_store_modal.js").read_text(encoding="utf-8"),
    ]

    catalog_packages = [
        {
            "id": "dep_core",
            "name": "Core Dep",
            "type": "plugin",
            "version": "1.0.0",
            "download_url": "https://example.com/dep_core.hpkg",
            "installed": False,
            "update_available": False,
            "dependencies": [],
            "tags": ["dep"],
        },
        {
            "id": "plugin_a",
            "name": "Plugin A",
            "type": "plugin",
            "version": "1.2.0",
            "download_url": "https://example.com/plugin_a.hpkg",
            "installed": False,
            "update_available": False,
            "dependencies": ["dep_core"],
            "tags": ["ai"],
        },
        {
            "id": "plugin_b",
            "name": "Plugin B",
            "type": "widget",
            "version": "2.0.0",
            "installed_version": "1.9.0",
            "download_url": "https://example.com/plugin_b.hpkg",
            "installed": True,
            "update_available": True,
            "dependencies": [],
            "tags": ["ui"],
        },
        {
            "id": "plugin_c",
            "name": "Plugin C",
            "type": "theme",
            "version": "1.0.0",
            "installed_version": "1.0.0",
            "download_url": "https://example.com/plugin_c.hpkg",
            "installed": True,
            "update_available": False,
            "dependencies": [],
            "tags": ["dark"],
        },
    ]

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True)
        except Exception as exc:
            pytest.skip(f"Chromium unavailable in test env: {exc}")

        try:
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))

            page.route(
                "http://hecos.local/store-test",
                lambda route: route.fulfill(
                    status=200,
                    content_type="text/html",
                    body="""<!doctype html>
                    <html lang="en">
                    <body>
                      <div id="hpm-pane-store"></div>
                      <input type="checkbox" id="hpm-allow-unsigned">
                    </body>
                    </html>""",
                ),
            )
            page.goto("http://hecos.local/store-test")

            # Stub globals + fetch for catalog & SSE installs
            page.evaluate("""(initialCatalog) => {
                window.__installedOrder = [];
                window.__failIds = new Set();
                window.__catalogPackages = JSON.parse(JSON.stringify(initialCatalog));
                window.hpmUpdateCount = () => {};
                window.hpmLoadPackages = () => {};
                window.hpmRefreshConfigHub = () => {};
                window.loadWidgetsPanel = () => {};
                window.hpmSignalRestartPending = () => { window.__restartSignaled = true; };

                window.fetch = async (url, opts = {}) => {
                  if (String(url).startsWith('/api/hpm/store/catalog')) {
                    return {
                      ok: true,
                      json: async () => ({ ok: true, offline: false, catalog: { packages: window.__catalogPackages } }),
                    };
                  }
                  if (String(url).startsWith('/api/hpm/store/install')) {
                    const body = JSON.parse(opts.body || '{}');
                    window.__installedOrder.push(body.id);
                    const pkg = window.__catalogPackages.find(p => p.id === body.id);
                    const sseChunks = window.__failIds.has(body.id)
                      ? [
                          'event: progress\\ndata: ' + JSON.stringify({step:'download', percent:20, message:'Downloading...'}) + '\\n\\n',
                          'event: error\\ndata: ' + JSON.stringify({message:'Simulated install failure'}) + '\\n\\n',
                        ]
                      : [
                          'event: progress\\ndata: ' + JSON.stringify({step:'download', percent:25, message:'Downloading...'}) + '\\n\\n',
                          'event: progress\\ndata: ' + JSON.stringify({step:'copy_code', percent:85, message:'Copying files...'}) + '\\n\\n',
                          'event: done\\ndata: ' + JSON.stringify({
                            id: body.id,
                            name: pkg?.name || body.id,
                            install_path: '/modules/' + body.id,
                            config_panel: body.id + '_cfg',
                            is_update: !!pkg?.installed,
                            requires_restart: body.id === 'plugin_a'
                          }) + '\\n\\n',
                        ];
                    if (!window.__failIds.has(body.id) && pkg) {
                      pkg.installed = true;
                      pkg.update_available = false;
                      pkg.installed_version = pkg.version;
                    }
                    const encoder = new TextEncoder();
                    let idx = 0;
                    return {
                      ok: true,
                      body: {
                        getReader() {
                          return {
                            async read() {
                              if (idx < sseChunks.length) {
                                return { done: false, value: encoder.encode(sseChunks[idx++]) };
                              }
                              return { done: true, value: undefined };
                            }
                          };
                        }
                      }
                    };
                  }
                  return { ok: true, json: async () => ({ ok: true }) };
                };
            }""", catalog_packages)

            for script_src in store_scripts:
                page.add_script_tag(content=script_src)

            page.evaluate("window.hpmStoreInit()")
            page.wait_for_selector('.hpm-store-card[data-store-pkg-id="plugin_a"]')
            assert errors == []

            # 1. Toggle selection mode -> toolbar visible, checkboxes only on 3 selectable cards
            page.click("#hpm-store-btn-select-mode")
            assert page.is_visible("#hpm-store-selection-toolbar")
            assert page.locator(".hpm-store-card-checkbox").count() == 3

            # 2. Select all -> selects 3 selectable items, skipping installed+up-to-date plugin_c
            page.click("#hpm-store-select-all")
            assert page.text_content("#hpm-store-selected-count") == "3"
            assert "Install / Update (3)" in page.text_content("#hpm-store-btn-install-selected")

            # 3. Unselect all, then select only plugin_a (which depends on uninstalled dep_core)
            page.click("#hpm-store-select-all")
            assert page.text_content("#hpm-store-selected-count") == "0"
            page.click('.hpm-store-card[data-store-pkg-id="plugin_a"]')
            assert page.text_content("#hpm-store-selected-count") == "1"

            # Clicking Install triggers missing-deps prompt (+1 dep_core)
            page.click("#hpm-store-btn-install-selected")
            page.wait_for_selector("#hpm-store-batch-dep-all")
            page.click("#hpm-store-batch-dep-all")

            # Wait for batch summary completion
            page.wait_for_function(
                "() => !window._hpmStoreInstallRunning && document.getElementById('hpm-store-progress-title')?.textContent?.includes('completed')",
                timeout=8000,
            )
            assert errors == []
            order = page.evaluate("() => window.__installedOrder")
            assert order == ["dep_core", "plugin_a"]
            assert page.evaluate("() => window.__restartSignaled === true")
            new_panels = page.evaluate("() => JSON.parse(localStorage.getItem('hpm_new_panels') || '[]')")
            assert "plugin_a_cfg" in new_panels
            assert "dep_core_cfg" in new_panels
            assert errors == []

            # 4. Close modal, verify resilience when one batch item fails and another succeeds
            page.evaluate("""() => {
                document.getElementById('hpm-store-progress-modal').style.display = 'none';
                window.__installedOrder = [];
                // Reset plugin_a as uninstalled and fail plugin_a while plugin_b succeeds
                const pa = window.__catalogPackages.find(p => p.id === 'plugin_a');
                pa.installed = false;
                window.__failIds = new Set(['plugin_a']);
                return window.hpmStoreLoad();
            }""")
            page.wait_for_selector('.hpm-store-card[data-store-pkg-id="plugin_b"]')
            page.click("#hpm-store-btn-select-mode")
            page.click('.hpm-store-card[data-store-pkg-id="plugin_a"]')
            page.click('.hpm-store-card[data-store-pkg-id="plugin_b"]')
            page.click("#hpm-store-btn-install-selected")

            page.wait_for_function(
                "() => !window._hpmStoreInstallRunning && document.getElementById('hpm-store-progress-msg')?.innerHTML?.includes('failed')",
                timeout=8000,
            )
            order2 = page.evaluate("() => window.__installedOrder")
            assert order2 == ["plugin_a", "plugin_b"]
            msg_html = page.inner_html("#hpm-store-progress-msg")
            assert "1 installed" in msg_html
            assert "1 failed" in msg_html
            assert errors == []
        finally:
            browser.close()

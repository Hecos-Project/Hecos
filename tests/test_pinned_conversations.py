"""Regression & Playwright UI tests for Pinned Conversations."""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from flask import Flask


_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

_JS_CH_ROOT = _REPO_ROOT / "hecos" / "modules" / "web_ui" / "static" / "js" / "chat_history"
_TPL_ROOT = _REPO_ROOT / "hecos" / "modules" / "web_ui" / "templates" / "modules"
_LOCALES_ROOT = _REPO_ROOT / "hecos" / "core" / "i18n" / "locales"


@pytest.fixture
def isolated_session_db(tmp_path, monkeypatch):
    """Point session_manager submodules at an isolated temporary SQLite DB."""
    from hecos.memory import (
        session_crud,
        session_db,
        session_maintenance,
        session_manager,
        session_state,
    )

    db_dir = tmp_path / "memory"
    db_dir.mkdir(parents=True, exist_ok=True)
    db_path = db_dir / "chat_history.db"

    for mod in (session_state, session_db, session_crud, session_maintenance):
        if hasattr(mod, "BASE_DIR"):
            monkeypatch.setattr(mod, "BASE_DIR", str(db_dir))
        if hasattr(mod, "PATH_DB"):
            monkeypatch.setattr(mod, "PATH_DB", str(db_path))

    monkeypatch.setattr(session_state, "_ram_sessions", {})
    monkeypatch.setattr(session_crud, "_ram_sessions", session_state._ram_sessions)
    monkeypatch.setattr(session_maintenance, "_ram_sessions", session_state._ram_sessions)
    monkeypatch.setattr(session_manager, "_ram_sessions", session_state._ram_sessions)

    session_db.migrate_schema()
    return db_path, session_manager


def test_migrate_schema_adds_is_pinned_to_legacy_db(tmp_path, monkeypatch):
    from hecos.memory import session_db, session_state

    db_dir = tmp_path / "legacy_mem"
    db_dir.mkdir(parents=True, exist_ok=True)
    db_path = db_dir / "chat_history.db"

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE sessions (
                id TEXT PRIMARY KEY,
                title TEXT,
                created_at TEXT,
                updated_at TEXT,
                is_archived INTEGER DEFAULT 0,
                privacy_mode TEXT DEFAULT 'normal',
                soul_id TEXT DEFAULT 'hecos'
            )
            """
        )
        conn.execute(
            "INSERT INTO sessions (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            ("legacy-1", "Legacy Chat", "2026-01-01T10:00:00", "2026-01-01T10:05:00"),
        )
        conn.commit()

    monkeypatch.setattr(session_state, "BASE_DIR", str(db_dir))
    monkeypatch.setattr(session_state, "PATH_DB", str(db_path))
    monkeypatch.setattr(session_db, "BASE_DIR", str(db_dir))
    monkeypatch.setattr(session_db, "PATH_DB", str(db_path))

    session_db.migrate_schema()

    with sqlite3.connect(str(db_path)) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(sessions)").fetchall()}
        pinned_val = conn.execute(
            "SELECT is_pinned FROM sessions WHERE id='legacy-1'"
        ).fetchone()[0]

    assert "is_pinned" in cols
    assert pinned_val == 0


def test_pin_sorting_preserves_timestamp_and_archive_rules(isolated_session_db):
    db_path, sm = isolated_session_db

    s_new = sm.create_session(title="Newest Chat", privacy_mode="normal")
    s_old = sm.create_session(title="Older Important", privacy_mode="normal")
    s_inc = sm.create_session(title="Secret Pinned", privacy_mode="incognito")

    # Set distinct timestamps so chronological order is New -> Incognito -> Old
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "UPDATE sessions SET updated_at=? WHERE id=?",
            ("2026-12-16T12:00:00", s_new),
        )
        conn.execute(
            "UPDATE sessions SET updated_at=? WHERE id=?",
            ("2026-12-10T09:30:00", s_old),
        )
        conn.commit()
    sm._ram_sessions[s_inc]["updated_at"] = "2026-12-12T08:00:00"

    # Pin the oldest persistent session and the incognito RAM session
    assert sm.pin_session(s_old, True) is True
    assert sm.pin_session(s_inc, True) is True

    # Pinning preserves original updated_at (so unpinning returns to original day)
    old_loaded = sm.get_session(s_old)
    assert old_loaded["updated_at"] == "2026-12-10T09:30:00"
    assert old_loaded["is_pinned"] == 1
    assert sm.get_session(s_inc)["is_pinned"] == 1

    # Active sessions list puts pinned conversations first (sorted by updated_at DESC), then unpinned
    ordered_ids = [s["id"] for s in sm.get_sessions()]
    assert ordered_ids == [s_inc, s_old, s_new]

    # Bulk archive spares pinned conversations
    archived_count = sm.archive_all_sessions()
    assert archived_count >= 1
    active_after_bulk = {s["id"] for s in sm.get_sessions()}
    assert s_old in active_after_bulk
    assert s_inc in active_after_bulk
    assert s_new not in active_after_bulk

    # Single archive automatically clears is_pinned
    assert sm.archive_session(s_old, archived=True) is True
    assert sm.get_session(s_old)["is_pinned"] == 0

    # Pinning an archived session unarchives it and pins it
    assert sm.pin_session(s_old, True) is True
    restored = sm.get_session(s_old)
    assert restored["is_archived"] == 0
    assert restored["is_pinned"] == 1

    # Unpinning restores chronological sorting by updated_at DESC
    assert sm.pin_session(s_old, False) is True
    assert sm.pin_session(s_inc, False) is True
    assert sm.archive_session(s_new, archived=False) is True
    sessions_after = sm.get_sessions()
    assert [s["updated_at"] for s in sessions_after] == sorted(
        (s["updated_at"] for s in sessions_after), reverse=True
    )


def test_pin_routes_and_backup_restore(isolated_session_db):
    _db_path, sm = isolated_session_db
    from hecos.modules.web_ui.routes_history import history_bp

    app = Flask(__name__)
    app.register_blueprint(history_bp)
    client = app.test_client()

    s1 = sm.create_session(title="Alpha", privacy_mode="normal")
    s2 = sm.create_session(title="Beta", privacy_mode="normal")

    # POST /api/chat/sessions returns session metadata for immediate sidebar render
    created_resp = client.post("/api/chat/sessions", json={"title": "Gamma", "privacy_mode": "normal"})
    assert created_resp.status_code == 200
    created_json = created_resp.get_json()
    assert created_json["ok"] is True
    assert created_json["session"]["id"] == created_json["session_id"]
    assert created_json["session"]["title"] == "Gamma"
    assert created_json["session"]["is_pinned"] == 0

    # Unknown session -> 404
    missing_resp = client.post("/api/chat/sessions/does-not-exist/pin", json={"pinned": True})
    assert missing_resp.status_code == 404

    # Toggle without explicit body pins it
    resp = client.post(f"/api/chat/sessions/{s1}/pin", json={})
    assert resp.status_code == 200
    assert resp.get_json() == {"ok": True, "pinned": True}

    # Verify list API returns is_pinned and pinned first
    list_resp = client.get("/api/chat/sessions?archived=0")
    assert list_resp.status_code == 200
    sessions = list_resp.get_json()["sessions"]
    assert [s["id"] for s in sessions[:2]] == [s1, s2]
    assert sessions[0]["is_pinned"] == 1
    assert sessions[1]["is_pinned"] == 0

    # Explicit unpin
    unpin_resp = client.post(f"/api/chat/sessions/{s1}/pin", json={"pinned": False})
    assert unpin_resp.status_code == 200
    assert unpin_resp.get_json() == {"ok": True, "pinned": False}

    # Backup / restore preserves is_pinned
    client.post(f"/api/chat/sessions/{s2}/pin", json={"pinned": True})
    backup_payload = client.get("/api/chat/sessions/backup").get_json()
    backup_s2 = next(s for s in backup_payload["sessions"] if s["id"] == s2)
    assert backup_s2["is_pinned"] == 1

    # Replace-restore generates fresh IDs while preserving title & is_pinned state
    restore_resp = client.post(
        "/api/chat/sessions/restore",
        json={"sessions": backup_payload["sessions"], "mode": "replace"},
    )
    assert restore_resp.status_code == 201
    restored_by_title = {s["title"]: s for s in sm.get_sessions()}
    assert restored_by_title["Beta"]["is_pinned"] == 1
    assert restored_by_title["Alpha"]["is_pinned"] == 0


def test_locales_contain_pinned_keys():
    required = {
        "webui_chat_pinned_group",
        "webui_chat_pin",
        "webui_chat_unpin",
        "webui_chat_resize_handle_tip",
        "webui_chat_expand_all",
        "webui_chat_collapse_all",
        "webui_chat_group_toggle_tip",
    }
    for lang in ("en", "it", "es"):
        data = json.loads((_LOCALES_ROOT / lang / "webui" / "chat.json").read_text(encoding="utf-8"))
        missing = required - set(data.keys())
        assert not missing, f"Missing keys in {lang}/webui/chat.json: {missing}"


def test_playwright_pinned_conversations_ui():
    playwright = pytest.importorskip("playwright.sync_api")

    now = datetime.now()
    today_iso = now.replace(hour=14, minute=30, second=0, microsecond=0).isoformat()
    yesterday_iso = (now - timedelta(days=1)).replace(hour=11, minute=15, second=0, microsecond=0).isoformat()
    older_iso = (now - timedelta(days=3)).replace(hour=9, minute=5, second=0, microsecond=0).isoformat()

    panel_html = (_TPL_ROOT / "chat_history_panel.html").read_text(encoding="utf-8")
    topbar_tpl = (_TPL_ROOT / "chat_topbar.html").read_text(encoding="utf-8")
    assert 'id="topbar-pin-btn"' in topbar_tpl
    assert ".ch-group-header.is-pinned" in panel_html

    ch_state_js = (_JS_CH_ROOT / "ch_state.js").read_text(encoding="utf-8")
    ch_render_js = (_JS_CH_ROOT / "ch_render.js").read_text(encoding="utf-8")
    ch_actions_js = (_JS_CH_ROOT / "ch_actions.js").read_text(encoding="utf-8")

    initial_sessions = [
        {
            "id": "s_today",
            "title": "Chat di Oggi",
            "updated_at": today_iso,
            "created_at": today_iso,
            "message_count": 4,
            "privacy_mode": "normal",
            "is_archived": 0,
            "is_pinned": 0,
        },
        {
            "id": "s_yesterday",
            "title": "Piano Settimanale",
            "updated_at": yesterday_iso,
            "created_at": yesterday_iso,
            "message_count": 7,
            "privacy_mode": "normal",
            "is_archived": 0,
            "is_pinned": 0,
        },
        {
            "id": "s_incognito",
            "title": "Nota Incognito",
            "updated_at": older_iso,
            "created_at": older_iso,
            "message_count": 2,
            "privacy_mode": "incognito",
            "is_archived": 0,
            "is_pinned": 0,
        },
    ]

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))

        try:
            html_shell = """
                <!DOCTYPE html>
                <html>
                <head>
                  <style>
                    :root { --accent: #38bdf8; --accent-rgb: 56, 189, 248; --accent2: #a855f7; --text: #f8fafc; --muted: #94a3b8; --glass-b: rgba(255,255,255,0.08); }
                    .history-item-actions { display: none; }
                    .history-item:hover .history-item-actions { display: flex; }
                    .ch-group-header.is-pinned .ch-group-label { color: var(--accent); }
                    .ch-group-items.is-collapsed, .ch-month-body.is-collapsed { display: none; }
                  </style>
                </head>
                <body>
                  <button id="topbar-pin-btn" type="button" class="topbar-link"
                          onclick="window.togglePinActiveSession && window.togglePinActiveSession()"
                          aria-pressed="false" title="Pin conversation">Pin</button>
                  <button id="toggle-archive-btn" type="button" onclick="window.toggleShowArchived()">📂</button>
                  <button id="ch-delete-all-btn" type="button"></button>
                  <button id="ch-new-chat-btn" type="button"></button>
                  <div id="chat-history-list"></div>
                </body>
                </html>
                """
            page.route(
                "http://127.0.0.1:9876/",
                lambda route: route.fulfill(status=200, content_type="text/html", body=html_shell),
            )
            page.goto("http://127.0.0.1:9876/")

            page.evaluate(
                """(sessions) => {
                    window.I18N = {
                        webui_chat_pinned_group: 'Fissate',
                        webui_chat_pin: 'Fissa in alto',
                        webui_chat_unpin: 'Rimuovi fissaggio',
                        webui_chat_history_empty: 'Nessuna chat'
                    };
                    window.__mockDb = JSON.parse(JSON.stringify(sessions));
                    window.fetch = async (url, opts = {}) => {
                        const method = (opts.method || 'GET').toUpperCase();
                        if (url === '/api/chat/sessions' || url.startsWith('/api/chat/sessions?archived=')) {
                            const archivedFlag = url.includes('archived=1') ? 1 : 0;
                            const filtered = window.__mockDb
                                .filter(s => (s.is_archived ? 1 : 0) === archivedFlag)
                                .sort((a, b) => {
                                    if (!archivedFlag && (b.is_pinned - a.is_pinned) !== 0) {
                                        return b.is_pinned - a.is_pinned;
                                    }
                                    return b.updated_at.localeCompare(a.updated_at);
                                });
                            return { ok: true, json: async () => ({ ok: true, sessions: filtered }) };
                        }
                        if (url === '/api/chat/sessions/active' && method === 'GET') {
                            return { ok: true, json: async () => ({ ok: true, session_id: window.chatHistoryState?.activeSessionId || 's_today', mode: 'normal' }) };
                        }
                        const pinMatch = url.match(/^\\/api\\/chat\\/sessions\\/([^/]+)\\/pin$/);
                        if (pinMatch && method === 'POST') {
                            const sid = pinMatch[1];
                            const body = opts.body ? JSON.parse(opts.body) : {};
                            const row = window.__mockDb.find(s => s.id === sid);
                            if (!row) return { ok: false, json: async () => ({ ok: false }) };
                            row.is_pinned = typeof body.pinned === 'boolean'
                                ? (body.pinned ? 1 : 0)
                                : (row.is_pinned ? 0 : 1);
                            return { ok: true, json: async () => ({ ok: true, pinned: Boolean(row.is_pinned) }) };
                        }
                        const msgMatch = url.match(/^\\/api\\/chat\\/sessions\\/([^/]+)\\/messages$/);
                        if (msgMatch) {
                            return { ok: true, json: async () => ({ ok: true, messages: [] }) };
                        }
                        return { ok: true, json: async () => ({ ok: true }) };
                    };
                }""",
                initial_sessions,
            )

            for src in (ch_state_js, ch_render_js, ch_actions_js):
                page.add_script_tag(content=src)

            page.evaluate(
                """async () => {
                    window.chatHistoryState.activeSessionId = 's_today';
                    window.chatHistoryState.isUIRendered = true;
                    await window.loadChatSessions();
                }"""
            )

            # 1. Initially no Pinned section exists; s_today is first
            assert page.locator(".ch-group-header.is-pinned").count() == 0
            assert page.get_attribute("#topbar-pin-btn", "aria-pressed") == "false"
            first_id = page.locator(".history-item").first.get_attribute("data-id")
            assert first_id == "s_today"

            # Expand all days first so s_yesterday and s_incognito are visible to hover/click
            page.evaluate("() => window.toggleAllChatHistoryGroups(true)")

            # 2. Hover s_yesterday and click its pin button -> moves into top Pinned group above Today
            page.locator('.history-item[data-id="s_yesterday"]').hover()
            page.locator('.history-item[data-id="s_yesterday"] .history-action-btn.is-pin').click()
            page.wait_for_selector('.ch-group-header.is-pinned')

            pinned_header = page.text_content(".ch-group-header.is-pinned .ch-group-label")
            pinned_badge = page.text_content(".ch-group-header.is-pinned .ch-group-badge")
            assert "Fissate" in pinned_header
            assert pinned_badge.strip() == "1"
            assert page.locator(".history-item").first.get_attribute("data-id") == "s_yesterday"
            assert page.locator('.history-item[data-id="s_yesterday"] .history-pin-indicator').count() == 1
            assert page.get_attribute("#topbar-pin-btn", "aria-pressed") == "false"

            # 3. Pin active session s_today via topbar button -> both pinned, s_today sorted before s_yesterday
            page.click("#topbar-pin-btn")
            page.wait_for_function(
                "() => document.getElementById('topbar-pin-btn')?.getAttribute('aria-pressed') === 'true'"
            )
            assert "is-pinned" in (page.get_attribute("#topbar-pin-btn", "class") or "")
            assert page.text_content(".ch-group-header.is-pinned .ch-group-badge").strip() == "2"
            ordered_ids = page.evaluate(
                "() => Array.from(document.querySelectorAll('.history-item')).map(el => el.getAttribute('data-id'))"
            )
            assert ordered_ids == ["s_today", "s_yesterday", "s_incognito"]

            # 4. Pin incognito session too
            page.locator('.history-item[data-id="s_incognito"]').hover()
            page.locator('.history-item[data-id="s_incognito"] .history-action-btn.is-pin').click()
            page.wait_for_function(
                "() => document.querySelector('.ch-group-header.is-pinned .ch-group-badge')?.textContent?.trim() === '3'"
            )

            # 5. Unpin s_yesterday via its visible pin indicator -> returns to non-pinned group below
            page.locator('.history-item[data-id="s_yesterday"] .history-pin-indicator').click()
            page.wait_for_function(
                "() => document.querySelector('.ch-group-header.is-pinned .ch-group-badge')?.textContent?.trim() === '2'"
            )
            assert page.get_attribute('.history-item[data-id="s_yesterday"]', "data-pinned") == "0"
            ordered_after_unpin = page.evaluate(
                "() => Array.from(document.querySelectorAll('.history-item')).map(el => el.getAttribute('data-id'))"
            )
            assert ordered_after_unpin == ["s_today", "s_incognito", "s_yesterday"]

            # 6. Switch to archive view hides #topbar-pin-btn and hides pinned header
            page.click("#toggle-archive-btn")
            page.wait_for_function(
                "() => window.chatHistoryState.showArchived === true"
            )
            assert page.is_hidden("#topbar-pin-btn")
            assert errors == []
        finally:
            browser.close()


def test_playwright_chat_history_resize_handle_and_double_click_reset():
    playwright = pytest.importorskip("playwright.sync_api")

    panel_html = (_TPL_ROOT / "chat_history_panel.html").read_text(encoding="utf-8")
    assert 'id="chat-history-resize-handle"' in panel_html
    assert ".history-resize-handle" in panel_html

    ch_state_js = (_JS_CH_ROOT / "ch_state.js").read_text(encoding="utf-8")
    ch_render_js = (_JS_CH_ROOT / "ch_render.js").read_text(encoding="utf-8")

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))

        try:
            many_rows = "".join(
                f'<div class="history-item" style="min-height:36px; flex-shrink:0;">Chat {i}</div>'
                for i in range(18)
            )
            html_shell = f"""
                <!DOCTYPE html>
                <html>
                <head>
                  <style>
                    .history-resize-handle {{ height: 14px; cursor: ns-resize; display: flex; align-items: center; justify-content: center; }}
                  </style>
                </head>
                <body>
                  <div id="chat-history-section" style="width:280px; padding:12px 12px 6px;">
                    <div id="chat-history-list" style="max-height:260px; overflow-y:auto; display:flex; flex-direction:column; gap:4px;">
                      {many_rows}
                    </div>
                    <div id="chat-history-resize-handle" class="history-resize-handle" role="separator" aria-orientation="horizontal">
                      <span class="history-resize-grip"></span>
                    </div>
                  </div>
                </body>
                </html>
            """
            page.route(
                "http://127.0.0.1:9877/",
                lambda route: route.fulfill(status=200, content_type="text/html", body=html_shell),
            )
            page.goto("http://127.0.0.1:9877/")

            page.evaluate("""() => {
                window.fetch = async () => ({ ok: true, json: async () => ({ ok: true }) });
            }""")
            for src in (ch_state_js, ch_render_js):
                page.add_script_tag(content=src)

            page.evaluate("() => window.initChatHistoryResizeHandle()")

            default_height = page.evaluate("() => document.getElementById('chat-history-list').getBoundingClientRect().height")
            assert abs(default_height - 260) <= 2

            # 1. Drag down by +140px -> expands list to ~400px & persists to localStorage
            box = page.locator("#chat-history-resize-handle").bounding_box()
            cx = box["x"] + box["width"] / 2
            cy = box["y"] + box["height"] / 2
            page.mouse.move(cx, cy)
            page.mouse.down()
            page.mouse.move(cx, cy + 140, steps=5)
            page.mouse.up()

            taller_height = page.evaluate("() => document.getElementById('chat-history-list').getBoundingClientRect().height")
            assert abs(taller_height - 400) <= 4
            assert page.evaluate("() => localStorage.getItem('hecos_chat_history_height')") == str(round(taller_height))

            # 2. Reload retains custom height from localStorage
            page.goto("http://127.0.0.1:9877/")
            page.evaluate("() => { window.fetch = async () => ({ ok: true, json: async () => ({ ok: true }) }); }")
            for src in (ch_state_js, ch_render_js):
                page.add_script_tag(content=src)
            restored_height = page.evaluate("() => document.getElementById('chat-history-list').getBoundingClientRect().height")
            assert abs(restored_height - taller_height) <= 2

            # 3. Drag up by -250px -> shrinks list cleanly (~150px)
            box = page.locator("#chat-history-resize-handle").bounding_box()
            cx = box["x"] + box["width"] / 2
            cy = box["y"] + box["height"] / 2
            page.mouse.move(cx, cy)
            page.mouse.down()
            page.mouse.move(cx, cy - 250, steps=5)
            page.mouse.up()

            shorter_height = page.evaluate("() => document.getElementById('chat-history-list').getBoundingClientRect().height")
            assert abs(shorter_height - 150) <= 4

            # 4. Double-click on handle resets back to exact default height (260px) and clears storage
            page.locator("#chat-history-resize-handle").dblclick()
            reset_height = page.evaluate("() => document.getElementById('chat-history-list').getBoundingClientRect().height")
            assert abs(reset_height - default_height) <= 1
            assert page.evaluate("() => document.getElementById('chat-history-list').style.height") == ""
            assert page.evaluate("() => document.getElementById('chat-history-list').style.maxHeight") == "260px"
            assert page.evaluate("() => localStorage.getItem('hecos_chat_history_height')") is None
            assert errors == []
        finally:
            browser.close()


def test_playwright_sidebar_and_room_footer_borders_align():
    playwright = pytest.importorskip("playwright.sync_api")

    css_root = _REPO_ROOT / "hecos" / "assets" / "css"
    vars_css = (css_root / "core" / "variables.css").read_text(encoding="utf-8")
    layout_css = (css_root / "chat" / "chat_layout_audio.css").read_text(encoding="utf-8")
    cr_css = (css_root / "control_room" / "cr_shell_grid.css").read_text(encoding="utf-8")

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            html_shell = f"""
                <!DOCTYPE html>
                <html>
                <head>
                  <style>
                    {vars_css}
                    {layout_css}
                    {cr_css}
                  </style>
                </head>
                <body>
                  <div id="sidebar">
                    <div class="sidebar-header">HECOS</div>
                    <div class="sidebar-footer">
                      <div style="font-size:11px;color:var(--muted);text-align:center;">
                        Hecos &mdash; <strong>Ghost Fire</strong><br>
                        <span style="color:var(--accent)">http://127.0.0.1:5000</span>
                      </div>
                    </div>
                  </div>
                  <div id="control-room-panel" class="open">
                    <div id="room-header"><span>CONTROL ROOM</span></div>
                    <div id="room-grid" class="grid-stack"></div>
                    <div id="room-footer">
                      <button class="sidebar-btn" style="justify-content:center; width:100%; font-size:12px; opacity:0.7;">
                        Add / Manage Widgets
                      </button>
                    </div>
                  </div>
                  <div id="main"></div>
                </body>
                </html>
            """
            page.set_content(html_shell)
            rects = page.evaluate("""() => {
                const sf = document.querySelector('.sidebar-footer').getBoundingClientRect();
                const rf = document.getElementById('room-footer').getBoundingClientRect();
                return {
                    sf: { top: sf.top, bottom: sf.bottom, height: sf.height },
                    rf: { top: rf.top, bottom: rf.bottom, height: rf.height },
                };
            }""")
            assert abs(rects["sf"]["height"] - 58.0) < 0.5
            assert abs(rects["rf"]["height"] - 58.0) < 0.5
            assert abs(rects["sf"]["top"] - rects["rf"]["top"]) < 0.5
            assert abs(rects["sf"]["bottom"] - rects["rf"]["bottom"]) < 0.5
        finally:
            browser.close()


def test_playwright_hybrid_option_c_collapse_expand_and_month_groups():
    playwright = pytest.importorskip("playwright.sync_api")

    now = datetime.now()
    today_key = now.strftime("%Y-%m-%d")
    yesterday_dt = now - timedelta(days=1)
    yesterday_key = yesterday_dt.strftime("%Y-%m-%d")
    prev_month_1 = (now.replace(day=1) - timedelta(days=5))
    prev_month_2 = (now.replace(day=1) - timedelta(days=40))
    pm1_key = prev_month_1.strftime("%Y-%m")
    pm2_key = prev_month_2.strftime("%Y-%m")

    ch_state_js = (_JS_CH_ROOT / "ch_state.js").read_text(encoding="utf-8")
    ch_render_js = (_JS_CH_ROOT / "ch_render.js").read_text(encoding="utf-8")

    sessions = [
        {"id": "s_pin", "title": "Pinned", "updated_at": prev_month_2.strftime("%Y-%m-%d 10:00:00"), "created_at": "", "message_count": 1, "privacy_mode": "normal", "is_archived": 0, "is_pinned": 1},
        {"id": "s_today", "title": "Today 1", "updated_at": f"{today_key} 14:00:00", "created_at": "", "message_count": 3, "privacy_mode": "normal", "is_archived": 0, "is_pinned": 0},
        {"id": "s_yest", "title": "Yesterday", "updated_at": f"{yesterday_key} 12:00:00", "created_at": "", "message_count": 2, "privacy_mode": "normal", "is_archived": 0, "is_pinned": 0},
        {"id": "s_pm1_a", "title": "Month1 A", "updated_at": prev_month_1.strftime("%Y-%m-%d 11:00:00"), "created_at": "", "message_count": 1, "privacy_mode": "normal", "is_archived": 0, "is_pinned": 0},
        {"id": "s_pm2_a", "title": "Month2 A", "updated_at": prev_month_2.strftime("%Y-%m-%d 09:00:00"), "created_at": "", "message_count": 4, "privacy_mode": "normal", "is_archived": 0, "is_pinned": 0},
    ]

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        try:
            html_shell = """
                <!DOCTYPE html>
                <html>
                <head>
                  <style>
                    .ch-group-items.is-collapsed, .ch-month-body.is-collapsed { display: none; }
                  </style>
                </head>
                <body>
                  <button type="button" id="ch-expand-all-btn" onclick="window.toggleAllChatHistoryGroups(true)">+</button>
                  <button type="button" id="ch-collapse-all-btn" onclick="window.toggleAllChatHistoryGroups(false)">-</button>
                  <div id="chat-history-list"></div>
                </body>
                </html>
            """
            page.route(
                "http://127.0.0.1:9878/",
                lambda route: route.fulfill(status=200, content_type="text/html", body=html_shell),
            )
            page.goto("http://127.0.0.1:9878/")

            page.evaluate("""(data) => {
                window.I18N = { webui_chat_pinned_group: 'Fissate', webui_chat_group_toggle_tip: 'Toggle' };
                window.fetch = async (url) => {
                    if (url.startsWith('/api/chat/sessions/active')) {
                        return { ok: true, json: async () => ({ ok: true, session_id: 's_today', mode: 'normal' }) };
                    }
                    return { ok: true, json: async () => ({ ok: true, sessions: data }) };
                };
            }""", sessions)

            for src in (ch_state_js, ch_render_js):
                page.add_script_tag(content=src)

            page.evaluate("""async () => {
                window.chatHistoryState.activeSessionId = 's_today';
                window.chatHistoryState.isUIRendered = true;
                await window.loadChatSessions();
            }""")

            # 1. Default smart state: Pinned & Today expanded; Yesterday (if same month) and older Months collapsed
            assert page.get_attribute('.ch-group-header[data-group-key="pinned"]', "aria-expanded") == "true"
            assert page.get_attribute(f'.ch-group-header[data-group-key="day:{today_key}"]', "aria-expanded") == "true"
            assert page.get_attribute(f'.ch-group-header[data-group-key="month:{pm1_key}"]', "aria-expanded") == "false"
            assert page.get_attribute(f'.ch-group-header[data-group-key="month:{pm2_key}"]', "aria-expanded") == "false"
            assert page.is_hidden(f'[data-group-body="month:{pm1_key}"]')
            assert page.is_visible('.history-item[data-id="s_today"]')
            if yesterday_key[:7] == today_key[:7]:
                assert page.get_attribute(f'.ch-group-header[data-group-key="day:{yesterday_key}"]', "aria-expanded") == "false"

            # 2. Clicking a collapsed month expands it; icon swaps fa-plus -> fa-minus
            page.click(f'.ch-group-header[data-group-key="month:{pm1_key}"]')
            assert page.get_attribute(f'.ch-group-header[data-group-key="month:{pm1_key}"]', "aria-expanded") == "true"
            assert page.is_visible(f'[data-group-body="month:{pm1_key}"]')
            assert "fa-minus" in page.get_attribute(f'.ch-group-header[data-group-key="month:{pm1_key}"] .ch-group-toggle i', "class")

            # 3. Expand All opens every group (pinned, days, months, nested days)
            page.click("#ch-expand-all-btn")
            states_all_open = page.evaluate("""() => Array.from(document.querySelectorAll('.ch-group-header')).map(el => el.getAttribute('aria-expanded'))""")
            assert all(s == "true" for s in states_all_open)
            assert page.is_visible('.history-item[data-id="s_pm2_a"]')

            # 4. Collapse All closes every group cleanly and persists in localStorage
            page.click("#ch-collapse-all-btn")
            states_all_closed = page.evaluate("""() => Array.from(document.querySelectorAll('.ch-group-header')).map(el => el.getAttribute('aria-expanded'))""")
            assert all(s == "false" for s in states_all_closed)
            assert page.is_hidden('.history-item[data-id="s_today"]')
            saved_state = page.evaluate("() => JSON.parse(localStorage.getItem('hecos_ch_group_state_v1'))")
            assert saved_state["pinned"] is False
            assert saved_state[f"day:{today_key}"] is False
            assert saved_state[f"month:{pm2_key}"] is False

            # 5. Creating a New Chat while Today is collapsed auto-expands Today and shows the new tab
            ch_actions_js = (_JS_CH_ROOT / "ch_actions.js").read_text(encoding="utf-8")
            page.add_script_tag(content=ch_actions_js)
            page.evaluate(f"""() => {{
                let createdCount = 0;
                const origFetch = window.fetch;
                window.__sessions = {json.dumps(sessions)};
                window.fetch = async (url, opts = {{}}) => {{
                    const method = (opts.method || 'GET').toUpperCase();
                    if (url === '/api/chat/sessions' && method === 'POST') {{
                        createdCount += 1;
                        const newId = 's_new_' + createdCount;
                        window.__sessions.unshift({{
                            id: newId,
                            title: 'Chat 16/12/2026 19:55',
                            updated_at: '{today_key} 19:55:00',
                            created_at: '{today_key} 19:55:00',
                            message_count: 0,
                            privacy_mode: 'normal',
                            is_archived: 0,
                            is_pinned: 0
                        }});
                        window.__activeId = newId;
                        return {{ ok: true, json: async () => ({{ ok: true, session_id: newId }}) }};
                    }}
                    if (url.startsWith('/api/chat/sessions/active')) {{
                        return {{ ok: true, json: async () => ({{ ok: true, session_id: window.__activeId || 's_today', mode: 'normal' }}) }};
                    }}
                    if (url.startsWith('/api/chat/sessions')) {{
                        return {{ ok: true, json: async () => ({{ ok: true, sessions: window.__sessions }}) }};
                    }}
                    return origFetch(url, opts);
                }};
            }}""")
            page.evaluate("() => window.newChatSession()")
            page.wait_for_selector('.history-item.active[data-id="s_new_1"]')
            assert page.get_attribute(f'.ch-group-header[data-group-key="day:{today_key}"]', "aria-expanded") == "true"
            assert page.is_visible('.history-item.active[data-id="s_new_1"]')
            assert errors == []
        finally:
            browser.close()


def test_playwright_chat_history_header_and_toolbar_stay_inside_260px_sidebar():
    playwright = pytest.importorskip("playwright.sync_api")
    import jinja2

    css_root = _REPO_ROOT / "hecos" / "assets" / "css"
    vars_css = (css_root / "core" / "variables.css").read_text(encoding="utf-8")
    layout_css = (css_root / "chat" / "chat_layout_audio.css").read_text(encoding="utf-8")
    it_i18n = json.loads((_LOCALES_ROOT / "it" / "webui" / "chat.json").read_text(encoding="utf-8"))

    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(_TPL_ROOT.parent)))
    env.globals["t"] = lambda key: it_i18n.get(key, key)
    panel_rendered = env.get_template("modules/chat_history_panel.html").render()

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        try:
            page.set_content(f"""
                <!DOCTYPE html>
                <html>
                <head>
                  <style>
                    {vars_css}
                    {layout_css}
                  </style>
                </head>
                <body>
                  <div id="sidebar">
                    {panel_rendered}
                  </div>
                </body>
                </html>
            """)

            bounds = page.evaluate("""() => {
                const sec = document.getElementById('chat-history-section').getBoundingClientRect();
                const ids = [
                    'cs-sidebar-search-btn',
                    'toggle-archive-btn',
                    'ch-delete-all-btn',
                    'ch-new-chat-btn',
                    'ch-expand-all-btn',
                    'ch-collapse-all-btn',
                ];
                const items = {};
                for (const id of ids) {
                    const r = document.getElementById(id).getBoundingClientRect();
                    items[id] = { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width };
                }
                return {
                    section: { left: sec.left, right: sec.right, width: sec.width },
                    items,
                };
            }""")
            sec = bounds["section"]
            for elem_id, rect in bounds["items"].items():
                assert rect["left"] >= sec["left"] - 0.5, f"{elem_id} overflows left of section"
                assert rect["right"] <= sec["right"] + 0.5, f"{elem_id} overflows right of section ({rect['right']} > {sec['right']})"
            # Expand/Collapse sit cleanly on the same row as New Chat
            assert abs(bounds["items"]["ch-new-chat-btn"]["top"] - bounds["items"]["ch-expand-all-btn"]["top"]) <= 6
            assert bounds["items"]["ch-new-chat-btn"]["right"] <= bounds["items"]["ch-expand-all-btn"]["left"] + 1
        finally:
            browser.close()


def test_playwright_new_chat_renders_immediately_even_if_hooks_fail():
    playwright = pytest.importorskip("playwright.sync_api")

    now = datetime.now()
    today_key = now.strftime("%Y-%m-%d")
    ch_state_js = (_JS_CH_ROOT / "ch_state.js").read_text(encoding="utf-8")
    ch_render_js = (_JS_CH_ROOT / "ch_render.js").read_text(encoding="utf-8")
    ch_actions_js = (_JS_CH_ROOT / "ch_actions.js").read_text(encoding="utf-8")

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page_errors = []
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        try:
            html_shell = """
                <!DOCTYPE html>
                <html>
                <head>
                  <style>
                    .ch-group-items.is-collapsed, .ch-month-body.is-collapsed { display: none; }
                  </style>
                </head>
                <body>
                  <button id="toggle-archive-btn" type="button" onclick="window.toggleShowArchived()">💬</button>
                  <button id="ch-delete-all-btn" type="button"></button>
                  <button id="ch-new-chat-btn" type="button" onclick="window.newChatSession()">Nuova Chat</button>
                  <div id="chat-history-list"></div>
                </body>
                </html>
            """
            page.route(
                "http://127.0.0.1:9879/",
                lambda route: route.fulfill(status=200, content_type="text/html", body=html_shell),
            )
            page.goto("http://127.0.0.1:9879/")

            page.evaluate(f"""() => {{
                window.I18N = {{ webui_chat_new: 'Nuova Chat' }};
                window._clearChatDOM = () => {{}};
                // Simulate broken / rejecting secondary hooks that must NOT block sidebar tab rendering
                window.soLoadActiveSessionState = () => Promise.reject(new Error('Simulated preset failure'));
                window.Presenter = {{
                    loadSessionFeed: () => {{ throw new Error('Simulated presenter error'); }}
                }};
                window.__db = [
                    {{
                        id: 's_existing',
                        title: 'Vecchia Chat',
                        updated_at: '{today_key} 08:00:00',
                        created_at: '{today_key} 08:00:00',
                        message_count: 1,
                        privacy_mode: 'normal',
                        is_archived: 0,
                        is_pinned: 0
                    }}
                ];
                window.__active = 's_existing';
                window.fetch = async (url, opts = {{}}) => {{
                    const method = (opts.method || 'GET').toUpperCase();
                    if (url === '/api/chat/sessions' && method === 'POST') {{
                        const created = {{
                            id: 's_brand_new',
                            title: 'Chat {now.strftime("%d/%m/%Y %H:%M")}',
                            updated_at: '{today_key} {now.strftime("%H:%M:%S")}',
                            created_at: '{today_key} {now.strftime("%H:%M:%S")}',
                            message_count: 0,
                            privacy_mode: 'normal',
                            is_archived: 0,
                            is_pinned: 0
                        }};
                        window.__db.unshift(created);
                        window.__active = created.id;
                        return {{ ok: true, json: async () => ({{ ok: true, session_id: created.id, session: created }}) }};
                    }}
                    if (url.startsWith('/api/chat/sessions/active')) {{
                        return {{ ok: true, json: async () => ({{ ok: true, session_id: window.__active, mode: 'normal' }}) }};
                    }}
                    if (url.startsWith('/api/chat/sessions')) {{
                        return {{ ok: true, json: async () => ({{ ok: true, sessions: window.__db }}) }};
                    }}
                    return {{ ok: true, json: async () => ({{ ok: true }}) }};
                }};
            }}""")

            for src in (ch_state_js, ch_render_js, ch_actions_js):
                page.add_script_tag(content=src)

            page.evaluate(f"""async () => {{
                window.chatHistoryState.activeSessionId = 's_existing';
                window.chatHistoryState.isUIRendered = true;
                window.chatHistoryState.showArchived = true;
                localStorage.setItem('hecos_ch_group_state_v1', JSON.stringify({{'day:{today_key}': false}}));
                await window.loadChatSessions();
            }}""")

            page.click("#ch-new-chat-btn")
            page.wait_for_selector('.history-item.active[data-id="s_brand_new"]')
            assert page.is_visible('.history-item.active[data-id="s_brand_new"]')
            assert page.get_attribute(f'.ch-group-header[data-group-key="day:{today_key}"]', "aria-expanded") == "true"
            assert page.evaluate("() => window.chatHistoryState.showArchived") is False
            assert page_errors == []
        finally:
            browser.close()

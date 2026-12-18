import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from flask import Flask
from flask_login import LoginManager

from hecos.modules.web_ui.routes_widgets_room import init_widget_room_routes
from hecos.modules.web_ui.widgets_room_helpers import _load_or_init_pages


def _make_test_app(cfg: dict):
    app = Flask(__name__)
    app.secret_key = "test-secret"
    app.config["LOGIN_DISABLED"] = True
    LoginManager(app)

    cfg_mgr = MagicMock()

    def _set(val, *keys):
        cur = cfg
        for k in keys[:-1]:
            cur = cur.setdefault(k, {})
        cur[keys[-1]] = val
        return True

    cfg_mgr.set.side_effect = _set
    log = MagicMock()
    init_widget_room_routes(app, cfg_mgr, log, lambda: cfg, lambda: True)
    return app


def test_new_control_room_page_starts_empty_and_can_be_deleted():
    cfg = {
        "widgets": {
            "per_widget": {
                "calendar": {"enabled": True, "room_visible": True},
                "lists_widget": {"enabled": True, "room_visible": True},
                "map_widget": {"enabled": True, "room_visible": False},
            },
            "room_pages": [
                {"id": "main", "name": "Main", "icon": "fa-layer-group", "widgets": ["calendar", "lists_widget"]}
            ],
        }
    }
    all_widgets = [
        {"extension_id": "calendar", "enabled": True, "plugin_active": True, "room_visible": True},
        {"extension_id": "lists_widget", "enabled": True, "plugin_active": True, "room_visible": True},
        {"extension_id": "map_widget", "enabled": True, "plugin_active": True, "room_visible": True},
    ]

    app = _make_test_app(cfg)
    client = app.test_client()

    with patch("hecos.core.system.extension_loader.get_all_widgets", return_value=all_widgets):
        resp = client.post("/api/widgets/room/pages", json={"name": "Camere", "icon": "fa-th-large"})
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["ok"] is True
        assert data["page"]["id"] == "camere"
        assert data["page"]["widgets"] == []
        assert len(data["pages"]) == 2
        assert data["pages"][0]["widgets"] == ["calendar", "lists_widget"]
        assert data["pages"][1]["widgets"] == []

        # Secondary pages must stay empty even across subsequent _load_or_init_pages calls
        pages = _load_or_init_pages(cfg, all_widgets, MagicMock(), lambda: True, auto_persist=False)
        assert pages[1]["id"] == "camere"
        assert pages[1]["widgets"] == []

        # Extra page can be deleted cleanly, leaving Main intact
        del_resp = client.delete("/api/widgets/room/pages/camere")
        assert del_resp.status_code == 200
        del_data = del_resp.get_json()
        assert del_data["ok"] is True
        assert [p["id"] for p in del_data["pages"]] == ["main"]
        assert del_data["fallback_page_id"] == "main"

        # Last remaining page cannot be deleted
        last_resp = client.delete("/api/widgets/room/pages/main")
        assert last_resp.status_code == 400

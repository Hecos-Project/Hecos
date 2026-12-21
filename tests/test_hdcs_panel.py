"""Tests for HDCS Direct Commands control panel, config API, custom aliases, and disable toggles."""
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from flask import Flask
from flask_login import LoginManager, UserMixin

from hecos.core.commands.executor import CommandExecutor
from hecos.core.commands.registry import CommandRegistry, get_hdcs_config
from hecos.modules.web_ui.routes_commands import init_commands_routes
from hecos.modules.web_ui.routes_config_ui import register_config_ui_routes, clear_hpm_panel_cache


class _DummyUser(UserMixin):
    def __init__(self, user_id="admin", role="admin"):
        self.id = user_id
        self.role = role


class _DummyCfgMgr:
    def __init__(self, cfg=None):
        self.config = dict(cfg or {})
        self.saved = 0

    def save(self):
        self.saved += 1


def _build_test_app(cfg=None):
    app = Flask(
        __name__,
        template_folder=r"C:\Hecos\hecos\modules\web_ui\templates",
    )
    app.secret_key = "test-secret"
    app.config["LOGIN_DISABLED"] = True

    lm = LoginManager()
    lm.init_app(app)

    @lm.user_loader
    def _load(uid):
        return _DummyUser(uid, "admin")

    cfg_mgr = _DummyCfgMgr(cfg)
    init_commands_routes(app, cfg_mgr, None, lambda: None)
    register_config_ui_routes(app, cfg_mgr)
    clear_hpm_panel_cache()
    return app, cfg_mgr


def test_hdcs_registry_config_aliases_and_disabled():
    reg = CommandRegistry()
    reg._register({
        "id": "ping_test",
        "aliases": ["/ping_test"],
        "description": "Test ping",
        "category": "CORE",
        "_handler": lambda **kw: "pong",
    })
    reg.apply_hdcs_config({
        "hdcs": {
            "save_to_memory": False,
            "disabled_commands": ["ping_test"],
            "custom_aliases": {"/pt": "ping_test"},
        }
    })

    # Active-only listing hides disabled command
    assert reg.get_all(include_disabled=False) == []
    all_cmds = reg.get_all(include_disabled=True)
    assert len(all_cmds) == 1
    assert all_cmds[0]["disabled"] is True
    assert "/pt" in all_cmds[0]["custom_aliases"]
    assert "/pt" in all_cmds[0]["aliases"]

    # Custom alias still resolves and marks disabled
    resolved = reg.resolve("/pt")
    assert resolved is not None
    assert resolved["id"] == "ping_test"
    assert resolved["disabled"] is True

    # Re-enabling and removing alias restores clean defaults
    reg.apply_hdcs_config({"hdcs": {"save_to_memory": True, "disabled_commands": [], "custom_aliases": {}}})
    assert len(reg.get_all(include_disabled=False)) == 1
    assert reg.resolve("/pt") is None
    assert get_hdcs_config({}) == {
        "save_to_memory": True,
        "disabled_commands": [],
        "custom_aliases": {},
    }


def test_hdcs_executor_blocks_disabled_command(monkeypatch):
    from hecos.core.commands import registry as reg_mod

    fake_reg = CommandRegistry()
    fake_reg._register({
        "id": "blocked_cmd",
        "aliases": ["/blocked_cmd"],
        "description": "Blocked",
        "category": "CORE",
        "_handler": lambda **kw: "should-not-run",
    })
    fake_reg.apply_hdcs_config({"hdcs": {"disabled_commands": ["blocked_cmd"]}})
    monkeypatch.setattr(reg_mod, "get_registry", lambda config=None, reload=False: fake_reg)

    res = CommandExecutor().execute("/blocked_cmd", config={"hdcs": {"disabled_commands": ["blocked_cmd"]}})
    assert res["ok"] is False
    assert "disabled" in res["output"].lower()
    assert res["save_to_memory"] is False


def test_hdcs_fragment_and_api_routes(monkeypatch):
    app, cfg_mgr = _build_test_app({"language": "en"})
    # Inject a lightweight user for routes accessing current_user attributes
    monkeypatch.setattr("hecos.modules.web_ui.routes_commands.current_user", _DummyUser("admin", "admin"))

    with app.test_client() as client:
        # Fragment renders properly
        r_frag = client.get("/hecos/config/fragment/hdcs")
        body = r_frag.get_data(as_text=True)
        assert r_frag.status_code == 200
        assert 'id="tab-hdcs"' in body
        assert "hdcs_panel.js" in body

        # Config GET
        r_cfg = client.get("/api/commands/config")
        assert r_cfg.status_code == 200
        d_cfg = r_cfg.get_json()
        assert d_cfg["ok"] is True
        assert d_cfg["stats"]["total"] > 0

        # Config POST saves settings, custom alias, and disabled command
        r_post = client.post("/api/commands/config", json={
            "save_to_memory": False,
            "disabled_commands": ["clear"],
            "custom_aliases": {"h_test": "help"},
        })
        assert r_post.status_code == 200
        d_post = r_post.get_json()
        assert d_post["ok"] is True
        assert cfg_mgr.saved == 1
        assert d_post["config"]["save_to_memory"] is False
        assert "clear" in d_post["config"]["disabled_commands"]
        assert d_post["config"]["custom_aliases"].get("/h_test") == "help"

        # Invalid alias with spaces is rejected
        r_bad = client.post("/api/commands/config", json={"custom_aliases": {"/bad alias": "help"}})
        assert r_bad.status_code == 400

        # Active list excludes disabled 'clear'; include_disabled=1 includes it
        r_active = client.get("/api/commands/list")
        ids_active = {c["id"] for c in r_active.get_json()["commands"]}
        assert "clear" not in ids_active

        r_all = client.get("/api/commands/list?include_disabled=1")
        all_map = {c["id"]: c for c in r_all.get_json()["commands"]}
        assert "clear" in all_map and all_map["clear"]["disabled"] is True
        assert "/h_test" in all_map["help"]["custom_aliases"]

        # Reload endpoint works
        r_rel = client.post("/api/commands/reload")
        assert r_rel.status_code == 200
        assert r_rel.get_json()["ok"] is True

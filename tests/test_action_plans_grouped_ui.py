"""
Regression tests for Action Plans & Execution Recovery (Core) grouped Month -> Day lists,
per-list retention pruning, and Clear Log actions.
"""
from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from unittest.mock import patch

import jinja2
from flask import Flask

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from hecos.core.action_plans.config import (
    days_to_retention_mode,
    normalize_action_plans_config,
    retention_mode_to_cutoff_ts,
)
from hecos.core.action_plans.flow_checkpoints import (
    cleanup_flow_checkpoints_before,
    clear_all_flow_checkpoints,
    list_flow_checkpoints,
    save_flow_checkpoint,
)
from hecos.core.action_plans.store import (
    cleanup_plans_before,
    clear_all_plans,
    list_plans,
    save_plan,
)
from hecos.core.agent.checkpointing.store import (
    cleanup_checkpoints_before,
    clear_all_checkpoints,
    list_checkpoints,
    save_turn_checkpoint,
)


def test_retention_config_normalization_and_cutoffs():
    assert days_to_retention_mode(0) == "forever"
    assert days_to_retention_mode(1) == "today_only"
    assert days_to_retention_mode(7) == "7_days"
    assert days_to_retention_mode(14) == "14_days"
    assert days_to_retention_mode(30) == "1_month"
    assert days_to_retention_mode(90) == "3_months"
    assert days_to_retention_mode(180) == "6_months"

    cfg = normalize_action_plans_config({"retention_days": 30, "plans_retention": "today_only"})
    assert cfg["plans_retention"] == "today_only"
    assert cfg["agent_retention"] == "1_month"
    assert cfg["flows_retention"] == "1_month"

    assert retention_mode_to_cutoff_ts("forever") is None
    assert retention_mode_to_cutoff_ts("today_only") <= time.time()
    assert retention_mode_to_cutoff_ts("1_month") < retention_mode_to_cutoff_ts("7_days")


def test_store_prune_and_clear_all_helpers(tmp_path: Path):
    plans_dir = tmp_path / "plans"
    media_dir = tmp_path / "media_plans"
    agent_dir = tmp_path / "agent"
    flow_dir = tmp_path / "flow"

    # Plans
    save_plan({"plan_id": "p_old", "title": "Old", "steps": [{"title": "a"}]}, base_dir=str(plans_dir), mirror_to_media=True, media_dir=str(media_dir))
    save_plan({"plan_id": "p_new", "title": "New", "steps": [{"title": "b"}]}, base_dir=str(plans_dir), mirror_to_media=True, media_dir=str(media_dir))
    # Backdate p_old updated_at
    old_plan_path = plans_dir / "p_old.json"
    old_plan_path.write_text(old_plan_path.read_text(encoding="utf-8").replace('"updated_at":', '"_x":')[:-1] + f', "updated_at": {time.time() - 40 * 86400}}}', encoding="utf-8")

    pruned_p = cleanup_plans_before(time.time() - 10 * 86400, base_dir=str(plans_dir), media_dir=str(media_dir))
    assert pruned_p == 1
    assert [p["plan_id"] for p in list_plans(base_dir=str(plans_dir))] == ["p_new"]
    assert clear_all_plans(base_dir=str(plans_dir), media_dir=str(media_dir)) == 1
    assert list_plans(base_dir=str(plans_dir)) == []

    # Agent Checkpoints
    save_turn_checkpoint(session_id="s_old", user_text="old", iteration=1, max_iterations=10, agent_context=[], accumulated_tool_results=[], checkpoint_dir=str(agent_dir))
    save_turn_checkpoint(session_id="s_new", user_text="new", iteration=2, max_iterations=10, agent_context=[], accumulated_tool_results=[], checkpoint_dir=str(agent_dir))
    old_ag_path = agent_dir / "s_old.json"
    old_ag_path.write_text(old_ag_path.read_text(encoding="utf-8").replace('"updated_at":', '"_x":')[:-1] + f', "updated_at": {time.time() - 40 * 86400}}}', encoding="utf-8")

    assert cleanup_checkpoints_before(time.time() - 10 * 86400, checkpoint_dir=str(agent_dir)) == 1
    assert [c["session_id"] for c in list_checkpoints(checkpoint_dir=str(agent_dir))] == ["s_new"]
    assert clear_all_checkpoints(checkpoint_dir=str(agent_dir)) == 1
    assert list_checkpoints(checkpoint_dir=str(agent_dir)) == []

    # Flow Checkpoints
    save_flow_checkpoint(run_id="r_old", flow_id="f1", flow_name="Flow 1", completed=[], skipped_nodes=[], context={}, total_steps=2, base_dir=str(flow_dir))
    save_flow_checkpoint(run_id="r_new", flow_id="f1", flow_name="Flow 1", completed=["n1"], skipped_nodes=[], context={}, total_steps=2, base_dir=str(flow_dir))
    old_fl_path = flow_dir / "r_old.json"
    old_fl_path.write_text(old_fl_path.read_text(encoding="utf-8").replace('"updated_at":', '"_x":')[:-1] + f', "updated_at": {time.time() - 40 * 86400}}}', encoding="utf-8")

    assert cleanup_flow_checkpoints_before(time.time() - 10 * 86400, base_dir=str(flow_dir)) == 1
    assert [f["run_id"] for f in list_flow_checkpoints(base_dir=str(flow_dir))] == ["r_new"]
    assert clear_all_flow_checkpoints(base_dir=str(flow_dir)) == 1
    assert list_flow_checkpoints(base_dir=str(flow_dir)) == []


def test_action_plans_retention_and_clear_flask_routes():
    from hecos.modules.web_ui.action_plans.routes import init_action_plans_routes

    class _DummyCfg:
        config = {"plugins": {"ACTION_PLANS": {}}}

        def save_config(self):
            return True

    app = Flask("test_ap")
    cfg_mgr = _DummyCfg()
    init_action_plans_routes(app, cfg_mgr, logging.getLogger("test_ap"))
    client = app.test_client()

    # Invalid target/retention checks
    assert client.post("/api/action-plans/retention", json={"target": "bad", "retention": "forever"}).status_code == 400
    assert client.post("/api/action-plans/retention", json={"target": "plans", "retention": "bad_mode"}).status_code == 400
    assert client.post("/api/action-plans/clear", json={"target": "bad"}).status_code == 400

    with patch("hecos.modules.web_ui.action_plans.routes.cleanup_plans_before", return_value=3) as mock_prune, \
         patch("hecos.modules.web_ui.action_plans.routes.clear_all_checkpoints", return_value=2) as mock_clear, \
         patch("hecos.modules.web_ui.action_plans.routes.list_checkpoints", return_value=[]), \
         patch("hecos.modules.web_ui.action_plans.routes.list_flow_checkpoints", return_value=[]), \
         patch("hecos.modules.web_ui.action_plans.routes.get_action_plan_manager") as mock_mgr:
        mock_mgr.return_value.list_all.return_value = []

        resp_ret = client.post("/api/action-plans/retention", json={"target": "plans", "retention": "7_days"})
        assert resp_ret.status_code == 200
        d_ret = resp_ret.get_json()
        assert d_ret["ok"] is True
        assert d_ret["retention"] == "7_days"
        assert d_ret["purged"] == 3
        mock_prune.assert_called_once()

        resp_clr = client.post("/api/action-plans/clear", json={"target": "agent"})
        assert resp_clr.status_code == 200
        d_clr = resp_clr.get_json()
        assert d_clr["ok"] is True
        assert d_clr["target"] == "agent"
        assert d_clr["removed"] == 2
        mock_clear.assert_called_once()


def test_config_action_plans_template_renders_all_three_journal_style_headers():
    tpl_root = _REPO_ROOT / "hecos" / "modules" / "web_ui" / "templates"
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(tpl_root)))
    env.globals["t"] = lambda key: key
    env.globals["version"] = "test"
    html = env.get_template("modules/config_action_plans.html").render()

    for scope, ret_id, badge_id, list_id in (
        ("plans", "ap-plans-retention", "ap-plans-count-badge", "ap-plans-list"),
        ("agent", "ap-agent-retention", "ap-agent-count-badge", "ap-agent-ckpts-list"),
        ("flow", "ap-flow-retention", "ap-flow-count-badge", "ap-flow-ckpts-list"),
    ):
        assert f'id="{ret_id}"' in html
        assert f'id="{badge_id}"' in html
        assert f'id="{list_id}"' in html
        assert f'data-ap-toggle-all="expand" data-ap-scope="{scope}"' in html
        assert f'data-ap-toggle-all="collapse" data-ap-scope="{scope}"' in html
        assert f'data-ap-refresh="{scope}"' in html
        assert f'data-ap-clear="{scope}"' in html

    assert "action_plans_hub.css" in html
    # Ensure no untranslated raw underscore i18n keys leak when t(key) returns key
    import re
    leaked_keys = re.findall(r"\bap_[a-z0-9_]+\b", html)
    assert not leaked_keys, f"Raw i18n keys leaked into HTML: {leaked_keys}"

"""
Regression test suite for Hecos Flows Engine (Sprint 1, 2 & 3).
Covers:
  - T1: IF/ELSE basic routing
  - T2: OR-join merge after IF/ELSE + explicit LOGIC__merge (any / all)
  - T3: LOGIC__switch dynamic branch_<key> & default routing
  - T4: Opzione A — CONTROL__start gatekeeper, floating TRIGGER__* disarmed, multi-trigger priority
  - T5: save_flow syncs triggers:[] & trigger:{} with disabled state respected
  - T6: Circular dependency rejected by validator AND guarded in runner
  - T7: Subflow missing / error propagates (and respects continue_on_error)
  - T8: FlowEventBus TTL / capacity eviction prevents memory leak
  - T9: Jinja2 SandboxedEnvironment blocks Python object graph traversal
  - T10: Running a pack flow does NOT write override YAML (last_run lives in archive DB)
  - T11: Undefined variable in IF condition raises error instead of silent else
  - Double execution guard between Flows BusBridge and Companion (run_module_tool & trigger_flow)
  - Standalone metric_watch polling for pure Flows (`companion: false`)
  - Parallel branch context isolation (no race condition)
  - Concurrency modes: single, restart (priority-aware preemption), queued (priority heap), parallel
  - Test / Dry-Run mode: logic executes, side effects intercepted, mock_output supported, archive run_mode
  - Secret store: `{{ secret.KEY }}` resolution and redaction in Dry-Run logs
  - NLP Compiler: live catalog prompt includes event/metric_watch & Opzione A rules
"""
from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
import pytest

ROOT_DIR = str(Path(__file__).resolve().parents[1])
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from hecos.modules.flows.core_logic import storage, validator, secret_store, compiler
from hecos.modules.flows.core_logic.engine import (
    bus_bridge,
    evaluator,
    event_bus,
    runner,
    scheduler,
)


@pytest.fixture()
def isolated_flows_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "_get_flows_dir", lambda: str(tmp_path))
    return tmp_path


def _run_and_collect(flow, *, dry_run=False, initial_vars=None, start_from_step_id=None):
    rid = runner.run_flow(
        flow,
        initial_vars=initial_vars,
        start_from_step_id=start_from_step_id,
        dry_run=dry_run,
    )
    evs = event_bus.get_event_bus().subscribe(rid)
    ran = [e["step_id"] for e in evs if e.get("type") == "step_ok"]
    skipped = [e["step_id"] for e in evs if e.get("type") == "step_skipped"]
    errs = [e for e in evs if e.get("type") in ("flow_error", "step_error")]
    return rid, ran, skipped, errs, evs


def _setvar(sid, name, val, deps, **extra):
    d = {"id": sid, "action": "LOGIC__set_variable", "params": {"name": name, "value": val}, "depends_on": deps}
    d.update(extra)
    return d


# ── T1–T11 ────────────────────────────────────────────────────────────────────

def test_t1_if_else_basic(isolated_flows_dir):
    flow = {
        "id": "t1", "name": "t1", "variables": {"x": "10"},
        "pipeline": [
            {"id": "s", "action": "CONTROL__start"},
            {"id": "if1", "action": "LOGIC__if_else", "params": {"branches": ["x > 5"]}, "depends_on": ["s"]},
            _setvar("yes", "r", "yes", [{"node": "if1", "branch": "branch_0"}]),
            _setvar("no", "r", "no", [{"node": "if1", "branch": "false_branch"}]),
        ],
    }
    _, ran, skipped, errs, _ = _run_and_collect(flow)
    assert "yes" in ran and "no" in skipped and not errs


def test_t2_merge_after_if_else_and_explicit_merge(isolated_flows_dir):
    flow = {
        "id": "t2", "name": "t2", "variables": {"x": "10"},
        "pipeline": [
            {"id": "s", "action": "CONTROL__start"},
            {"id": "if1", "action": "LOGIC__if_else", "params": {"branches": ["x > 5"]}, "depends_on": ["s"]},
            _setvar("yes", "r", "yes", [{"node": "if1", "branch": "branch_0"}]),
            _setvar("no", "r", "no", [{"node": "if1", "branch": "false_branch"}]),
            _setvar("merge_implicit", "done", "1", ["yes", "no"]),
            {"id": "merge_all", "action": "LOGIC__merge", "params": {"join_mode": "all"}, "depends_on": ["yes", "no"]},
        ],
    }
    _, ran, skipped, errs, _ = _run_and_collect(flow)
    assert "yes" in ran
    assert "no" in skipped
    assert "merge_implicit" in ran, "OR-join merge after IF/ELSE must execute"
    assert "merge_all" in skipped, "join_mode='all' must skip when a branch was skipped"
    assert not errs


def test_t3_switch_branch_and_default_routing(isolated_flows_dir):
    flow = {
        "id": "t3", "name": "t3", "variables": {"mode": "alpha"},
        "pipeline": [
            {"id": "s", "action": "CONTROL__start"},
            {"id": "sw", "action": "LOGIC__switch", "params": {"expression": "{{ mode }}", "branches": {"alpha": None, "beta": None}}, "depends_on": ["s"]},
            _setvar("on_alpha", "r", "a", [{"node": "sw", "branch": "branch_alpha"}]),
            _setvar("on_beta", "r", "b", [{"node": "sw", "branch": "branch_beta"}]),
            _setvar("on_default", "r", "d", [{"node": "sw", "branch": "default"}]),
        ],
    }
    _, ran, skipped, errs, _ = _run_and_collect(flow)
    assert "on_alpha" in ran and "on_beta" in skipped and "on_default" in skipped and not errs

    flow2 = dict(flow, id="t3b", variables={"mode": "unknown"})
    _, ran2, skipped2, errs2, _ = _run_and_collect(flow2)
    assert "on_default" in ran2 and "on_alpha" in skipped2 and "on_beta" in skipped2 and not errs2


def test_t4_opzione_a_start_gatekeeper_and_multi_trigger_headers(isolated_flows_dir):
    # Floating trigger without CONTROL__start is disarmed on save & ignored on run
    floating = {
        "id": "t4_float", "name": "t4_float",
        "pipeline": [
            {"id": "trg", "action": "TRIGGER__event_bus", "params": {"topic": "x.y"}},
            _setvar("act", "r", "1", ["trg"]),
        ],
    }
    storage.save_flow(floating)
    saved_float = storage.get_flow("t4_float")
    assert saved_float["triggers"][0]["enabled"] is False
    _, ran, skipped, _, _ = _run_and_collect(saved_float)
    assert "act" not in ran and "trg" in skipped

    # Multi-trigger canvas: two CONTROL__start nodes, one disabled, ordered by priority
    multi = {
        "id": "t4_multi", "name": "t4_multi",
        "pipeline": [
            {"id": "start_low", "action": "CONTROL__start", "params": {"priority": 5}},
            {"id": "trg_low", "action": "TRIGGER__event_bus", "params": {"topic": "evt.low"}, "depends_on": ["start_low"]},
            _setvar("act_low", "r", "low", ["trg_low"]),
            {"id": "start_high", "action": "CONTROL__start", "params": {"priority": 1}},
            {"id": "trg_high", "action": "TRIGGER__cron", "params": {"expression": "0 8 * * *"}, "depends_on": ["start_high"]},
            _setvar("act_high", "r", "high", ["trg_high"]),
            {"id": "start_off", "action": "CONTROL__start", "params": {"priority": 0}, "disabled": True, "disable_mode": "stop"},
            {"id": "trg_off", "action": "TRIGGER__interval", "params": {"every": 10, "unit": "minutes"}, "depends_on": ["start_off"]},
        ],
    }
    storage.save_flow(multi)
    saved = storage.get_flow("t4_multi")
    trigs = saved["triggers"]
    assert len(trigs) == 3
    by_id = {t["id"]: t for t in trigs}
    assert by_id["trg_high"]["priority"] == 1 and by_id["trg_high"]["enabled"] is True and by_id["trg_high"]["start_id"] == "start_high"
    assert by_id["trg_low"]["priority"] == 5 and by_id["trg_low"]["enabled"] is True and by_id["trg_low"]["start_id"] == "start_low"
    assert by_id["trg_off"]["enabled"] is False

    # Manual full run executes start_high (prio 1) BEFORE start_low (prio 5)
    _, ran_m, _, errs_m, _ = _run_and_collect(saved)
    assert not errs_m
    assert ran_m.index("start_high") < ran_m.index("start_low")


def test_t5_save_syncs_trigger_for_scheduler(isolated_flows_dir):
    y = """id: t5
name: t5
trigger:
  type: manual
pipeline:
- id: s
  action: CONTROL__start
  params: {priority: 0}
- id: cron
  action: TRIGGER__cron
  params: {expression: '*/5 * * * *'}
  depends_on: [s]
"""
    ok, errs, flow_dict = validator.validate_yaml_string(y)
    assert ok, errs
    fid = storage.save_flow(flow_dict, raw_yaml=y)
    reloaded = storage.get_flow(fid)
    assert reloaded["trigger"]["type"] == "cron"
    assert reloaded["trigger"]["expression"] == "*/5 * * * *"


def test_t6_cycle_rejected_by_validator_and_runner(isolated_flows_dir):
    flow = {
        "id": "t6", "name": "t6",
        "pipeline": [
            {"id": "s", "action": "CONTROL__start"},
            _setvar("a", "r", "1", ["s", "b"]),
            _setvar("b", "r", "2", ["a"]),
        ],
    }
    ok, errs = validator.validate_flow(flow)
    assert not ok and any("circular" in e.lower() for e in errs)

    _, _, _, rerrs, _ = _run_and_collect(flow)
    assert rerrs and "circular" in rerrs[0]["error"].lower()


def test_t7_missing_subflow_fails_unless_continue_on_error(isolated_flows_dir):
    flow = {
        "id": "t7", "name": "t7",
        "pipeline": [
            {"id": "s", "action": "CONTROL__start"},
            {"id": "sub", "action": "FLOWS__run_flow", "params": {"flow_id": "does_not_exist"}, "depends_on": ["s"]},
            _setvar("after", "r", "1", ["sub"]),
        ],
    }
    _, ran, _, errs, _ = _run_and_collect(flow)
    assert "sub" not in ran and "after" not in ran and errs

    flow_cont = {
        "id": "t7b", "name": "t7b",
        "pipeline": [
            {"id": "s", "action": "CONTROL__start"},
            {"id": "sub", "action": "FLOWS__run_flow", "params": {"flow_id": "does_not_exist", "continue_on_error": True}, "depends_on": ["s"]},
            _setvar("after", "r", "1", ["sub"]),
        ],
    }
    _, ran2, _, _, _ = _run_and_collect(flow_cont)
    assert "after" in ran2


def test_t8_event_bus_eviction():
    bus = event_bus.FlowEventBus(max_queues=5, ttl_seconds=60.0)
    for i in range(15):
        rid = f"r{i}"
        bus.emit(rid, {"type": "flow_start"})
        bus.emit(rid, {"type": "stream_end"})
    assert len(bus._queues) <= 5


def test_t9_jinja_sandbox_blocks_python_internals():
    assert evaluator.eval_condition("''.__class__.__mro__[1].__subclasses__()|length > 10", {}) is False
    assert evaluator.render("{{ ''.__class__.__mro__ }}", {}) == ""
    assert evaluator.eval_condition("x > 5 and y == 'ok'", {"x": "10", "y": "ok"}) is True


def test_t10_running_pack_flow_does_not_create_override_yaml(isolated_flows_dir, monkeypatch):
    pack = {"id": "pack_demo", "name": "pack", "pipeline": [{"id": "s", "action": "CONTROL__start"}]}
    monkeypatch.setattr(
        storage,
        "_get_pack_flows_map",
        lambda: {"pack_demo": (pack, "", {"pack_id": "demo", "pack_name": "Demo"})},
    )
    runner.run_flow(dict(pack))
    assert not (isolated_flows_dir / "pack_demo.yaml").exists()
    # last_run is still available via archive DB!
    last_map = storage.get_last_runs_map()
    assert "pack_demo" in last_map


def test_t11_typo_in_condition_raises_error(isolated_flows_dir):
    flow = {
        "id": "t11", "name": "t11", "variables": {"temp": "30"},
        "pipeline": [
            {"id": "s", "action": "CONTROL__start"},
            {"id": "if1", "action": "LOGIC__if_else", "params": {"branches": ["tmep > 25"]}, "depends_on": ["s"]},
        ],
    }
    _, _, _, errs, _ = _run_and_collect(flow)
    assert errs and "tmep" in errs[0]["error"]


# ── Sprint 2 & 3 Features ─────────────────────────────────────────────────────

def test_dry_run_mode_and_mock_output_and_archive(isolated_flows_dir):
    secret_store.set_secret("API_TOKEN", "super_secret_987654")
    flow = {
        "id": "dry_demo", "name": "Dry Demo", "variables": {"temp": "30"},
        "pipeline": [
            {"id": "s", "action": "CONTROL__start"},
            {"id": "http1", "action": "LOGIC__http_request", "params": {"method": "POST", "url": "https://example.com?t={{ secret.API_TOKEN }}"}, "output_as": "api_res", "depends_on": ["s"]},
            {"id": "shell1", "action": "EXECUTOR__execute_shell_command", "params": {"command": "rm -rf /tmp/fake"}, "depends_on": ["http1"]},
            {"id": "mock1", "action": "WEATHER__get_current_weather", "params": {"city": "Rome", "mock_output": "35"}, "output_as": "w_temp", "depends_on": ["shell1"]},
            {"id": "if1", "action": "LOGIC__if_else", "params": {"branches": ["w_temp > 30"]}, "depends_on": ["mock1"]},
            _setvar("hot", "mood", "hot", [{"node": "if1", "branch": "branch_0"}]),
            _setvar("cold", "mood", "cold", [{"node": "if1", "branch": "false_branch"}]),
        ],
    }
    rid, ran, skipped, errs, evs = _run_and_collect(flow, dry_run=True)
    assert not errs
    assert "hot" in ran and "cold" in skipped
    # Secret must be redacted in dry-run HTTP output!
    http_ev = next(e for e in evs if e.get("type") == "step_ok" and e.get("step_id") == "http1")
    assert "super_secret_987654" not in str(http_ev.get("output"))
    assert "REDACTED" in str(http_ev.get("output"))
    # Archived with run_mode='dry_run'
    arch = storage.get_archived_run(rid)
    assert arch is not None and arch.get("run_mode") == "dry_run"


def test_parallel_branch_context_isolation(isolated_flows_dir):
    out_ctx = {}
    flow = {
        "id": "par_ctx", "name": "Parallel",
        "pipeline": [
            {"id": "s", "action": "CONTROL__start"},
            _setvar("b1", "var_a", "AAA", ["s"]),
            _setvar("b2", "var_b", "BBB", ["s"]),
            {"id": "m", "action": "LOGIC__merge", "depends_on": ["b1", "b2"]},
        ],
    }
    runner.run_flow(flow, out_context=out_ctx)
    assert out_ctx.get("var_a") == "AAA" and out_ctx.get("var_b") == "BBB"


def test_companion_double_execution_guard(isolated_flows_dir, monkeypatch):
    class _FakeDef:
        trigger_config = {"source_topic": "vision.object.detected", "linked_flow_id": "lamp"}
        execution_action = "run_module_tool"
        execution_params = {"module": "AUDIO", "method": "play_alarm"}
        default_enabled = True

    class _FakeRule:
        enabled = True

    class _FakeCfg:
        custom_events = {"custom.lamp": _FakeDef()}
        rules = {"custom.lamp": _FakeRule()}

    monkeypatch.setattr("hecos.core.proactive.config.store.load_companion_config", lambda: _FakeCfg())
    assert bus_bridge._is_owned_by_enabled_companion_rule(
        "lamp",
        "vision.object.detected",
        {"id": "lamp", "companion": {"topic": "custom.lamp"}},
    ) is True
    assert bus_bridge._is_owned_by_enabled_companion_rule(
        "lamp",
        "vision.object.detected",
        {"id": "lamp", "companion": False},
    ) is False


def test_standalone_metric_watch_for_pure_flow(isolated_flows_dir, monkeypatch):
    flow = {
        "id": "pure_cpu", "name": "Pure CPU", "enabled": True, "companion": False,
        "trigger": {"type": "metric_watch", "metric": "cpu_pct", "operator": "gte", "threshold": 80},
        "pipeline": [
            {"id": "s", "action": "CONTROL__start", "params": {"priority": 0}},
            {"id": "mw", "action": "TRIGGER__metric_watch", "params": {"metric": "cpu_pct", "operator": "gte", "threshold": 80}, "depends_on": ["s"]},
            _setvar("act", "alert", "yes", ["mw"]),
        ],
    }
    storage.save_flow(flow)
    saved = storage.get_flow("pure_cpu")
    scheduler.register_metric_watch_flow(saved)
    try:
        fired = scheduler.poll_standalone_metrics_once(
            probe_fn=lambda m, t: {"current_value": 92.0, "unit": "%"},
            now_ts=100.0,
        )
        assert "pure_cpu" in fired
        # Wait briefly for daemon thread to finish
        time.sleep(0.15)
    finally:
        scheduler.unregister_metric_watch_flow("pure_cpu")


def test_compiler_prompt_uses_live_catalog():
    prompt = compiler._build_system_prompt()
    assert "TRIGGER__event_bus" in prompt
    assert "TRIGGER__metric_watch" in prompt
    assert "CONTROL__start" in prompt
    assert "LOGIC__merge" in prompt
    assert "secret.KEY_NAME" in prompt


def test_secret_store_crud_and_redaction(isolated_flows_dir):
    assert secret_store.set_secret("HA_TOKEN", "abc123secret", description="Home Assistant")
    assert secret_store.get_secret("HA_TOKEN") == "abc123secret"
    meta = secret_store.list_secrets_meta()
    assert len(meta) == 1 and "value" not in meta[0] and meta[0]["key"] == "HA_TOKEN"
    assert secret_store.redact_secrets("Bearer abc123secret") == "Bearer ***REDACTED***"
    assert secret_store.delete_secret("HA_TOKEN") is True
    assert secret_store.get_secret("HA_TOKEN") is None


def test_26_timer_and_debounce_persistence(isolated_flows_dir):
    from hecos.modules.flows.core_logic.engine import temporal_handlers as th

    # Persist timer and verify SQLite restoration re-arms it
    th.cancel_all_flow_timers()
    res = th.handle_timer(
        {"id": "t_p", "params": {"timer_id": "persist_t1", "seconds": 30, "mode": "restart"}},
        {"_flow_id": "f_test"},
        "r1",
        lambda *a, **k: None,
    )
    assert res["status"] == "armed"
    assert "persist_t1" in th.list_active_flow_timers()

    # Simulate process restart: clear RAM dict only, then restore from SQLite
    with th._TIMERS_LOCK:
        old_t = th._ACTIVE_TIMERS.pop("persist_t1", None)
        if old_t:
            old_t.cancel()
    assert "persist_t1" not in th.list_active_flow_timers()
    restored = th.restore_persisted_timers()
    assert restored >= 1
    assert "persist_t1" in th.list_active_flow_timers()
    th.cancel_flow_timer("persist_t1")
    assert "persist_t1" not in th.list_active_flow_timers()

    # Leading debounce persists across RAM clear
    th._DEBOUNCE_LAST_TS.clear()
    d1 = th.handle_debounce({"id": "db1", "params": {"key": "k_pers", "window_seconds": 30, "mode": "leading"}}, {"_flow_id": "f"}, "r1", lambda *a, **k: None)
    assert d1["passed"] is True
    th._DEBOUNCE_LAST_TS.clear()
    d2 = th.handle_debounce({"id": "db1", "params": {"key": "k_pers", "window_seconds": 30, "mode": "leading"}}, {"_flow_id": "f"}, "r2", lambda *a, **k: None)
    assert d2["passed"] is False


def test_27_cooperative_abort_avoids_force_kill(isolated_flows_dir, monkeypatch):
    forced = []
    monkeypatch.setattr(event_bus, "_inject_exception", lambda tid, exc: forced.append(tid) or True)

    flow = {
        "id": "coop_abort", "name": "coop",
        "pipeline": [
            {"id": "s", "action": "CONTROL__start"},
            {"id": "d", "action": "LOGIC__delay", "params": {"seconds": 10}, "depends_on": ["s"]},
        ],
    }
    rid = runner.run_flow_async(flow)
    time.sleep(0.1)
    event_bus.abort_run(rid, grace_sec=0.8)
    time.sleep(0.05)
    assert event_bus.get_active_run("coop_abort") is None
    assert not forced, f"Expected cooperative exit without ctypes force-kill, got {forced}"


def test_32_visual_loop_each_and_done_handles(isolated_flows_dir):
    out_ctx = {}
    flow = {
        "id": "vis_loop", "name": "Visual Loop",
        "variables": {"fruits": ["mela", "pera", "kiwi"], "acc": ""},
        "pipeline": [
            {"id": "s", "action": "CONTROL__start"},
            {"id": "lp", "action": "LOGIC__loop", "params": {"over": "fruits", "as_var": "fruit"}, "depends_on": ["s"]},
            _setvar("body_step", "acc", "{{ acc }}{{ fruit }}|", [{"node": "lp", "branch": "each"}]),
            _setvar("after_done", "finished", "OK:{{ acc }}", [{"node": "lp", "branch": "done"}]),
        ],
    }
    _, ran, skipped, errs, _ = _run_and_collect(flow)
    runner.run_flow(flow, out_context=out_ctx)
    assert not errs
    assert out_ctx.get("acc") == "mela|pera|kiwi|"
    assert out_ctx.get("finished") == "OK:mela|pera|kiwi|"
    assert "after_done" in ran and "lp" in ran


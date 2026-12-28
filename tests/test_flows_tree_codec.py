"""
Tests for the unified Flows pipeline <-> Companion stacked block-tree codec
(`hecos/core/proactive/flows_tree`) and real execution via the Flows engine.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from hecos.core.proactive.flows_tree import (
    condition_to_jinja,
    jinja_to_condition,
    pipeline_to_tree,
    tree_to_pipeline,
)
from hecos.modules.flows.core_logic.engine.evaluator import eval_condition
from hecos.modules.flows.core_logic.engine.runner import run_flow


def test_condition_expr_round_trip_and_eval():
    cases = [
        {"mode": "visual", "logic": "AND", "conditions": [{"field": "text", "operator": "contains", "value": "cat, gatto"}]},
        {"mode": "visual", "logic": "AND", "conditions": [{"field": "text", "operator": "not_contains", "value": "spam, bot"}]},
        {"mode": "visual", "logic": "AND", "conditions": [{"field": "status", "operator": "equals", "value": "ok"}]},
        {"mode": "visual", "logic": "AND", "conditions": [{"field": "status", "operator": "not_equals", "value": "err"}]},
        {"mode": "visual", "logic": "AND", "conditions": [{"field": "name", "operator": "starts_with", "value": "pre"}]},
        {"mode": "visual", "logic": "AND", "conditions": [{"field": "name", "operator": "ends_with", "value": ".py"}]},
        {"mode": "visual", "logic": "AND", "conditions": [{"field": "cpu", "operator": "gte", "value": "85"}]},
        {"mode": "visual", "logic": "AND", "conditions": [{"field": "note", "operator": "is_empty", "value": ""}]},
        {"mode": "visual", "logic": "AND", "conditions": [{"field": "note", "operator": "not_empty", "value": ""}]},
        {
            "mode": "visual",
            "logic": "OR",
            "conditions": [
                {"field": "cpu", "operator": "gt", "value": "90"},
                {"field": "text", "operator": "contains", "value": "urgent"},
            ],
        },
    ]
    for cond in cases:
        expr = condition_to_jinja(cond)
        assert expr, f"Empty expr for {cond}"
        back = jinja_to_condition(expr)
        assert back["mode"] == "visual", f"Unexpected raw fallback for expr={expr}"
        assert back["logic"] == cond["logic"]
        assert len(back["conditions"]) == len(cond["conditions"])
        assert back["conditions"][0]["operator"] == cond["conditions"][0]["operator"]

    # Raw complex expression preserved verbatim
    raw_expr = "(a + b) > (c * 2) and text|length > 5"
    parsed_raw = jinja_to_condition(raw_expr)
    assert parsed_raw["mode"] == "raw"
    assert parsed_raw["expr"] == raw_expr

    # Evaluate against real Flows evaluator
    c_expr = condition_to_jinja(cases[0])
    assert eval_condition(c_expr, {"text": "Ho visto un gatto nero"}) is True
    assert eval_condition(c_expr, {"text": "Ho visto un cane"}) is False


def test_tree_pipeline_round_trip_nested_all_phase1_phase2():
    tree = [
        {
            "type": "if_else",
            "branches": [
                {
                    "label": "IF",
                    "condition": {"mode": "visual", "logic": "AND", "conditions": [{"field": "cpu", "operator": "gte", "value": "90"}]},
                    "steps": [
                        {"type": "set_variable", "name": "tier", "value": "high"},
                        {
                            "type": "if_else",
                            "branches": [
                                {
                                    "label": "IF",
                                    "condition": {"mode": "visual", "logic": "AND", "conditions": [{"field": "temp", "operator": "gt", "value": "80"}]},
                                    "steps": [
                                        {"type": "notify", "message": "Overheat!", "channels": ["voice_tts", "notifications_ext"], "severity": "critical"},
                                    ],
                                }
                            ],
                            "else_steps": [
                                {"type": "delay", "seconds": 2},
                                {"type": "abort", "reason": "cooldown"},
                            ],
                        },
                    ],
                },
                {
                    "label": "ELSE IF",
                    "condition": {"mode": "visual", "logic": "AND", "conditions": [{"field": "cpu", "operator": "gte", "value": "70"}]},
                    "steps": [
                        {"type": "ai_prompt", "prompt": "Analyze {{ cpu }}", "output_as": "ai_note", "save_to_chat": False},
                    ],
                },
            ],
            "else_steps": [
                {
                    "type": "loop",
                    "over": "{{ items }}",
                    "as_var": "it",
                    "steps": [
                        {
                            "type": "switch",
                            "expression": "{{ it }}",
                            "cases": [
                                {"key": "a", "steps": [{"type": "template", "template": "A={{ it }}", "output_as": "tpl_out"}]},
                            ],
                            "default_steps": [
                                {"type": "http_request", "method": "GET", "url": "https://example.com", "output_as": "http_out"},
                            ],
                        }
                    ],
                }
            ],
        }
    ]

    pipeline = tree_to_pipeline(tree, include_start=True)
    assert pipeline[0]["action"] == "CONTROL__start"
    actions = {s["action"] for s in pipeline}
    assert "LOGIC__if_else" in actions
    assert "LOGIC__loop" in actions
    assert "AI__prompt" in actions

    parsed_tree, has_unsupported = pipeline_to_tree(pipeline)
    assert has_unsupported is False
    assert len(parsed_tree) == 1
    root = parsed_tree[0]
    assert root["type"] == "if_else"
    assert len(root["branches"]) == 2
    assert root["branches"][0]["steps"][1]["type"] == "if_else"
    assert root["branches"][0]["steps"][1]["else_steps"][1]["type"] == "abort"
    assert root["branches"][1]["steps"][0]["type"] == "ai_prompt"
    assert root["else_steps"][0]["type"] == "loop"
    assert root["else_steps"][0]["steps"][0]["type"] == "switch"


def test_real_flows_engine_executes_dag_and_inline_nested_if_else():
    # 1. Top-level DAG if/else/else-if generated by tree_to_pipeline
    dag_tree = [
        {
            "type": "if_else",
            "branches": [
                {
                    "label": "IF",
                    "condition": {"mode": "visual", "logic": "AND", "conditions": [{"field": "score", "operator": "gte", "value": "90"}]},
                    "steps": [{"type": "set_variable", "name": "grade", "value": "A"}],
                },
                {
                    "label": "ELSE IF",
                    "condition": {"mode": "visual", "logic": "AND", "conditions": [{"field": "score", "operator": "gte", "value": "60"}]},
                    "steps": [{"type": "set_variable", "name": "grade", "value": "B"}],
                },
            ],
            "else_steps": [{"type": "set_variable", "name": "grade", "value": "C"}],
        }
    ]
    dag_pipeline = tree_to_pipeline(dag_tree, include_start=True)

    for score, expected in ((95, "A"), (75, "B"), (20, "C")):
        out_ctx: dict = {}
        run_flow(
            {"id": "t_dag_if", "name": "Test", "variables": {"score": score}, "pipeline": dag_pipeline},
            run_id=f"run_dag_{score}",
            out_context=out_ctx,
        )
        assert out_ctx.get("grade") == expected

    # 2. Inline nested if/else inside LOGIC__loop
    loop_tree = [
        {
            "type": "loop",
            "over": "{{ items }}",
            "as_var": "val",
            "steps": [
                {
                    "type": "if_else",
                    "branches": [
                        {
                            "label": "IF",
                            "condition": {"mode": "visual", "logic": "AND", "conditions": [{"field": "val", "operator": "gte", "value": "10"}]},
                            "steps": [{"type": "template", "template": "BIG:{{ val }}", "output_as": "tag"}],
                        },
                        {
                            "label": "ELSE IF",
                            "condition": {"mode": "visual", "logic": "AND", "conditions": [{"field": "val", "operator": "gte", "value": "5"}]},
                            "steps": [{"type": "template", "template": "MID:{{ val }}", "output_as": "tag"}],
                        },
                    ],
                    "else_steps": [{"type": "template", "template": "LOW:{{ val }}", "output_as": "tag"}],
                }
            ],
        }
    ]
    loop_pipe = tree_to_pipeline(loop_tree, include_start=True)
    # Run directly via handler to verify return values from each iteration
    from hecos.modules.flows.core_logic.engine.logic_handlers import _handle_loop
    loop_step = next(s for s in loop_pipe if s["action"] == "LOGIC__loop")
    results = _handle_loop(loop_step, {"items": [1, 7, 15]}, "run_loop_if", lambda *a, **kw: None)
    assert results == ["LOW:1", "MID:7", "BIG:15"]


def test_raw_node_preservation_for_unknown_and_multi_parent():
    pipeline = [
        {"id": "control__start_1", "action": "CONTROL__start", "params": {}},
        {"id": "exotic_1", "action": "LOGIC__wait_until", "params": {"wait_type": "time", "until_time": "08:00"}, "depends_on": ["control__start_1"]},
        {"id": "a_1", "action": "LOGIC__set_variable", "params": {"name": "x", "value": "1"}, "depends_on": ["control__start_1"]},
        {"id": "join_1", "action": "LOGIC__abort", "params": {"reason": "done"}, "depends_on": ["exotic_1", "a_1"]},
    ]
    tree, has_unsupported = pipeline_to_tree(pipeline)
    assert has_unsupported is True
    raw_ids = {b["id"] for b in tree if b["type"] == "raw_node"}
    assert "exotic_1" in raw_ids
    assert "join_1" in raw_ids

    rebuilt = tree_to_pipeline(tree, include_start=True)
    rebuilt_by_id = {s["id"]: s for s in rebuilt}
    assert "exotic_1" in rebuilt_by_id
    assert rebuilt_by_id["exotic_1"]["action"] == "LOGIC__wait_until"
    assert rebuilt_by_id["join_1"]["depends_on"] == ["exotic_1", "a_1"]


def test_existing_scifi_flow_parses_cleanly_if_present():
    from hecos.modules.flows.core_logic import storage
    fl = storage.get_flow("scifi_command_bridge_protocol")
    if not fl:
        pytest.skip("scifi_command_bridge_protocol not present in workspace")
    tree, _ = pipeline_to_tree(fl.get("pipeline") or [])
    assert isinstance(tree, list) and len(tree) >= 1

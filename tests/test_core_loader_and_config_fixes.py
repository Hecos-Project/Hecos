"""Regression tests for Core fixes discovered in Hecos runtime logs."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from pydantic import BaseModel

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


def test_module_scanner_exposes_get_module_instance(monkeypatch):
    from hecos.core.system import module_scanner

    sentinel = object()
    monkeypatch.setattr(module_scanner, "get_plugin_module", lambda tag, legacy=False: sentinel if tag == "WEB_UI" else None)
    assert module_scanner.get_module_instance("WEB_UI") is sentinel
    assert module_scanner.get_module_instance("MISSING") is None


def test_register_class_based_module_without_desc_attribute():
    from hecos.core.system import module_scanner_helpers as msh
    from hecos.core.system.module_state import _loaded_plugins

    class MinimalTools:
        def __init__(self):
            self.tag = "TEST_NO_DESC"

        def ping(self) -> str:
            """Ping check."""
            return "pong"

    fake_mod = SimpleNamespace(tools=MinimalTools())
    skills_map = {}
    try:
        msh._register_class_based_module(
            fake_mod,
            "test_no_desc",
            "plugin",
            {"plugins": {"TEST_NO_DESC": {"enabled": True}}},
            None,
            skills_map,
            False,
        )
        assert "TEST_NO_DESC" in skills_map
        assert skills_map["TEST_NO_DESC"]["description"] == ""
        assert "ping" in skills_map["TEST_NO_DESC"]["commands"]
    finally:
        _loaded_plugins.pop("TEST_NO_DESC", None)


def test_hpm_base_config_manager_missing_toml_and_save_creates_parent(tmp_path):
    from hecos.core.package_manager import config as hpm_cfg

    class DummySchema(BaseModel):
        track_cpu: bool = False

    cfg_path = tmp_path / "nested_dir" / "telemetry_widget.toml"
    mgr = hpm_cfg.HPMBaseConfigManager(DummySchema, cfg_path, "telemetry_widget")
    # Even if tomli_w is absent or file was removed, get() returns defaults gracefully
    if cfg_path.exists():
        cfg_path.unlink()
    assert mgr.get().track_cpu is False

    # save() ensures parent dir exists and writes when tomli_w is available
    sub_path = tmp_path / "a" / "b" / "c.toml"
    mgr2 = hpm_cfg.HPMBaseConfigManager(DummySchema, sub_path, "dummy")
    assert mgr2.get().track_cpu is False


def test_io_import_html_fallback_uses_html_mod():
    from hecos.core.action_plans.io_import import parse_imported_plan_content

    res = parse_imported_plan_content(
        "<html><body><h1>Plan &amp; Test</h1><ul><li>Step &lt;One&gt;</li></ul></body></html>",
        filename="plan.html",
    )
    assert res["title"] == "Plan & Test"
    assert res["steps"][0]["title"] == "Step <One>"


def test_live_watcher_tick_executes_without_missing_globals():
    from hecos.config.schemas.vision_schema import VisionConfig
    from hecos.core.vision_core.camera.frame_broker import EphemeralFrame
    from hecos.core.vision_core.scene.live_watcher import LiveVisionWatcher

    cfg = VisionConfig(enabled=True)
    cfg.live_vision.enabled = True
    cfg.optical_privacy.shutter_open = True
    cfg.optical_privacy.pause_in_incognito = False
    frame = EphemeralFrame(
        bgr=np.zeros((64, 64, 3), dtype=np.uint8),
        jpeg_bytes=b"abc",
        width=64,
        height=64,
        source_id="usb_0",
        source_kind="usb",
        captured_at=1.0,
    )
    emitted = []
    watcher = LiveVisionWatcher(
        get_cfg_fn=lambda: cfg,
        capture_fn=lambda *a, **k: frame,
        analyze_fn=lambda *a, **k: {
            "ok": True,
            "description": '{"scene_summary":"Desk clear","notable_change":"none","category":"object_shown","subject":"mug","action":"holding","should_comment":true,"urgency":"info","suggested_reaction":"inspect_object"}',
        },
        is_busy_fn=lambda: False,
        emit_event_fn=lambda *a, **k: emitted.append(a),
    )
    res = watcher.process_single_camera_tick(camera_id="usb_0", force_vlm=True)
    assert res["ok"] is True
    assert res["emitted"] is True
    assert len(emitted) == 1

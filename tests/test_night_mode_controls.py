import sys
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.core.commands.executor import CommandExecutor
from hecos.core.commands.registry import get_registry
from hecos.core.processing.tool_invoker import execute_system_tool
from hecos.core.proactive.config.schema import CompanionConfig, ContextGuardsConfig, RuleConfig
from hecos.core.proactive.engine import apply_night_mode_action, get_proactive_engine
from hecos.core.proactive.policy import (
    PolicyEvaluator,
    get_night_mode_override,
    set_night_mode_override,
)
from hecos.core.system.module_tool_schemas import _build_builtin_night_mode_tool


def _sample_cfg() -> CompanionConfig:
    return CompanionConfig(
        enabled=True,
        session_paused=False,
        context_guards=ContextGuardsConfig(
            quiet_hours_enabled=True,
            quiet_hours_start="21:30",
            quiet_hours_end="08:00",
            allow_critical_during_quiet_hours=True,
        ),
        rules={
            "net.connectivity.lost": RuleConfig(
                enabled=True,
                severity="info",
                cooldown_sec=0,
                channels=["webui_chat", "voice_tts"],
            )
        },
    )


def test_temporary_night_mode_override_controls_policy_without_disk_write():
    evaluator = PolicyEvaluator()
    cfg = _sample_cfg()
    night_dt = datetime(2026, 12, 18, 2, 0, 0)   # 02:00 AM -> inside 21:30-08:00
    day_dt = datetime(2026, 12, 18, 14, 0, 0)    # 02:00 PM -> outside quiet hours
    ev = {"type": "net.connectivity.lost", "severity": "info"}

    try:
        set_night_mode_override(None)
        d_default_night = evaluator.evaluate(ev, cfg, now_dt=night_dt, ignore_cooldowns=True)
        assert d_default_night.quiet_hours_active is True
        assert d_default_night.voice_muted_by_quiet_hours is True
        assert "voice_tts" not in d_default_night.effective_channels

        # Temporarily turn OFF Night Mode -> voice_tts stays active even at 02:00 AM
        set_night_mode_override(False, duration_minutes=60)
        d_off = evaluator.evaluate(ev, cfg, now_dt=night_dt, ignore_cooldowns=True)
        assert d_off.quiet_hours_active is False
        assert d_off.voice_muted_by_quiet_hours is False
        assert "voice_tts" in d_off.effective_channels
        assert cfg.context_guards.quiet_hours_enabled is True  # Saved config untouched

        # Temporarily force ON Night Mode during daytime -> mutes voice_tts at 14:00
        set_night_mode_override(True, duration_minutes=10)
        d_on = evaluator.evaluate(ev, cfg, now_dt=day_dt, ignore_cooldowns=True)
        assert d_on.quiet_hours_active is True
        assert d_on.voice_muted_by_quiet_hours is True
        assert "voice_tts" not in d_on.effective_channels

        # Expired override automatically clears back to schedule
        with patch("hecos.core.proactive.policy.time.time", return_value=time.time() + 999999):
            ov = get_night_mode_override()
            assert ov["enabled"] is None
            assert ov["mode"] is None
    finally:
        set_night_mode_override(None)


def test_slash_command_nightmode_and_llm_tool():
    cfg = _sample_cfg()
    eng = get_proactive_engine()
    try:
        set_night_mode_override(None)
        reg = get_registry(config={"language": "en"})
        reg.load(config={"language": "en"})
        exe = CommandExecutor()

        with patch("hecos.core.proactive.engine.load_companion_config", return_value=cfg):
            res_off = exe.execute("/nightmode off 90", config={"language": "en"})
            assert res_off["ok"] is True
            assert "OFF" in res_off["output"]
            assert get_night_mode_override()["mode"] == "off"
            assert eng.get_status()["quiet_hours_override"] == "off"
            assert eng.get_status()["quiet_hours_active"] is False

            res_space = exe.execute("/night mode on", config={"language": "en"})
            assert res_space["ok"] is True
            assert "ON" in res_space["output"]
            assert get_night_mode_override()["mode"] == "on"
            assert eng.get_status()["quiet_hours_active"] is True

            res_status = exe.execute("/nightmode status", config={"language": "en"})
            assert res_status["ok"] is True
            assert "MANUAL" not in res_status["output"] or "ON" in res_status["output"]

            # LLM tool SYSTEM__night_mode resets override back to schedule
            schema = _build_builtin_night_mode_tool()
            assert schema["function"]["name"] == "SYSTEM__night_mode"
            out_reset = execute_system_tool("night_mode", {"action": "reset"}, "call_nm_1", {})
            assert out_reset is not None and "override cleared" in out_reset.lower()
            assert get_night_mode_override()["mode"] is None

            out_off = apply_night_mode_action("disattiva", duration_minutes=45)
            assert "OFF" in out_off and "45m" in out_off
    finally:
        set_night_mode_override(None)

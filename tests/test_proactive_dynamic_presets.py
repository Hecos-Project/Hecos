"""
End-to-end tests for Dynamic Proactive Events, Companion Preset Packs
(including Senior Care / Elderly Assistance), Privacy-Sanitized Import/Export,
Whitelisted Context Actions, Dynamic Temporal Scheduler, and Global Preset
Manager cascade (`SoulCompanion.companion_preset_id`).
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import pytest
from pydantic import ValidationError

from hecos.core.events import bus as event_bus
from hecos.core.global_presets.schema import SoulCompanion, SoulProfile
from hecos.core.proactive.config.schema import CompanionConfig, FailoverPrivacyConfig, RuleConfig
from hecos.core.proactive.engine import ProactiveEngine
from hecos.core.proactive.events import (
    ProactiveEventDefinition,
    UsefulContactEntry,
    get_merged_event_catalog,
)
from hecos.core.proactive.events_catalog import (
    EVT_CARE_MORNING_BRIEFING,
    EVT_CARE_USEFUL_NUMBERS,
)
from hecos.core.proactive.journal import ProactiveJournal
from hecos.core.proactive.presets import (
    apply_preset_to_config,
    build_builtin_companion_presets,
    delete_companion_preset,
    export_companion_pack,
    get_companion_preset,
    import_companion_pack,
    list_companion_presets,
    save_companion_preset,
)
from hecos.core.proactive.triggers import DynamicTriggerScheduler


def test_dynamic_event_whitelist_blocks_untrusted_context_actions():
    ev = ProactiveEventDefinition(
        id="care.custom.check",
        category="care",
        label_en="Custom Care Check",
        trigger_type="daily_time",
        trigger_config={"time": "10:15"},
        context_action="targeted_web_search",
        action_params={"query": "weather {user_city}"},
    )
    assert ev.id == "care.custom.check"
    assert ev.context_action == "targeted_web_search"

    # Untrusted / shell-like action MUST be rejected by Pydantic Literal whitelist
    with pytest.raises(ValidationError):
        ProactiveEventDefinition(
            id="bad.exec",
            label_en="Bad",
            context_action="shell_exec",  # type: ignore[arg-type]
        )


def test_builtin_starter_presets_and_senior_care_pack(tmp_path):
    packs = list_companion_presets(presets_dir=str(tmp_path))
    ids = [p.id for p in packs]
    assert "hecos_default" in ids
    assert "senior_care_guardian" in ids
    assert "cyber_sentinel" in ids
    assert "wellbeing_focus" in ids
    assert "minimal_essential" in ids

    senior = get_companion_preset("senior_care_guardian", presets_dir=str(tmp_path))
    assert senior is not None
    assert senior.autonomy_profile == "synergy"
    assert any(c.phone == "112" and c.is_public_emergency for c in senior.useful_contacts)
    assert "care.senior.pharmacy_lookup" in senior.custom_events
    assert senior.rules[EVT_CARE_USEFUL_NUMBERS].enabled is True

    # Applying Senior Care preset preserves user's privacy failover lock & LAN trusted MACs
    base = CompanionConfig(
        failover=FailoverPrivacyConfig(cloud_failover_unlocked=False, allow_local_to_cloud_failover=False),
    )
    base.network_watchdog.trusted_macs = ["aa:bb:cc:dd:ee:ff"]
    applied = apply_preset_to_config(base, senior, preserve_privacy_and_hw=True)
    assert applied.active_companion_preset == "senior_care_guardian"
    assert applied.autonomy_profile == "synergy"
    assert applied.failover.cloud_failover_unlocked is False
    assert applied.network_watchdog.trusted_macs == ["aa:bb:cc:dd:ee:ff"]
    merged_cat = get_merged_event_catalog(applied.custom_events)
    assert "care.senior.pharmacy_lookup" in merged_cat


def test_export_privacy_sanitizer_and_safe_import_collision(tmp_path):
    senior = build_builtin_companion_presets()["senior_care_guardian"].model_copy(deep=True)
    # Fill a personal caregiver phone number
    for c in senior.useful_contacts:
        if not c.is_public_emergency and "Family / Primary" in c.role:
            c.name = "Marco Rossi"
            c.phone = "+39 333 1234567"

    # 1. Privacy export (default): strips personal phone numbers, keeps public 112/118 & role labels
    sanitized = export_companion_pack(senior, strip_personal_phones=True)
    assert sanitized["format"] == "hecos-companion-pack"
    assert "failover" not in sanitized
    assert "trusted_macs" not in sanitized
    fam = [c for c in sanitized["useful_contacts"] if "Family / Primary" in c["role"]][0]
    pub = [c for c in sanitized["useful_contacts"] if c["phone"] == "112"][0]
    assert fam["phone"] == ""
    assert pub["is_public_emergency"] is True

    # 2. Full family-transfer export: keeps personal phone numbers intact
    full_exp = export_companion_pack(senior, strip_personal_phones=False)
    fam_full = [c for c in full_exp["useful_contacts"] if "Family / Primary" in c["role"]][0]
    assert fam_full["phone"] == "+39 333 1234567"

    # 3. Importing a pack whose ID collides with built-in never overwrites the built-in
    imported = import_companion_pack(full_exp, overwrite=False, presets_dir=str(tmp_path))
    assert imported.id != "senior_care_guardian"
    assert imported.id.startswith("senior_care_guardian_")
    assert imported.is_builtin is False

    # 4. Custom preset can be deleted cleanly
    ok, outcome = delete_companion_preset(imported.id, presets_dir=str(tmp_path))
    assert ok is True and outcome == "deleted"


def test_global_preset_cascade_switches_companion_preset_and_runs_actions(tmp_path):
    soul = SoulProfile(
        companion=SoulCompanion(
            proactive_enabled=True,
            companion_preset_id="senior_care_guardian",
        )
    )
    assert soul.companion.companion_preset_id == "senior_care_guardian"

    eng = ProactiveEngine()
    eng._journal = ProactiveJournal(db_path=str(tmp_path / "j.db"))

    # Base Hub config has hecos_default (where useful_numbers is disabled & contacts empty),
    # while active Global Preset selects `senior_care_guardian`!
    base_cfg = CompanionConfig(active_companion_preset="hecos_default", default_style_mode="template_fast", language="it")
    ev_contacts = event_bus.build_event_envelope(EVT_CARE_USEFUL_NUMBERS, {}, severity="important")

    with patch("hecos.modules.web_ui.server.get_state_manager", return_value=None):
        res = eng.process_event(
            ev_contacts,
            cfg_override=base_cfg,
            active_preset_override={"_preset_id": "urania_nonno", "companion_preset_id": "senior_care_guardian"},
            ignore_cooldowns=True,
            ignore_quiet_hours=True,
            dry_run=True,
        )

    assert res["ok"] is True
    assert res["delivered"] is True
    text_out = res["event"]["text"]
    assert "112" in text_out
    assert "Emergenze" in text_out or "Numeri Utili" in text_out

    # Test targeted_web_search context action with mocked search_fn
    ev_weather = event_bus.build_event_envelope(EVT_CARE_MORNING_BRIEFING, {}, severity="info")
    with patch("hecos.modules.web_ui.server.get_state_manager", return_value=None):
        res_web = eng.process_event(
            ev_weather,
            cfg_override=base_cfg,
            active_preset_override={"_preset_id": "urania_nonno", "companion_preset_id": "senior_care_guardian"},
            ignore_cooldowns=True,
            ignore_quiet_hours=True,
            dry_run=True,
            force_offline=False,
            ollama_probe_fn=None,
            llm_generate_fn=lambda *a, **k: "",
            search_fn=lambda q, n: "Sunny 21C in Rome, clear sky all afternoon.",
        )
    assert res_web["ok"] is True
    assert res_web["delivered"] is True
    assert "Sunny 21C" in res_web["event"]["text"]


def test_dynamic_scheduler_daily_interval_and_inactivity():
    emitted = []

    def _fake_emit(topic, payload=None, **kwargs):
        emitted.append((topic, payload or {}, kwargs))

    sched = DynamicTriggerScheduler(poll_interval_sec=10.0, emit_fn=_fake_emit)

    custom_ev_daily = ProactiveEventDefinition(
        id="care.test.daily_pill",
        category="care",
        label_en="Daily Pill",
        trigger_type="daily_time",
        trigger_config={"time": "09:00"},
        default_enabled=True,
    )
    custom_ev_idle = ProactiveEventDefinition(
        id="care.test.idle_watch",
        category="care",
        label_en="Idle Watch",
        trigger_type="inactivity",
        trigger_config={"inactivity_minutes": 60, "active_start": "08:00", "active_end": "21:00"},
        default_enabled=True,
    )
    cfg = CompanionConfig(
        enabled=True,
        custom_events={custom_ev_daily.id: custom_ev_daily, custom_ev_idle.id: custom_ev_idle},
        rules={
            custom_ev_daily.id: RuleConfig(enabled=True, severity="important", channels=["webui_chat"]),
            custom_ev_idle.id: RuleConfig(enabled=True, severity="important", channels=["webui_chat"]),
        },
    )

    # Simulate user activity at t=1000.0
    sched._last_user_activity_ts = 1000.0

    with patch("hecos.core.proactive.triggers.scheduler_sensor.load_companion_config", return_value=cfg), \
         patch("hecos.core.proactive.triggers.scheduler_sensor.resolve_effective_companion_config", return_value=(cfg, "test")):
        # At 09:00 and idle 10m -> daily_time fires once, inactivity does NOT
        n1 = sched.tick(now_dt=datetime(2026, 12, 10, 9, 0), now_mono=1600.0)
        assert n1 == 1
        assert emitted[-1][0] == "care.test.daily_pill"

        # Same day 09:01 -> daily_time must NOT double-fire
        n2 = sched.tick(now_dt=datetime(2026, 12, 10, 9, 1), now_mono=1660.0)
        assert n2 == 0

        # At 10:30 (idle 90m > 60m) -> inactivity fires!
        n3 = sched.tick(now_dt=datetime(2026, 12, 10, 10, 30), now_mono=6400.0)
        assert n3 == 1
        assert emitted[-1][0] == "care.test.idle_watch"


def test_webui_companion_presets_and_custom_events_routes():
    from flask import Flask
    from flask_login import LoginManager

    from hecos.core.proactive.config.store import load_companion_config, save_companion_config
    from hecos.modules.web_ui.extensions.companion.main import init_routes

    app = Flask(__name__)
    app.secret_key = "test-cmp-presets"
    app.config["LOGIN_DISABLED"] = True
    LoginManager().init_app(app)

    orig_cfg = load_companion_config(force_reload=True)
    created_preset_id = None
    try:
        with patch("hecos.modules.web_ui.extensions.companion.main.start_proactive"):
            init_routes(app)

        client = app.test_client()

        # 1. List presets
        r_list = client.get("/api/ext/companion/presets")
        assert r_list.status_code == 200
        ids = [p["id"] for p in r_list.get_json()["presets"]]
        assert "senior_care_guardian" in ids

        # 2. Apply Senior Care preset
        r_apply = client.post("/api/ext/companion/presets/apply", json={"preset_id": "senior_care_guardian"})
        assert r_apply.status_code == 200
        d_apply = r_apply.get_json()
        assert d_apply["config"]["active_companion_preset"] == "senior_care_guardian"
        assert "care.senior.pharmacy_lookup" in d_apply["catalog"]

        # 3. Create custom dynamic event via POST /api/ext/companion/events
        r_ev = client.post(
            "/api/ext/companion/events",
            json={
                "event": {
                    "id": "care.test.water_evening",
                    "category": "care",
                    "severity": "info",
                    "label_en": "Evening Herbal Tea Check",
                    "trigger_type": "daily_time",
                    "trigger_config": {"time": "19:30"},
                    "context_action": "interactive_question",
                    "action_params": {"question_hint": "Offer a relaxing tea reminder."},
                }
            },
        )
        assert r_ev.status_code == 200
        assert "care.test.water_evening" in r_ev.get_json()["catalog"]

        # 4. Export sanitized pack & re-import
        r_exp = client.get("/api/ext/companion/presets/__current__/export?strip_phones=1")
        assert r_exp.status_code == 200
        pack_json = r_exp.get_json()["pack"]
        assert "care.test.water_evening" in pack_json["custom_events"]

        r_imp = client.post(
            "/api/ext/companion/presets/import",
            json={"pack": pack_json, "overwrite": False, "apply_now": False},
        )
        assert r_imp.status_code == 200
        created_preset_id = r_imp.get_json()["imported_preset"]["id"]

        # 5. Delete custom event
        r_del_ev = client.delete("/api/ext/companion/events/care.test.water_evening")
        assert r_del_ev.status_code == 200
        assert "care.test.water_evening" not in r_del_ev.get_json()["catalog"]

        # 6. Verify new static assets load with HTTP 200
        for asset in (
            "/ext/companion/static/js/hub/hub_presets.js",
            "/ext/companion/static/js/hub/hub_event_editor.js",
            "/ext/companion/static/js/companion_preset_hook.js",
        ):
            assert client.get(asset).status_code == 200, asset
    finally:
        if created_preset_id:
            delete_companion_preset(created_preset_id)
        save_companion_config(orig_cfg)

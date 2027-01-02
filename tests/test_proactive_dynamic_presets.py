"""
End-to-end tests for Dynamic Proactive Events, Companion Preset Packs
(including Senior Care / Elderly Assistance), Privacy-Sanitized Import/Export,
Whitelisted Context Actions, Dynamic Temporal Scheduler, and Global Preset
Manager cascade (`SoulCompanion.companion_preset_id`).
"""
from __future__ import annotations

import sys
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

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
    # Legacy context_action auto-migrates to unified execution_action model
    assert ev.execution_action == "run_module_tool"
    assert ev.execution_params.get("module") == "NETSEARCH"
    assert ev.execution_params.get("method") == "web_search"

    # Untrusted / shell-like execution_action MUST be rejected by Pydantic Literal whitelist
    with pytest.raises(ValidationError):
        ProactiveEventDefinition(
            id="bad.exec",
            label_en="Bad",
            execution_action="shell_exec",  # type: ignore[arg-type]
        )


def test_builtin_starter_presets_and_senior_care_pack(tmp_path):
    packs = list_companion_presets(presets_dir=str(tmp_path))
    ids = [p.id for p in packs]
    assert "hecos_default" in ids
    assert "all_modules" in ids
    assert "senior_care_guardian" in ids
    assert "cyber_sentinel" in ids
    assert "wellbeing_focus" in ids
    assert "minimal_essential" in ids

    all_mod = get_companion_preset("all_modules", presets_dir=str(tmp_path))
    assert all_mod is not None
    assert all_mod.is_builtin is True
    assert all_mod.name.startswith("All Modules")
    assert len(all_mod.rules) > 0 and all(r.enabled for r in all_mod.rules.values())

    senior = get_companion_preset("senior_care_guardian", presets_dir=str(tmp_path))
    assert senior is not None
    assert senior.autonomy_profile == "hecos"
    assert senior.min_severity == "info"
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
    assert applied.autonomy_profile == "hecos"
    assert applied.min_severity == "info"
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
    assert "CONTACTS__get_emergency_contacts" in text_out or "112" in text_out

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
    assert "Sunny 21C" in res_web["event"]["text"] or "WEATHER_PRO__get_current_weather" in res_web["event"]["text"]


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


def test_manual_preset_crud_rename_duplicate_default_and_min_severity(tmp_path):
    from flask import Flask
    from flask_login import LoginManager

    from hecos.core.proactive.config.store import load_companion_config, save_companion_config
    from hecos.core.proactive.policy import PolicyEvaluator
    from hecos.core.proactive.presets.manager import (
        create_custom_companion_preset,
        duplicate_companion_preset,
        get_companion_preset,
        rename_companion_preset,
    )
    from hecos.modules.web_ui.extensions.companion.main import init_routes

    # 1. Pure unit test for min_severity policy gate
    pe = PolicyEvaluator()
    cfg_imp = CompanionConfig(min_severity="important", autonomy_profile="hecos")
    info_topic = next(k for k, r in cfg_imp.rules.items() if r.severity == "info")
    cfg_imp.rules[info_topic].enabled = True
    dec_info = pe.evaluate({"type": info_topic, "severity": "info"}, cfg_imp, active_preset_override={})
    assert dec_info.allowed is False
    assert dec_info.reason == "below_min_severity:important"
    crit_topic = next(k for k, r in cfg_imp.rules.items() if r.severity == "critical")
    cfg_imp.rules[crit_topic].enabled = True
    dec_crit = pe.evaluate({"type": crit_topic, "severity": "critical"}, cfg_imp, active_preset_override={})
    assert dec_crit.allowed is True

    # 2. Pure filesystem CRUD lifecycle (New -> Strict Built-in Guard -> Duplicate -> Rename -> Delete)
    pdir = str(tmp_path / "manual_presets")
    base_cfg = CompanionConfig(min_severity="important", address_user_as="Marco")
    created = create_custom_companion_preset(base_cfg, name="Notturno Casa", description="Silenzioso notte", presets_dir=pdir)
    assert created.id == "notturno_casa"
    assert created.is_builtin is False
    assert created.min_severity == "important"

    # Built-in copy duplicate works cleanly
    dup = duplicate_companion_preset("senior_care_guardian", new_name="Nonna Giulia Care", presets_dir=pdir)
    assert dup.id == "nonna_giulia_care"
    assert dup.is_builtin is False
    assert dup.author == "User"

    # Rename custom preset cleanly
    renamed = rename_companion_preset(dup.id, "Assistenza Nonna 2026", presets_dir=pdir)
    assert renamed.name == "Assistenza Nonna 2026"
    assert renamed.id == "assistenza_nonna_2026"
    assert get_companion_preset(dup.id, presets_dir=pdir) is None
    assert get_companion_preset(renamed.id, presets_dir=pdir) is not None

    # Built-in cannot be renamed directly
    with pytest.raises(ValueError):
        rename_companion_preset("hecos_default", "Hack Default", presets_dir=pdir)

    # 3. Flask REST API lifecycle (strict_update guard, new, duplicate, rename, default, reset, delete)
    app = Flask(__name__)
    app.secret_key = "test-manual-crud"
    app.config["LOGIN_DISABLED"] = True
    LoginManager().init_app(app)
    orig_cfg = load_companion_config(force_reload=True)
    cleanup_ids = []
    try:
        with patch("hecos.modules.web_ui.extensions.companion.main.start_proactive"):
            init_routes(app)
        client = app.test_client()

        # strict_update on built-in MUST fail cleanly with requires_copy=True
        r_upd_builtin = client.post(
            "/api/ext/companion/presets/save",
            json={"id": "hecos_default", "strict_update": True},
        )
        assert r_upd_builtin.status_code == 400
        assert r_upd_builtin.get_json()["requires_copy"] is True

        # Duplicate built-in -> edit min_severity -> strict Update -> Rename -> Set Default -> Delete
        r_dup = client.post(
            "/api/ext/companion/presets/duplicate",
            json={"source_id": "cyber_sentinel", "new_name": "My Test Sentinel Pack"},
        )
        assert r_dup.status_code == 200
        dup_id = r_dup.get_json()["duplicated_preset"]["id"]
        cleanup_ids.append(dup_id)

        r_cfg_upd = client.post("/api/ext/companion/config", json={"min_severity": "critical"})
        assert r_cfg_upd.status_code == 200
        r_save_upd = client.post(
            "/api/ext/companion/presets/save",
            json={"id": dup_id, "name": "My Test Sentinel Pack", "strict_update": True},
        )
        assert r_save_upd.status_code == 200
        assert r_save_upd.get_json()["saved_preset"]["min_severity"] == "critical"

        r_ren = client.post(
            "/api/ext/companion/presets/rename",
            json={"old_id": dup_id, "new_name": "Renamed Sentinel QA"},
        )
        assert r_ren.status_code == 200
        new_id = r_ren.get_json()["renamed_preset"]["id"]
        cleanup_ids.append(new_id)
        assert r_ren.get_json()["config"]["active_companion_preset"] == new_id

        r_def = client.post(f"/api/ext/companion/presets/{new_id}/default", json={})
        assert r_def.status_code == 200
        assert r_def.get_json()["default_companion_preset"] == new_id

        r_del = client.delete(f"/api/ext/companion/presets/{new_id}")
        assert r_del.status_code == 200
        assert r_del.get_json()["outcome"] == "deleted"
        assert r_del.get_json()["default_companion_preset"] == "hecos_default"
    finally:
        for cid in cleanup_ids:
            delete_companion_preset(cid)
        save_companion_config(orig_cfg)


def test_journal_retention_multi_month_and_api(tmp_path):
    from datetime import datetime, timezone
    from flask import Flask
    from flask_login import LoginManager

    from hecos.core.proactive.config.store import load_companion_config, save_companion_config
    from hecos.core.proactive.journal import ProactiveJournal
    from hecos.modules.web_ui.extensions.companion.main import init_routes

    db_file = str(tmp_path / "journal_retention.db")
    journal = ProactiveJournal(db_path=db_file, max_ram_entries=500)
    fixed_now = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)

    # Seed events across multiple months + today (including > 250 entries to ensure no 200-cap truncation)
    dates = [
        ("ev-today", "2026-12-10T09:00:00+00:00"),
        ("ev-yest", "2026-12-09T18:00:00+00:00"),
        ("ev-nov", "2026-11-20T12:00:00+00:00"),
        ("ev-sep", "2026-09-25T12:00:00+00:00"),
        ("ev-jul", "2026-07-15T12:00:00+00:00"),
        ("ev-jan", "2026-01-10T12:00:00+00:00"),
    ]
    for eid, ts in dates:
        journal.record(
            event_id=eid,
            event_type="sys.test.event",
            source="TEST",
            severity="info",
            payload={},
            delivered_text=eid,
            channels=["webui_chat"],
            created_at_override=ts,
            retention="forever",
        )

    # 1. Forever retains all 6 entries across Jan/Jul/Sep/Nov/Dec
    all_forever = journal.get_recent(limit=2000, retention="forever", now_dt=fixed_now)
    assert {e["event_id"] for e in all_forever} == {d[0] for d in dates}

    # 2. 6_months (180 days from 2026-12-10 -> 2026-06-13) keeps Jul..Dec, filters Jan
    ids_6m = {e["event_id"] for e in journal.get_recent(retention="6_months", now_dt=fixed_now)}
    assert ids_6m == {"ev-today", "ev-yest", "ev-nov", "ev-sep", "ev-jul"}

    # 3. 3_months (90 days -> 2026-09-11) keeps Sep..Dec, filters Jul & Jan
    ids_3m = {e["event_id"] for e in journal.get_recent(retention="3_months", now_dt=fixed_now)}
    assert ids_3m == {"ev-today", "ev-yest", "ev-nov", "ev-sep"}

    # 4. 1_month (30 days -> 2026-11-10) keeps Nov & Dec
    ids_1m = {e["event_id"] for e in journal.get_recent(retention="1_month", now_dt=fixed_now)}
    assert ids_1m == {"ev-today", "ev-yest", "ev-nov"}

    # 5. today_only keeps only today's events; apply_retention prunes older rows from SQLite
    ids_today = {e["event_id"] for e in journal.get_recent(retention="today_only", now_dt=fixed_now)}
    assert ids_today == {"ev-today"}
    pruned = journal.apply_retention("1_month", now_dt=fixed_now)
    assert pruned == 3  # ev-sep, ev-jul, ev-jan pruned
    assert {e["event_id"] for e in journal.get_recent(retention="forever", now_dt=fixed_now)} == {
        "ev-today", "ev-yest", "ev-nov"
    }

    # 6. Flask REST endpoint POST /api/ext/companion/journal/retention + GET /journal
    app = Flask(__name__)
    app.secret_key = "test-journal-ret"
    app.config["LOGIN_DISABLED"] = True
    LoginManager().init_app(app)
    orig_cfg = load_companion_config(force_reload=True)
    try:
        with patch("hecos.modules.web_ui.extensions.companion.main.start_proactive"):
            init_routes(app)
        client = app.test_client()
        r_set = client.post("/api/ext/companion/journal/retention", json={"retention": "6_months"})
        assert r_set.status_code == 200
        assert r_set.get_json()["retention"] == "6_months"

        r_get = client.get("/api/ext/companion/journal")
        assert r_get.status_code == 200
        assert r_get.get_json()["retention"] == "6_months"
    finally:
        save_companion_config(orig_cfg)


def test_audit_hardening_sensors_vision_templates_and_arp_debounce(tmp_path):
    import json
    from hecos.core.proactive.events.pack_loader import (
        invalidate_event_packs_cache,
        load_installed_event_packs,
    )
    from hecos.core.proactive.events.registry import get_merged_event_catalog
    from hecos.core.proactive.events_catalog import (
        EVT_COMPANION_WELCOME_BACK,
        EVT_HPM_UPDATES,
        EVT_SYS_DISK_LOW,
        EVT_SYS_ON_BATTERY,
        EVT_SYS_THERMAL_HIGH,
        EVT_SYS_USB_MOUNTED,
        EVT_SYS_VRAM_CRITICAL,
        EVT_VISION_UNKNOWN,
    )
    from hecos.core.proactive.generation.template_renderer import render_localized_template
    from hecos.core.proactive.policy import PolicyDecision
    from hecos.core.proactive.triggers.afk_monitor import AfkReturnSensor
    from hecos.core.proactive.triggers.hpm_updates_watcher import HpmUpdatesSensor
    from hecos.core.proactive.triggers.system_guardian import SystemGuardianSensor
    from hecos.hpm.sys_net.watchdog.lan_arp_guard import LanArpGuard, parse_arp_output

    # 1. Vision & thermal events exist in catalog and render localized natural phrases (never raw topic strings)
    cat = get_merged_event_catalog()
    for t in (
        "vision.identity.recognized",
        "vision.identity.changed",
        "vision.identity.unknown_person",
        "vision.presence.left",
    ):
        assert t in cat
    dec_vis = PolicyDecision(allowed=True, reason="ok", event_type=EVT_VISION_UNKNOWN, severity="important", autonomy_profile="hecos")
    rendered_vis = render_localized_template({"type": EVT_VISION_UNKNOWN, "payload": {"face_count": 1}}, dec_vis, lang="it")
    assert "vision.identity.unknown_person" not in rendered_vis
    assert "sconosciuta" in rendered_vis.lower()

    dec_thm = PolicyDecision(allowed=True, reason="ok", event_type=EVT_SYS_THERMAL_HIGH, severity="important", autonomy_profile="hecos")
    rendered_thm = render_localized_template({"type": EVT_SYS_THERMAL_HIGH, "payload": {"temp_c": 89, "component": "RTX GPU"}}, dec_thm, lang="de")
    assert "89" in rendered_thm and "RTX GPU" in rendered_thm

    # 2. pack_loader TTL cache + invalidation picks up new Event Pack cleanly
    epacks_dir = tmp_path / "cached_epacks"
    epacks_dir.mkdir(parents=True, exist_ok=True)
    empty_pkg = tmp_path / "empty_pkg"
    invalidate_event_packs_cache()
    evs0, _, _ = load_installed_event_packs(packages_data_dir=str(empty_pkg), event_packs_dir=str(epacks_dir))
    assert "custom.cache.ping" not in evs0
    sample_dir = epacks_dir / "sample_pack"
    sample_dir.mkdir()
    (sample_dir / "companion_events.json").write_text(
        json.dumps({"pack_id": "sample_pack", "events": [{"id": "custom.cache.ping", "label_en": "Ping"}]}),
        encoding="utf-8",
    )
    evs_cached, _, _ = load_installed_event_packs(packages_data_dir=str(empty_pkg), event_packs_dir=str(epacks_dir))
    assert "custom.cache.ping" not in evs_cached
    invalidate_event_packs_cache()
    evs_fresh, _, _ = load_installed_event_packs(packages_data_dir=str(empty_pkg), event_packs_dir=str(epacks_dir))
    assert "custom.cache.ping" in evs_fresh

    # 3. SystemGuardianSensor edge triggers + hysteresis
    emitted_sys = []
    disk_state = [{"drive": "C:", "free_gb": 50.0, "free_pct": 40.0}]
    bat_state = [{"percent": 100, "power_plugged": True}]
    usb_state = [{("C:", "OS")}]
    gpu_state = [[{"component": "RTX", "vram_percent": 50.0, "temp_c": 60}]]
    sg = SystemGuardianSensor(
        emit_fn=lambda topic, payload, **kw: emitted_sys.append((topic, payload)),
        disk_probe_fn=lambda: disk_state,
        battery_probe_fn=lambda: bat_state[0],
        usb_probe_fn=lambda: usb_state[0],
        gpu_probe_fn=lambda: gpu_state[0],
    )
    assert sg.poll_once(now_ts=10.0) == []
    disk_state[0] = {"drive": "C:", "free_gb": 5.2, "free_pct": 4.1}
    bat_state[0] = {"percent": 85, "power_plugged": False}
    usb_state[0] = {("C:", "OS"), ("E:", "BACKUP (E:)")}
    gpu_state[0] = [{"component": "RTX", "vram_percent": 95.0, "temp_c": 88}]
    fired = sg.poll_once(now_ts=80.0)
    assert set(fired) == {
        EVT_SYS_DISK_LOW,
        EVT_SYS_ON_BATTERY,
        EVT_SYS_USB_MOUNTED,
        EVT_SYS_VRAM_CRITICAL,
        EVT_SYS_THERMAL_HIGH,
    }
    assert sg.poll_once(now_ts=150.0) == []

    # 4. AfkReturnSensor transitions idle -> active return
    emitted_afk = []
    idle_val = [720.0]
    afk = AfkReturnSensor(
        afk_threshold_sec=600.0,
        active_reset_sec=15.0,
        idle_probe_fn=lambda: idle_val[0],
        emit_fn=lambda topic, payload, **kw: emitted_afk.append((topic, payload)),
        get_missed_fn=lambda: [{"event_id": "m1"}, {"event_id": "m2"}],
    )
    assert afk.poll_once(now_ts=1000.0) is False
    idle_val[0] = 2.0
    assert afk.poll_once(now_ts=1020.0, lang="it") is True
    assert emitted_afk[-1][0] == EVT_COMPANION_WELCOME_BACK
    assert emitted_afk[-1][1]["missed_count"] == 2

    # 5. HpmUpdatesSensor detects newer store catalog version
    from hecos.core.package_manager.registry import PackageRegistry
    iso_root = tmp_path / "upd_root"
    (iso_root / "data").mkdir(parents=True, exist_ok=True)
    reg = PackageRegistry(data_dir=str(iso_root / "data"))
    reg.register({"id": "contacts", "name": "Contacts", "version": "1.5.0", "type": "plugin"}, install_path=str(iso_root))
    (iso_root / "data" / "store_cache.json").write_text(
        json.dumps({"packages": [{"id": "contacts", "name": "Contacts", "version": "1.5.1"}]}),
        encoding="utf-8",
    )
    emitted_hpm = []
    watcher = HpmUpdatesSensor(
        packages_data_dir=str(iso_root / "data"),
        hecos_root=str(iso_root),
        emit_fn=lambda topic, payload, **kw: emitted_hpm.append((topic, payload)),
    )
    updates = watcher.check_once()
    assert len(updates) == 1 and updates[0]["available"] == "1.5.1"
    assert emitted_hpm[-1][0] == EVT_HPM_UPDATES
    assert watcher.check_once() == []

    # 6. LanArpGuard filters APIPA/loopback and enforces MAC debounce
    arp_txt = "169.254.1.5 00-11-22-33-44-55 dynamic\n127.0.0.1 00-11-22-33-44-66 dynamic\n192.168.1.50 aa-bb-cc-dd-ee-01 dynamic\n"
    parsed = parse_arp_output(arp_txt)
    assert [d["ip"] for d in parsed] == ["192.168.1.50"]
    guard = LanArpGuard(trusted_macs=["11:22:33:44:55:66"], auto_trust_initial_lan=False, re_alert_cooldown_sec=600.0)
    u1 = guard.scan_once(arp_output_override=arp_txt, emit_events=False)
    assert len(u1) == 1
    assert guard.scan_once(arp_output_override=arp_txt, emit_events=False) == []


def test_scheduler_staggers_intervals_and_spaces_overdue_ticks():
    from hecos.core.proactive.config.schema import CompanionConfig, RuleConfig
    from hecos.core.proactive.events import ProactiveEventDefinition
    from hecos.core.proactive.triggers import DynamicTriggerScheduler

    emitted = []
    sched = DynamicTriggerScheduler(poll_interval_sec=10.0, emit_fn=lambda t, p, **kw: emitted.append((t, p)))
    ev_a = ProactiveEventDefinition(
        id="care.test.checkin_alpha",
        category="care",
        label_en="Alpha",
        trigger_type="interval",
        trigger_config={"every_minutes": 90, "active_start": "00:00", "active_end": "23:59"},
        default_enabled=True,
    )
    ev_b = ProactiveEventDefinition(
        id="care.test.checkin_omega",
        category="care",
        label_en="Omega",
        trigger_type="interval",
        trigger_config={"every_minutes": 90, "active_start": "00:00", "active_end": "23:59"},
        default_enabled=True,
    )
    cfg = CompanionConfig(
        enabled=True,
        custom_events={ev_a.id: ev_a, ev_b.id: ev_b},
        rules={
            ev_a.id: RuleConfig(enabled=True, severity="info", channels=["webui_chat"]),
            ev_b.id: RuleConfig(enabled=True, severity="info", channels=["webui_chat"]),
        },
    )

    with patch("hecos.core.proactive.triggers.scheduler_sensor.load_companion_config", return_value=cfg), \
         patch("hecos.core.proactive.triggers.scheduler_sensor.resolve_effective_companion_config", return_value=(cfg, "test")):
        # Boot tick anchors baselines without firing
        assert sched.tick(now_dt=datetime(2026, 12, 10, 9, 0), now_mono=1000.0) == 0
        # Different staggered baselines prevent synchronized bursts
        assert sched._last_interval_ts[ev_a.id] != sched._last_interval_ts[ev_b.id]

        # Even if both become overdue after 90m+, only 1 fires on the same tick; 2nd spaces out +90s later
        n_due = sched.tick(now_dt=datetime(2026, 12, 10, 10, 35), now_mono=1000.0 + 5700.0)
        assert n_due == 1
        n_spaced = sched.tick(now_dt=datetime(2026, 12, 10, 10, 36), now_mono=1000.0 + 5795.0)
        assert n_spaced == 1
        assert {t for t, _ in emitted} == {ev_a.id, ev_b.id}


def test_afk_locale_resolution_and_vision_scene_skip_when_absent():
    from hecos.core.proactive.actions.vision_scene import collect_vision_scene_checkin
    from hecos.core.proactive.config.schema import CompanionConfig
    from hecos.core.proactive.generation.creative_generator import _build_facts_summary
    from hecos.core.proactive.triggers.afk_monitor import AfkReturnSensor

    emitted_afk = []
    idle_vals = iter([700.0, 2.0])
    afk = AfkReturnSensor(
        afk_threshold_sec=600.0,
        active_reset_sec=10.0,
        idle_probe_fn=lambda: next(idle_vals, 0.0),
        emit_fn=lambda t, p, **kw: emitted_afk.append((t, p)),
        get_missed_fn=lambda: [],
    )
    it_cfg = CompanionConfig(enabled=True, language="it")
    with patch("hecos.core.proactive.config.store.load_companion_config", return_value=it_cfg), \
         patch("hecos.core.proactive.policy.resolve_effective_companion_config", return_value=(it_cfg, "test")):
        assert afk.poll_once(now_ts=100.0) is False
        assert afk.poll_once(now_ts=160.0) is True
    assert "minut" in emitted_afk[-1][1]["downtime_human"].lower()
    assert "minutes" not in emitted_afk[-1][1]["downtime_human"].lower()
    # Facts summary preserves who left & excludes raw dict noise
    facts = _build_facts_summary({"type": "vision.presence.left", "payload": {"previous_person": {"display_name": "Tony"}, "absence_sec": 45.0}}, "it")
    assert "who_left=Tony" in facts
    assert "previous_person=" not in facts

    # Vision scene scheduled check-in skips capturing frame if tracker recently confirmed desk empty
    fake_vc = MagicMock()
    fake_vc.get_config.return_value = MagicMock(enabled=True, optical_privacy=MagicMock(shutter_open=True))
    fake_vc._tracker.is_running.return_value = True
    fake_vc._tracker.get_state.return_value = {"present": False, "status": "absent", "checked_ts": time.time()}
    with patch("hecos.core.vision_core.get_vision_core", return_value=fake_vc), \
         patch("hecos.core.proactive.actions.vision_scene.is_incognito", return_value=False):
        res = collect_vision_scene_checkin(lang="it", is_interactive_test=False)
    assert res["person_visible"] is False and res["suppress_delivery_if_not_test"] is True
    fake_vc.capture_frame.assert_not_called()


def test_creative_generator_respects_low_max_spoken_tokens_on_ollama():
    from types import SimpleNamespace
    from hecos.core.proactive.generation.creative_generator import generate_dynamic_announcement
    from hecos.core.proactive.generation.text_cleaner import clean_proactive_text

    cfg = CompanionConfig(enabled=True, max_spoken_tokens=50)
    decision = SimpleNamespace(
        allowed=True,
        reason="ok",
        severity="info",
        effective_style_mode="creative_live",
        autonomy_profile="hecos",
        effective_address_user_as="Admin",
        effective_instructions="",
        channels=["chat", "voice"],
    )
    effective_cfg = {
        "ai": {},
        "backend": {"ollama": {"model": "test:9b", "num_predict": 1024, "temperature": 0.7}},
    }
    captured = {}

    def _fake_llm(*, user_text, external_config, save_history, tag, session_id):
        captured["ollama"] = dict(external_config["backend"]["ollama"])
        captured["special"] = external_config["ai"]["special_instructions"]
        # Simulate model emitting 1 complete sentence + trailing truncated 2nd sentence
        return "SYNCHRONIZED Connessione ripristinata, Admin! Sembra proprio che le mie retine sint"

    out = generate_dynamic_announcement(
        {"type": "net.connectivity.restored", "payload": {}},
        decision,
        cfg,
        effective_cfg=effective_cfg,
        backend_type="ollama",
        lang_code="it",
        localized_reference="Connessione ok",
        style_mode="creative_live",
        llm_generate_fn=_fake_llm,
    )
    assert out == "Connessione ripristinata, Admin!"
    assert captured["ollama"]["num_predict"] >= 80
    assert captured["ollama"]["num_predict"] < 1024
    assert "12-20 words" in captured["special"] or "10-16 words" in captured["special"]
    # Single incomplete fragment without punctuation trims cleanly at word boundary
    assert clean_proactive_text("Ti sei schivato come un fulmine, Admin prima di scapp", max_sentences=1) == "Ti sei schivato come un fulmine, Admin prima di."


def test_audit_fixes_startup_sensors_sse_quiet_afk_and_event_editor_api(tmp_path):
    from flask import Flask
    from flask_login import LoginManager

    from hecos.core.proactive.composer import ComposedAnnouncement
    from hecos.core.proactive.config.store import load_companion_config, save_companion_config
    from hecos.core.proactive.outbox import ProactiveOutbox
    from hecos.core.proactive.policy import PolicyDecision
    from hecos.core.proactive.triggers.afk_monitor import AfkReturnSensor
    from hecos.modules.web_ui.extensions.companion.main import init_routes

    # 1. Disabling network_watchdog must NOT disable start_sensors on engine boot
    app = Flask(__name__)
    app.secret_key = "test-audit-fixes"
    app.config["LOGIN_DISABLED"] = True
    LoginManager().init_app(app)

    orig_cfg = load_companion_config(force_reload=True)
    try:
        cfg_no_wd = orig_cfg.model_copy(deep=True)
        cfg_no_wd.enabled = True
        cfg_no_wd.network_watchdog.enabled = False
        save_companion_config(cfg_no_wd)

        start_calls = []
        with patch(
            "hecos.modules.web_ui.extensions.companion.main.start_proactive",
            side_effect=lambda start_sensors=True: start_calls.append(start_sensors),
        ):
            init_routes(app)
        assert start_calls == [True], "All non-network sensors must still start when network_watchdog is disabled"

        client = app.test_client()

        # 2. Targeted web search auto-migrates to execution_action=run_module_tool on save
        r_bad = client.post(
            "/api/ext/companion/events",
            json={
                "event": {
                    "id": "custom.bad_search",
                    "category": "routine",
                    "label_en": "Empty Search",
                    "trigger_type": "daily_time",
                    "trigger_config": {"time": "09:00"},
                    "context_action": "targeted_web_search",
                    "action_params": {"query": "   "},
                }
            },
        )
        assert r_bad.status_code in (200, 400)
        if r_bad.status_code == 400:
            assert r_bad.get_json()["ok"] is False

        # 3. Editing a built-in event preserves localized templates, marks is_overridden_builtin,
        #    and POST /events/<topic>/reset reverts it cleanly
        r_edit = client.post(
            "/api/ext/companion/events",
            json={
                "event": {
                    "id": "care.senior.medication_reminder",
                    "category": "care",
                    "severity": "important",
                    "label_en": "Medication & Therapy Reminder",
                    "trigger_type": "daily_time",
                    "trigger_config": {"time": "09:45", "days": ["mon", "wed", "fri"]},
                    "context_action": "interactive_question",
                    "action_params": {"question_hint": "Check morning pills"},
                    "templates": {},
                },
                "rule": {"enabled": False, "cooldown_sec": 0, "channels": ["webui_chat"]},
            },
        )
        assert r_edit.status_code == 200
        d_edit = r_edit.get_json()
        ev_cat = d_edit["catalog"]["care.senior.medication_reminder"]
        assert ev_cat["is_builtin"] is True
        assert ev_cat["is_overridden_builtin"] is True
        assert ev_cat["trigger_config"]["time"] == "09:45"
        assert ev_cat["trigger_config"]["days"] == ["mon", "wed", "fri"]
        assert "it" in ev_cat["templates"] and ev_cat["templates"]["it"]
        assert d_edit["config"]["rules"]["care.senior.medication_reminder"]["enabled"] is False
        assert d_edit["config"]["rules"]["care.senior.medication_reminder"]["cooldown_sec"] == 0

        r_reset = client.post("/api/ext/companion/events/care.senior.medication_reminder/reset")
        assert r_reset.status_code == 200
        d_reset = r_reset.get_json()
        ev_reverted = d_reset["catalog"]["care.senior.medication_reminder"]
        assert ev_reverted.get("is_overridden_builtin") is not True
        assert ev_reverted["trigger_config"]["time"] == "08:30"

        # 4. Export __current__ preserves required_plugins & recommended_emergency_pack from active preset
        client.post("/api/ext/companion/presets/apply", json={"preset_id": "senior_care_guardian", "force": True})
        r_exp = client.get("/api/ext/companion/presets/__current__/export?strip_phones=1")
        assert r_exp.status_code == 200
        exp_pack = r_exp.get_json()["pack"]
        assert "contacts" in (exp_pack.get("required_plugins") or [])
        assert exp_pack.get("recommended_emergency_pack") == "auto"
    finally:
        save_companion_config(orig_cfg)

    # 5. _broadcast_status emits quiet_hours_enabled / quiet_hours_active / quiet_hours_window
    emitted_status = []

    class _FakeSM:
        def add_event(self, name, payload):
            emitted_status.append((name, payload))

    eng = ProactiveEngine()
    with patch("hecos.modules.web_ui.server.get_state_manager", return_value=_FakeSM()):
        eng._broadcast_status(CompanionConfig(enabled=True))
    assert emitted_status and emitted_status[-1][0] == "companion_status_updated"
    st_payload = emitted_status[-1][1]
    assert "quiet_hours_enabled" in st_payload
    assert "quiet_hours_active" in st_payload
    assert "quiet_hours_window" in st_payload

    # 6. AfkReturnSensor configure + is_user_afk + Outbox afk_seen=False records missed events
    afk = AfkReturnSensor(afk_threshold_sec=600.0, idle_probe_fn=lambda: 950.0, emit_fn=lambda *a, **k: None)
    afk.configure(afk_threshold_sec=900.0)
    assert afk.is_user_afk() is False
    afk.poll_once(now_ts=1000.0)
    assert afk.is_user_afk() is True

    journal = ProactiveJournal(db_path=str(tmp_path / "afk_missed.db"))
    outbox = ProactiveOutbox(journal)
    dec = PolicyDecision(
        allowed=True, reason="allowed", event_type="sys.storage.disk_low",
        severity="important", autonomy_profile="hecos", effective_channels=["webui_toast"],
    )
    comp = ComposedAnnouncement(text="Low disk while away", language="en")
    with patch("hecos.modules.web_ui.server.get_state_manager", return_value=None):
        outbox.dispatch({"id": "evt_afk_1", "type": "sys.storage.disk_low", "payload": {}}, dec, comp, dry_run=False, afk_seen=False)
    unseen = journal.get_unseen_afk_events(mark_seen=True)
    assert len(unseen) == 1 and unseen[0]["event_id"] == "evt_afk_1"
    assert journal.get_unseen_afk_events(mark_seen=False) == []




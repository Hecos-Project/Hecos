"""
Integration tests for the upgraded Proactive Companion & Flows event architecture:
  1. Double-scheduler fix (`scheduler.py` skips `managed_by == "companion"`)
  2. Self-recursion guard in `bus_bridge.py` for `flows.run.*`
  3. Declarative `emits` discovery (`emits_loader.py` + `sources_registry` + `is_proactive_topic`)
  4. Default `flows/*.yaml` auto-loading from `messenger`, `reminder`, `calendar`
  5. `external_dispatcher` (`notifications_ext`) AFK routing, `CONTACT:`, `MAIL:`, `MESSENGER:`, Templates
  6. `calendar.watcher.check_upcoming_events()` deduplicated `upcoming`/`started` signals
  7. `event_bus.emit_critical_error()` anti-spam throttling
  8. `ProactiveEngine.trigger_shutdown_notice()` once-only synchronous shutdown dispatch
  9. Migration of legacy `notifications.toml` destinations
"""
from __future__ import annotations

import os
import sys
import types
from datetime import datetime, timedelta
from unittest.mock import MagicMock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from hecos.core.events import bus as event_bus
from hecos.core.proactive.config.schema import CompanionConfig, ExternalNotificationsConfig, RuleConfig
from hecos.core.proactive.events.emits_loader import (
    invalidate_manifest_emits_cache,
    load_installed_manifest_emits,
)
from hecos.core.proactive.events.pack_loader import (
    invalidate_event_packs_cache,
    load_installed_event_packs,
)
from hecos.core.proactive.events.registry import get_topic_category, is_proactive_topic
from hecos.core.proactive.events.sources_registry import list_event_sources
from hecos.core.proactive.external_dispatcher import dispatch_external_notification


def test_scheduler_skips_companion_managed_cron(monkeypatch):
    from hecos.modules.flows.core_logic.engine import scheduler as fl_sched

    added_jobs = []

    class _FakeSched:
        def add_job(self, *args, **kwargs):
            added_jobs.append((args, kwargs))

        def remove_job(self, *args, **kwargs):
            pass

    monkeypatch.setattr(fl_sched, "_get_scheduler", lambda: _FakeSched())
    companion_flow = {
        "id": "cmp_test_cron",
        "enabled": True,
        "trigger": {"type": "cron", "expression": "0 9 * * *"},
        "companion": {"managed_by": "companion"},
    }
    standalone_flow = {
        "id": "standalone_cron",
        "enabled": True,
        "trigger": {"type": "cron", "expression": "0 9 * * *"},
    }
    assert fl_sched.schedule_flow(companion_flow) is True
    assert len(added_jobs) == 0, "Companion-managed cron flow must NOT be scheduled by Flows APScheduler"

    assert fl_sched.schedule_flow(standalone_flow) is True
    assert len(added_jobs) == 1, "Standalone cron flow MUST be scheduled by Flows APScheduler"


def test_bus_bridge_blocks_self_recursion_on_flow_lifecycle(monkeypatch):
    from hecos.modules.flows.core_logic.engine import bus_bridge, runner
    from hecos.modules.flows.core_logic import storage

    triggered = []
    monkeypatch.setattr(runner, "run_flow_async", lambda fd, initial_vars=None: triggered.append(fd["id"]))
    monkeypatch.setattr(storage, "get_flow", lambda fid: {"id": fid, "enabled": True})
    monkeypatch.setattr(bus_bridge, "_ensure_subscribed", lambda: None)
    monkeypatch.setitem(
        bus_bridge._event_flows,
        "flow_self_watcher",
        {"topic": "flows.run.completed", "match_filter": {}, "cooldown_sec": 0},
    )
    try:
        # Same flow_id -> MUST be blocked
        bus_bridge._on_hecos_bus_event(
            {"type": "flows.run.completed", "payload": {"flow_id": "flow_self_watcher"}}
        )
        assert triggered == []
        # Different flow_id -> allowed
        bus_bridge._on_hecos_bus_event(
            {"type": "flows.run.completed", "payload": {"flow_id": "other_flow"}}
        )
        assert triggered == ["flow_self_watcher"]
    finally:
        bus_bridge._event_flows.pop("flow_self_watcher", None)


def test_emits_and_default_flow_packs_discovered():
    invalidate_event_packs_cache()
    invalidate_manifest_emits_cache()

    emits = load_installed_manifest_emits(use_cache=False)
    for topic in (
        "messenger.message.received",
        "messenger.message.sent",
        "reminder.fired",
        "calendar.event.upcoming",
        "calendar.event.started",
        "calendar.event.created",
        "backup.started",
        "backup.completed",
        "backup.failed",
    ):
        assert topic in emits, f"Missing manifest emit topic: {topic}"
        assert is_proactive_topic(topic), f"Topic not recognized as proactive: {topic}"

    for core_topic in ("sys.shutdown", "sys.error.critical", "sec.auth.login_failed", "flows.run.completed", "flows.run.failed"):
        assert is_proactive_topic(core_topic)

    assert get_topic_category("messenger.message.received") == "messaging"
    assert get_topic_category("flows.run.failed") == "flows"
    assert get_topic_category("backup.completed") == "backup"

    pack_events, _, summaries = load_installed_event_packs(use_cache=False)
    for ev_topic in (
        "messenger.message.received",
        "messenger.message.urgent",
        "reminder.fired",
        "reminder.fired_external",
        "calendar.event.upcoming",
        "calendar.event.started",
    ):
        assert ev_topic in pack_events, f"Missing projected flow pack event: {ev_topic}"

    pack_ids = {s["pack_id"] for s in summaries}
    assert {"messenger", "reminder", "calendar"}.issubset(pack_ids)

    sources = list_event_sources(lang="en")["sources"]
    src_topics = {s["topic"] for s in sources}
    assert {"messenger.message.received", "reminder.fired", "calendar.event.upcoming", "flows.run.completed", "backup.failed"}.issubset(src_topics)


def test_external_dispatcher_afk_routing_and_contact_resolution(monkeypatch):
    sent_mails = []
    sent_msgs = []

    fake_mail = types.SimpleNamespace(
        tools=types.SimpleNamespace(
            send_email=lambda **kw: sent_mails.append(kw) or True
        )
    )
    fake_msg = types.SimpleNamespace(
        tools=types.SimpleNamespace(
            send_message=lambda **kw: sent_msgs.append(kw) or "✅ Sent"
        )
    )
    fake_contacts = types.SimpleNamespace(
        get_by_id=lambda cid: {
            "id": cid,
            "fields": [{"field_type": "telegram", "value": "@admin_tg", "is_primary": 1}],
        }
        if cid == "c-123"
        else None
    )
    fake_tpls = types.SimpleNamespace(
        render_template=lambda tid, variables=None: {
            "subject": f"[TPL:{tid}] {variables['subject']}",
            "body_html": f"<p>{variables['message']}</p>",
        }
    )

    import hecos.hpm.contacts as contacts_pkg
    monkeypatch.setattr(
        "hecos.core.proactive.external_dispatcher._get_plugin_tools",
        lambda tag, retries=4: {"MAIL": fake_mail.tools, "MESSENGER": fake_msg.tools}.get(tag),
    )
    monkeypatch.setattr(contacts_pkg, "store", fake_contacts, raising=False)
    monkeypatch.setitem(sys.modules, "hecos.hpm.contacts.store", fake_contacts)
    monkeypatch.setitem(sys.modules, "hecos.hpm.libraries.templates.store", fake_tpls)

    cfg = CompanionConfig(
        external_notifications=ExternalNotificationsConfig(
            enabled=True,
            only_when_afk=True,
            allow_critical_even_when_present=True,
            destinations={
                "admin_mail": "MAIL:admin@example.com",
                "admin_contact": "CONTACT:c-123",
            },
            default_destinations=["admin_mail", "admin_contact"],
            default_mail_accounts=["acc_1"],
            default_template_id="tpl_alert",
        )
    )

    # User present + non-critical -> skipped because only_when_afk=True
    r1 = dispatch_external_notification(
        {"event_type": "backup.completed", "severity": "info", "text": "Backup ok", "afk_seen": True},
        cfg_override=cfg,
    )
    assert r1["skipped_reason"] == "user_present_afk_only"
    assert not sent_mails and not sent_msgs

    # User present + critical -> ALLOWED by allow_critical_even_when_present
    r2 = dispatch_external_notification(
        {"event_type": "backup.failed", "severity": "critical", "text": "Backup failed!", "afk_seen": True},
        cfg_override=cfg,
    )
    assert r2["sent"] == 2
    assert len(sent_mails) == 1
    assert sent_mails[0]["to"] == "admin@example.com"
    assert sent_mails[0]["account_id"] == "acc_1"
    assert sent_mails[0]["is_html"] is True
    assert "[TPL:tpl_alert]" in sent_mails[0]["subject"]
    assert len(sent_msgs) == 1
    assert sent_msgs[0]["to"] == "@admin_tg"
    assert sent_msgs[0]["platform"] == "telegram"


def test_calendar_watcher_emits_upcoming_and_started_once(monkeypatch):
    from hecos.hpm.calendar import store, watcher

    watcher._fired_markers.clear()
    now = datetime(2026, 12, 28, 10, 0, 0)
    fake_events = [
        {"id": "ev-up", "title": "Standup", "start_iso": (now + timedelta(minutes=10)).isoformat(), "all_day": False},
        {"id": "ev-st", "title": "Demo", "start_iso": (now + timedelta(seconds=20)).isoformat(), "all_day": False},
        {"id": "ev-all", "title": "Holiday", "start_iso": (now + timedelta(minutes=5)).isoformat(), "all_day": True},
    ]
    emitted = []
    monkeypatch.setattr(store, "get_upcoming", lambda n=25: fake_events)
    monkeypatch.setattr(event_bus, "emit_async", lambda t, p=None, **kw: emitted.append((t, p)))

    first = watcher.check_upcoming_events(now_dt=now, lead_minutes=15)
    assert first == 2
    topics = {t for t, _ in emitted}
    assert topics == {"calendar.event.upcoming", "calendar.event.started"}

    # Second tick must deduplicate
    second = watcher.check_upcoming_events(now_dt=now, lead_minutes=15)
    assert second == 0


def test_emit_critical_error_throttles_duplicates(monkeypatch):
    emitted = []
    event_bus._critical_err_last_ts.clear()
    monkeypatch.setattr(event_bus, "emit_async", lambda t, p=None, **kw: emitted.append((t, p)) or {"type": t})

    event_bus.emit_critical_error("TEST_MOD", "Boom connection reset", cooldown_sec=60.0)
    event_bus.emit_critical_error("TEST_MOD", "Boom connection reset", cooldown_sec=60.0)
    assert len(emitted) == 1
    assert emitted[0][0] == "sys.error.critical"


def test_shutdown_notice_fires_once(monkeypatch):
    from hecos.core.proactive.engine import ProactiveEngine

    eng = ProactiveEngine()
    calls = []
    cfg = CompanionConfig(enabled=True)
    cfg.rules["sys.shutdown"] = RuleConfig(enabled=True, severity="important", channels=["webui_chat"])
    monkeypatch.setattr("hecos.core.proactive.engine.load_companion_config", lambda **kw: cfg)
    monkeypatch.setattr(eng, "process_event", lambda env, **kw: calls.append(env["type"]) or {"ok": True, "delivered": True})

    res1 = eng.trigger_shutdown_notice(reason="test_exit", timeout_sec=2.0)
    res2 = eng.trigger_shutdown_notice(reason="test_exit", timeout_sec=2.0)
    assert res1["delivered"] is True
    assert res2["already_announced"] is True
    assert calls == ["sys.shutdown"]


def test_all_modules_preset_enables_every_rule_and_all_channels():
    from hecos.core.proactive.presets.builtin_presets import (
        ALL_DELIVERY_CHANNELS,
        build_builtin_companion_presets,
    )
    from hecos.core.proactive.presets.overlay import apply_preset_to_config

    assert "notifications_ext" in ALL_DELIVERY_CHANNELS
    all_pack = build_builtin_companion_presets()["all_modules"]
    applied = apply_preset_to_config(CompanionConfig(), all_pack)

    assert len(applied.rules) >= 60
    disabled = [k for k, r in applied.rules.items() if not r.enabled]
    missing_ch = [
        k for k, r in applied.rules.items()
        if not set(ALL_DELIVERY_CHANNELS).issubset(set(r.channels or []))
    ]
    assert disabled == [], f"all_modules left rules disabled: {disabled}"
    assert missing_ch == [], f"all_modules left channels missing: {missing_ch}"


def test_external_dispatcher_sender_overrides(monkeypatch):
    sent_mails = []
    sent_msgs = []

    fake_mail = types.SimpleNamespace(
        send_email=lambda **kw: sent_mails.append(kw) or "📮 Sent"
    )
    fake_msg = types.SimpleNamespace(
        send_message=lambda **kw: sent_msgs.append(kw) or "✅ Sent"
    )

    monkeypatch.setattr(
        "hecos.core.proactive.external_dispatcher._get_plugin_tools",
        lambda tag, retries=4: {"MAIL": fake_mail, "MESSENGER": fake_msg}.get(tag),
    )

    cfg = CompanionConfig(
        external_notifications=ExternalNotificationsConfig(
            enabled=True,
            only_when_afk=False,
            destinations={
                "tg_def": "MESSENGER:Telegram:@user_default",
                "tg_urania": "MESSENGER:Telegram:@user_urania",
                "mail_def": "MAIL:def@example.com",
                "mail_work": "MAIL:work@example.com",
            },
            default_destinations=["tg_def", "tg_urania", "mail_def", "mail_work"],
            default_telegram_bot="hecos",
            default_mail_accounts=["acc_default"],
            destination_senders={
                "tg_urania": {"telegram_bot": "Urania"},
                "mail_work": {"mail_accounts": ["acc_work"]},
            },
        )
    )

    res = dispatch_external_notification(
        {"event_type": "custom", "severity": "info", "text": "Sender test"},
        cfg_override=cfg,
        force_send=True,
    )

    assert res["sent"] == 4
    assert res["failed"] == 0

    msg_by_to = {m["to"]: m for m in sent_msgs}
    assert msg_by_to["@user_default"]["bot_name"] == "hecos"
    assert msg_by_to["@user_urania"]["bot_name"] == "Urania"

    mail_by_to = {m["to"]: m for m in sent_mails}
    assert mail_by_to["def@example.com"]["account_id"] == "acc_default"
    assert mail_by_to["work@example.com"]["account_id"] == "acc_work"

    target_by_alias = {t["alias"]: t for t in res["targets"]}
    assert target_by_alias["tg_def"]["sender"] == "hecos"
    assert target_by_alias["tg_urania"]["sender"] == "Urania"
    assert target_by_alias["mail_def"]["sender"] == "acc_default"
    assert target_by_alias["mail_work"]["sender"] == "acc_work"

    # Explicit override_sender_bot takes precedence over per-destination override
    sent_msgs.clear()
    res_ov = dispatch_external_notification(
        {"event_type": "custom", "severity": "info", "text": "Force bot"},
        cfg_override=cfg,
        override_destinations=["tg_urania"],
        override_sender_bot="hecos",
        force_send=True,
    )
    assert res_ov["sent"] == 1
    assert sent_msgs[0]["bot_name"] == "hecos"
    assert res_ov["targets"][0]["sender"] == "hecos"


def test_preset_diff_detects_real_modifications_and_channels():
    from hecos.core.proactive.presets.builtin_presets import build_builtin_companion_presets
    from hecos.core.proactive.presets.diff import compare_config_to_preset
    from hecos.core.proactive.presets.overlay import apply_preset_to_config

    pack = build_builtin_companion_presets()["all_modules"]
    clean_cfg = apply_preset_to_config(CompanionConfig(), pack)
    diff_clean = compare_config_to_preset(clean_cfg, pack)
    assert diff_clean["is_modified"] is False
    assert diff_clean["live_channels_label"] == "6 ch"

    # Toggle one rule OFF and drop `notifications_ext` from another rule
    dirty_cfg = clean_cfg.model_copy(deep=True)
    topics = list(pack.rules.keys())
    dirty_cfg.rules[topics[0]].enabled = False
    dirty_cfg.rules[topics[1]].channels = [c for c in dirty_cfg.rules[topics[1]].channels if c != "notifications_ext"]

    diff_dirty = compare_config_to_preset(dirty_cfg, pack)
    assert diff_dirty["is_modified"] is True
    assert diff_dirty["changed_rules"] == 2
    assert diff_dirty["toggled_rules"] == 1
    assert diff_dirty["changed_channels_rules"] == 1
    assert diff_dirty["live_channels_label"] == "5-6 ch"
    assert "Modified vs" in diff_dirty["summary"]
    assert any(topics[0] in line and "disabled" in line for line in diff_dirty["changed_details"])
    assert any(topics[1] in line and "-External" in line for line in diff_dirty["changed_details"])



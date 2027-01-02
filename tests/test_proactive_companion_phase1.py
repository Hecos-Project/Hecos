"""
End-to-end test suite for Hecos Phase 0 (Foundation Cleanup) and
Phase 1 (Isolated Proactive Companion Core, Global Presets, Privacy-Locked
Cloud Failover, WebUI Companion Extension, and Sys Net Watchdog).
"""
from __future__ import annotations

import importlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import pytest

from hecos.core.constants import DATA_DIR, HECOS_DIR
from hecos.core.events import bus as event_bus
from hecos.core.global_presets.merger import merge_soul_into_config
from hecos.core.global_presets.schema import SoulCompanion, SoulCompanionRuleOverride, SoulProfile
from hecos.core.package_manager.registry import PackageRegistry
from hecos.core.privacy import privacy_manager
from hecos.core.proactive.composer import compose_announcement
from hecos.core.proactive.config.schema import CompanionConfig, FailoverPrivacyConfig
from hecos.core.proactive.engine import ProactiveEngine
from hecos.core.proactive.events_catalog import (
    EVT_NET_IP_CHANGED,
    EVT_NET_LAN_UNKNOWN,
    EVT_NET_LOST,
    EVT_NET_PROXY_DROPPED,
    EVT_NET_RESTORED,
)
from hecos.core.proactive.failover import resolve_execution_backend
from hecos.core.proactive.journal import ProactiveJournal
from hecos.core.proactive.policy import PolicyEvaluator
from hecos.hpm.sys_net.watchdog import LanArpGuard, NetworkWatchdog, parse_arp_output


# ── PHASE 0 VERIFICATION ──────────────────────────────────────────────────────

def test_phase0_single_canonical_packages_db():
    repo_root = Path(HECOS_DIR).parent
    found = [
        p for p in repo_root.rglob("packages.db")
        if "python_env" not in p.parts and "node_modules" not in p.parts and "tools" not in p.parts
    ]
    assert len(found) == 1, f"Expected only 1 canonical packages.db, found: {found}"
    assert found[0].resolve() == (Path(DATA_DIR) / "packages.db").resolve()


def test_phase0_registry_guards_against_packages_db_directory(tmp_path):
    bad_dir_arg = str(tmp_path / "packages.db")
    reg = PackageRegistry(data_dir=bad_dir_arg)
    assert os.path.isfile(tmp_path / "packages.db")
    assert not os.path.isdir(tmp_path / "packages.db")
    assert reg.list_all() == []


def test_phase0_pc_automation_no_duplicate():
    assert os.path.isdir(os.path.join(HECOS_DIR, "modules", "pc_automation"))
    assert not os.path.exists(os.path.join(HECOS_DIR, "hpm", "pc_automation"))


def test_phase0_sys_net_root_entrypoint_and_tools():
    mod = importlib.import_module("hecos.hpm.sys_net.main")
    assert hasattr(mod, "SysNetTools")
    assert hasattr(mod, "tools")
    assert callable(mod.get_plugin)
    assert callable(mod.tools.get_watchdog_status)
    assert callable(mod.tools.slash_ip)


# ── PHASE 1.1: EVENT BUS ENVELOPE ─────────────────────────────────────────────

def test_event_bus_standardized_envelope_backward_compatible():
    received = []

    def _cb(ev):
        received.append(ev)

    event_bus.subscribe("net.test.envelope", _cb)
    try:
        out = event_bus.emit(
            "net.test.envelope",
            {"downtime_sec": 42},
            source="HPM_SYS_NET",
            severity="important",
            offline_safe=True,
        )
        assert len(received) == 1
        ev = received[0]
        assert ev["type"] == "net.test.envelope"
        assert ev["id"].startswith("evt_")
        assert ev["source"] == "HPM_SYS_NET"
        assert ev["severity"] == "important"
        assert ev["offline_safe"] is True
        assert ev["payload"]["downtime_sec"] == 42
        assert ev["id"] == out["id"]
    finally:
        event_bus.unsubscribe("net.test.envelope", _cb)


# ── PHASE 1.2 & 1.3: PRIVACY-LOCKED CLOUD FAILOVER ────────────────────────────

def test_privacy_lock_schema_forces_allow_cloud_false_when_locked():
    # Even if a client sends allow_local_to_cloud_failover=True without unlocking, Pydantic clamps it!
    fo = FailoverPrivacyConfig(cloud_failover_unlocked=False, allow_local_to_cloud_failover=True)
    assert fo.cloud_failover_unlocked is False
    assert fo.allow_local_to_cloud_failover is False

    # Only when explicitly unlocked does opt-in stay enabled
    fo_open = FailoverPrivacyConfig(cloud_failover_unlocked=True, allow_local_to_cloud_failover=True)
    assert fo_open.cloud_failover_unlocked is True
    assert fo_open.allow_local_to_cloud_failover is True


def test_failover_local_to_cloud_strictly_blocked_by_default():
    cfg = {
        "backend": {
            "type": "ollama",
            "ollama": {"url": "http://localhost:11434", "model": "qwen3:8b"},
            "cloud": {"model": "gemini/gemini-2.5-flash"},
        }
    }
    fo_cfg = FailoverPrivacyConfig()  # Default: locked!
    decision = resolve_execution_backend(
        cfg,
        fo_cfg,
        force_offline=False,
        ollama_probe_fn=lambda _c: (False, ""),
    )
    assert decision.use_llm is False
    assert decision.backend_type == "template"
    assert decision.failover_mode == "local_unavailable_template_only"


def test_failover_local_to_cloud_blocked_in_incognito_even_when_unlocked():
    cfg = {
        "backend": {
            "type": "ollama",
            "ollama": {"url": "http://localhost:11434", "model": "qwen3:8b"},
            "cloud": {"model": "gemini/gemini-2.5-flash"},
        }
    }
    fo_cfg = FailoverPrivacyConfig(cloud_failover_unlocked=True, allow_local_to_cloud_failover=True)
    prev_mode = privacy_manager.get_mode()
    try:
        privacy_manager.set_session("incognito_test_sess", "incognito")
        decision = resolve_execution_backend(
            cfg,
            fo_cfg,
            force_offline=False,
            ollama_probe_fn=lambda _c: (False, ""),
        )
        assert decision.use_llm is False
        assert decision.failover_mode == "local_unavailable_template_only"
    finally:
        privacy_manager.set_session("normal_restore", prev_mode)


def test_failover_local_to_cloud_allowed_only_on_explicit_unlock_and_normal_mode():
    cfg = {
        "backend": {
            "type": "ollama",
            "ollama": {"url": "http://localhost:11434", "model": "qwen3:8b"},
            "cloud": {"model": "gemini/gemini-2.5-flash"},
        }
    }
    fo_cfg = FailoverPrivacyConfig(cloud_failover_unlocked=True, allow_local_to_cloud_failover=True)
    prev_mode = privacy_manager.get_mode()
    try:
        privacy_manager.set_session("normal_test_sess", "normal")
        decision = resolve_execution_backend(
            cfg,
            fo_cfg,
            force_offline=False,
            ollama_probe_fn=lambda _c: (False, ""),
        )
        assert decision.use_llm is True
        assert decision.backend_type == "cloud"
        assert decision.failover_mode == "local_to_cloud_opt_in"
    finally:
        privacy_manager.set_session("normal_restore", prev_mode)


def test_failover_cloud_to_local_when_offline_is_safe():
    cfg = {
        "backend": {
            "type": "cloud",
            "cloud": {"model": "gemini/gemini-2.5-flash"},
            "ollama": {"url": "http://localhost:11434", "model": "llama3.2:3b"},
        }
    }
    fo_cfg = FailoverPrivacyConfig(offline_fallback_to_local=True)
    decision = resolve_execution_backend(
        cfg,
        fo_cfg,
        force_offline=True,
        ollama_probe_fn=lambda _c: (True, "llama3.2:3b"),
    )
    assert decision.use_llm is True
    assert decision.backend_type == "ollama"
    assert decision.failover_mode == "cloud_to_local_offline"
    assert decision.effective_config["backend"]["type"] == "ollama"


# ── PHASE 1.4: GLOBAL PRESETS CASCADE & POLICY ────────────────────────────────

def test_global_preset_soul_companion_schema_and_merger():
    soul = SoulProfile(
        companion=SoulCompanion(
            proactive_enabled=True,
            autonomy_profile="kitt",
            dedicated_preset_id="urania_light_local",
            address_user_as="Comandante",
            proactive_instructions="Be witty like KITT.",
            rule_overrides={
                EVT_NET_RESTORED: SoulCompanionRuleOverride(enabled=True, style_mode="template_fast")
            },
        )
    )
    merged = merge_soul_into_config({"ai": {}, "backend": {"type": "ollama"}}, soul)
    assert merged["companion"]["autonomy_profile"] == "kitt"
    assert merged["companion"]["dedicated_preset_id"] == "urania_light_local"
    assert merged["companion"]["address_user_as"] == "Comandante"

    # Backward compatibility: empty preset loads cleanly
    legacy = SoulProfile.model_validate({"meta": {"id": "old_soul", "name": "Old Soul"}})
    assert legacy.companion.proactive_enabled is None
    assert legacy.companion.dedicated_preset_id is None


def test_policy_cascade_master_switch_and_preset_override():
    evaluator = PolicyEvaluator()
    cfg = CompanionConfig(enabled=True, autonomy_profile="jarvis")
    ev = event_bus.build_event_envelope(EVT_NET_RESTORED, {"downtime_sec": 75}, severity="important")

    # 1. Master Switch OFF blocks immediately
    cfg_off = CompanionConfig(enabled=False)
    d_off = evaluator.evaluate(ev, cfg_off, active_preset_override={}, now_dt=datetime(2026, 12, 9, 14, 0))
    assert d_off.allowed is False
    assert d_off.reason == "master_switch_off"

    # 2. Preset proactive_enabled=False blocks even if Hub is ON
    d_mute = evaluator.evaluate(
        ev,
        cfg,
        active_preset_override={"_preset_id": "deep_focus", "proactive_enabled": False},
        now_dt=datetime(2026, 12, 9, 14, 0),
    )
    assert d_mute.allowed is False
    assert d_mute.reason == "disabled_by_preset:deep_focus"

    # 3. Preset Teletraan switches style_mode to template_fast and applies dedicated preset override
    d_tel = evaluator.evaluate(
        ev,
        cfg,
        active_preset_override={
            "_preset_id": "sentry",
            "autonomy_profile": "teletraan",
            "dedicated_preset_id": "urania_local_voice",
            "address_user_as": "Tony",
        },
        now_dt=datetime(2026, 12, 9, 14, 0),
        ignore_cooldowns=True,
    )
    assert d_tel.allowed is True
    assert d_tel.effective_style_mode == "template_fast"
    assert d_tel.effective_preset_id == "urania_local_voice"
    assert d_tel.effective_address_user_as == "Tony"

    # 4. Quiet hours mute non-critical voice_tts while keeping webui_toast
    d_quiet = evaluator.evaluate(
        ev,
        cfg,
        active_preset_override={},
        now_dt=datetime(2026, 12, 9, 2, 15),
        ignore_cooldowns=True,
    )
    assert d_quiet.allowed is True
    assert "voice_tts" not in d_quiet.effective_channels
    assert "webui_toast" in d_quiet.effective_channels


def test_journal_incognito_never_writes_to_disk(tmp_path):
    db_file = str(tmp_path / "journal.db")
    journal = ProactiveJournal(db_path=db_file)
    prev_mode = privacy_manager.get_mode()
    try:
        privacy_manager.set_session("inc_j_test", "incognito")
        entry = journal.record(
            event_id="evt_inc1",
            event_type=EVT_NET_LOST,
            source="TEST",
            severity="important",
            payload={"reason": "test"},
            delivered_text="Offline alert",
            channels=["webui_toast"],
        )
        assert entry["ram_only"] is True
        assert not os.path.exists(db_file)
        assert len(journal.get_recent()) == 1

        # Normal mode DOES persist to SQLite
        privacy_manager.set_session("norm_j_test", "normal")
        entry2 = journal.record(
            event_id="evt_norm1",
            event_type=EVT_NET_RESTORED,
            source="TEST",
            severity="important",
            payload={"downtime_sec": 30},
            delivered_text="Back online",
            channels=["webui_toast"],
        )
        assert entry2["ram_only"] is False
        assert os.path.isfile(db_file)
        assert journal.get_recent()[0]["event_id"] == "evt_norm1"
    finally:
        privacy_manager.set_session("norm_restore", prev_mode)


# ── PHASE 1.6 & 1.7: SYS NET WATCHDOG + E2E OUTAGE/RESTORE SIMULATION ────────

def test_sys_net_watchdog_outage_restore_ip_proxy_and_arp_e2e(tmp_path):
    captured_events = []

    def _capture(ev):
        captured_events.append(ev)

    event_bus.subscribe("*", _capture)
    try:
        state = {"online": True, "ip": "87.14.1.10", "proxy_ok": True, "proxy_url": "socks5://127.0.0.1:9150"}
        wd = NetworkWatchdog(
            connectivity_probe_fn=lambda h, p, t: state["online"],
            public_ip_probe_fn=lambda t: state["ip"] if state["online"] else None,
            proxy_probe_fn=lambda u, t: state["proxy_ok"],
            proxy_url_reader_fn=lambda: state["proxy_url"],
        )
        wd.configure({"fail_threshold": 2, "arp_scan_enabled": True, "public_ip_interval_sec": 60})

        arp_initial = """
        Interface: 192.168.1.50 --- 0x6
          Internet Address      Physical Address      Type
          192.168.1.1           aa-bb-cc-dd-ee-01     dynamic
          224.0.0.22            01-00-5e-00-00-16     static
          255.255.255.255       ff-ff-ff-ff-ff-ff     static
        """
        # Poll 1 (t=1000): Online baseline + initial ARP auto-trust (ignores multicast/broadcast)
        r1 = wd.poll_once(now=1000.0, arp_output_override=arp_initial)
        assert r1["online"] is True
        assert r1["emitted"] == []
        assert len(wd.get_known_devices()) == 1

        # Poll 2 & 3 (t=1010, t=1020): Network drops (2 consecutive misses -> net.connectivity.lost)
        state["online"] = False
        r2 = wd.poll_once(now=1010.0)
        assert r2["emitted"] == []  # Debounced (1st miss)
        r3 = wd.poll_once(now=1020.0)
        assert EVT_NET_LOST in r3["emitted"]

        # Poll 4 (t=1145): Network restored after 125s with new IP -> net.connectivity.restored
        state["online"] = True
        state["ip"] = "87.18.99.44"
        r4 = wd.poll_once(now=1145.0)
        assert EVT_NET_RESTORED in r4["emitted"]
        restored_ev = [e for e in captured_events if e["type"] == EVT_NET_RESTORED][-1]
        assert restored_ev["payload"]["downtime_sec"] == 125
        assert restored_ev["payload"]["ip_changed"] is True

        # Poll 5 (t=1160): Proxy drops -> net.vpn_or_proxy.dropped
        state["proxy_ok"] = False
        r5 = wd.poll_once(now=1160.0)
        assert EVT_NET_PROXY_DROPPED in r5["emitted"]

        # Poll 6 (t=1230): New unknown LAN device appears -> net.lan.unknown_device
        arp_intruder = arp_initial + "\n  192.168.1.147         12-34-56-78-9a-bc     dynamic\n"
        r6 = wd.poll_once(now=1230.0, arp_output_override=arp_intruder)
        assert EVT_NET_LAN_UNKNOWN in r6["emitted"]
        intruder_ev = [e for e in captured_events if e["type"] == EVT_NET_LAN_UNKNOWN][-1]
        assert intruder_ev["payload"]["mac"] == "12:34:56:78:9a:bc"

        # Trusting the MAC clears future alerts
        wd.trust_device("12-34-56-78-9A-BC")
        r7 = wd.poll_once(now=1300.0, arp_output_override=arp_intruder)
        assert EVT_NET_LAN_UNKNOWN not in r7["emitted"]
    finally:
        event_bus.unsubscribe("*", _capture)


def test_proactive_engine_end_to_end_template_composition(tmp_path):
    engine = ProactiveEngine()
    engine._journal = ProactiveJournal(db_path=str(tmp_path / "e2e_journal.db"))
    cfg = CompanionConfig(
        enabled=True,
        autonomy_profile="jarvis",
        default_style_mode="template_fast",
        address_user_as="Tony",
    )
    ev = event_bus.build_event_envelope(
        EVT_NET_RESTORED,
        {"downtime_sec": 125, "interface": "Wi-Fi"},
        source="HPM_SYS_NET",
        severity="important",
    )
    res = engine.process_event(ev, cfg_override=cfg, active_preset_override={}, dry_run=True, ignore_cooldowns=True)
    assert res["ok"] is True
    assert res["delivered"] is True
    assert "Tony" in res["event"]["text"]
    assert "2 minuti" in res["event"]["text"] or "2 minutes" in res["event"]["text"]

    # Verify SYNCHRONIZED + markdown cleanup for clean speech
    from hecos.core.proactive.composer import _strip_thinking_tags
    assert _strip_thinking_tags("<think>plan</think>\nSYNCHRONIZED\n**Sistema online, Admin!**") == "Sistema online, Admin!"

    # Verify disabled rule preview works when user clicks Test button explicitly
    # (isolate from live user session_paused DND switch)
    from hecos.core.proactive.config import store as _cmp_store
    _orig_load = _cmp_store.load_companion_config
    _unpaused_cfg = cfg.model_copy(deep=True)
    _unpaused_cfg.session_paused = False
    with patch("hecos.core.proactive.engine.load_companion_config", return_value=_unpaused_cfg), \
         patch("hecos.core.proactive.config.store.load_companion_config", return_value=_unpaused_cfg):
        res_prev = engine.trigger_test_event("companion.wellbeing.late_night", dry_run=True, ignore_rule_disabled=True)
        assert res_prev["ok"] is True
        assert res_prev["delivered"] is True
        assert res_prev["event"]["text"]

        # Verify once-per-boot startup check-in fires once and does not spam (dry_run for fast CI)
        res_boot1 = engine.trigger_startup_checkin(from_browser=True, dry_run=True)
        assert res_boot1["ok"] is True
        res_boot2 = engine.trigger_startup_checkin(from_browser=True, dry_run=True)
        assert res_boot2.get("already_announced") is True


def test_multilanguage_spoken_resolver_and_creative_live_anti_repetition():
    from hecos.core.proactive.generation import (
        generate_dynamic_announcement,
        get_phrase_memory,
        render_localized_template,
        resolve_spoken_language,
    )
    from hecos.core.proactive.policy import PolicyDecision

    # 1. Auto language resolves from TTS voice locale (e.g. Piper Italian) even when system UI is 'en'
    lang_auto, src = resolve_spoken_language("auto", {"language": "en", "ai": {"tts_voice": "it_IT-paola-medium.onnx"}})
    assert lang_auto == "it"
    assert src == "tts_voice_locale"

    # Explicit language always wins
    lang_fr, src_fr = resolve_spoken_language("fr", {"language": "en", "ai": {"tts_voice": "it_IT-paola-medium.onnx"}})
    assert lang_fr == "fr"
    assert src_fr == "explicit_config"

    # 2. Localized static templates dynamically translate without hardcoded Italian lock-in
    dec = PolicyDecision(
        allowed=True,
        reason="allowed",
        event_type=EVT_NET_RESTORED,
        severity="important",
        autonomy_profile="hecos",
        effective_channels=["webui_toast"],
        effective_style_mode="template_fast",
        effective_precision_mode="conversational",
        effective_address_user_as="Tony",
        fallback_template="",
    )
    ev = event_bus.build_event_envelope(EVT_NET_RESTORED, {"downtime_sec": 65})
    assert "online" in render_localized_template(ev, dec, lang="en").lower()
    assert "rete" in render_localized_template(ev, dec, lang="it").lower()
    assert "réseau" in render_localized_template(ev, dec, lang="fr").lower()
    assert "netzwerk" in render_localized_template(ev, dec, lang="de").lower()

    # 3. Creative Live sends ZERO hardcoded reference line, enforces spoken language & injects anti-repetition memory
    mem = get_phrase_memory()
    mem.clear()
    captured_prompts = []

    def _fake_llm(user_text, external_config=None, **_kwargs):
        captured_prompts.append((user_text, external_config))
        return f"Frase creativa numero {len(captured_prompts)} per Tony!"

    cfg = CompanionConfig(default_style_mode="creative_live", language="it")
    base_eff = {"ai": {}, "backend": {"type": "ollama", "ollama": {"model": "qwen3:8b", "temperature": 0.6}}}

    out1 = generate_dynamic_announcement(
        ev, dec, cfg,
        effective_cfg=base_eff, backend_type="ollama", lang_code="it",
        localized_reference="HARDCODED_SHOULD_NOT_APPEAR", style_mode="creative_live",
        llm_generate_fn=_fake_llm,
    )
    out2 = generate_dynamic_announcement(
        ev, dec, cfg,
        effective_cfg=base_eff, backend_type="ollama", lang_code="it",
        localized_reference="HARDCODED_SHOULD_NOT_APPEAR", style_mode="creative_live",
        llm_generate_fn=_fake_llm,
    )
    assert out1 == "Frase creativa numero 1 per Tony!"
    assert out2 == "Frase creativa numero 2 per Tony!"
    assert "HARDCODED_SHOULD_NOT_APPEAR" not in captured_prompts[0][0]
    assert "Italian (IT)" in captured_prompts[0][1]["ai"]["special_instructions"]
    assert captured_prompts[0][1]["backend"]["ollama"]["temperature"] >= 0.88
    # Second prompt MUST contain the first phrase in its anti-repetition block
    assert "Frase creativa numero 1 per Tony!" in captured_prompts[1][0]


# ── PHASE 1.5: WEBUI COMPANION EXTENSION FLASK ROUTES ────────────────────────

def test_webui_companion_extension_routes_and_privacy_lock():
    from flask import Flask
    from flask_login import LoginManager, UserMixin

    app = Flask(__name__)
    app.secret_key = "test-companion-secret"
    app.config["LOGIN_DISABLED"] = True
    lm = LoginManager()
    lm.init_app(app)

    from hecos.modules.web_ui.extensions.companion.main import init_routes
    from hecos.core.proactive.config.store import load_companion_config, save_companion_config

    orig_cfg = load_companion_config(force_reload=True)
    try:
        with patch("hecos.modules.web_ui.extensions.companion.main.start_proactive"):
            init_routes(app)

        client = app.test_client()

        # GET /api/ext/companion/config
        r = client.get("/api/ext/companion/config")
        assert r.status_code == 200
        data = r.get_json()
        assert data["ok"] is True
        assert data["defaults"]["autonomy_profile"] == "hecos"
        assert "categories" in data and "network" in data["categories"] and "companion" in data["categories"]
        assert data["config"]["failover"]["cloud_failover_unlocked"] is False
        assert data["config"]["failover"]["allow_local_to_cloud_failover"] is False

        # POST attempting to enable Cloud failover WITHOUT unlocking -> MUST remain False!
        r_lock = client.post(
            "/api/ext/companion/config",
            json={
                "autonomy_profile": "hecos",
                "failover": {"cloud_failover_unlocked": False, "allow_local_to_cloud_failover": True},
            },
        )
        assert r_lock.status_code == 200
        locked_data = r_lock.get_json()
        assert locked_data["config"]["autonomy_profile"] == "hecos"
        assert locked_data["config"]["failover"]["allow_local_to_cloud_failover"] is False

        # POST /api/ext/companion/toggle (called by Module Manager -> Built-in)
        r_tog = client.post("/api/ext/companion/toggle", json={"enabled": False})
        assert r_tog.status_code == 200
        assert r_tog.get_json()["enabled"] is False

        # Verify POST /api/ext/companion/config cannot bypass Module Manager's disabled state
        r_bypass = client.post("/api/ext/companion/config", json={"enabled": True})
        assert r_bypass.status_code == 200
        assert r_bypass.get_json()["config"]["enabled"] is False

        # Re-enable via Module Manager toggle and run dry_run test event
        client.post("/api/ext/companion/toggle", json={"enabled": True})
        r_test = client.post(
            "/api/ext/companion/test",
            json={"event_type": EVT_NET_RESTORED, "dry_run": True, "simulate_offline": True},
        )
        assert r_test.status_code == 200
        test_data = r_test.get_json()
        assert test_data["ok"] is True

        # Verify static asset delivery (including split hub/ and chat/ modules)
        for asset in (
            "/ext/companion/static/css/companion.css",
            "/ext/companion/static/css/companion_journal.css",
            "/ext/companion/static/js/companion_hub.js",
            "/ext/companion/static/js/companion_chat_hook.js",
            "/ext/companion/static/js/chat/companion_chat_audio.js",
            "/ext/companion/static/js/chat/companion_chat_bubbles.js",
            "/ext/companion/static/js/hub/hub_utils.js",
            "/ext/companion/static/js/hub/hub_rules_bulk.js",
            "/ext/companion/static/js/hub/hub_rules.js",
            "/ext/companion/static/js/hub/hub_event_editor_ui.js",
            "/ext/companion/static/js/hub/hub_event_editor.js",
            "/ext/companion/static/js/hub/hub_journal.js",
            "/ext/companion/static/js/hub/hub_telemetry_lan.js",
            "/ext/companion/static/js/hub/hub_core.js",
        ):
            r_asset = client.get(asset)
            assert r_asset.status_code == 200, f"Asset missing: {asset}"

        # Verify locales JSON validity & key parity
        loc_dir = Path(HECOS_DIR) / "modules" / "web_ui" / "extensions" / "companion" / "locales"
        en_keys = set(json.loads((loc_dir / "en.json").read_text(encoding="utf-8")).keys())
        it_keys = set(json.loads((loc_dir / "it.json").read_text(encoding="utf-8")).keys())
        es_keys = set(json.loads((loc_dir / "es.json").read_text(encoding="utf-8")).keys())
        assert en_keys == it_keys == es_keys
    finally:
        save_companion_config(orig_cfg)


def test_proactive_outbox_chat_channel_sse_and_incognito_persistence(tmp_path):
    """Verify webui_chat sets show_in_chat, emits companion_event SSE once, and persists cleanly (Incognito RAM-only)."""
    from hecos.core.proactive.composer import ComposedAnnouncement
    from hecos.core.proactive.outbox import ProactiveOutbox
    from hecos.core.proactive.policy import PolicyDecision
    from hecos.memory import session_manager

    journal = ProactiveJournal(db_path=str(tmp_path / "journal.db"))
    outbox = ProactiveOutbox(journal)

    emitted_sse = []

    class _FakeSM:
        def add_event(self, event_name, payload):
            emitted_sse.append((event_name, payload))

    prev_sid = privacy_manager.get_session_id()
    prev_mode = privacy_manager.get_mode()
    inc_sid = session_manager.create_session(title="Incognito Proactive Test", privacy_mode="incognito")
    try:
        privacy_manager.set_session(inc_sid, "incognito")

        decision = PolicyDecision(
            allowed=True,
            reason="allowed",
            event_type=EVT_NET_RESTORED,
            severity="important",
            autonomy_profile="hecos",
            effective_channels=["webui_chat"],
            effective_style_mode="template_fast",
            effective_address_user_as="Admin",
        )
        composed = ComposedAnnouncement(
            text="Connessione ripristinata, Admin.",
            preset_id="urania_9800_gp",
            preset_name="Urania 9800 GP",
            persona_name="Urania_9800",
            avatar_url="/personas/Urania_9800/avatars/Urania.png",
            avatar_type="image",
            backend_used="template",
            failover_mode="template_fast",
            style_used="template_fast",
            language="it",
            merged_config={"ai": {"active_personality": "Urania_9800"}},
        )
        ev = event_bus.build_event_envelope(EVT_NET_RESTORED, {"downtime_sec": 20}, severity="important")

        with patch("hecos.modules.web_ui.server.get_state_manager", return_value=_FakeSM()):
            res = outbox.dispatch(ev, decision, composed, dry_run=False)

        assert res["ok"] is True
        assert res["delivered"] is True
        sse_ev = res["event"]
        assert sse_ev["event_id"] == ev["id"]
        assert sse_ev["show_in_chat"] is True
        assert sse_ev["show_toast"] is False
        assert sse_ev["session_id"] == inc_sid
        assert sse_ev["persona_name"] == "Urania_9800"
        assert sse_ev["avatar_url"] == "/personas/Urania_9800/avatars/Urania.png"
        assert sse_ev["avatar_type"] == "image"

        # Exactly one companion_event SSE emitted, and ZERO duplicate chat_background_append
        assert [name for name, _ in emitted_sse] == ["companion_event"]

        # Persisted in Incognito RAM session (zero disk writes) with real Soul persona_name for avatar resolution
        ram_msgs = session_manager.get_session_messages(inc_sid)
        assert len(ram_msgs) == 1
        assert ram_msgs[0]["role"] == "assistant"
        assert ram_msgs[0]["message"] == "Connessione ripristinata, Admin."
        assert ram_msgs[0]["persona_name"] == "Urania_9800"
        meta = json.loads(ram_msgs[0]["model_info"])
        assert meta["proactive"] is True
        assert meta["event_id"] == ev["id"]
        assert meta["global_preset"] == "Urania 9800 GP"
        assert meta["persona_name"] == "Urania_9800"

        # Dry run must NOT append a second message to the session
        with patch("hecos.modules.web_ui.server.get_state_manager", return_value=_FakeSM()):
            outbox.dispatch(ev, decision, composed, dry_run=True)
        assert len(session_manager.get_session_messages(inc_sid)) == 1
    finally:
        session_manager.delete_session(inc_sid)
        if prev_sid:
            privacy_manager.set_session(prev_sid, prev_mode)


def test_proactive_three_level_style_inheritance_and_rapid_voice_bypass():
    """Verify Global -> Section/Category -> Rule style inheritance, preset preservation, and rapid_voice bypass."""
    from hecos.core.proactive.policy import PolicyEvaluator
    from hecos.core.proactive.events.schema import ProactiveEventDefinition
    from hecos.core.proactive.presets import build_pack_from_config, apply_preset_to_config

    pe = PolicyEvaluator()
    cfg = CompanionConfig(
        enabled=True,
        autonomy_profile="hecos",
        default_style_mode="creative_live",
        category_styles={"vision": "persona_llm"},
    )
    cfg.context_guards.quiet_hours_enabled = False
    cfg.context_guards.global_voice_cooldown_sec = 45
    cfg.rules["vision.live.commentary"].enabled = True
    cfg.rules["vision.live.commentary"].style_mode = None
    cfg.rules["vision.live.interaction"].enabled = True
    cfg.rules["vision.live.interaction"].style_mode = "template_fast"
    cfg.rules["net.connectivity.restored"].enabled = True
    cfg.rules["net.connectivity.restored"].style_mode = None

    # 1. Rule=None + Category(vision)=persona_llm -> inherits persona_llm from Section
    ev_vis_c = event_bus.build_event_envelope(
        "vision.live.commentary",
        {"category": "pet", "scene_summary": "Cat jumped on desk.", "rapid_voice": True},
        severity="info",
    )
    d_vis_c = pe.evaluate(ev_vis_c, cfg, active_preset_override={}, now_ts=1000.0)
    assert d_vis_c.allowed is True
    assert d_vis_c.effective_style_mode == "persona_llm"
    assert "voice_tts" in d_vis_c.effective_channels

    # 2. Rule=template_fast overrides Category(vision)=persona_llm + rapid_voice=True bypasses 45s voice cooldown (dt=5s)
    ev_vis_i = event_bus.build_event_envelope(
        "vision.live.interaction",
        {"category": "object_shown", "subject": "remote", "rapid_voice": True},
        severity="info",
    )
    d_vis_i = pe.evaluate(ev_vis_i, cfg, active_preset_override={}, now_ts=1005.0)
    assert d_vis_i.allowed is True
    assert d_vis_i.effective_style_mode == "template_fast"
    assert "voice_tts" in d_vis_i.effective_channels

    # 3. Rule=None + Category(network)=unset -> falls back to Global(creative_live), and rapid_voice=False respects 45s voice cooldown
    ev_net = event_bus.build_event_envelope("net.connectivity.restored", {"downtime_sec": 30}, severity="important")
    d_net = pe.evaluate(ev_net, cfg, active_preset_override={}, now_ts=1010.0)
    assert d_net.allowed is True
    assert d_net.effective_style_mode == "creative_live"
    assert "voice_tts" not in d_net.effective_channels

    # 4. Preset export/apply preserves category_styles & event description
    cfg.custom_events["custom.desk_stretch"] = ProactiveEventDefinition(
        id="custom.desk_stretch",
        category="care",
        description="Reminds user to stretch their back every 90 minutes.",
        label_en="Desk Stretch",
    )
    pack = build_pack_from_config(cfg, preset_id="inherit_test", name="Inherit Test")
    assert pack.category_styles == {"vision": "persona_llm"}
    restored = apply_preset_to_config(CompanionConfig(), pack)
    assert restored.category_styles == {"vision": "persona_llm"}
    assert restored.custom_events["custom.desk_stretch"].description == "Reminds user to stretch their back every 90 minutes."


def test_proactive_model_info_tooltip_parity_with_sidebar():
    """Verify proactive model_info includes full Model/Backend/Preset/Soul/Inference/TTS fields like sidebar & normal chat."""
    from hecos.core.proactive.chat_bridge import build_proactive_model_info

    merged_cfg = {
        "ai": {"active_personality": "Urania_9800.yaml", "tts_engine": "piper", "tts_voice": "it_IT-paola-medium.onnx"},
        "voice": {"tts_engine": "piper", "tts_voice": "it_IT-paola-medium.onnx"},
        "backend": {
            "type": "ollama",
            "ollama": {
                "model": "masska129/gemma-4-abliterated:12b-qat",
                "temperature": 0.88,
                "top_p": 0.92,
                "repeat_penalty": 1.16,
                "num_ctx": 40960,
                "num_predict": 104,
                "num_gpu": 99,
            },
        },
        "llm": {"temperature": 0.7, "top_p": 0.9, "repeat_penalty": 1.1, "num_ctx": 4096, "num_predict": 512},
    }
    info = build_proactive_model_info(
        event_id="evt_tip1",
        event_type="vision.live.commentary",
        severity="info",
        source="VISION_LIVE",
        preset_id="urania_9800_gp",
        preset_name="Urania 9800 GP",
        persona_name="Urania_9800",
        backend_used="ollama",
        style_used="creative_live",
        merged_config=merged_cfg,
    )
    assert info["proactive"] is True
    assert info["model"] == "masska129/gemma-4-abliterated:12b-qat"
    assert info["backend"] == "ollama"
    assert "ollama" in info["backend_label"].lower() and "creative_live" in info["backend_label"]
    assert info["global_preset"] == "Urania 9800 GP"
    assert info["persona"] == "Urania_9800"
    assert info["persona_name"] == "Urania_9800"
    assert info["temperature"] == 0.88
    assert info["top_p"] == 0.92
    assert info["repeat_penalty"] == 1.16
    assert info["num_ctx"] == 40960
    assert info["num_predict"] == 104
    assert info["num_gpu"] == 99
    assert info["tts_engine"] == "piper"
    assert "paola" in info["tts_voice"]


def test_proactive_speaking_status_exposed_and_cleared_on_audio_stop():
    """Verify /api/audio/speaking/start -> /hecos/status yellow speaking tracking -> /api/audio/stop reset."""
    from types import SimpleNamespace
    import logging
    from flask import Flask
    from hecos.modules.web_ui.routes_audio_controls import register_audio_controls_routes
    from hecos.modules.web_ui.routes_system_status import init_system_status_routes

    app = Flask("speaking_status_test")
    app.secret_key = "test-secret"
    log = logging.getLogger("speaking_status_test")
    sm = SimpleNamespace(
        listening_status=True,
        voice_status=True,
        push_to_talk=False,
        last_tool=None,
        last_tokens_prompt=0,
        last_tokens_completion=0,
        last_model="test",
        system_speaking=False,
        speaking_session_id=None,
        speaking_persona="",
        speaking_source="",
    )
    cfg_mgr = SimpleNamespace(config={"ai": {}, "backend": {"type": "ollama", "ollama": {"model": "gemma"}}, "routing_engine": {}}, yaml_path="")
    register_audio_controls_routes(app, cfg_mgr, ".", log, get_sm=lambda: sm)
    init_system_status_routes(app, cfg_mgr, ".", log, get_sm=lambda: sm, cpu_cache={"v": 0}, get_vram_usage=lambda: "0%")

    cl = app.test_client()
    r1 = cl.post("/api/audio/speaking/start", json={"session_id": "sess_proactive_99", "persona_name": "Urania_9800", "source": "companion"})
    assert r1.status_code == 200 and r1.get_json()["ok"] is True

    st1 = cl.get("/hecos/status").get_json()
    assert st1["system_speaking"] is True
    assert st1["speaking_session_id"] == "sess_proactive_99"
    assert st1["speaking_persona"] == "Urania_9800"
    assert st1["speaking_source"] == "companion"

    with patch("hecos.core.audio.tts_manager.TTSManager.stop") as mock_stop:
        r2 = cl.post("/api/audio/stop")
        assert r2.status_code == 200 and r2.get_json()["ok"] is True
        mock_stop.assert_called_once()

    st2 = cl.get("/hecos/status").get_json()
    assert st2["system_speaking"] is False
    assert st2["speaking_session_id"] is None


def test_proactive_voice_dispatcher_respects_global_voice_toggle(tmp_path):
    """When sidebar Voice Output toggle (`voice_status`) is OFF, Proactive Companion must skip TTS completely."""
    from hecos.core.proactive.composer import ComposedAnnouncement
    from hecos.core.proactive.journal import ProactiveJournal
    from hecos.core.proactive.outbox import ProactiveOutbox
    from hecos.core.proactive.policy import PolicyDecision
    from hecos.core.proactive.voice_dispatcher import ProactiveVoiceDispatcher

    dispatcher = ProactiveVoiceDispatcher()
    with patch("hecos.core.proactive.voice_dispatcher.is_global_voice_enabled", return_value=False), \
         patch("hecos.core.audio.tts_manager.TTSManager.generate_wav") as mock_gen:
        audio_url, auto_play = dispatcher.synthesize_and_route(
            "Vedo una tazza di caffè!",
            {},
            voice_output="auto",
        )
        assert audio_url == ""
        assert auto_play is False
        mock_gen.assert_not_called()

    journal = ProactiveJournal(db_path=str(tmp_path / "journal.db"))
    outbox = ProactiveOutbox(journal)
    decision = PolicyDecision(
        allowed=True,
        reason="allowed",
        event_type="vision.live.commentary",
        severity="info",
        autonomy_profile="hecos",
        effective_channels=["voice_tts", "webui_chat", "webui_toast"],
    )
    composed = ComposedAnnouncement(
        text="Vedo una tazza di caffè!",
        spoken_text="Vedo una tazza di caffè!",
        language="it",
        preset_id="urania_9800_gp",
        preset_name="Urania 9800 GP",
        persona_name="Urania_9800",
        avatar_url="",
        avatar_type="image",
        backend_used="ollama",
        style_used="creative_live",
        failover_mode="primary",
        merged_config={},
    )
    with patch("hecos.core.proactive.outbox.is_global_voice_enabled", return_value=False), \
         patch("hecos.core.proactive.voice_dispatcher.is_global_voice_enabled", return_value=False), \
         patch("hecos.core.proactive.outbox.append_proactive_message_to_active_session", return_value="sess_1"), \
         patch.object(ProactiveOutbox, "_emit_webui_sse", return_value=True) as mock_sse, \
         patch("hecos.core.audio.tts_manager.TTSManager.generate_wav") as mock_gen:
        res = outbox.dispatch(
            {"id": "evt_mute_1", "type": "vision.live.commentary", "source": "VISION_LIVE"},
            decision,
            composed,
        )
        mock_gen.assert_not_called()
        assert res["event"]["audio_url"] == ""
        assert res["event"]["auto_play_browser"] is False
        assert "voice_tts" not in res["event"]["channels"]
        assert "voice_tts" not in res["journal_entry"]["channels"]
        assert "webui_chat" in res["journal_entry"]["channels"]
        mock_sse.assert_called_once()


def test_toggle_tts_off_cancels_proactive_playback():
    """Toggling Voice Output OFF via /api/audio/toggle/tts immediately stops any active Proactive playback."""
    from types import SimpleNamespace
    import logging
    from flask import Flask
    from hecos.modules.web_ui.routes_audio_controls import register_audio_controls_routes

    app = Flask("toggle_tts_proactive_stop")
    app.secret_key = "test-secret"
    log = logging.getLogger("toggle_tts_proactive_stop")
    sm = SimpleNamespace(voice_status=True, listening_status=True, push_to_talk=False)
    cfg_mgr = SimpleNamespace(config={}, yaml_path="")
    register_audio_controls_routes(app, cfg_mgr, ".", log, get_sm=lambda: sm)

    cl = app.test_client()
    fake_acfg = {"voice_status": True}
    with patch("hecos.core.audio.device_manager.get_audio_config", return_value=fake_acfg), \
         patch("hecos.core.audio.device_manager._save_audio_config", return_value=True), \
         patch("hecos.core.proactive.voice_dispatcher.ProactiveVoiceDispatcher.stop_active_playback") as mock_stop:
        r = cl.post("/api/audio/toggle/tts")
        assert r.status_code == 200
        body = r.get_json()
        assert body["ok"] is True
        assert body["voice_status"] is False
        assert sm.voice_status is False
        mock_stop.assert_called_once()



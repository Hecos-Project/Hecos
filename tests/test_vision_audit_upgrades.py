"""
tests/test_vision_audit_upgrades.py
Unit tests for modular, user-configurable Vision optimizations:
- Fast OpenCV BGR resize encoder (with safe Pillow fallback on dimension mismatch)
- Configurable Live Vision prompt builder (modes, focus tags, custom prompt, single-pass)
- Live commentary GPU concurrency guard (with TTL expiry)
- Dedicated Ollama num_ctx override in VisionInspector (0 inherits system default)
- Single-pass precomposed_text fast path in Proactive composer
- LiveVisionWatcher silent_context mode, duplicate_window_sec, and emit_severity
"""
from __future__ import annotations

import base64
import io
import json
import os
import sys
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.config.schemas.vision_schema import (
    VisionConfig,
    VisionLiveVisionConfig,
    VisionOpticalPrivacyConfig,
)
from hecos.core.proactive.composer import compose_announcement
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.policy import PolicyDecision
from hecos.core.vision_core.camera.frame_broker import EphemeralFrame
from hecos.core.vision_core.camera.frame_encoder import encode_frame_to_b64_dict
from hecos.core.vision_core.scene.live_prompt_builder import build_live_vlm_prompt
from hecos.core.vision_core.scene.live_runtime_guard import (
    is_live_commentary_active,
    track_live_commentary,
)
from hecos.core.vision_core.scene.live_watcher import (
    EVT_VISION_LIVE_INTERACTION,
    LiveVisionWatcher,
)
from hecos.modules.web_ui.vision.inspector import _inspect_via_ollama


def _make_bgr_frame(w: int = 1280, h: int = 720, color=(40, 90, 160)) -> EphemeralFrame:
    bgr = np.zeros((h, w, 3), dtype=np.uint8)
    bgr[:, :] = color
    ok, enc = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    assert ok
    return EphemeralFrame(
        bgr=bgr,
        jpeg_bytes=enc.tobytes(),
        width=w,
        height=h,
        source_id="usb_0",
        source_kind="usb",
        captured_at=1000.0,
    )


def test_frame_encoder_prefers_bgr_and_falls_back_cleanly():
    fr = _make_bgr_frame(1280, 720)
    with patch("hecos.core.vision_core.camera.frame_encoder._encode_jpeg_bytes_resized") as mock_pil:
        out = encode_frame_to_b64_dict(
            bgr=fr.bgr, jpeg_bytes=fr.jpeg_bytes, width=fr.width, height=fr.height, max_px=640, jpeg_quality=80
        )
        mock_pil.assert_not_called()
    with Image.open(io.BytesIO(base64.b64decode(out["data_b64"]))) as im:
        assert im.size == (640, 360)

    # Mismatched bgr dimensions must safely fall back to jpeg_bytes
    small_bgr = np.zeros((120, 160, 3), dtype=np.uint8)
    out_fb = encode_frame_to_b64_dict(
        bgr=small_bgr, jpeg_bytes=fr.jpeg_bytes, width=1280, height=720, max_px=512, jpeg_quality=80
    )
    with Image.open(io.BytesIO(base64.b64decode(out_fb["data_b64"]))) as im:
        assert max(im.size) == 512


def test_live_prompt_builder_configurable_modes_and_focus():
    p_cont = build_live_vlm_prompt(
        camera_id="usb_0",
        camera_name="Desk Cam",
        time_of_day="evening",
        history=[],
        now_ts=1000.0,
        commentary_mode="continuous",
        observation_focus=["attire_appearance", "expression"],
        custom_focus_prompt="Note posture clearly.",
        single_pass_commentary=True,
        language_name="Italian",
    )
    assert "Re-inspect the ENTIRE frame fresh" in p_cont
    assert "state of dress" in p_cont
    assert "facial expression" in p_cont
    assert "Note posture clearly." in p_cont
    assert '"comment_text"' in p_cont
    assert "Italian" in p_cont

    p_silent = build_live_vlm_prompt(
        camera_id="usb_0",
        camera_name="Desk Cam",
        time_of_day="night",
        history=[],
        now_ts=1000.0,
        commentary_mode="silent_context",
        single_pass_commentary=False,
    )
    assert "unless there is a critical safety alert" in p_silent
    assert '"comment_text"' not in p_silent


def test_live_runtime_guard_tracks_and_cleans_up():
    assert is_live_commentary_active() is False
    with track_live_commentary():
        assert is_live_commentary_active() is True
    assert is_live_commentary_active() is False


def test_inspector_honors_optional_num_ctx_override():
    fr = _make_bgr_frame(320, 240)
    b64 = fr.to_b64_dict(max_px=0)
    seen = {}

    class _FakeResp:
        status_code = 200
        text = "{}"

        def json(self):
            return {"message": {"content": "ok"}}

    def _fake_post(url, json=None, timeout=None):
        seen["options"] = json["options"]
        return _FakeResp()

    sys_cfg = {"backend": {"ollama": {"url": "http://127.0.0.1:11434", "model": "gemma4", "num_ctx": 40960}}}
    with patch("hecos.modules.web_ui.vision.inspector._get_system_config", return_value=sys_cfg), \
         patch("hecos.core.llm.vision.factory.resolve_ollama_base_url", return_value="http://127.0.0.1:11434"), \
         patch("hecos.core.llm.vision.factory.find_best_local_ollama_vision_model", return_value="gemma4"), \
         patch("hecos.modules.web_ui.vision.inspector._is_ollama_model_vision_capable", return_value=True), \
         patch("requests.post", side_effect=_fake_post):
        _inspect_via_ollama(b64, "prompt", {"local_model": "default", "num_ctx": 4096})
        assert seen["options"]["num_ctx"] == 4096
        _inspect_via_ollama(b64, "prompt", {"local_model": "default", "local_num_ctx": 2048})
        assert seen["options"]["num_ctx"] == 2048
        _inspect_via_ollama(b64, "prompt", {"local_model": "default", "num_ctx": 0})
        assert seen["options"]["num_ctx"] == 40960


def test_composer_uses_single_pass_precomposed_text():
    cfg = CompanionConfig(enabled=True, default_style_mode="creative_live", language="it")
    decision = PolicyDecision(
        allowed=True,
        reason="allowed",
        event_type=EVT_VISION_LIVE_INTERACTION,
        severity="important",
        autonomy_profile="hecos",
        effective_channels=["webui_chat"],
        effective_style_mode="creative_live",
    )
    event = {
        "id": "evt_sp_1",
        "type": EVT_VISION_LIVE_INTERACTION,
        "source": "VISION_LIVE",
        "severity": "important",
        "payload": {
            "scene_summary": "User holding a mug",
            "precomposed_text": "Bella quella tazza, pausa caffè?",
        },
    }
    with patch("hecos.core.proactive.composer.generate_dynamic_announcement") as mock_gen:
        out = compose_announcement(event, decision, cfg, dry_run=True)
        mock_gen.assert_not_called()
    assert out.text == "Bella quella tazza, pausa caffè?"
    assert out.style_used == "single_pass_vlm"
    assert out.backend_used == "single_pass_vlm"


def test_watcher_silent_context_single_pass_and_severity():
    cfg = VisionConfig(
        enabled=True,
        optical_privacy=VisionOpticalPrivacyConfig(shutter_open=True),
        live_vision=VisionLiveVisionConfig(
            enabled=True,
            reactivity_profile="live",
            heartbeat_vlm_sec=0.0,
            commentary_mode="selective",
            single_pass_commentary=True,
            duplicate_window_sec=0,
            emit_severity="auto",
            pause_when_commentary_active=True,
        ),
    )
    emitted = []
    watcher = LiveVisionWatcher(
        get_cfg_fn=lambda: cfg,
        capture_fn=lambda *_a, **_kw: _make_bgr_frame(160, 120),
        analyze_fn=lambda *_a, **_kw: {
            "ok": True,
            "description": json.dumps({
                "scene_summary": "User waving at desk.",
                "notable_change": "waving",
                "category": "gesture",
                "subject": "user",
                "action": "waving",
                "should_comment": True,
                "urgency": "info",
                "suggested_reaction": "greet_wave",
                "comment_text": "Ciao! Ti vedo salutare.",
            }),
        },
        is_busy_fn=lambda: False,
        emit_event_fn=lambda etype, payload, **kw: emitted.append((etype, payload, kw)),
    )

    with patch("hecos.core.vision_core.scene.live_watcher.is_incognito", return_value=False):
        with track_live_commentary():
            r_busy = watcher.process_single_camera_tick(now_mono=5.0, now_wall=1005.0)
            assert r_busy["skipped"] is True and r_busy["reason"] == "commentary_busy"

        r1 = watcher.process_single_camera_tick(now_mono=10.0, now_wall=1010.0)
        assert r1["emitted"] is True
        assert emitted[0][0] == EVT_VISION_LIVE_INTERACTION
        assert emitted[0][2]["severity"] == "important"  # auto-promoted from info
        assert emitted[0][1]["precomposed_text"] == "Ciao! Ti vedo salutare."

        # silent_context suppresses non-critical emit but keeps scene summary fresh
        cfg.live_vision.commentary_mode = "silent_context"
        r2 = watcher.process_single_camera_tick(force_vlm=True, now_mono=40.0, now_wall=1040.0)
        assert r2["emitted"] is False and r2["gate_reason"] == "silent_context_mode"
        assert watcher.get_status()["last_observation"] == "User waving at desk."


def test_continuous_human_live_fixes_and_stale_relay_guard():
    # 1. Fresh history_window=0, appearance category, custom category & persona injection
    p = build_live_vlm_prompt(
        camera_id="usb_0",
        camera_name="Desk Cam",
        time_of_day="morning",
        history=[{"ts": 990.0, "category": "activity_change", "scene_summary": "Old repeated summary"}],
        now_ts=1000.0,
        viewer_name="Admin",
        commentary_mode="continuous",
        observation_focus=["attire_appearance"],
        single_pass_commentary=True,
        history_window=0,
        custom_categories=["outfit_change"],
        use_persona_in_single_pass=True,
        persona_context={"persona_name": "Urania_9800", "style_hint": "Witty and attentive.", "language_name": "Italian"},
    )
    assert "Old repeated summary" not in p
    assert "ignore prior phrasing" in p
    assert "appearance" in p
    assert "outfit_change" in p
    assert "Urania_9800" in p
    assert "Witty and attentive." in p

    # 2. Temperature override forwarded to Ollama /api/chat
    fr = _make_bgr_frame(320, 240)
    b64 = fr.to_b64_dict(max_px=0)
    captured = {}

    class _FakeResp:
        status_code = 200
        text = "{}"

        def json(self):
            return {"message": {"content": "ok"}}

    def _fake_post(url, json=None, timeout=None):
        captured["options"] = json["options"]
        return _FakeResp()

    sys_cfg = {"backend": {"ollama": {"url": "http://127.0.0.1:11434", "model": "gemma4"}}}
    with patch("hecos.modules.web_ui.vision.inspector._get_system_config", return_value=sys_cfg), \
         patch("hecos.core.llm.vision.factory.resolve_ollama_base_url", return_value="http://127.0.0.1:11434"), \
         patch("hecos.core.llm.vision.factory.find_best_local_ollama_vision_model", return_value="gemma4"), \
         patch("hecos.modules.web_ui.vision.inspector._is_ollama_model_vision_capable", return_value=True), \
         patch("requests.post", side_effect=_fake_post):
        _inspect_via_ollama(b64, "prompt", {"local_model": "default", "temperature": 0.55})
        assert captured["options"]["temperature"] == 0.55

    # 3. comment=True + cat=none promotes instead of dropping, enforce_category_cooldowns=False bypasses cooldown,
    #    and stale duplicate browser_relay frames are skipped cleanly.
    cfg = VisionConfig(
        enabled=True,
        optical_privacy=VisionOpticalPrivacyConfig(shutter_open=True),
        live_vision=VisionLiveVisionConfig(
            enabled=True,
            reactivity_profile="live",
            heartbeat_vlm_sec=0.0,
            commentary_mode="continuous",
            enforce_category_cooldowns=False,
            min_comment_interval_sec=1.0,
            duplicate_window_sec=0,
            ignore_stale_relay_frames=True,
            custom_categories=["outfit_change"],
        ),
    )
    seq_state = {"seq": 1}

    def _cap_relay(*_a, **_kw):
        col = (40, 90, 160) if seq_state["seq"] == 1 else (200, 180, 60)
        f = _make_bgr_frame(160, 120, color=col)
        f.source_id = "browser"
        f.source_kind = "browser_relay"
        f.seq = seq_state["seq"]
        return f

    res_list = [
        {"ok": True, "description": json.dumps({
            "scene_summary": "User took off shirt.",
            "category": "none",
            "subject": "user",
            "action": "changed clothes",
            "should_comment": True,
            "urgency": "info",
        })},
        {"ok": True, "description": json.dumps({
            "scene_summary": "User in underwear now.",
            "category": "outfit_change",
            "subject": "user",
            "action": "undressed",
            "should_comment": True,
            "urgency": "info",
        })},
    ]
    idx = {"i": 0}
    emitted = []

    def _ana(*_a, **_kw):
        out = res_list[idx["i"]]
        idx["i"] += 1
        return out

    watcher = LiveVisionWatcher(
        get_cfg_fn=lambda: cfg,
        capture_fn=_cap_relay,
        analyze_fn=_ana,
        is_busy_fn=lambda: False,
        emit_event_fn=lambda etype, payload, **kw: emitted.append((etype, payload)),
    )
    with patch("hecos.core.vision_core.scene.live_watcher.is_incognito", return_value=False):
        r1 = watcher.process_single_camera_tick(now_mono=10.0, now_wall=1010.0)
        assert r1["emitted"] is True and r1["category"] == "environment"

        # Same relay seq -> skipped as frozen/stale
        r_stale = watcher.process_single_camera_tick(now_mono=20.0, now_wall=1020.0)
        assert r_stale["skipped"] is True and r_stale["reason"] == "stale_relay_frame"

        # New relay seq -> custom category accepted & emitted even with short interval
        seq_state["seq"] = 2
        r2 = watcher.process_single_camera_tick(now_mono=25.0, now_wall=1025.0)
        assert r2["emitted"] is True and r2["category"] == "outfit_change"
    assert len(emitted) == 2


def test_category_rules_priority_directives_disabled_and_bypass():
    from hecos.config.schemas.vision_schema import VisionLiveCategoryRule
    from hecos.core.vision_core.scene.live_category_rules import (
        format_category_rules_prompt_block,
        get_allowed_category_slugs,
        resolve_effective_category_rules,
    )

    live_cfg = VisionLiveVisionConfig(
        enabled=True,
        reactivity_profile="live",
        heartbeat_vlm_sec=0.0,
        min_comment_interval_sec=30.0,
        duplicate_window_sec=0,
        enforce_category_cooldowns=True,
        category_rules={
            "pet": VisionLiveCategoryRule(
                label="My Cats",
                enabled=True,
                priority=6,
                cooldown_sec=60,
                directive="Be extra enthusiastic about my cats.",
                bypass_global_cooldown=False,
            ),
            "affection": VisionLiveCategoryRule(
                label="Affection",
                enabled=True,
                priority=10,
                cooldown_sec=10,
                directive="Top priority! Comment immediately over all other events.",
                bypass_global_cooldown=True,
            ),
            "drinking": VisionLiveCategoryRule(
                label="Drinking",
                enabled=False,
                priority=2,
                cooldown_sec=1800,
                directive="",
            ),
        },
    )

    ordered = resolve_effective_category_rules(live_cfg)
    ids_ordered = [r["id"] for r in ordered]
    assert ids_ordered.index("affection") < ids_ordered.index("pet")
    assert "drinking" not in get_allowed_category_slugs(live_cfg)

    block = format_category_rules_prompt_block(live_cfg)
    assert "[P10] `affection` (Affection): Top priority!" in block
    assert "[P6] `pet` (My Cats): Be extra enthusiastic about my cats." in block
    assert "drinking" not in block
    assert "HIGHEST `[P#]` score" in block

    cfg = VisionConfig(
        enabled=True,
        optical_privacy=VisionOpticalPrivacyConfig(shutter_open=True),
        live_vision=live_cfg,
    )
    frame_toggle = {"n": 0}

    colors = [(30, 80, 150), (220, 200, 40), (40, 220, 90)]

    def _cap(*_a, **_kw):
        c = colors[frame_toggle["n"] % len(colors)]
        frame_toggle["n"] += 1
        return _make_bgr_frame(160, 120, color=c)

    responses = [
        {"ok": True, "description": json.dumps({
            "scene_summary": "Cat jumped on desk.",
            "category": "pet",
            "subject": "cat",
            "action": "jumping",
            "should_comment": True,
            "urgency": "info",
        })},
        {"ok": True, "description": json.dumps({
            "scene_summary": "Two people kissing.",
            "category": "affection",
            "subject": "couple",
            "action": "kissing",
            "should_comment": True,
            "urgency": "info",
        })},
        {"ok": True, "description": json.dumps({
            "scene_summary": "User drinking coffee.",
            "category": "drinking",
            "subject": "user",
            "action": "drinking",
            "should_comment": True,
            "urgency": "info",
        })},
    ]
    ridx = {"i": 0}
    emitted = []

    def _ana_cat(*_a, **_kw):
        out = responses[ridx["i"]]
        ridx["i"] += 1
        return out

    watcher = LiveVisionWatcher(
        get_cfg_fn=lambda: cfg,
        capture_fn=_cap,
        analyze_fn=_ana_cat,
        is_busy_fn=lambda: False,
        emit_event_fn=lambda etype, payload, **kw: emitted.append((etype, payload)),
    )
    with patch("hecos.core.vision_core.scene.live_watcher.is_incognito", return_value=False):
        r1 = watcher.process_single_camera_tick(now_mono=10.0, now_wall=1010.0)
        assert r1["emitted"] is True and r1["category"] == "pet"

        # 5s later (inside 30s global cooldown), affection bypasses global cooldown!
        r2 = watcher.process_single_camera_tick(now_mono=15.0, now_wall=1015.0)
        assert r2["emitted"] is True and r2["category"] == "affection"
        assert emitted[1][1]["category_priority"] == 10
        assert emitted[1][1]["rapid_voice"] is True

        # Disabled category is suppressed cleanly
        r3 = watcher.process_single_camera_tick(force_vlm=True, now_mono=60.0, now_wall=1060.0)
        assert r3["emitted"] is False and r3["gate_reason"] == "category_disabled:drinking"


def test_spoken_memory_formatting_and_commentary_rule_override():
    from hecos.core.vision_core.scene.live_spoken_memory import (
        DEFAULT_COMMENTARY_MODE_PROMPTS,
        DEFAULT_LIVE_SPOKEN_MEMORY_PROMPT,
        format_spoken_memory_block,
        resolve_commentary_mode_prompt,
    )

    assert format_spoken_memory_block([], now_ts=100.0, window=5) == ""
    assert format_spoken_memory_block([{"ts": 90.0, "text": "Ciao"}], now_ts=100.0, window=0) == ""

    items = [
        {"ts": 70.0, "category": "appearance", "text": "Line one."},
        {"ts": 80.0, "category": "gesture", "text": "Line two."},
        {"ts": 95.0, "category": "pet", "text": "Line three."},
    ]
    blk = format_spoken_memory_block(items, now_ts=100.0, window=2, prompt_enabled=True)
    assert "Line one." not in blk
    assert '(20s ago) [gesture] "Line two."' in blk
    assert '(5s ago) [pet] "Line three."' in blk
    assert DEFAULT_LIVE_SPOKEN_MEMORY_PROMPT in blk

    blk_custom = format_spoken_memory_block(
        items, now_ts=100.0, window=3, prompt_enabled=True, custom_prompt="ALWAYS advance with a new joke."
    )
    assert "ALWAYS advance with a new joke." in blk_custom
    assert DEFAULT_LIVE_SPOKEN_MEMORY_PROMPT not in blk_custom

    blk_no_dir = format_spoken_memory_block(items, now_ts=100.0, window=3, prompt_enabled=False)
    assert '"Line three."' in blk_no_dir
    assert DEFAULT_LIVE_SPOKEN_MEMORY_PROMPT not in blk_no_dir

    assert resolve_commentary_mode_prompt("continuous") == DEFAULT_COMMENTARY_MODE_PROMPTS["continuous"]
    assert resolve_commentary_mode_prompt("continuous", "Custom rule.") == "Custom rule."


def test_inspector_forwards_repeat_penalty_when_non_neutral():
    fr = _make_bgr_frame(320, 240)
    b64 = fr.to_b64_dict(max_px=0)
    seen = {}

    class _FakeResp:
        status_code = 200
        text = "{}"

        def json(self):
            return {"message": {"content": "ok"}}

    def _fake_post(url, json=None, timeout=None):
        seen["options"] = json["options"]
        return _FakeResp()

    sys_cfg = {"backend": {"ollama": {"url": "http://127.0.0.1:11434", "model": "gemma4"}}}
    with patch("hecos.modules.web_ui.vision.inspector._get_system_config", return_value=sys_cfg), \
         patch("hecos.core.llm.vision.factory.resolve_ollama_base_url", return_value="http://127.0.0.1:11434"), \
         patch("hecos.core.llm.vision.factory.find_best_local_ollama_vision_model", return_value="gemma4"), \
         patch("hecos.modules.web_ui.vision.inspector._is_ollama_model_vision_capable", return_value=True), \
         patch("requests.post", side_effect=_fake_post):
        _inspect_via_ollama(b64, "prompt", {"local_model": "default", "repeat_penalty": 1.15})
        assert seen["options"]["repeat_penalty"] == 1.15
        _inspect_via_ollama(b64, "prompt", {"local_model": "default", "repeat_penalty": 1.0})
        assert "repeat_penalty" not in seen["options"]


def test_watcher_spoken_memory_records_injects_and_clears():
    cfg = VisionConfig(
        enabled=True,
        optical_privacy=VisionOpticalPrivacyConfig(shutter_open=True),
        live_vision=VisionLiveVisionConfig(
            enabled=True,
            reactivity_profile="live",
            heartbeat_vlm_sec=0.0,
            commentary_mode="continuous",
            single_pass_commentary=True,
            history_window=0,
            spoken_memory_window=5,
            spoken_memory_prompt_enabled=True,
            spoken_memory_prompt="Custom anti-repeat directive.",
            commentary_rule_prompt="Custom commentary mode directive.",
            vlm_repeat_penalty=1.14,
            enforce_category_cooldowns=False,
            min_comment_interval_sec=0.0,
            duplicate_window_sec=0,
        ),
    )
    seen_prompts = []
    seen_rep = []
    colors = [(30, 80, 150), (210, 190, 40)]
    turn = {"n": 0}

    def _cap(*_a, **_kw):
        c = colors[turn["n"] % len(colors)]
        turn["n"] += 1
        return _make_bgr_frame(160, 120, color=c)

    def _ana(*_a, **kw):
        seen_prompts.append(kw.get("custom_prompt", ""))
        seen_rep.append(kw.get("repeat_penalty"))
        return {
            "ok": True,
            "description": json.dumps({
                "scene_summary": f"Scene {turn['n']}.",
                "category": "appearance",
                "subject": "user",
                "action": "posing",
                "should_comment": True,
                "urgency": "info",
                "comment_text": f"Unique comment number {turn['n']}.",
            }),
        }

    emitted = []
    with patch("hecos.core.vision_core.scene.live_watcher.is_incognito", return_value=False), \
         patch("hecos.core.vision_core.scene.live_watcher_tick.analyze_ephemeral_scene", _ana):
        watcher = LiveVisionWatcher(
            get_cfg_fn=lambda: cfg,
            capture_fn=_cap,
            analyze_fn=_ana,
            is_busy_fn=lambda: False,
            emit_event_fn=lambda etype, payload, **kw: emitted.append((etype, payload)),
        )
        r1 = watcher.process_single_camera_tick(now_mono=10.0, now_wall=1010.0)
        assert r1["emitted"] is True
        assert watcher.get_status()["recent_spoken_count"] == 1
        assert seen_rep[0] == 1.14

        r2 = watcher.process_single_camera_tick(now_mono=20.0, now_wall=1020.0)
        assert r2["emitted"] is True
        assert watcher.get_status()["recent_spoken_count"] == 2
        assert "Unique comment number 1." in seen_prompts[1]
        assert "Custom anti-repeat directive." in seen_prompts[1]
        assert "Custom commentary mode directive." in seen_prompts[1]

        watcher.clear_memory()
        assert watcher.get_status()["recent_spoken_count"] == 0


def test_live_clear_memory_route():
    from flask import Flask
    from hecos.modules.web_ui.extensions.vision_core.main import init_routes

    app = Flask(__name__)
    app.secret_key = "test-key"

    class _FakeWatcher:
        def __init__(self):
            self.cleared = False

        def clear_memory(self):
            self.cleared = True

        def get_status(self):
            return {"recent_spoken_count": 0 if self.cleared else 3}

    class _FakeSvc:
        def __init__(self):
            self.live_watcher = _FakeWatcher()

    fake_svc = _FakeSvc()
    with patch("hecos.modules.web_ui.extensions.vision_core.main.start_vision_core"), \
         patch("hecos.modules.web_ui.extensions.vision_core.main.get_vision_core", return_value=fake_svc), \
         patch("hecos.modules.web_ui.extensions.vision_core.main.login_required", lambda f: f):
        init_routes(app)
        client = app.test_client()
        resp = client.post("/api/ext/vision_core/live/clear-memory")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["ok"] is True
        assert fake_svc.live_watcher.cleared is True
        assert data["live_vision"]["recent_spoken_count"] == 0


def test_unified_category_tags_and_no_fallback_when_all_disabled():
    from hecos.config.schemas.vision_schema import VisionLiveCategoryRule
    from hecos.core.vision_core.scene.live_category_rules import (
        DEFAULT_CATEGORY_RULES,
        collect_effective_tags,
        format_category_rules_prompt_block,
        get_allowed_category_slugs,
        resolve_effective_category_rules,
    )

    # 1. Custom tags (e.g. driving/outdoor) + explicitly cleared tags on built-in stay intact
    live_cfg = VisionLiveVisionConfig(
        enabled=True,
        category_tags=["driving", "outdoor", "custom_empty_tag"],
        category_rules={
            "alert": VisionLiveCategoryRule(
                label="Safety Alert",
                enabled=True,
                priority=10,
                cooldown_sec=30,
                tags=[],  # explicitly cleared
                directive="Critical safety alerts.",
                bypass_global_cooldown=True,
            ),
            "vehicles": VisionLiveCategoryRule(
                label="Vehicles / Traffic",
                enabled=True,
                priority=9,
                cooldown_sec=15,
                tags=["driving", "outdoor"],
                directive="Cars, trucks, bikes, traffic lights, road hazards.",
            ),
        },
    )
    resolved = {r["id"]: r for r in resolve_effective_category_rules(live_cfg)}
    assert resolved["alert"]["tags"] == []
    assert resolved["vehicles"]["tags"] == ["driving", "outdoor"]
    assert resolved["object_shown"]["tags"] == ["objects"]
    tags = collect_effective_tags(live_cfg)
    assert "driving" in tags and "outdoor" in tags and "custom_empty_tag" in tags

    block = format_category_rules_prompt_block(live_cfg)
    assert "[P9] `vehicles` (Vehicles / Traffic) [tags: driving, outdoor]:" in block

    # Prompt omits legacy redundant "Pay special attention to:" when category_rules_block is active
    prompt_unified = build_live_vlm_prompt(
        camera_id="dash_0",
        camera_name="Dashcam",
        time_of_day="afternoon",
        history=[],
        now_ts=1000.0,
        observation_focus=[],
        allowed_categories=get_allowed_category_slugs(live_cfg),
        category_rules_block=block,
    )
    assert "Pay special attention to:" not in prompt_unified
    assert "vehicles" in prompt_unified

    # 2. Disabling ALL categories produces explicit suppression notice — zero silent fallback
    all_off_rules = {
        slug: VisionLiveCategoryRule(label=base["label"], enabled=False, priority=base["priority"], cooldown_sec=base["cooldown_sec"])
        for slug, base in DEFAULT_CATEGORY_RULES.items()
    }
    off_cfg = VisionLiveVisionConfig(enabled=True, heartbeat_vlm_sec=0.0, category_rules=all_off_rules)
    assert get_allowed_category_slugs(off_cfg) == ["none"]
    off_block = format_category_rules_prompt_block(off_cfg)
    assert "ALL observation categories are currently DISABLED" in off_block
    assert "should_comment" in off_block

    full_cfg = VisionConfig(
        enabled=True,
        optical_privacy=VisionOpticalPrivacyConfig(shutter_open=True),
        live_vision=off_cfg,
    )
    watcher = LiveVisionWatcher(
        get_cfg_fn=lambda: full_cfg,
        capture_fn=lambda *_a, **_kw: _make_bgr_frame(160, 120),
        analyze_fn=lambda *_a, **_kw: {
            "ok": True,
            "description": json.dumps({
                "scene_summary": "A car passing by.",
                "category": "object_shown",
                "should_comment": True,
                "urgency": "info",
            }),
        },
        is_busy_fn=lambda: False,
        emit_event_fn=lambda *_a, **_kw: None,
    )
    with patch("hecos.core.vision_core.scene.live_watcher.is_incognito", return_value=False):
        res = watcher.process_single_camera_tick(now_mono=10.0, now_wall=1010.0)
        assert res["emitted"] is False
        assert res["gate_reason"] == "category_disabled:object_shown"

    # 3. WebUI script order sanity check
    tpl_path = os.path.join(_REPO_ROOT, "hecos", "modules", "web_ui", "templates", "modules", "config_vision.html")
    with open(tpl_path, "r", encoding="utf-8") as fh:
        tpl = fh.read()
    pos_tags = tpl.index("vision_hub_live_tags.js")
    pos_cats = tpl.index("vision_hub_live_categories.js")
    pos_live = tpl.index("vision_hub_live.js")
    assert pos_tags < pos_cats < pos_live





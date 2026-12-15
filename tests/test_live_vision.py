"""
tests/test_live_vision.py
Comprehensive tests for Hecos Continuous Live Vision ("Eyes Always Open"):
- VisionLiveVisionConfig schema defaults & partial YAML update preservation
- Stage 1 CPU frame motion gate (static vs changed frames)
- Stage 2 VLM semantic delta + per-category anti-spam cooldowns + critical alert bypass
- Multi-camera round-robin watching
- Optical Privacy Shutter, Incognito wipe, and TTS/LLM busy contention guard
- Live visual scene injection into Chat prompt (`get_prompt_viewer_block`)
- Proactive Companion end-to-end routing for `vision.live.*` events
- WebUI `/api/ext/vision_core/live/{status,toggle,profile}` endpoints
"""
from __future__ import annotations

import json
import os
import sys
from unittest.mock import patch

import cv2
import numpy as np
from flask import Flask
from flask_login import LoginManager, UserMixin, login_user

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.config.schemas.vision_schema import (
    VisionCameraSourceConfig,
    VisionConfig,
    VisionLiveVisionConfig,
    VisionOpticalPrivacyConfig,
)
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.engine import ProactiveEngine
from hecos.core.proactive.events_catalog import (
    EVENT_CATALOG,
    EVT_VISION_LIVE_ALERT,
    EVT_VISION_LIVE_COMMENTARY,
    EVT_VISION_LIVE_INTERACTION,
)
from hecos.core.proactive.generation.creative_generator import _build_facts_summary
from hecos.core.vision_core.camera.frame_broker import EphemeralFrame
from hecos.core.vision_core.scene.live_watcher import (
    LiveVisionWatcher,
    compute_frame_motion_score,
    parse_live_scene_json,
)
from hecos.core.vision_core.service import VisionCoreService


def _make_frame(color: tuple[int, int, int], cam_id: str = "usb_0", seed_noise: int = 0) -> EphemeralFrame:
    img = np.zeros((120, 160, 3), dtype=np.uint8)
    img[:, :] = color
    if seed_noise:
        cv2.rectangle(img, (20, 20), (110, 95), (255, 255, 255), -1)
    ok, enc = cv2.imencode(".jpg", img)
    assert ok
    return EphemeralFrame(
        bgr=img,
        jpeg_bytes=enc.tobytes(),
        width=160,
        height=120,
        source_id=cam_id,
        source_kind="usb",
        captured_at=1000.0,
    )


def _open_cfg(**live_kwargs) -> VisionConfig:
    return VisionConfig(
        enabled=True,
        optical_privacy=VisionOpticalPrivacyConfig(shutter_open=True),
        live_vision=VisionLiveVisionConfig(enabled=True, **live_kwargs),
    )


def test_live_vision_schema_defaults_and_privacy_safety():
    cfg = VisionConfig()
    assert cfg.optical_privacy.shutter_open is False
    assert cfg.optical_privacy.cloud_vision_unlocked is False
    assert cfg.live_vision.enabled is False
    assert cfg.live_vision.reactivity_profile == "balanced"
    assert cfg.live_vision.inject_scene_in_chat is True
    assert cfg.live_vision.pause_when_llm_busy is True
    assert cfg.live_vision.category_cooldowns["eating"] >= 1800


def test_cpu_motion_gate_static_vs_changed_frame():
    f_a = _make_frame((30, 30, 30))
    f_b = _make_frame((30, 30, 30))
    f_c = _make_frame((30, 30, 30), seed_noise=1)

    s1, gray1 = compute_frame_motion_score(None, f_a.bgr)
    assert s1 == 1.0

    s2, gray2 = compute_frame_motion_score(gray1, f_b.bgr)
    assert s2 < 0.005

    s3, _ = compute_frame_motion_score(gray2, f_c.bgr)
    assert s3 > 0.15


def test_watcher_two_stage_antispam_and_critical_bypass():
    cfg = _open_cfg(reactivity_profile="live", heartbeat_vlm_sec=0.0)
    frames = [
        _make_frame((20, 20, 20), "usb_0"),                      # Tick 1: first frame -> eating
        _make_frame((20, 20, 20), "usb_0"),                      # Tick 2: static -> CPU gate skips VLM!
        _make_frame((20, 20, 20), "usb_0", seed_noise=1),        # Tick 3: moved, still eating -> category cooldown blocks repeat
        _make_frame((180, 50, 20), "usb_0"),                     # Tick 4: moved -> cat appeared -> commentary emitted!
        _make_frame((40, 200, 40), "usb_0"),                     # Tick 5: user showing object -> interaction emitted!
        _make_frame((10, 10, 220), "usb_0"),                     # Tick 6: critical alert -> bypasses global cooldown!
    ]
    vlm_responses = [
        {"ok": True, "description": json.dumps({
            "scene_summary": "User just sat down with a steaming bowl of pasta.",
            "notable_change": "meal appeared on desk",
            "category": "eating",
            "subject": "user",
            "action": "eating pasta",
            "should_comment": True,
            "urgency": "info",
            "suggested_reaction": "bon_appetit",
        })},
        {"ok": True, "description": json.dumps({
            "scene_summary": "User is still eating pasta at the desk.",
            "notable_change": "none",
            "category": "eating",
            "subject": "user",
            "action": "eating pasta",
            "should_comment": True,
            "urgency": "info",
            "suggested_reaction": "bon_appetit",
        })},
        {"ok": True, "description": json.dumps({
            "scene_summary": "An orange cat jumped onto the desk beside the keyboard.",
            "notable_change": "cat entered frame",
            "category": "pet",
            "subject": "cat",
            "action": "walking on desk",
            "should_comment": True,
            "urgency": "info",
            "suggested_reaction": "react_pet",
        })},
        {"ok": True, "description": json.dumps({
            "scene_summary": "User is holding a retro espresso mug up toward the webcam.",
            "notable_change": "mug held close to camera",
            "category": "object_shown",
            "subject": "espresso mug",
            "action": "showing mug to camera",
            "should_comment": True,
            "urgency": "important",
            "suggested_reaction": "inspect_object",
        })},
        {"ok": True, "description": json.dumps({
            "scene_summary": "Visible smoke rising near the doorway in the background.",
            "notable_change": "smoke detected",
            "category": "alert",
            "subject": "smoke",
            "action": "smoke alert",
            "should_comment": True,
            "urgency": "critical",
            "suggested_reaction": "safety_alert",
        })},
    ]

    idx_fr = {"i": 0}
    idx_vlm = {"i": 0}
    emitted = []

    def _cap(*_a, **_kw):
        fr = frames[idx_fr["i"]]
        idx_fr["i"] += 1
        return fr

    def _ana(*_a, **_kw):
        res = vlm_responses[idx_vlm["i"]]
        idx_vlm["i"] += 1
        return res

    watcher = LiveVisionWatcher(
        get_cfg_fn=lambda: cfg,
        capture_fn=_cap,
        analyze_fn=_ana,
        is_busy_fn=lambda: False,
        emit_event_fn=lambda etype, payload, **kw: emitted.append((etype, payload, kw)),
    )

    with patch("hecos.core.vision_core.scene.live_watcher.is_incognito", return_value=False):
        r1 = watcher.process_single_camera_tick(now_mono=10.0, now_wall=1010.0)
        assert r1["vlm_called"] is True and r1["emitted"] is True
        assert r1["event_type"] == EVT_VISION_LIVE_COMMENTARY

        r2 = watcher.process_single_camera_tick(now_mono=15.0, now_wall=1015.0)
        assert r2["vlm_called"] is False and r2["reason"] == "below_motion_threshold"

        r3 = watcher.process_single_camera_tick(now_mono=35.0, now_wall=1035.0)
        assert r3["vlm_called"] is True and r3["emitted"] is False
        assert r3["gate_reason"] == "category_cooldown:eating"

        r4 = watcher.process_single_camera_tick(now_mono=55.0, now_wall=1055.0)
        assert r4["vlm_called"] is True and r4["emitted"] is True
        assert r4["event_type"] == EVT_VISION_LIVE_COMMENTARY

        r5 = watcher.process_single_camera_tick(now_mono=75.0, now_wall=1075.0)
        assert r5["vlm_called"] is True and r5["emitted"] is True
        assert r5["event_type"] == EVT_VISION_LIVE_INTERACTION

        # Even 2 seconds after r5, critical safety alert bypasses global cooldown
        r6 = watcher.process_single_camera_tick(force_vlm=True, now_mono=77.0, now_wall=1077.0)
        assert r6["emitted"] is True and r6["event_type"] == EVT_VISION_LIVE_ALERT

    assert [e[0] for e in emitted] == [
        EVT_VISION_LIVE_COMMENTARY,
        EVT_VISION_LIVE_COMMENTARY,
        EVT_VISION_LIVE_INTERACTION,
        EVT_VISION_LIVE_ALERT,
    ]


def test_multicam_round_robin_and_live_chat_scene_injection():
    cfg = _open_cfg(watched_camera_ids=["usb_0", "rtsp_living"])
    cfg.camera_hub.custom_cameras = [
        VisionCameraSourceConfig(id="rtsp_living", name="Living Room Cam", kind="rtsp", url="rtsp://example/1")
    ]
    seen_cams = []

    def _cap(_hub, camera_id=None, **_kw):
        seen_cams.append(camera_id)
        return _make_frame((60, 80, 120), camera_id or "usb_0")

    def _ana(frame, _cfg, **_kw):
        return {
            "ok": True,
            "description": json.dumps({
                "scene_summary": f"Clean view from {frame.source_id}",
                "notable_change": "none",
                "category": "environment",
                "should_comment": False,
            }),
        }

    watcher = LiveVisionWatcher(
        get_cfg_fn=lambda: cfg,
        capture_fn=_cap,
        analyze_fn=_ana,
        is_busy_fn=lambda: False,
        emit_event_fn=lambda *_a, **_kw: None,
    )

    with patch("hecos.core.vision_core.scene.live_watcher.is_incognito", return_value=False), \
         patch("hecos.core.vision_core.scene.live_watcher.time.time", return_value=2000.0):
        watcher.process_single_camera_tick(now_mono=10.0, now_wall=2000.0)
        watcher.process_single_camera_tick(now_mono=15.0, now_wall=2000.0)
        assert seen_cams == ["usb_0", "rtsp_living"]

        block = watcher.format_prompt_scene_block(max_age_sec=60.0)
        assert "LIVE VISUAL SCENE (ACTIVE CAMERAS)" in block
        assert "Clean view from usb_0" in block
        assert "Clean view from rtsp_living" in block


def test_privacy_incognito_and_system_busy_guards():
    cfg = _open_cfg()
    vlm_calls = {"n": 0}

    watcher = LiveVisionWatcher(
        get_cfg_fn=lambda: cfg,
        capture_fn=lambda *_a, **_kw: _make_frame((50, 50, 50)),
        analyze_fn=lambda *_a, **_kw: (
            vlm_calls.__setitem__("n", vlm_calls["n"] + 1)
            or {"ok": True, "description": '{"scene_summary":"Desk","category":"none","should_comment":false}'}
        ),
        is_busy_fn=lambda: True,
    )

    # Busy guard skips VLM
    with patch("hecos.core.vision_core.scene.live_watcher.is_incognito", return_value=False):
        r_busy = watcher.process_single_camera_tick()
        assert r_busy["skipped"] is True and r_busy["reason"] == "system_busy"
        assert vlm_calls["n"] == 0

    # Unbusy runs VLM once, then Incognito wipes memory and blocks prompt block
    watcher._is_busy_fn = lambda: False
    with patch("hecos.core.vision_core.scene.live_watcher.is_incognito", return_value=False):
        watcher.process_single_camera_tick(now_mono=10.0, now_wall=5000.0)
        assert watcher.get_status()["last_observation"] == "Desk"

    with patch("hecos.core.vision_core.scene.live_watcher.is_incognito", return_value=True):
        r_inc = watcher.process_single_camera_tick(now_mono=20.0, now_wall=5010.0)
        assert r_inc["skipped"] is True and r_inc["reason"] == "incognito_paused"
        assert watcher.get_status()["last_observation"] == ""
        assert watcher.format_prompt_scene_block() == ""


def test_proactive_companion_processes_live_vision_events(tmp_path):
    assert EVT_VISION_LIVE_COMMENTARY in EVENT_CATALOG
    assert EVT_VISION_LIVE_INTERACTION in EVENT_CATALOG
    assert EVT_VISION_LIVE_ALERT in EVENT_CATALOG

    from hecos.core.proactive.journal import ProactiveJournal
    eng = ProactiveEngine()
    eng._journal = ProactiveJournal(db_path=str(tmp_path / "cmp_test.db"))
    eng._outbox._journal = eng._journal

    cfg = CompanionConfig(enabled=True, default_style_mode="template_fast", language="it")
    facts = _build_facts_summary(
        {
            "type": EVT_VISION_LIVE_COMMENTARY,
            "payload": {
                "camera_id": "usb_0",
                "camera_name": "Webcam",
                "category": "eating",
                "scene_summary": "Pasta fumante sulla scrivania",
                "notable_change": "",
            },
        },
        "it",
    )
    assert "camera_id=" not in facts
    assert "Pasta fumante" in facts

    res = eng.process_event(
        {
            "id": "live_evt_1",
            "type": EVT_VISION_LIVE_COMMENTARY,
            "source": "VISION_LIVE",
            "severity": "info",
            "payload": {
                "camera_name": "Webcam",
                "scene_summary": "Pasta fumante sulla scrivania",
                "viewer_name": "Tony",
            },
        },
        cfg_override=cfg,
        active_preset_override={},
        ignore_cooldowns=True,
        ignore_quiet_hours=True,
        dry_run=True,
    )
    assert res["ok"] is True and res["delivered"] is True
    assert "Pasta fumante sulla scrivania" in res["event"]["text"]


def test_live_vision_flask_endpoints(tmp_path):
    from hecos.modules.web_ui.extensions.vision_core.main import init_routes

    cfg_holder = {"cfg": VisionConfig()}

    def _fake_update(patch):
        cur = cfg_holder["cfg"].model_dump(mode="json")
        for k, v in patch.items():
            if isinstance(v, dict) and isinstance(cur.get(k), dict):
                cur[k].update(v)
            else:
                cur[k] = v
        cfg_holder["cfg"] = VisionConfig.model_validate(cur)
        return cfg_holder["cfg"]

    svc = VisionCoreService(vault_db_path=str(tmp_path / "vault.db"))
    svc.get_config = lambda force_reload=False: cfg_holder["cfg"]

    app = Flask("live_vision_test")
    app.secret_key = "test-secret"
    lm = LoginManager(app)

    class _User(UserMixin):
        id = "admin"
        username = "admin"

    @lm.user_loader
    def _load_u(uid):
        return _User() if uid == "admin" else None

    @app.route("/login_test")
    def _login_test():
        login_user(_User())
        return "ok"

    try:
        with patch("hecos.modules.web_ui.extensions.vision_core.main.get_vision_core", return_value=svc), \
             patch("hecos.modules.web_ui.extensions.vision_core.main.start_vision_core", return_value=svc), \
             patch("hecos.modules.web_ui.extensions.vision_core.main.update_vision_core_sections", side_effect=_fake_update), \
             patch("hecos.core.vision_core.service.update_vision_core_sections", side_effect=_fake_update), \
             patch("hecos.core.vision_core.scene.live_watcher.is_incognito", return_value=False), \
             patch("hecos.core.vision_core.service.is_incognito", return_value=False):
            init_routes(app)
            client = app.test_client()
            client.get("/login_test")

            st0 = client.get("/api/ext/vision_core/live/status").get_json()
            assert st0["ok"] is True and st0["live_vision"]["enabled"] is False

            t1 = client.post("/api/ext/vision_core/live/toggle", json={"enabled": True}).get_json()
            assert t1["ok"] is True
            assert t1["enabled"] is True
            assert cfg_holder["cfg"].optical_privacy.shutter_open is True
            assert cfg_holder["cfg"].live_vision.enabled is True

            p1 = client.post("/api/ext/vision_core/live/profile", json={"reactivity_profile": "live"}).get_json()
            assert p1["ok"] is True
            assert p1["live_vision"]["reactivity_profile"] == "live"

            t0 = client.post("/api/ext/vision_core/live/toggle", json={"enabled": False}).get_json()
            assert t0["ok"] is True and t0["enabled"] is False
            assert cfg_holder["cfg"].optical_privacy.shutter_open is False
    finally:
        svc.stop()


def test_parse_live_scene_json_tolerates_fences():
    parsed = parse_live_scene_json("```json\n{\"scene_summary\": \"A cat\", \"category\": \"pet\", \"should_comment\": true}\n```")
    assert parsed["category"] == "pet"
    assert parsed["should_comment"] is True


def test_live_vision_configurability_resolution_and_ollama_chat(tmp_path):
    """Verify full user configurability (0=Native vs 640px downscale, cadence, rapid_voice, Ollama /api/chat options)."""
    import base64
    import io
    from PIL import Image
    from hecos.modules.web_ui.vision.inspector import _inspect_via_ollama
    from hecos.modules.web_ui.extensions.vision_core.main import init_routes

    # 1. Resolution control: 0 = Native 1280x720 preserved, 640 = downscaled <= 640px in RAM
    big_frame = _make_frame((55, 110, 180), "usb_0")
    img_big = Image.new("RGB", (1280, 720), color=(55, 110, 180))
    buf = io.BytesIO()
    img_big.save(buf, format="JPEG", quality=92)
    big_frame.jpeg_bytes = buf.getvalue()
    big_frame.width = 1280
    big_frame.height = 720

    native_b64 = big_frame.to_b64_dict(max_px=0)
    with Image.open(io.BytesIO(base64.b64decode(native_b64["data_b64"]))) as im_nat:
        assert im_nat.size == (1280, 720)

    scaled_b64 = big_frame.to_b64_dict(max_px=640, jpeg_quality=80)
    with Image.open(io.BytesIO(base64.b64decode(scaled_b64["data_b64"]))) as im_scaled:
        assert max(im_scaled.size) == 640
        assert im_scaled.size == (640, 360)

    # 2. Ollama inspector uses /api/chat & forwards num_ctx, num_gpu, keep_alive, num_predict
    captured_req = {}

    class _FakeResp:
        status_code = 200
        text = "{}"

        def json(self):
            return {"message": {"content": "A person holding a TV remote at the desk."}}

    def _fake_post(url, json=None, timeout=None):
        captured_req["url"] = url
        captured_req["json"] = json
        captured_req["timeout"] = timeout
        return _FakeResp()

    fake_sys_cfg = {
        "backend": {
            "ollama": {
                "url": "http://127.0.0.1:11434",
                "model": "masska129/gemma-4-abliterated:12b-qat",
                "num_ctx": 40960,
                "num_gpu": 99,
                "keep_alive": "120m",
            }
        }
    }
    with patch("hecos.modules.web_ui.vision.inspector._get_system_config", return_value=fake_sys_cfg), \
         patch("hecos.core.llm.vision.factory.resolve_ollama_base_url", return_value="http://127.0.0.1:11434"), \
         patch("hecos.modules.web_ui.vision.inspector._is_ollama_model_vision_capable", return_value=True), \
         patch("requests.post", side_effect=_fake_post):
        out = _inspect_via_ollama(
            scaled_b64,
            "Describe frame",
            {"local_model": "default", "num_predict": 220, "timeout_sec": 19},
        )
    assert out == "A person holding a TV remote at the desk."
    assert captured_req["url"].endswith("/api/chat")
    assert captured_req["timeout"] == 19
    assert captured_req["json"]["keep_alive"] == "120m"
    assert captured_req["json"]["options"]["num_ctx"] == 40960
    assert captured_req["json"]["options"]["num_gpu"] == 99
    assert captured_req["json"]["options"]["num_predict"] == 220
    assert captured_req["json"]["messages"][0]["images"] == [scaled_b64["data_b64"]]

    # 3. rapid_voice toggle in LiveVisionWatcher + Flask config persistence for 0 Native vs 640px
    emitted_rapid = []
    cfg_live = _open_cfg(reactivity_profile="live", heartbeat_vlm_sec=0.0, bypass_global_voice_cooldown=False)
    fr_obj = _make_frame((120, 80, 40), "usb_0")
    watcher = LiveVisionWatcher(
        get_cfg_fn=lambda: cfg_live,
        capture_fn=lambda *_a, **_kw: fr_obj,
        analyze_fn=lambda *_a, **_kw: {
            "ok": True,
            "description": json.dumps({
                "scene_summary": "User holding a remote.",
                "notable_change": "remote held up",
                "category": "object_shown",
                "subject": "remote",
                "action": "showing remote",
                "should_comment": True,
                "urgency": "info",
                "suggested_reaction": "inspect_object",
            }),
        },
        is_busy_fn=lambda: False,
        emit_event_fn=lambda etype, payload, **kw: emitted_rapid.append(payload),
    )
    with patch("hecos.core.vision_core.scene.live_watcher.is_incognito", return_value=False):
        watcher.process_single_camera_tick(now_mono=10.0, now_wall=1010.0)
    assert len(emitted_rapid) == 1
    assert emitted_rapid[0]["rapid_voice"] is False

    # Config persistence test through Flask /api/ext/vision_core/config
    cfg_holder = {"cfg": VisionConfig()}

    def _fake_update(patch_dict):
        cur = cfg_holder["cfg"].model_dump(mode="json")
        for k, v in patch_dict.items():
            if isinstance(v, dict) and isinstance(cur.get(k), dict):
                cur[k].update(v)
            else:
                cur[k] = v
        cfg_holder["cfg"] = VisionConfig.model_validate(cur)
        return cfg_holder["cfg"]

    svc = VisionCoreService(vault_db_path=str(tmp_path / "vault_cfg.db"))
    svc.get_config = lambda force_reload=False: cfg_holder["cfg"]
    app = Flask("lv_cfg_test")
    app.secret_key = "secret"
    lm = LoginManager(app)

    class _Admin(UserMixin):
        id = "admin"

    @lm.user_loader
    def _lu(uid):
        return _Admin() if uid == "admin" else None

    @app.route("/login")
    def _lg():
        login_user(_Admin())
        return "ok"

    try:
        with patch("hecos.modules.web_ui.extensions.vision_core.main.get_vision_core", return_value=svc), \
             patch("hecos.modules.web_ui.extensions.vision_core.main.update_vision_core_sections", side_effect=_fake_update), \
             patch("hecos.core.vision_core.service.update_vision_core_sections", side_effect=_fake_update):
            init_routes(app)
            cl = app.test_client()
            cl.get("/login")
            r_native = cl.post("/api/ext/vision_core/config", json={
                "live_vision": {
                    "vlm_max_resolution_px": 0,
                    "vlm_num_predict": 320,
                    "vlm_timeout_sec": 30,
                    "motion_threshold": 0.01,
                    "live_category_cooldown_scale": 0.5,
                    "bypass_global_voice_cooldown": True,
                }
            }).get_json()
            assert r_native["ok"] is True
            lv = r_native["config"]["live_vision"]
            assert lv["vlm_max_resolution_px"] == 0
            assert lv["vlm_num_predict"] == 320
            assert lv["vlm_timeout_sec"] == 30
            assert lv["motion_threshold"] == 0.01
            assert lv["live_category_cooldown_scale"] == 0.5
            assert lv["bypass_global_voice_cooldown"] is True
            assert r_native["status"]["live_vision"]["vlm_max_resolution_px"] == 0

            r_640 = cl.post("/api/ext/vision_core/config", json={
                "live_vision": {"vlm_max_resolution_px": 640}
            }).get_json()
            assert r_640["config"]["live_vision"]["vlm_max_resolution_px"] == 640

            # Browser claim yields DirectShow usb_0 background polling without opening OpenCV
            from hecos.core.vision_core.camera import capture_ephemeral_frame, get_browser_relay
            from hecos.config.schemas.vision_schema import VisionCameraHubConfig

            relay = get_browser_relay()
            relay.clear()
            c_on = cl.post("/api/ext/vision_core/browser-claim", json={"claiming": True, "ttl_sec": 6.0}).get_json()
            assert c_on["ok"] is True and c_on["claimed"] is True
            hub = VisionCameraHubConfig(active_camera_id="usb_0", prefer_browser_relay=True)
            with patch("hecos.core.vision_core.camera.frame_broker._capture_opencv_source") as mock_cv:
                res_yield = capture_ephemeral_frame(hub, camera_id="usb_0", allow_backoff=True)
                assert res_yield is None
                mock_cv.assert_not_called()

            c_off = cl.post("/api/ext/vision_core/browser-claim", json={"claiming": False}).get_json()
            assert c_off["ok"] is True and c_off["claimed"] is False
    finally:
        svc.stop()

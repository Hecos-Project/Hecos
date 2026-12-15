"""
tests/test_vision_core.py
Automated verification for Shared Vision Core (Piano #5):
- Optical Privacy Shutter & 2-Step Camera Cloud Vision Lock
- Unified vision.yaml partial-merge preservation
- Browser Frame Relay (RAM-only, zero-conflict)
- Face Identity Vault (128-D vectors only, Tony vs Bob vs Unknown matching)
- PresenceTracker Event Bus transitions & PromptBuilder viewer identity injection
- Biometric Face Login security gates (opt-in, per-profile authorization, 2-frame liveness)
- Isolated WebUI extension REST routes & static asset delivery
"""
from __future__ import annotations

import base64
import os
import sys
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.config.schemas.vision_schema import (
    VisionConfig,
    VisionFaceIdentityConfig,
    VisionOpticalPrivacyConfig,
)
from hecos.core.events import bus as event_bus
from hecos.core.vision_core.camera import capture_ephemeral_frame, get_browser_relay
from hecos.core.vision_core.identity import (
    DetectedFace,
    EVT_VISION_CHANGED,
    EVT_VISION_RECOGNIZED,
    EVT_VISION_UNKNOWN,
    FaceIdentityVault,
    compute_liveness_delta,
)
from hecos.core.vision_core.scene import analyze_ephemeral_scene
from hecos.core.vision_core.service import VisionCoreService


def _make_jpeg_b64(seed: int = 1, w: int = 120, h: int = 90) -> str:
    rng = np.random.default_rng(seed)
    img = rng.integers(0, 255, size=(h, w, 3), dtype=np.uint8)
    ok, enc = cv2.imencode(".jpg", img)
    assert ok
    return "data:image/jpeg;base64," + base64.b64encode(enc.tobytes()).decode("utf-8")


def _unit_vec(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    v = rng.standard_normal(128).astype(np.float32)
    return v / np.linalg.norm(v)


def test_optical_privacy_shutter_and_cloud_lock_defaults():
    cfg = VisionConfig()
    assert cfg.optical_privacy.shutter_open is False
    assert cfg.optical_privacy.ram_only_frames is True
    assert cfg.optical_privacy.cloud_vision_unlocked is False
    assert cfg.optical_privacy.allow_cloud_vision_on_camera is False
    assert cfg.face_identity.face_login_enabled is False

    clamped = VisionOpticalPrivacyConfig(cloud_vision_unlocked=False, allow_cloud_vision_on_camera=True)
    assert clamped.allow_cloud_vision_on_camera is False

    unlocked = VisionOpticalPrivacyConfig(cloud_vision_unlocked=True, allow_cloud_vision_on_camera=True)
    assert unlocked.allow_cloud_vision_on_camera is True


def test_browser_frame_relay_ram_only_capture():
    relay = get_browser_relay()
    relay.clear()
    try:
        assert relay.push_base64(_make_jpeg_b64(seed=42), source_label="Test WebRTC") is True
        assert relay.get_status()["active"] is True

        frame = capture_ephemeral_frame(camera_id="browser")
        assert frame is not None
        assert frame.width == 120 and frame.height == 90
        assert frame.source_kind == "browser_relay"
        frame.wipe()
        assert frame.jpeg_bytes == b""
    finally:
        relay.clear()


def test_face_vault_tony_vs_bob_vs_unknown_and_chat_prompt_awareness(tmp_path):
    db_path = str(tmp_path / "face_test.db")
    vault = FaceIdentityVault(db_path=db_path)
    vec_tony = _unit_vec(101)
    vec_bob = _unit_vec(202)
    vec_stranger = _unit_vec(303)

    vault.upsert_profile(
        person_key="tony", display_name="Tony", linked_username="admin",
        relation="owner", can_face_login=True, notes="Primary owner",
    )
    vault.add_embedding("tony", vec_tony, det_score=0.98, sample_label="front")

    vault.upsert_profile(
        person_key="bob", display_name="Bob", linked_username="",
        relation="friend", can_face_login=False, notes="Tony's colleague",
    )
    vault.add_embedding("bob", vec_bob, det_score=0.95, sample_label="front")

    m_tony = vault.match_embedding(vec_tony + (0.08 * _unit_vec(102)), threshold=0.38)
    m_bob = vault.match_embedding(vec_bob + (0.08 * _unit_vec(203)), threshold=0.38)
    assert m_tony["matched"] is True and m_tony["display_name"] == "Tony"
    assert m_bob["matched"] is True and m_bob["display_name"] == "Bob"
    assert vault.match_embedding(vec_bob, threshold=0.38, require_face_login=True)["matched"] is False
    assert vault.match_embedding(vec_stranger, threshold=0.38)["matched"] is False

    svc = VisionCoreService(vault_db_path=db_path)
    active_cfg = VisionConfig(
        enabled=True,
        optical_privacy=VisionOpticalPrivacyConfig(shutter_open=True),
        face_identity=VisionFaceIdentityConfig(enabled=True, inject_viewer_in_chat=True, emit_bus_events=True),
    )

    emitted = []
    event_bus.subscribe("*", lambda ev: emitted.append(ev["type"]))
    try:
        with patch.object(svc, "get_config", return_value=active_cfg), \
             patch("hecos.core.vision_core.identity.presence_tracker.is_incognito", return_value=False), \
             patch("hecos.core.vision_core.service.is_incognito", return_value=False):

            svc.tracker.record_observation({"face_count": 1, "status": "recognized", "primary_person": m_tony, "all_faces": [m_tony]})
            assert "RECOGNIZED_LOGGED_IN_USER" in svc.get_prompt_viewer_block(logged_in_username="admin")

            svc.tracker.record_observation({"face_count": 1, "status": "recognized", "primary_person": m_bob, "all_faces": [m_bob]})
            blk_bob = svc.get_prompt_viewer_block(logged_in_username="admin")
            assert "RECOGNIZED_DIFFERENT_PERSON" in blk_bob and "Bob" in blk_bob

            svc.tracker.record_observation({"face_count": 1, "status": "unknown", "primary_person": None, "all_faces": [{"matched": False}]})
            assert "UNKNOWN_PERSON" in svc.get_prompt_viewer_block(logged_in_username="admin")
            assert EVT_VISION_RECOGNIZED in emitted and EVT_VISION_CHANGED in emitted and EVT_VISION_UNKNOWN in emitted

            with patch("hecos.core.vision_core.service.is_incognito", return_value=True):
                assert svc.get_prompt_viewer_block(logged_in_username="admin") == ""
    finally:
        pass


def test_face_login_security_gates_and_liveness(tmp_path):
    svc = VisionCoreService(vault_db_path=str(tmp_path / "login_vault.db"))
    vec_tony = _unit_vec(777)
    svc.vault.upsert_profile(
        person_key="tony", display_name="Tony", linked_username="admin",
        relation="owner", can_face_login=True,
    )
    svc.vault.add_embedding("tony", vec_tony, det_score=0.99, sample_label="front")

    f1, f2 = _make_jpeg_b64(seed=10), _make_jpeg_b64(seed=11)
    assert compute_liveness_delta(capture_ephemeral_frame(image_b64=f1).bgr, capture_ephemeral_frame(image_b64=f1).bgr) == 0.0
    assert compute_liveness_delta(capture_ephemeral_frame(image_b64=f1).bgr, capture_ephemeral_frame(image_b64=f2).bgr) > 0.05

    assert svc.verify_face_login(image_b64_frames=[f1, f2])["ok"] is False

    enabled_cfg = VisionConfig(
        enabled=True,
        face_identity=VisionFaceIdentityConfig(
            enabled=True, face_login_enabled=True, face_login_threshold=0.45, face_login_require_liveness=True,
        ),
    )
    fake_face = DetectedFace(bbox=[10, 10, 50, 50], det_score=0.99, embedding=vec_tony, area=2500)

    with patch.object(svc, "get_config", return_value=enabled_cfg), \
         patch.object(svc._engine, "is_ready", return_value=True), \
         patch.object(svc._engine, "detect_and_embed", return_value=[fake_face]):
        assert svc.verify_face_login(image_b64_frames=[f1, f1])["ok"] is False
        res_ok = svc.verify_face_login(image_b64_frames=[f1, f2])
        assert res_ok["ok"] is True and res_ok["username"] == "admin"

    # Tiny/low-confidence background phantom detection must NOT block Face Login
    phantom_face = DetectedFace(bbox=[300, 200, 26, 28], det_score=0.71, embedding=_unit_vec(888), area=728)
    big_primary = DetectedFace(bbox=[100, 60, 180, 200], det_score=0.95, embedding=vec_tony, area=36000)
    with patch.object(svc, "get_config", return_value=enabled_cfg), \
         patch.object(svc._engine, "is_ready", return_value=True), \
         patch.object(svc._engine, "detect_and_embed", return_value=[big_primary, phantom_face]):
        res_phantom = svc.verify_face_login(image_b64_frames=[f1, f2])
        assert res_phantom["ok"] is True and res_phantom["username"] == "admin"

    # Real second person standing next to user MUST still block Face Login
    real_second = DetectedFace(bbox=[320, 70, 140, 160], det_score=0.91, embedding=_unit_vec(999), area=22400)
    with patch.object(svc, "get_config", return_value=enabled_cfg), \
         patch.object(svc._engine, "is_ready", return_value=True), \
         patch.object(svc._engine, "detect_and_embed", return_value=[big_primary, real_second]):
        res_multi = svc.verify_face_login(image_b64_frames=[f1, f2])
        assert res_multi["ok"] is False and "Multiple faces" in res_multi["error"]


def test_scene_analyzer_enforces_local_only_camera_lock():
    frame = capture_ephemeral_frame(image_b64=_make_jpeg_b64(seed=9))
    assert frame is not None
    locked_cfg = VisionConfig(
        enabled=True,
        optical_privacy=VisionOpticalPrivacyConfig(cloud_vision_unlocked=False, allow_cloud_vision_on_camera=True),
    )
    captured = []
    with patch(
        "hecos.modules.web_ui.vision.inspector.inspect_image",
        side_effect=lambda img, custom_prompt=None, config=None: (captured.append(config), "Person with headphones.")[1],
    ):
        res = analyze_ephemeral_scene(frame, locked_cfg)
        assert res["ok"] is True
        assert res["cloud_allowed"] is False
        assert captured[0]["bridge"]["mode"] == "local_ollama"
    frame.wipe()


def test_webui_vision_core_routes_partial_merge_and_static_assets():
    from flask import Flask
    from flask_login import LoginManager

    from hecos.core.vision_core.config.store import load_vision_core_config, save_vision_core_config
    from hecos.modules.web_ui.extensions.vision_core.main import init_routes
    from hecos.modules.web_ui.routes_config_vision import init_config_vision_routes

    orig_cfg = load_vision_core_config(force_reload=True)
    app = Flask(__name__)
    app.secret_key = "test-vision-core-secret"
    app.config["LOGIN_DISABLED"] = True
    LoginManager().init_app(app)

    try:
        with patch("hecos.modules.web_ui.extensions.vision_core.main.start_vision_core"):
            init_routes(app)
        init_config_vision_routes(app, _REPO_ROOT, logger=type("L", (), {"info": lambda *a: None, "error": lambda *a: None})())

        client = app.test_client()
        assert client.get("/api/ext/vision_core/config").status_code == 200

        r_post = client.post("/api/ext/vision_core/config", json={
            "optical_privacy": {"shutter_open": False, "cloud_vision_unlocked": False, "allow_cloud_vision_on_camera": True},
            "camera_hub": {"active_camera_id": "browser"},
        })
        assert r_post.status_code == 200
        assert r_post.get_json()["config"]["optical_privacy"]["allow_cloud_vision_on_camera"] is False
        assert r_post.get_json()["config"]["camera_hub"]["active_camera_id"] == "browser"

        r_gen = client.post("/hecos/config/vision", json={"enabled": True, "max_resolution_px": 512})
        assert r_gen.status_code == 200
        assert load_vision_core_config(force_reload=True).camera_hub.active_camera_id == "browser"

        fl_json = client.get("/api/ext/vision_core/face-login/status").get_json()
        assert set(fl_json.keys()) == {"ok", "available", "require_liveness"}

        for asset in (
            "/ext/vision_core/static/css/vision_core.css",
            "/ext/vision_core/static/js/vision_hub_cameras.js",
            "/ext/vision_core/static/js/vision_hub_identity.js",
            "/ext/vision_core/static/js/vision_hub_core.js",
            "/ext/vision_core/static/js/vision_face_login.js",
        ):
            assert client.get(asset).status_code == 200, f"Missing asset: {asset}"

        tpl_v = (Path(_REPO_ROOT) / "hecos" / "modules" / "web_ui" / "templates" / "modules" / "config_vision.html").read_text(encoding="utf-8")
        assert "vision-core-mount" in tpl_v and "vision_hub_core.js" in tpl_v
        tpl_l = (Path(_REPO_ROOT) / "hecos" / "modules" / "web_ui" / "templates" / "login.html").read_text(encoding="utf-8")
        assert "vision_face_login.js" in tpl_l
    finally:
        save_vision_core_config(orig_cfg)


def test_ollama_native_vision_for_qwen35_gemma4_and_api_chat_multipart():
    from hecos.core.llm.vision.factory import get_vision_adapter
    from hecos.core.llm.backends.ollama_direct import _to_native_ollama_messages

    ad_q = get_vision_adapter("nandhank/qwen3.5-abliterated-truthful:9b", "ollama")
    ad_g = get_vision_adapter("masska129/gemma-4-abliterated:12b-qat", "ollama")
    assert ad_q is not None and ad_q.__class__.__name__ == "OllamaVisionAdapter"
    assert ad_g is not None and ad_g.__class__.__name__ == "OllamaVisionAdapter"

    msgs = ad_q.build_messages("sys", "mi vedi?", [{"data_b64": "QUJD", "mime_type": "image/jpeg"}])
    native = _to_native_ollama_messages(msgs)
    assert native[1]["content"] == "mi vedi?"
    assert native[1]["images"] == ["QUJD"]


def test_face_login_route_exempt_from_flask_login():
    from unittest.mock import MagicMock
    from hecos.core.logging import logger
    from hecos.modules.web_ui.server_flask import create_flask_app

    fake_cm = MagicMock()
    fake_cm.config = {}
    with patch("hecos.modules.web_ui.extensions.vision_core.main.start_vision_core"):
        app, _ = create_flask_app(fake_cm, _REPO_ROOT, logger, lambda: None)
    client = app.test_client()

    # Protected Vision Core route must still reject unauthenticated clients (Flask-Login 401)
    protected_resp = client.get("/api/ext/vision_core/config")
    assert protected_resp.status_code == 401
    assert "Authentication required" in str((protected_resp.get_json() or {}).get("error") or "")

    # Unauthenticated client on /login must reach face-login status & authenticate (bypass require_login)
    resp = client.get("/api/ext/vision_core/face-login/status")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True

    auth_resp = client.post("/api/ext/vision_core/face-login/authenticate", json={})
    auth_data = auth_resp.get_json() or {}
    assert "Authentication required" not in str(auth_data.get("error") or "")
    assert "ok" in auth_data


def test_presence_continuity_hysteresis_and_last_known_person(tmp_path):
    from hecos.core.vision_core.identity import EVT_VISION_LEFT, PresenceTracker

    vault = FaceIdentityVault(db_path=str(tmp_path / "cont.db"))
    tony_vec = _unit_vec(101)
    bob_vec = _unit_vec(202)
    vault.upsert_profile(
        person_key="tony",
        display_name="Tony",
        linked_username="admin",
        relation="owner",
        can_face_login=True,
    )
    vault.add_embedding("tony", tony_vec, sample_label="front")

    # Create a slightly noisy full-body-distance vector targeting ~0.34 cosine similarity with tony_vec
    ortho = bob_vec - float(np.dot(bob_vec, tony_vec)) * tony_vec
    ortho = ortho / np.linalg.norm(ortho)
    dist_vec = 0.345 * tony_vec + float(np.sqrt(max(0.0, 1.0 - 0.345 ** 2))) * ortho
    dist_vec = dist_vec / np.linalg.norm(dist_vec)

    # Normal threshold 0.38 misses; continuity rescues ONLY tony when not biometric login
    assert vault.match_embedding(dist_vec, threshold=0.38, require_face_login=False)["matched"] is False
    cont_hit = vault.match_embedding(
        dist_vec,
        threshold=0.38,
        require_face_login=False,
        continuity_person_key="tony",
        continuity_threshold=0.32,
    )
    assert cont_hit["matched"] is True and cont_hit["continuity_match"] is True
    assert vault.match_embedding(
        dist_vec,
        threshold=0.38,
        require_face_login=True,
        continuity_person_key="tony",
        continuity_threshold=0.32,
    )["matched"] is False

    # Hysteresis: inconclusive + first 2 misses keep Tony recognized; 3rd miss emits ONLY unknown (no double changed); left keeps Tony
    cfg = VisionConfig()
    cfg.face_identity.confirm_unknown_misses = 3
    cfg.face_identity.suppress_changed_on_unknown = True
    cfg.face_identity.emit_bus_events = True

    tracker = PresenceTracker(lambda: {}, lambda: cfg)
    events = []
    sub = lambda env: events.append((env["type"], env.get("payload") or {})) if str(env.get("type", "")).startswith("vision.") else None
    event_bus.subscribe("*", sub)
    try:
        tony_obs = {
            "face_count": 1,
            "status": "recognized",
            "primary_person": {"person_key": "tony", "display_name": "Tony", "linked_username": "admin", "relation": "owner", "confidence": 0.62},
            "all_faces": [{"matched": True}],
        }
        tracker.record_observation(tony_obs, emit_events=True, allow_hysteresis=True)
        assert tracker.get_state()["primary_person"]["person_key"] == "tony"

        # Inconclusive distant crop does NOT drop Tony
        tracker.record_observation({"face_count": 1, "status": "unknown", "primary_person": None, "all_faces": [{"matched": False}], "inconclusive": True}, emit_events=True, allow_hysteresis=True)
        assert tracker.get_state()["primary_person"]["person_key"] == "tony"

        # Misses 1 & 2 hold Tony
        tracker.record_observation({"face_count": 1, "status": "unknown", "primary_person": None, "all_faces": [{"matched": False}], "inconclusive": False}, emit_events=True, allow_hysteresis=True)
        tracker.record_observation({"face_count": 1, "status": "unknown", "primary_person": None, "all_faces": [{"matched": False}], "inconclusive": False}, emit_events=True, allow_hysteresis=True)
        assert tracker.get_state()["primary_person"]["person_key"] == "tony"

        # Miss 3 confirms unknown, emits EVT_VISION_UNKNOWN WITHOUT double EVT_VISION_CHANGED
        tracker.record_observation({"face_count": 1, "status": "unknown", "primary_person": None, "all_faces": [{"matched": False}], "inconclusive": False}, emit_events=True, allow_hysteresis=True)
        assert tracker.get_state()["status"] == "unknown"
        emitted_types = [t for t, _ in events]
        assert EVT_VISION_UNKNOWN in emitted_types
        assert EVT_VISION_CHANGED not in emitted_types

        # When absence timeout expires after an unknown transition, EVT_VISION_LEFT still remembers Tony!
        with tracker._lock:
            tracker._state["last_seen_ts"] = 1.0
        tracker.record_observation({"face_count": 0, "status": "absent", "primary_person": None, "all_faces": []}, emit_events=True, allow_hysteresis=True)
        left_evts = [p for t, p in events if t == EVT_VISION_LEFT]
        assert len(left_evts) == 1
        assert left_evts[0]["previous_person"]["person_key"] == "tony"
    finally:
        event_bus.unsubscribe("*", sub)


def test_small_face_roi_crop_upscaling_for_sface():
    from hecos.core.vision_core.identity.face_engine import LocalFaceEngine

    eng = LocalFaceEngine()
    captured_crops = []

    class _FakeRecognizer:
        def alignCrop(self, img, row):
            captured_crops.append((img.shape, list(row[:4])))
            return np.zeros((112, 112, 3), dtype=np.uint8)

        def feature(self, aligned):
            return _unit_vec(7)

    eng._loaded = True
    eng._recognizer = _FakeRecognizer()
    tiny_row = np.array([100.0, 80.0, 28.0, 34.0, 108.0, 92.0, 118.0, 92.0, 113.0, 99.0, 109.0, 106.0, 117.0, 106.0, 0.91], dtype=np.float32)

    with patch.object(eng, "_ensure_loaded", return_value=True), \
         patch.object(eng, "_run_yunet_on", return_value=np.array([tiny_row], dtype=np.float32)):
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        faces = eng.detect_and_embed(frame)

    assert len(faces) == 1
    assert faces[0].bbox == [100, 80, 28, 34]
    assert len(captured_crops) == 1
    # Small 28x34 face must be upscaled via padded ROI before alignCrop
    assert captured_crops[0][0][0] > 60 and captured_crops[0][1][2] > 70.0


def test_media_interceptor_webcam_snapshot_sentence_period(tmp_path):
    from hecos.core.agent.media_interceptor import MediaInterceptor, _extract_image_paths

    snap = tmp_path / "snapshots" / "hecos_snap_12345.jpg"
    snap.parent.mkdir(parents=True, exist_ok=True)
    img_bytes = base64.b64decode(_make_jpeg_b64(seed=9).split(",", 1)[1])
    snap.write_bytes(img_bytes)

    en_out = f"Snapshot acquired. File stored at: {snap}. You look interesting today, Admin."
    it_out = f"Istantanea acquisita. File archiviato in: {snap}. Sembri interessante oggi, Admin."

    assert _extract_image_paths(en_out) == [str(snap)]
    assert _extract_image_paths(it_out) == [str(snap)]
    # Ensure backup suffix like .jpg.bak is NOT matched
    assert _extract_image_paths(f"File: {snap}.bak") == []

    loaded = MediaInterceptor.load_vision_images(en_out, None, None)
    assert loaded and len(loaded) == 1
    assert loaded[0]["name"] == "hecos_snap_12345.jpg"
    assert loaded[0]["data_b64"]

    ui_txt = MediaInterceptor.append_ui_media_to_text("Ecco cosa vedo:", [{"tag": "WEBCAM", "output": en_out}])
    assert "![Snapshot](/snapshots/hecos_snap_12345.jpg)" in ui_txt


def test_cloud_vision_bridge_privacy_gates_and_ui_defaults():
    from hecos.modules.web_ui.vision.inspector import inspect_image

    # 1. Schema defaults to cloud_enabled=False (Hecos Privacy-First)
    default_cfg = VisionConfig()
    assert default_cfg.bridge.cloud_enabled is False

    img = {"data_b64": _make_jpeg_b64(seed=15).split(",", 1)[1], "mime_type": "image/jpeg", "name": "test.jpg"}

    # 2. Even in 'auto' with local_model='disabled', cloud_enabled=False blocks Cloud Inspector
    with patch("hecos.modules.web_ui.vision.inspector._get_system_config", return_value={"backend": {"type": "cloud", "active_model_source": "cloud"}, "llm": {"allow_cloud": True}}), \
         patch("hecos.modules.web_ui.vision.inspector._inspect_via_cloud") as mock_cloud:
        res = inspect_image(img, config={"bridge": {"enabled": True, "mode": "auto", "cloud_enabled": False, "local_model": "disabled", "cloud_model": "gemini/gemini-2.5-flash"}})
        assert res is None
        mock_cloud.assert_not_called()

    # 3. Even in 'cloud' mode, cloud_enabled=False blocks Cloud Inspector
    with patch("hecos.modules.web_ui.vision.inspector._get_system_config", return_value={"backend": {"type": "cloud", "active_model_source": "cloud"}, "llm": {"allow_cloud": True}}), \
         patch("hecos.modules.web_ui.vision.inspector._inspect_via_cloud") as mock_cloud:
        res = inspect_image(img, config={"bridge": {"enabled": True, "mode": "cloud", "cloud_enabled": False, "cloud_model": "gemini/gemini-2.5-flash"}})
        assert res is None
        mock_cloud.assert_not_called()

    # 4. In 'auto' with cloud_enabled=True, a local Ollama active backend still suppresses Cloud fallback
    with patch("hecos.modules.web_ui.vision.inspector._get_system_config", return_value={"backend": {"type": "ollama", "active_model_source": "ollama"}, "llm": {"allow_cloud": True}}), \
         patch("hecos.modules.web_ui.vision.inspector._inspect_via_ollama", return_value=None), \
         patch("hecos.modules.web_ui.vision.inspector._inspect_via_cloud") as mock_cloud:
        res = inspect_image(img, config={"bridge": {"enabled": True, "mode": "auto", "cloud_enabled": True, "local_model": "default", "cloud_model": "gemini/gemini-2.5-flash"}})
        assert res is None
        mock_cloud.assert_not_called()

    # 5. Explicitly opted-in cloud_enabled=True + cloud_model='disabled' OR allow_cloud=False still blocks Cloud
    with patch("hecos.modules.web_ui.vision.inspector._get_system_config", return_value={"backend": {"type": "cloud", "active_model_source": "cloud"}, "llm": {"allow_cloud": False}}), \
         patch("hecos.modules.web_ui.vision.inspector._inspect_via_cloud") as mock_cloud:
        assert inspect_image(img, config={"bridge": {"enabled": True, "mode": "cloud", "cloud_enabled": True, "cloud_model": "gemini/gemini-2.5-flash"}}) is None
        mock_cloud.assert_not_called()

    with patch("hecos.modules.web_ui.vision.inspector._get_system_config", return_value={"backend": {"type": "cloud", "active_model_source": "cloud"}, "llm": {"allow_cloud": True}}), \
         patch("hecos.modules.web_ui.vision.inspector._inspect_via_cloud") as mock_cloud:
        assert inspect_image(img, config={"bridge": {"enabled": True, "mode": "cloud", "cloud_enabled": True, "cloud_model": "disabled"}}) is None
        mock_cloud.assert_not_called()

    # 6. Explicitly opted-in cloud_enabled=True + cloud backend + allow_cloud=True allows Cloud fallback
    with patch("hecos.modules.web_ui.vision.inspector._get_system_config", return_value={"backend": {"type": "cloud", "active_model_source": "cloud"}, "llm": {"allow_cloud": True}}), \
         patch("hecos.modules.web_ui.vision.inspector._inspect_via_ollama", return_value=None), \
         patch("hecos.modules.web_ui.vision.inspector._inspect_via_cloud", return_value="cloud ok") as mock_cloud:
        assert inspect_image(img, config={"bridge": {"enabled": True, "mode": "auto", "cloud_enabled": True, "local_model": "default", "cloud_model": "gemini/gemini-2.5-flash"}}) == "cloud ok"
        mock_cloud.assert_called_once()

    # 7. UI & CSS carry explicit INACTIVE / gray-locked Privacy Lock + hidden Cloud card policy
    tpl = Path(_REPO_ROOT, "hecos", "modules", "web_ui", "templates", "modules", "config_vision.html").read_text(encoding="utf-8")
    mapper = Path(_REPO_ROOT, "hecos", "modules", "web_ui", "static", "js", "config_mapper_components.js").read_text(encoding="utf-8")
    cam_js = Path(_REPO_ROOT, "hecos", "modules", "web_ui", "extensions", "vision_core", "static", "js", "vision_hub_cameras.js").read_text(encoding="utf-8")
    css = Path(_REPO_ROOT, "hecos", "modules", "web_ui", "extensions", "vision_core", "static", "css", "vision_core.css").read_text(encoding="utf-8")

    assert "vision-bridge-cloud-enabled" in tpl
    assert "_getVisionCloudPolicy" in tpl
    assert "INACTIVE / DISABLED" in mapper
    assert "vc-cloud-lock-badge" in cam_js
    assert ".vc-lock-box.is-inactive" in css


def test_camera_capabilities_detection_and_native_max_resolution():
    import io
    from PIL import Image
    from hecos.config.schemas.vision_schema import VisionCameraHubConfig
    from hecos.core.vision_core.camera.device_registry import _probe_capture_capabilities
    from hecos.core.vision_core.camera.frame_broker import capture_ephemeral_frame
    from hecos.modules.web_ui.vision.processor import optimize_image_bytes
    from hecos.modules.web_ui.vision.router import VisionRouter

    # 1. Schema supports up to 4K capture and defaults to Native (0 = no downscale)
    default_cfg = VisionConfig()
    assert default_cfg.max_resolution_px == 0
    assert default_cfg.camera_hub.capture_resolution_mode == "auto_max"
    hub_4k = VisionCameraHubConfig(capture_resolution_mode="3840x2160", capture_width=3840, capture_height=2160)
    assert hub_4k.capture_width == 3840 and hub_4k.capture_height == 2160

    # 2. optimize_image_bytes: max_px=0 preserves full 1920x1080 pixels; max_px=512 downscales
    buf = io.BytesIO()
    Image.new("RGB", (1920, 1080), color=(40, 90, 140)).save(buf, format="JPEG", quality=92)
    raw_1080 = buf.getvalue()

    native_bytes, mime_nat = optimize_image_bytes(raw_1080, max_px=0, quality=90)
    assert mime_nat == "image/jpeg"
    with Image.open(io.BytesIO(native_bytes)) as im_nat:
        assert im_nat.size == (1920, 1080)

    down_bytes, mime_dn = optimize_image_bytes(raw_1080, max_px=512, quality=85)
    assert mime_dn == "image/jpeg"
    with Image.open(io.BytesIO(down_bytes)) as im_dn:
        assert im_dn.size == (512, 288)

    # 3. VisionRouter._optimize_images_list preserves max_resolution_px=0 (no '0 || 512' fallback)
    routed = VisionRouter._optimize_images_list(
        [{"data_b64": base64.b64encode(raw_1080).decode("utf-8"), "mime_type": "image/jpeg", "name": "hd.jpg"}],
        {"max_resolution_px": 0, "jpeg_quality": 90},
    )
    out_raw = base64.b64decode(routed[0]["data_b64"])
    with Image.open(io.BytesIO(out_raw)) as im_routed:
        assert im_routed.size == (1920, 1080)

    # 4. Camera capability prober discovers highest supported WxH
    class _FakeCap:
        def __init__(self):
            self.w, self.h = 640, 480

        def set(self, prop, val):
            if prop == 3:
                self.w = min(1920, int(val))
            elif prop == 4:
                self.h = min(1080, int(val))
            return True

        def get(self, prop):
            if prop == 3:
                return float(self.w)
            if prop == 4:
                return float(self.h)
            if prop == 5:
                return 30.0
            return 0.0

    caps = _probe_capture_capabilities(_FakeCap())
    assert caps["max_width"] == 1920 and caps["max_height"] == 1080
    assert caps["max_resolution"] == "1920x1080"
    assert caps["supported_resolutions"][0] == "1920x1080"
    assert caps["fps"] == 30.0

    # 5. frame_broker auto_max forwards detected max_width x max_height to _capture_opencv_source
    captured_dims = {}

    def _fake_capture(target, **kwargs):
        captured_dims["w"] = kwargs.get("width")
        captured_dims["h"] = kwargs.get("height")
        return None

    with patch("hecos.core.vision_core.camera.frame_broker.resolve_camera_descriptor", return_value={"id": "usb_0", "kind": "usb", "index": 0, "max_width": 1920, "max_height": 1080}), \
         patch("hecos.core.vision_core.camera.frame_broker._capture_opencv_source", side_effect=_fake_capture):
        capture_ephemeral_frame(
            VisionCameraHubConfig(active_camera_id="usb_0", prefer_browser_relay=False, capture_resolution_mode="auto_max", capture_width=640, capture_height=480)
        )
    assert captured_dims == {"w": 1920, "h": 1080}


def test_face_vault_sample_thumbnails_gallery_and_routes(tmp_path):
    from flask import Flask
    from flask_login import LoginManager
    from hecos.core.vision_core.identity.face_vault import FaceIdentityVault
    from hecos.modules.web_ui.extensions.vision_core.main import init_routes

    db_path = str(tmp_path / "vault_thumbs.db")
    vault = FaceIdentityVault(db_path=db_path)
    vault.upsert_profile(person_key="tony", display_name="Tony", linked_username="admin", relation="owner", can_face_login=True)

    # Extract a real JPEG thumbnail via VisionCoreService._extract_face_thumb_jpeg
    fake_bgr = np.zeros((240, 320, 3), dtype=np.uint8)
    fake_bgr[60:160, 110:210] = (90, 140, 200)
    thumb_bytes = VisionCoreService._extract_face_thumb_jpeg(fake_bgr, [120, 70, 80, 90])
    assert thumb_bytes and thumb_bytes[:2] == b"\xff\xd8"

    prof = vault.add_embedding("tony", _unit_vec(11), det_score=0.95, sample_label="front", thumb_jpeg=thumb_bytes)
    prof = vault.add_embedding("tony", _unit_vec(12), det_score=0.91, sample_label="left", thumb_jpeg=None)
    assert prof["sample_count"] == 2
    assert prof["thumb_count"] == 1
    assert len(prof["samples"]) == 2
    s_with_thumb = prof["samples"][0]
    s_vec_only = prof["samples"][1]
    assert s_with_thumb["has_thumb"] is True and s_with_thumb["thumb_url"].endswith(f"/samples/{s_with_thumb['id']}/thumb")
    assert s_vec_only["has_thumb"] is False and s_vec_only["thumb_url"] is None
    assert vault.get_sample_thumb(s_with_thumb["id"]) == thumb_bytes

    # Test REST routes for sample thumbnail fetch, clear-thumbs, and single-sample delete
    svc = VisionCoreService(vault_db_path=db_path)
    app = Flask(__name__)
    app.secret_key = "test-vision-core-thumbs-secret"
    app.config["LOGIN_DISABLED"] = True
    LoginManager().init_app(app)
    with patch("hecos.modules.web_ui.extensions.vision_core.main.start_vision_core"):
        init_routes(app)
    client = app.test_client()

    with patch("hecos.modules.web_ui.extensions.vision_core.main.get_vision_core", return_value=svc):
        r_thumb = client.get(f"/api/ext/vision_core/identities/samples/{s_with_thumb['id']}/thumb")
        assert r_thumb.status_code == 200
        assert r_thumb.mimetype == "image/jpeg"
        assert r_thumb.data == thumb_bytes

        r_strip = client.post("/api/ext/vision_core/identities/tony/clear-thumbs")
        assert r_strip.status_code == 200 and r_strip.get_json()["cleared"] == 1
        assert svc.vault.get_profile("tony")["sample_count"] == 2
        assert svc.vault.get_profile("tony")["thumb_count"] == 0

        r_del = client.delete(f"/api/ext/vision_core/identities/tony/samples/{s_vec_only['id']}")
        assert r_del.status_code == 200 and r_del.get_json()["deleted"] is True
        assert svc.vault.get_profile("tony")["sample_count"] == 1


def test_core_system_multimodal_perception_toggle_disables_all_vision(tmp_path):
    from flask import Flask
    from flask_login import LoginManager
    from hecos.core.agent.guards.vision_guard import are_webcam_tools_enabled
    from hecos.core.agent.media_interceptor import MediaInterceptor
    from hecos.core.vision_core.config.store import load_vision_core_config, save_vision_core_config
    from hecos.modules.web_ui.extensions.vision_core.main import init_routes
    from hecos.modules.web_ui.vision.inspector import inspect_image
    from hecos.modules.web_ui.vision.netsearch_bridge import extract_search_session_images
    from hecos.modules.web_ui.vision.router import VisionRouter

    # 1. Redundant #vision-enabled switch must be removed from config_vision.html
    tpl_v = Path(_REPO_ROOT, "hecos", "modules", "web_ui", "templates", "modules", "config_vision.html").read_text(encoding="utf-8")
    assert 'id="vision-enabled"' not in tpl_v
    plugins_js = Path(_REPO_ROOT, "hecos", "modules", "web_ui", "static", "js", "config_mapper_plugins.js").read_text(encoding="utf-8")
    assert "/api/ext/vision_core/toggle" in plugins_js

    orig_cfg = load_vision_core_config(force_reload=True)
    svc = VisionCoreService(vault_db_path=str(tmp_path / "toggle_vault.db"))
    app = Flask(__name__)
    app.secret_key = "test-vision-toggle-secret"
    app.config["LOGIN_DISABLED"] = True
    LoginManager().init_app(app)
    with patch("hecos.modules.web_ui.extensions.vision_core.main.start_vision_core"):
        init_routes(app)
    client = app.test_client()

    snap = tmp_path / "hecos_snap_toggle.jpg"
    snap.write_bytes(base64.b64decode(_make_jpeg_b64(seed=33).split(",", 1)[1]))
    img_dict = {"data_b64": _make_jpeg_b64(seed=33).split(",", 1)[1], "mime_type": "image/jpeg", "name": "test.jpg"}

    try:
        with patch("hecos.modules.web_ui.extensions.vision_core.main.get_vision_core", return_value=svc):
            # Push a frame into relay, then disable Multimodal Perception via Core System endpoint
            get_browser_relay().push_base64(_make_jpeg_b64(seed=33), source_label="Test")
            assert get_browser_relay().get_status()["active"] is True

            r_off = client.post("/api/ext/vision_core/toggle", json={"enabled": False})
            assert r_off.status_code == 200 and r_off.get_json()["enabled"] is False
            assert load_vision_core_config(force_reload=True).enabled is False
            assert get_browser_relay().get_status()["active"] is False

            # Frame relay refuses new frames while disabled
            r_rel = client.post("/api/ext/vision_core/frame-relay", json={"image_b64": _make_jpeg_b64(seed=33)})
            assert r_rel.get_json()["ok"] is False and r_rel.get_json()["disabled"] is True

            # Every Vision subsystem stops completely when disabled
            assert svc.capture_frame(image_b64=_make_jpeg_b64(seed=33), explicit_user_action=True) is None
            assert svc.identify_now(explicit_user_action=True)["status"] == "vision_disabled"
            assert svc.enroll_face_sample(person_key="x", display_name="X")["code"] == "vision_disabled"
            assert svc.analyze_live_scene(explicit_user_action=True)["error"] == "vision_disabled"
            assert svc.verify_face_login(image_b64_frames=[_make_jpeg_b64(seed=33)])["ok"] is False
            assert svc.get_prompt_viewer_block(logged_in_username="admin") == ""

            msg_out, imgs_out = VisionRouter.process_incoming_turn("guarda", [img_dict], "gemma4", "ollama")
            assert msg_out == "guarda" and imgs_out is None
            assert inspect_image(img_dict) is None
            assert extract_search_session_images("sess_123") == []
            assert MediaInterceptor.load_vision_images(f"File: {snap}", None, None) is None
            assert are_webcam_tools_enabled({"plugins": {"VISION": {"enabled": False}}}) is False
            assert are_webcam_tools_enabled({"plugins": {}}) is False

            # Re-enable cleanly via Core System toggle
            r_on = client.post("/api/ext/vision_core/toggle", json={"enabled": True})
            assert r_on.status_code == 200 and r_on.get_json()["enabled"] is True
            assert load_vision_core_config(force_reload=True).enabled is True
    finally:
        save_vision_core_config(orig_cfg)
        get_browser_relay().clear()


def test_native_full_res_sface_align_crop_on_hd_frame():
    from hecos.core.vision_core.identity.face_engine import LocalFaceEngine

    eng = LocalFaceEngine()
    captured = []

    class _FakeRecognizer:
        def alignCrop(self, img, row):
            captured.append((img.shape[:2], [round(float(v), 2) for v in row[:6]]))
            return np.zeros((112, 112, 3), dtype=np.uint8)

        def feature(self, aligned):
            return _unit_vec(11)

    eng._loaded = True
    eng._recognizer = _FakeRecognizer()
    # Face at 640x360 = 27x34 -> in 1920x1080 native space (3x) it is 81x102 (>= 72px!)
    # If Pass 2 (1280x720) returns scale=1280/1920=0.6667, 54x68 -> native 81x102
    row_1280 = np.array(
        [400.0, 200.0, 54.0, 68.0, 416.0, 224.0, 438.0, 224.0, 427.0, 238.0, 418.0, 252.0, 436.0, 252.0, 0.89],
        dtype=np.float32,
    )
    frame_hd = np.zeros((1080, 1920, 3), dtype=np.uint8)

    with patch.object(eng, "_ensure_loaded", return_value=True), \
         patch.object(eng, "_run_yunet_on", side_effect=[None, np.array([row_1280], dtype=np.float32)]):
        faces_nat = eng.detect_and_embed(frame_hd, use_native_crop=True)

    assert len(faces_nat) == 1
    assert faces_nat[0].bbox == [600, 300, 81, 102]
    assert len(captured) == 1
    # Native crop must sample directly from the 1080x1920 frame at full mapped coordinates
    assert captured[0][0] == (1080, 1920)
    assert captured[0][1][:4] == [600.0, 300.0, 81.0, 102.0]

    captured.clear()
    with patch.object(eng, "_ensure_loaded", return_value=True), \
         patch.object(eng, "_run_yunet_on", side_effect=[None, np.array([row_1280], dtype=np.float32)]):
        eng.detect_and_embed(frame_hd, use_native_crop=False)

    assert len(captured) == 1
    assert captured[0][0] != (1080, 1920)


def test_presence_unknown_hysteresis_from_absent_state():
    from hecos.core.vision_core.identity import EVT_VISION_UNKNOWN, PresenceTracker

    cfg = VisionConfig()
    cfg.face_identity.confirm_unknown_misses = 3
    cfg.face_identity.emit_bus_events = True

    tracker = PresenceTracker(lambda: {}, lambda: cfg)
    events = []
    sub = lambda env: events.append((env["type"], env.get("payload") or {})) if str(env.get("type", "")).startswith("vision.") else None
    event_bus.subscribe("*", sub)
    try:
        # Transition first to explicit "absent" state (as happens after user steps away)
        tracker.record_observation({"face_count": 0, "status": "absent", "primary_person": None, "all_faces": []}, emit_events=True, allow_hysteresis=True)
        assert tracker.get_state()["status"] == "absent"

        unk_obs = {"face_count": 1, "status": "unknown", "primary_person": None, "all_faces": [{"matched": False}], "inconclusive": False}
        # Coming from absent: misses 1 & 2 must NOT trigger Unknown Visitor yet
        st1 = tracker.record_observation(unk_obs, emit_events=True, allow_hysteresis=True)
        st2 = tracker.record_observation(unk_obs, emit_events=True, allow_hysteresis=True)
        assert st1["status"] == "absent" and st2["status"] == "absent"
        assert [t for t, _ in events] == []

        # Inconclusive frame must NOT advance the streak to confirmation
        tracker.record_observation({**unk_obs, "inconclusive": True}, emit_events=True, allow_hysteresis=True)
        assert tracker.get_state()["status"] == "absent"
        assert [t for t, _ in events] == []

        # 3rd genuine unrecognized observation confirms Unknown Visitor
        st3 = tracker.record_observation(unk_obs, emit_events=True, allow_hysteresis=True)
        assert st3["status"] == "unknown"
        assert [t for t, _ in events] == [EVT_VISION_UNKNOWN]
    finally:
        event_bus.unsubscribe("*", sub)


def test_static_background_ghost_filter_vs_moving_visitor(tmp_path):
    import time
    from hecos.core.vision_core.camera import EphemeralFrame
    from hecos.core.vision_core.identity import DetectedFace, EVT_VISION_UNKNOWN

    def _mk_frame(arr):
        return EphemeralFrame(bgr=arr, jpeg_bytes=b"", width=640, height=480, source_id="usb_0", source_kind="usb", captured_at=time.time())

    cfg = VisionConfig()
    cfg.enabled = True
    cfg.optical_privacy.shutter_open = True
    cfg.face_identity.enabled = True
    cfg.face_identity.emit_bus_events = True
    cfg.face_identity.confirm_unknown_misses = 3
    cfg.face_identity.static_ghost_filter_enabled = True
    cfg.face_identity.static_ghost_min_motion = 0.008

    svc = VisionCoreService(vault_db_path=str(tmp_path / "ghost_vault.db"))
    svc._tracker.record_observation({"face_count": 0, "status": "absent", "primary_person": None, "all_faces": []}, emit_events=False, allow_hysteresis=True)
    events = []
    sub = lambda env: events.append((env["type"], env.get("payload") or {})) if str(env.get("type", "")).startswith("vision.") else None
    event_bus.subscribe("*", sub)

    # Identical wall texture inside bbox [100, 100, 64, 80] across static frames
    wall_frame = np.full((480, 640, 3), 120, dtype=np.uint8)
    fake_face = DetectedFace(bbox=[100, 100, 64, 80], det_score=0.82, embedding=_unit_vec(77), area=5120)

    try:
        with patch.object(svc, "get_config", return_value=cfg), \
             patch.object(svc._engine, "is_ready", return_value=True), \
             patch.object(svc._engine, "detect_and_embed", return_value=[fake_face]), \
             patch.object(svc, "capture_frame", side_effect=lambda **kw: _mk_frame(wall_frame.copy())):
            obs1 = svc.identify_now(allow_hysteresis=True, emit_events=True)
            obs2 = svc.identify_now(allow_hysteresis=True, emit_events=True)
            obs3 = svc.identify_now(allow_hysteresis=True, emit_events=True)

        assert obs1["static_ghost"] is False
        assert obs2["static_ghost"] is True and obs2["inconclusive"] is True
        assert obs3["static_ghost"] is True and obs3["inconclusive"] is True
        assert svc.tracker.get_state()["status"] == "absent"
        assert [t for t, _ in events] == []

        # Real moving visitor changes luminance across consecutive frames -> reaches confirm_misses=3
        moving_frames = []
        for idx in range(3):
            img = np.full((480, 640, 3), 60 + idx * 60, dtype=np.uint8)
            moving_frames.append(_mk_frame(img))

        with patch.object(svc, "get_config", return_value=cfg), \
             patch.object(svc._engine, "is_ready", return_value=True), \
             patch.object(svc._engine, "detect_and_embed", return_value=[fake_face]), \
             patch.object(svc, "capture_frame", side_effect=moving_frames):
            m1 = svc.identify_now(allow_hysteresis=True, emit_events=True)
            m2 = svc.identify_now(allow_hysteresis=True, emit_events=True)
            m3 = svc.identify_now(allow_hysteresis=True, emit_events=True)

        assert m1["static_ghost"] is False and m2["static_ghost"] is False and m3["static_ghost"] is False
        assert svc.tracker.get_state()["status"] == "unknown"
        assert [t for t, _ in events] == [EVT_VISION_UNKNOWN]

        # Disabling static_ghost_filter_enabled allows even static frames through
        events.clear()
        cfg.face_identity.static_ghost_filter_enabled = False
        cfg.face_identity.confirm_unknown_misses = 2
        svc._tracker = svc._tracker.__class__(lambda: {}, lambda: cfg)
        svc._prev_unknown_roi = None
        with patch.object(svc, "get_config", return_value=cfg), \
             patch.object(svc._engine, "is_ready", return_value=True), \
             patch.object(svc._engine, "detect_and_embed", return_value=[fake_face]), \
             patch.object(svc, "capture_frame", side_effect=lambda **kw: _mk_frame(wall_frame.copy())):
            s1 = svc.identify_now(allow_hysteresis=True, emit_events=True)
            s2 = svc.identify_now(allow_hysteresis=True, emit_events=True)
        assert s1["static_ghost"] is False and s2["static_ghost"] is False
        assert svc.tracker.get_state()["status"] == "unknown"
        assert [t for t, _ in events] == [EVT_VISION_UNKNOWN]
    finally:
        event_bus.unsubscribe("*", sub)


def test_vision_core_config_api_persists_new_face_identity_knobs(tmp_path):
    from flask import Flask
    from flask_login import LoginManager
    from hecos.core.vision_core.config.store import load_vision_core_config, save_vision_core_config
    from hecos.modules.web_ui.extensions.vision_core.main import init_routes

    orig_cfg = load_vision_core_config(force_reload=True)
    svc = VisionCoreService(vault_db_path=str(tmp_path / "cfg_vault.db"))
    app = Flask(__name__)
    app.secret_key = "test-vision-fi-cfg"
    app.config["LOGIN_DISABLED"] = True
    LoginManager().init_app(app)
    with patch("hecos.modules.web_ui.extensions.vision_core.main.start_vision_core"):
        init_routes(app)
    client = app.test_client()

    try:
        with patch("hecos.modules.web_ui.extensions.vision_core.main.get_vision_core", return_value=svc):
            resp = client.post(
                "/api/ext/vision_core/config",
                json={
                    "face_identity": {
                        "align_crop_on_native": False,
                        "static_ghost_filter_enabled": False,
                        "static_ghost_min_motion": 0.015,
                        "confirm_unknown_misses": 5,
                        "absence_timeout_sec": 35,
                        "continuity_threshold_delta": 0.08,
                        "continuity_window_sec": 180.0,
                        "min_face_px_for_unknown": 56,
                        "min_det_score_for_unknown": 0.84,
                        "suppress_changed_on_unknown": False,
                    }
                },
            )
            assert resp.status_code == 200 and resp.get_json()["ok"] is True
            reloaded = load_vision_core_config(force_reload=True).face_identity
            assert reloaded.align_crop_on_native is False
            assert reloaded.static_ghost_filter_enabled is False
            assert reloaded.static_ghost_min_motion == 0.015
            assert reloaded.confirm_unknown_misses == 5
            assert reloaded.absence_timeout_sec == 35
            assert reloaded.continuity_threshold_delta == 0.08
            assert reloaded.continuity_window_sec == 180.0
            assert reloaded.min_face_px_for_unknown == 56
            assert reloaded.min_det_score_for_unknown == 0.84
            assert reloaded.suppress_changed_on_unknown is False
    finally:
        save_vision_core_config(orig_cfg)


def test_optical_telemetry_hud_monitor_bus_and_routes(tmp_path):
    from flask import Flask
    from flask_login import LoginManager
    from hecos.core.vision_core.config.store import load_vision_core_config, save_vision_core_config
    from hecos.core.vision_core.monitor import get_vision_monitor
    from hecos.modules.web_ui.extensions.vision_core.main import init_routes
    from hecos.modules.web_ui.extensions.webcam_feed.main import init_routes as init_wf_routes

    mon = get_vision_monitor()
    mon.clear()
    mon.record_face_scan(
        frame_width=1920,
        frame_height=1080,
        faces=[{
            "bbox": [480, 270, 192, 216],
            "det_score": 0.91,
            "matched": True,
            "continuity_match": False,
            "confidence": 0.64,
            "person_key": "tony",
            "display_name": "Tony",
        }],
        status="recognized",
        camera_id="usb_0",
    )
    mon.record_motion_tick(camera_id="usb_0", camera_name="Cam 0", motion_score=0.031, threshold=0.012, hit=True, reason="vlm_trigger")
    mon.record_vlm_start(camera_id="usb_0", camera_name="Cam 0", motion_score=0.031, trigger="motion")
    mon.record_vlm_result(
        ok=True,
        camera_id="usb_0",
        camera_name="Cam 0",
        category="object_shown",
        subject="Tony",
        action="holding a wristwatch",
        summary="Tony is holding a wristwatch toward the lens.",
        gate_reason="ok",
        emitted=True,
        event_type="vision.live.interaction",
    )

    snap = mon.get_snapshot(since_seq=0, max_events=20)
    assert snap["pipeline_phase"] == "detected"
    assert snap["faces"][0]["norm_bbox"] == [0.25, 0.25, 0.1, 0.2]
    assert snap["faces"][0]["status"] == "recognized"
    kinds = [e["kind"] for e in snap["events"]]
    assert "FACE_LOCK" in kinds and "VLM_SCAN" in kinds and "VLM_LOCK" in kinds

    orig_cfg = load_vision_core_config(force_reload=True)
    svc = VisionCoreService(vault_db_path=str(tmp_path / "hud_vault.db"))
    app = Flask(__name__)
    app.secret_key = "test-optical-hud-secret"
    app.config["LOGIN_DISABLED"] = True
    LoginManager().init_app(app)
    with patch("hecos.modules.web_ui.extensions.vision_core.main.start_vision_core"):
        init_routes(app)
    init_wf_routes(app)
    client = app.test_client()

    try:
        with patch("hecos.modules.web_ui.extensions.vision_core.main.get_vision_core", return_value=svc):
            r_snap = client.get("/api/ext/vision_core/monitor/snapshot")
            assert r_snap.status_code == 200
            js_snap = r_snap.get_json()
            assert js_snap["ok"] is True and js_snap["hud_config"]["enabled"] is True

            # Persist optical_hud config toggle
            r_cfg = client.post("/api/ext/vision_core/config", json={
                "optical_hud": {
                    "enabled": False,
                    "show_face_reticles": False,
                    "show_motion_bar": True,
                    "show_vlm_sync_banner": False,
                    "show_event_log": False,
                    "max_log_lines": 10,
                }
            })
            assert r_cfg.status_code == 200 and r_cfg.get_json()["ok"] is True
            reloaded = load_vision_core_config(force_reload=True).optical_hud
            assert reloaded.enabled is False
            assert reloaded.show_face_reticles is False
            assert reloaded.show_event_log is False
            assert reloaded.max_log_lines == 10

            # Clear endpoint wipes telemetry RAM buffer
            r_clr = client.post("/api/ext/vision_core/monitor/clear")
            assert r_clr.status_code == 200 and r_clr.get_json()["ok"] is True
            assert mon.get_snapshot(since_seq=0)["events"] == []

        # Modular webcam_feed static/hud/ assets are served cleanly
        for rel in ("hud/hud_styles.css", "hud/hud_overlay.js", "hud/hud_ticker.js", "hud/hud_controller.js"):
            r_asset = client.get(f"/ext/webcam_feed/{rel}")
            assert r_asset.status_code == 200, f"Missing asset {rel}"
    finally:
        save_vision_core_config(orig_cfg)
        mon.clear()










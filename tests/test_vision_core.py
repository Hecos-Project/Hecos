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
    from hecos.modules.web_ui.extensions.webcam_feed_pro.main import init_routes as init_wf_routes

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
            assert "reactivity_profile" in js_snap

        # Modular webcam_feed_pro static/hud/ assets are served cleanly
        for rel in ("hud/hud_styles.css", "hud/hud_overlay.js", "hud/hud_ticker.js", "hud/hud_controller.js"):
            r_asset = client.get(f"/ext/webcam_feed_pro/{rel}")
            assert r_asset.status_code == 200, f"Missing asset {rel}"
    finally:
        save_vision_core_config(orig_cfg)
        mon.clear()


def test_anti_hallucination_injected_and_toggleable():
    from hecos.config.schemas.vision_schema import (
        DEFAULT_VISION_ANTI_HALLUCINATION_PROMPT,
        DEFAULT_VISION_INSPECTION_PROMPTS,
        VisionConfig,
    )
    from hecos.core.llm.prompting.vision_context import build_vision_note
    from hecos.core.vision_core.scene.live_watcher import LiveVisionWatcher
    from hecos.modules.web_ui.vision import inspector

    assert "full_scene_background" in DEFAULT_VISION_INSPECTION_PROMPTS
    assert "STRICT VISUAL GROUNDING" in DEFAULT_VISION_ANTI_HALLUCINATION_PROMPT

    cfg_on = VisionConfig(
        anti_hallucination_guard_enabled=True,
        anti_hallucination_prompt="STRICT VISUAL GROUNDING: Never invent beards or hats.",
    ).model_dump(mode="json")
    cfg_off = VisionConfig(
        anti_hallucination_guard_enabled=False,
        anti_hallucination_prompt="Never invent beards.",
    ).model_dump(mode="json")

    with patch("hecos.modules.web_ui.vision.config.load_vision_config", return_value=cfg_on):
        note_on = build_vision_note(["img.jpg"])
        assert "Never invent beards or hats." in note_on

    with patch("hecos.modules.web_ui.vision.config.load_vision_config", return_value=cfg_off):
        note_off = build_vision_note(["img.jpg"])
        assert "Never invent beards." not in note_off

    captured_prompts = []

    def _fake_ollama(img_dict, prompt, bcfg):
        captured_prompts.append(prompt)
        return "Objective description"

    with patch.object(inspector, "_inspect_via_ollama", side_effect=_fake_ollama):
        res1 = inspector.inspect_image(
            {"data_b64": "abc"},
            custom_prompt="Describe background.",
            config={**cfg_on, "bridge": {**cfg_on["bridge"], "mode": "local_ollama"}},
        )
        assert res1 == "Objective description"
        assert "Never invent beards or hats." in captured_prompts[-1]

        # Already containing the guard directive must not double-append
        inspector.inspect_image(
            {"data_b64": "abc"},
            custom_prompt="Describe background.\n\nSTRICT VISUAL GROUNDING: custom",
            config={**cfg_on, "bridge": {**cfg_on["bridge"], "mode": "local_ollama"}},
        )
        assert captured_prompts[-1].count("STRICT VISUAL GROUNDING") == 1

    watcher_on = LiveVisionWatcher(get_cfg_fn=lambda: VisionConfig(anti_hallucination_guard_enabled=True))
    p_on = watcher_on._build_vlm_prompt("usb_0", "Cam", 100.0)
    assert "STRICT VISUAL GROUNDING" in p_on

    watcher_off = LiveVisionWatcher(get_cfg_fn=lambda: VisionConfig(anti_hallucination_guard_enabled=False))
    p_off = watcher_off._build_vlm_prompt("usb_0", "Cam", 100.0)
    assert "STRICT VISUAL GROUNDING" not in p_off


def test_yunet_landmark_plausibility_guard():
    from hecos.core.vision_core.identity.face_engine import LocalFaceEngine

    # Plausible human face in 200x200 box
    good_row = [100, 100, 120, 140, 130, 145, 185, 145, 158, 175, 138, 205, 178, 205, 0.91]
    assert LocalFaceEngine._has_plausible_face_geometry(good_row) is True

    # Zeroed / test-mock landmarks pass safely
    mock_zero = [100, 100, 120, 140, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.85]
    assert LocalFaceEngine._has_plausible_face_geometry(mock_zero) is True

    # Collapsed eyes (non-face dark corner phantom) -> rejected
    collapsed_eyes = [400, 0, 200, 200, 480, 70, 482, 70, 485, 110, 470, 150, 495, 150, 0.82]
    assert LocalFaceEngine._has_plausible_face_geometry(collapsed_eyes) is False

    # Upside-down mouth above eyes -> rejected
    inverted = [100, 100, 120, 140, 130, 200, 185, 200, 158, 170, 138, 130, 178, 130, 0.84]
    assert LocalFaceEngine._has_plausible_face_geometry(inverted) is False


def test_multizone_static_ghost_and_solo_desk_mode(tmp_path):
    import numpy as np
    from hecos.config.schemas.vision_schema import VisionConfig
    from hecos.core.vision_core.identity.presence_tracker import PresenceTracker
    from hecos.core.vision_core.monitor import get_vision_monitor
    from hecos.core.vision_core.service import VisionCoreService

    svc = VisionCoreService(vault_db_path=str(tmp_path / "ghost_vault.db"))
    bgr = np.zeros((480, 640, 3), dtype=np.uint8)
    bgr[10:210, 400:600] = 42  # Dark static corner
    bgr[150:310, 80:220] = 95  # Second static shelf zone

    # First sight registers each zone; second sight detects motionless phantom in BOTH slots
    assert svc._check_static_ghost(bgr, [400, 10, 180, 190], 0.020)[0] is False
    assert svc._check_static_ghost(bgr, [80, 150, 140, 160], 0.020)[0] is False
    is_ghost_a, delta_a = svc._check_static_ghost(bgr, [402, 12, 178, 188], 0.020)
    is_ghost_b, delta_b = svc._check_static_ghost(bgr, [82, 152, 138, 158], 0.020)
    assert is_ghost_a is True and delta_a < 0.020
    assert is_ghost_b is True and delta_b < 0.020

    # Solo Home Desk mode requires >= 4 consecutive unknown misses before emitting unknown_person
    cfg_solo = VisionConfig()
    cfg_solo.face_identity.solo_home_desk_mode = True
    cfg_solo.face_identity.confirm_unknown_misses = 2
    emitted = []
    tracker = PresenceTracker(
        poll_callback=lambda: None,
        get_cfg_fn=lambda: cfg_solo,
    )
    with patch("hecos.core.vision_core.identity.presence_tracker.event_bus.emit", side_effect=lambda et, pl, **kw: emitted.append((et, pl))):
        tracker.record_observation({
            "status": "recognized",
            "face_count": 1,
            "primary_person": {"person_key": "tony", "display_name": "Tony", "confidence": 0.62, "relation": "owner"},
            "inconclusive": False,
        }, allow_hysteresis=True)
        for _ in range(3):
            tracker.record_observation({"status": "unknown", "face_count": 1, "primary_person": None, "inconclusive": False}, allow_hysteresis=True)
        assert not any(e[0] == "vision.identity.unknown_person" for e in emitted)
        tracker.record_observation({"status": "unknown", "face_count": 1, "primary_person": None, "inconclusive": False}, allow_hysteresis=True)
        assert any(e[0] == "vision.identity.unknown_person" for e in emitted)

    mon = get_vision_monitor()
    mon.clear()
    mon.record_motion_tick(
        camera_id="usb_0",
        camera_name="Cam",
        motion_score=0.004,
        threshold=0.024,
        hit=False,
        reason="below_motion_threshold",
        next_heartbeat_sec=27.4,
    )
    snap1 = mon.get_snapshot()
    assert snap1["motion"]["reason"] == "below_motion_threshold"
    assert snap1["motion"]["next_heartbeat_sec"] == 27.4
    mon.record_pause_reason("system_busy")
    snap2 = mon.get_snapshot()
    assert snap2["pause_reason"] == "system_busy"
    mon.clear()


def test_yolov8_decoder_motion_regions_and_multi_hud_toggles(tmp_path):
    import numpy as np
    from flask import Flask
    from flask_login import LoginManager

    from hecos.core.vision_core.config.store import load_vision_core_config, save_vision_core_config
    from hecos.core.vision_core.monitor import get_vision_monitor
    from hecos.core.vision_core.scene.live_watcher import compute_motion_regions
    from hecos.core.vision_core.scene.object_detector import decode_yolov8_predictions
    from hecos.core.vision_core.service import VisionCoreService
    from hecos.modules.web_ui.extensions.vision_core.main import init_routes

    # 1. Synthetic YOLOv8 tensor (1, 84, 3): cup (cid=41), cell phone (cid=67), person (cid=0)
    raw = np.zeros((1, 84, 3), dtype=np.float32)
    # Center box (320, 320, 100, 100) at scale=1, pad=(0, 80) on 640x480 frame -> (270, 190, 100, 100)
    raw[0, :4, 0] = [320.0, 320.0, 100.0, 100.0]
    raw[0, 4 + 41, 0] = 0.88  # cup
    raw[0, :4, 1] = [100.0, 200.0, 60.0, 120.0]
    raw[0, 4 + 67, 1] = 0.79  # cell phone
    raw[0, :4, 2] = [500.0, 300.0, 140.0, 200.0]
    raw[0, 4 + 0, 2] = 0.92   # person

    all_objs = decode_yolov8_predictions(raw, 640, 480, 1.0, 0.0, 80.0, conf_threshold=0.4)
    labels = {o["label"] for o in all_objs}
    assert {"cup", "cell phone", "person"} <= labels

    filtered_objs = decode_yolov8_predictions(
        raw, 640, 480, 1.0, 0.0, 80.0, conf_threshold=0.4, allowed_classes=["cup", "cat"]
    )
    assert [o["label"] for o in filtered_objs] == ["cup"]

    # 2. CPU motion region contours
    g1 = np.zeros((72, 96), dtype=np.uint8)
    g2 = g1.copy()
    g2[15:40, 20:50] = 200
    regions = compute_motion_regions(g1, g2)
    assert len(regions) == 1
    assert 0.15 < regions[0]["norm_bbox"][0] < 0.25

    # 3. Monitor telemetry exposes phantom_faces, motion_regions, and objects
    mon = get_vision_monitor()
    mon.clear()
    mon.record_face_scan(
        frame_width=640,
        frame_height=480,
        faces=[],
        status="absent",
        filtered_phantoms=[{"bbox": [400, 0, 180, 180], "det_score": 0.81, "reason": "geometry_guard"}],
    )
    mon.record_motion_tick(
        camera_id="usb_0",
        camera_name="Cam",
        motion_score=0.05,
        threshold=0.02,
        hit=True,
        motion_regions=regions,
    )
    mon.record_object_detections(camera_id="usb_0", objects=all_objs)
    snap = mon.get_snapshot()
    assert len(snap["phantom_faces"]) == 1 and snap["phantom_faces"][0]["reason"] == "geometry_guard"
    assert len(snap["motion_regions"]) == 1
    assert len(snap["objects"]) == 3

    # 4. API persistence + object-models status
    orig_cfg = load_vision_core_config(force_reload=True)
    svc = VisionCoreService(vault_db_path=str(tmp_path / "multi_hud.db"))
    app = Flask(__name__)
    app.secret_key = "test-multi-hud-secret"
    app.config["LOGIN_DISABLED"] = True
    LoginManager().init_app(app)
    with patch("hecos.modules.web_ui.extensions.vision_core.main.start_vision_core"):
        init_routes(app)
    client = app.test_client()
    try:
        with patch("hecos.modules.web_ui.extensions.vision_core.main.get_vision_core", return_value=svc):
            r_obj = client.get("/api/ext/vision_core/object-models/status")
            assert r_obj.status_code == 200 and "yolov8n" in r_obj.get_json()["object_model"]["models"]

            r_save = client.post("/api/ext/vision_core/config", json={
                "optical_hud": {
                    "show_filtered_phantoms": True,
                    "show_motion_regions": True,
                    "show_object_reticles": True,
                    "object_det_confidence": 0.5,
                    "object_det_interval_sec": 0.8,
                    "object_det_classes": ["cup", "cell phone"],
                }
            })
            assert r_save.status_code == 200
            hud = load_vision_core_config(force_reload=True).optical_hud
            assert hud.show_filtered_phantoms is True
            assert hud.show_motion_regions is True
            assert hud.show_object_reticles is True
            assert hud.object_det_classes == ["cup", "cell phone"]
    finally:
        svc.stop()
        save_vision_core_config(orig_cfg)
        mon.clear()


def test_vision_presets_crud_privacy_and_global_preset_f3_integration(tmp_path):
    from flask import Flask
    from flask_login import LoginManager

    from hecos.core.global_presets.schema import SoulProfile
    from hecos.core.vision_core.config.store import load_vision_core_config, save_vision_core_config
    from hecos.core.vision_core.presets import (
        apply_vision_preset_to_config,
        build_builtin_vision_presets,
        create_custom_vision_preset,
        delete_vision_preset,
        duplicate_vision_preset,
        list_vision_presets,
        rename_vision_preset,
        update_custom_vision_preset,
    )
    from hecos.core.vision_core.service import VisionCoreService
    from hecos.modules.web_ui.extensions.vision_core.main import init_routes
    from hecos.modules.web_ui.routes_global_presets_activation import _sync_vision_config_for_soul

    builtins = build_builtin_vision_presets()
    assert len(builtins) == 10
    assert "max_ultra_local" in builtins
    max_p = builtins["max_ultra_local"]
    assert max_p.max_resolution_px == 0
    assert max_p.jpeg_quality == 100
    assert max_p.live_vision["vlm_max_resolution_px"] == 0
    assert max_p.live_vision["reactivity_profile"] == "live"

    # Privacy & hardware preservation across preset switches
    pdir = str(tmp_path / "vision_presets")
    packs = list_vision_presets(presets_dir=pdir)
    assert len(packs) == 10

    base_cfg = load_vision_core_config(force_reload=True).model_copy(deep=True)
    base_cfg.optical_privacy.shutter_open = False
    base_cfg.optical_privacy.cloud_vision_unlocked = False
    base_cfg.bridge.cloud_enabled = False
    base_cfg.camera_hub.active_camera_id = "rtsp_custom_1"
    base_cfg.face_identity.face_login_enabled = True

    applied = apply_vision_preset_to_config(base_cfg, max_p, preserve_privacy_and_hw=True)
    assert applied.max_resolution_px == 0
    assert applied.active_vision_preset == "max_ultra_local"
    assert applied.optical_privacy.shutter_open is False
    assert applied.bridge.cloud_enabled is False
    assert applied.camera_hub.active_camera_id == "rtsp_custom_1"
    assert applied.face_identity.face_login_enabled is True

    # Core CRUD lifecycle in isolated temp directory
    created = create_custom_vision_preset(applied, name="Tony Night Desk", description="Test", presets_dir=pdir)
    assert created.is_builtin is False and created.max_resolution_px == 0
    applied.jpeg_quality = 88
    updated = update_custom_vision_preset(applied, preset_id=created.id, presets_dir=pdir)
    assert updated.jpeg_quality == 88
    renamed = rename_vision_preset(created.id, "Tony Studio Vision", presets_dir=pdir)
    assert renamed.name == "Tony Studio Vision"
    dup = duplicate_vision_preset("low_spec_eco", "My Eco Copy", presets_dir=pdir)
    assert dup.is_builtin is False and dup.max_resolution_px == 384
    assert delete_vision_preset(dup.id, presets_dir=pdir) is True
    assert delete_vision_preset(renamed.id, presets_dir=pdir) is True

    # Flask REST CRUD routes + F3 SoulVision activation hook
    orig_cfg = load_vision_core_config(force_reload=True)
    svc = VisionCoreService(vault_db_path=str(tmp_path / "presets_vault.db"))
    app = Flask(__name__)
    app.secret_key = "test-vision-presets-secret"
    app.config["LOGIN_DISABLED"] = True
    LoginManager().init_app(app)
    with patch("hecos.modules.web_ui.extensions.vision_core.main.start_vision_core"):
        init_routes(app)
    client = app.test_client()
    created_id = None
    try:
        with patch("hecos.modules.web_ui.extensions.vision_core.main.get_vision_core", return_value=svc):
            r_list = client.get("/api/ext/vision_core/presets")
            assert r_list.status_code == 200
            assert len(r_list.get_json()["presets"]) >= 10

            r_new = client.post("/api/ext/vision_core/presets/new", json={
                "name": "Pytest Vision Pack",
                "description": "Temp test pack",
            })
            assert r_new.status_code == 200 and r_new.get_json()["ok"] is True
            created_id = r_new.get_json()["saved_preset"]["id"]

            r_ren = client.post("/api/ext/vision_core/presets/rename", json={
                "old_id": created_id,
                "new_name": "Pytest Vision Renamed",
            })
            assert r_ren.status_code == 200 and r_ren.get_json()["renamed_preset"]["name"] == "Pytest Vision Renamed"

            r_apply = client.post("/api/ext/vision_core/presets/apply", json={"preset_id": "ocr_workspace_reader"})
            assert r_apply.status_code == 200
            assert r_apply.get_json()["config"]["bridge"]["inspection_prompt_preset"] == "ocr_screen"

            # Export & Import round-trip (sanitizing privacy/cloud keys)
            r_exp = client.get("/api/ext/vision_core/presets/__current__/export")
            assert r_exp.status_code == 200
            exp_data = r_exp.get_json()
            assert exp_data["ok"] is True and exp_data["filename"].endswith(".hecos-vision.json")
            exported_pack = dict(exp_data["pack"])
            exported_pack["name"] = "Imported Vision Pack"
            exported_pack["bridge"]["cloud_enabled"] = True  # must be stripped on import
            r_imp = client.post("/api/ext/vision_core/presets/import", json={"pack": exported_pack, "apply_now": False})
            assert r_imp.status_code == 200 and r_imp.get_json()["ok"] is True
            imp_id = r_imp.get_json()["imported_preset"]["id"]
            assert delete_vision_preset(imp_id) is True

            # Global Preset (F3) SoulVision schema & activation hook
            soul = SoulProfile()
            soul.vision.vision_preset_id = "max_ultra_local"
            soul.vision.live_reactivity_profile = "live"
            with patch("hecos.core.vision_core.get_vision_core", return_value=svc):
                _sync_vision_config_for_soul(soul)
            cfg_after_f3 = load_vision_core_config(force_reload=True)
            assert cfg_after_f3.active_vision_preset == "max_ultra_local"
            assert cfg_after_f3.live_vision.reactivity_profile == "live"

            # Static preset JS assets served cleanly
            assert client.get("/ext/vision_core/static/js/vision_hub_presets.js").status_code == 200
            assert client.get("/ext/vision_core/static/js/vision_preset_hook.js").status_code == 200

            r_del = client.delete(f"/api/ext/vision_core/presets/{created_id}")
            assert r_del.status_code == 200
            created_id = None
    finally:
        if created_id:
            try:
                delete_vision_preset(created_id)
            except Exception:
                pass
        svc.stop()
        save_vision_core_config(orig_cfg)


def test_ignored_zones_masking_and_rest_lifecycle(tmp_path):
    """Verify Ctrl+Click false-positive Ignored Zones across schema, detectors, presets, and REST routes."""
    from flask import Flask
    from flask_login import LoginManager

    from hecos.config.schemas.vision_schema import VisionIgnoredZoneConfig, match_ignored_zone
    from hecos.core.vision_core import (
        VisionCoreService,
        load_vision_core_config,
        save_vision_core_config,
    )
    from hecos.core.vision_core.camera import EphemeralFrame
    from hecos.core.vision_core.monitor import get_vision_monitor
    from hecos.core.vision_core.presets import apply_vision_preset_to_config, get_vision_preset
    from hecos.core.vision_core.scene.live_watcher import (
        compute_frame_motion_score,
        compute_motion_regions,
    )
    from hecos.modules.web_ui.extensions.vision_core.main import init_routes

    mirror_zone = VisionIgnoredZoneConfig(
        id="iz_mirror",
        camera_id="",
        label="Specchio Divano",
        norm_bbox=[0.65, 0.25, 0.25, 0.35],
    )

    # 1. Geometry matcher checks center & >=40% intersection, plus camera_id and kind flags
    assert match_ignored_zone([0.70, 0.32, 0.12, 0.18], [mirror_zone], kind="face") is mirror_zone
    assert match_ignored_zone([0.10, 0.10, 0.15, 0.15], [mirror_zone], kind="face") is None
    cam_only = VisionIgnoredZoneConfig(
        id="iz_rtsp",
        camera_id="rtsp_hall",
        label="Hall Mirror",
        norm_bbox=[0.65, 0.25, 0.25, 0.35],
        ignore_objects=False,
    )
    assert match_ignored_zone([0.70, 0.32, 0.12, 0.18], [cam_only], camera_id="usb_0", kind="face") is None
    assert match_ignored_zone([0.70, 0.32, 0.12, 0.18], [cam_only], camera_id="rtsp_hall", kind="face") is cam_only
    assert match_ignored_zone([0.70, 0.32, 0.12, 0.18], [cam_only], camera_id="rtsp_hall", kind="object") is None

    # 2. Motion score & contour region filtering inside masked mirror zone
    frame_a = np.zeros((240, 320, 3), dtype=np.uint8)
    frame_b = np.zeros((240, 320, 3), dtype=np.uint8)
    # Bright flicker inside the masked mirror bbox [x:0.65..0.90, y:0.25..0.60] -> [208..288, 60..144]
    frame_b[75:125, 222:272] = 240
    _, prev_gray = compute_frame_motion_score(None, frame_a)
    unmasked_score, cur_gray = compute_frame_motion_score(prev_gray, frame_b)
    masked_score, _ = compute_frame_motion_score(prev_gray, frame_b, ignored_zones=[mirror_zone])
    assert unmasked_score > 0.02
    assert masked_score == 0.0
    assert len(compute_motion_regions(prev_gray, cur_gray)) >= 1
    assert compute_motion_regions(prev_gray, cur_gray, ignored_zones=[mirror_zone]) == []

    # 3. Face detection inside masked zone goes to rejected_phantoms ('ignored_zone') and emits no unknown alert
    import time

    svc = VisionCoreService(vault_db_path=str(tmp_path / "ignored_zone_vault.db"))
    svc._tracker.record_observation({"face_count": 0, "status": "absent", "primary_person": None, "all_faces": []}, emit_events=False, allow_hysteresis=True)
    cfg = VisionConfig(
        enabled=True,
        optical_privacy=VisionOpticalPrivacyConfig(shutter_open=True),
        face_identity=VisionFaceIdentityConfig(enabled=True, presence_tracking_enabled=True, confirm_unknown_misses=1),
    )
    cfg.camera_hub.ignored_zones = [mirror_zone]

    # Mirror face centered around norm [0.74, 0.35, 0.10, 0.15] in 640x480 -> [474, 168, 64, 72]
    mirror_face = DetectedFace(bbox=[474, 168, 64, 72], det_score=0.91, embedding=_unit_vec(91), area=4608)
    cap = EphemeralFrame(
        bgr=np.full((480, 640, 3), 140, dtype=np.uint8),
        jpeg_bytes=b"",
        width=640,
        height=480,
        source_id="browser",
        source_kind="browser",
        captured_at=time.time(),
    )
    events = []
    sub = lambda env: events.append((env["type"], env.get("payload") or {})) if str(env.get("type", "")).startswith("vision.") else None
    event_bus.subscribe("*", sub)
    try:
        with patch.object(svc, "get_config", return_value=cfg), \
             patch.object(svc._engine, "is_ready", return_value=True), \
             patch.object(svc._engine, "detect_and_embed", return_value=[mirror_face]), \
             patch.object(svc, "capture_frame", return_value=cap):
            res = svc.identify_now(allow_hysteresis=True, emit_events=True)
        assert res["status"] == "absent"
        assert res["face_count"] == 0
        assert res["all_faces"] == []
        assert events == []
        snap = get_vision_monitor().get_snapshot(hud_cfg={"show_filtered_phantoms": True})
        assert any(p.get("reason") == "ignored_zone" for p in snap.get("phantom_faces", []))
    finally:
        try:
            event_bus.unsubscribe("*", sub)
        except Exception:
            pass
        svc.stop()

    # 4. Preset switching preserves camera_hub.ignored_zones
    pack = get_vision_preset("max_ultra_local")
    assert pack is not None
    switched = apply_vision_preset_to_config(cfg, pack, preserve_privacy_and_hw=True)
    assert len(switched.camera_hub.ignored_zones) == 1
    assert switched.camera_hub.ignored_zones[0].label == "Specchio Divano"

    # 5. REST lifecycle: POST add -> GET monitor/snapshot -> DELETE zone -> POST clear
    orig_cfg = load_vision_core_config(force_reload=True)
    svc_api = VisionCoreService(vault_db_path=str(tmp_path / "ignored_api_vault.db"))
    app = Flask(__name__)
    app.secret_key = "test-ignored-zones-secret"
    app.config["LOGIN_DISABLED"] = True
    LoginManager().init_app(app)
    with patch("hecos.modules.web_ui.extensions.vision_core.main.start_vision_core"):
        init_routes(app)
    client = app.test_client()
    try:
        with patch("hecos.modules.web_ui.extensions.vision_core.main.get_vision_core", return_value=svc_api):
            base_count = len(orig_cfg.camera_hub.ignored_zones or [])
            r_add = client.post("/api/ext/vision_core/ignored-zones/add", json={
                "norm_bbox": [0.66, 0.24, 0.20, 0.30],
                "label": "Specchio Test",
            })
            assert r_add.status_code == 200
            add_data = r_add.get_json()
            assert add_data["ok"] is True
            zid = add_data["zone"]["id"]
            assert any(z["id"] == zid for z in add_data["ignored_zones"])
            assert len(add_data["ignored_zones"]) == base_count + 1

            r_snap = client.get("/api/ext/vision_core/monitor/snapshot")
            assert r_snap.status_code == 200
            assert any(z["id"] == zid for z in r_snap.get_json().get("ignored_zones", []))

            r_del = client.delete(f"/api/ext/vision_core/ignored-zones/{zid}")
            assert r_del.status_code == 200
            assert not any(z["id"] == zid for z in r_del.get_json()["ignored_zones"])

            client.post("/api/ext/vision_core/ignored-zones/add", json={"norm_bbox": [0.1, 0.1, 0.2, 0.2]})
            r_clr = client.post("/api/ext/vision_core/ignored-zones/clear")
            assert r_clr.status_code == 200 and r_clr.get_json()["ignored_zones"] == []
    finally:
        svc_api.stop()
        save_vision_core_config(orig_cfg)
        get_vision_monitor().clear()


def test_nvr_recording_engine_retention_privacy_and_rest_routes(tmp_path):
    """Verify VideoRecorderManager, FIFO retention, privacy stops, MJPEG gate, and Recording REST routes."""
    import io
    import time
    from flask import Flask
    from flask_login import LoginManager

    from hecos.config.schemas.vision_schema import VisionRecordingConfig
    from hecos.core.vision_core import (
        VisionConfig,
        VisionCoreService,
        VisionOpticalPrivacyConfig,
    )
    from hecos.core.vision_core.camera import EphemeralFrame
    from hecos.core.vision_core.monitor import get_vision_monitor
    from hecos.core.vision_core.presets import apply_vision_preset_to_config, get_vision_preset
    from hecos.core.vision_core.recording import (
        VideoRecorderManager,
        enforce_retention,
        list_recordings,
    )
    from hecos.modules.web_ui.extensions.vision_core.main import init_routes
    from hecos.modules.web_ui.extensions.webcam_feed_pro.main import init_routes as init_wf_routes

    rec_dir = tmp_path / "recordings"
    rec_dir.mkdir(parents=True, exist_ok=True)
    cfg = VisionConfig(
        enabled=True,
        optical_privacy=VisionOpticalPrivacyConfig(shutter_open=True),
        recording=VisionRecordingConfig(
            enabled=True,
            output_dir=str(rec_dir),
            fps=10,
            retention_days=7,
            max_storage_gb=0.5,
            record_audio_default=False,
            auto_record_on_motion=True,
            pre_roll_seconds=2,
            post_roll_seconds=3,
        ),
    )

    # Preset switch must preserve user recording settings & quotas
    switched = apply_vision_preset_to_config(cfg, get_vision_preset("max_ultra_local"), preserve_privacy_and_hw=True)
    assert switched.recording.auto_record_on_motion is True
    assert switched.recording.output_dir == str(rec_dir)

    # 1. Retention cleanup deletes expired & FIFO oldest clips above byte cap
    for idx in range(3):
        p = rec_dir / f"rec_cam_manual_2026121{idx}_120000.mp4"
        p.write_bytes(b"0" * 1024)
        (rec_dir / f"rec_cam_manual_2026121{idx}_120000.meta.json").write_text("{}", encoding="utf-8")
        os.utime(p, (time.time() - (20 - idx) * 86400, time.time() - (20 - idx) * 86400))
    ret_res = enforce_retention(rec_dir, retention_days=7, max_storage_gb=10.0)
    assert ret_res["deleted_age"] == 3 and ret_res["remaining_clips"] == 0

    # 2. Recorder captures frames -> finalizes non-empty MP4 -> privacy shutter stops & wipes pre-roll
    frame_img = np.full((120, 160, 3), 95, dtype=np.uint8)
    fake_cap = lambda **kw: EphemeralFrame(
        bgr=frame_img.copy(), jpeg_bytes=b"", width=160, height=120,
        source_id="usb_0", source_kind="usb", captured_at=time.time(),
    )
    mgr = VideoRecorderManager(get_cfg_fn=lambda: cfg)
    mgr.push_preroll_frame("usb_0", frame_img)
    assert "usb_0" in mgr._preroll_buffers
    with patch("hecos.core.vision_core.recording.recorder_service.capture_ephemeral_frame", side_effect=fake_cap):
        st = mgr.start_recording("usb_0", trigger="manual")
        assert st["ok"] is True
        time.sleep(0.45)
        stopped = mgr.stop_recording("usb_0")
        assert stopped["ok"] is True and len(stopped["stopped"]) >= 1
        clips = list_recordings(cfg)
        assert len(clips) >= 1 and clips[0]["size_bytes"] > 256
        assert clips[0]["thumb_url"].endswith(f"/recordings/thumb/{clips[0]['filename']}")
        assert clips[0]["meta_url"].endswith(f"/recordings/meta/{clips[0]['filename']}")
        assert len(clips[0]["sha256"]) == 64 and clips[0]["resolution"] == "160x120"
        assert clips[0]["date_str"] and clips[0]["time_str"] and clips[0]["osd_stamped"] is True
        assert clips[0]["codec"] and clips[0]["fps"] > 0 and clips[0]["bitrate_kbps"] > 0
        thumb_file = rec_dir / f"{os.path.splitext(clips[0]['filename'])[0]}.thumb.jpg"
        assert thumb_file.exists() and thumb_file.stat().st_size > 128

    # Closed shutter blocks start & wipes pre-roll
    cfg.optical_privacy.shutter_open = False
    mgr.push_preroll_frame("usb_0", frame_img)
    assert mgr._preroll_buffers == {}
    assert mgr.start_recording("usb_0")["ok"] is False

    # 3. REST Routes: upload -> list -> thumb -> range download -> open-folder -> delete -> mjpeg privacy gate
    cfg.optical_privacy.shutter_open = True
    svc = VisionCoreService(vault_db_path=str(tmp_path / "rec_vault.db"))
    app = Flask(__name__)
    app.secret_key = "test-nvr-rec"
    app.config["LOGIN_DISABLED"] = True
    LoginManager().init_app(app)
    with patch("hecos.modules.web_ui.extensions.vision_core.main.start_vision_core"):
        init_routes(app)
    init_wf_routes(app)
    client = app.test_client()
    try:
        with patch("hecos.modules.web_ui.extensions.vision_core.main.get_vision_core", return_value=svc), \
             patch.object(svc, "get_config", return_value=cfg):
            # Recorded real MP4 clip serves thumbnail cleanly
            real_clip_name = clips[0]["filename"]
            assert real_clip_name.startswith("HECOS_Helping_Companion_System_REC_")
            assert clips[0]["recorded_by"] == "HECOS - Helping Companion System"
            with client.get(f"/api/ext/vision_core/recordings/thumb/{real_clip_name}") as r_th:
                assert r_th.status_code == 200 and r_th.mimetype == "image/jpeg" and len(r_th.data) > 128

            r_meta = client.get(f"/api/ext/vision_core/recordings/meta/{real_clip_name}")
            assert r_meta.status_code == 200
            m_clip = r_meta.get_json()["clip"]
            assert m_clip["sha256"] and m_clip["resolution"] == "160x120"

            r_rep = client.get(f"/api/ext/vision_core/recordings/meta/{real_clip_name}?download=1")
            assert r_rep.status_code == 200 and "_report.json" in r_rep.headers.get("Content-Disposition", "")

            with patch("os.startfile", create=True) as mock_startfile, \
                 patch("subprocess.Popen") as mock_popen:
                r_open = client.post("/api/ext/vision_core/recordings/open-folder")
                assert r_open.status_code == 200 and r_open.get_json()["ok"] is True
                assert (mock_startfile.called or mock_popen.called)
            # Upload fallback container cleanly persists & exposes clip
            r_up = client.post(
                "/api/ext/vision_core/recordings/upload",
                data={
                    "video": (io.BytesIO(b"\x00\x00\x00\x20ftypmp42" + b"A" * 2048), "clip.webm"),
                    "camera_id": "browser",
                    "trigger": "manual",
                    "has_audio": "true",
                    "duration_sec": "4.2",
                },
                content_type="multipart/form-data",
            )
            assert r_up.status_code == 200 and r_up.get_json()["ok"] is True
            up_name = r_up.get_json()["clip"]["filename"]

            r_list = client.get("/api/ext/vision_core/recordings")
            assert r_list.status_code == 200
            assert any(c["filename"] == up_name for c in r_list.get_json()["clips"])

            with client.get(f"/api/ext/vision_core/recordings/file/{up_name}") as r_file:
                assert r_file.status_code == 200 and len(r_file.data) > 512

            r_del = client.delete(f"/api/ext/vision_core/recordings/file/{up_name}")
            assert r_del.status_code == 200

            # Closed shutter denies MJPEG stream cleanly
            cfg.optical_privacy.shutter_open = False
            r_mj = client.get("/api/ext/vision_core/cameras/usb_0/mjpeg")
            assert r_mj.status_code == 403

        # Split webcam_feed_pro JS/CSS modules & Vision Hub modules served cleanly
        assert client.get("/ext/webcam_feed_pro/webcam_feed.css").status_code == 200
        assert client.get("/ext/webcam_feed_pro/js/wf_camera.js").status_code == 200
        assert client.get("/ext/webcam_feed_pro/js/wf_capture.js").status_code == 200
        assert client.get("/ext/webcam_feed_pro/js/wf_recorder.js").status_code == 200
        assert client.get("/ext/webcam_feed_pro/js/wf_playback.js").status_code == 200
        assert client.get("/ext/webcam_feed_pro/js/wf_core.js").status_code == 200
        assert client.get("/ext/vision_core/static/js/vision_hub_zones.js").status_code == 200
        assert client.get("/ext/vision_core/static/js/vision_hub_vault.js").status_code == 200
        assert client.get("/ext/vision_core/static/js/vision_hub_recording.js").status_code == 200
    finally:
        svc.stop()
        get_vision_monitor().clear()


def test_control_room_multicam_instances_and_toolbar_layout():
    """Verify generic manifest-driven multi-instance widget tiles, auto slot IDs/renaming, and control_room.html toolbar layout."""
    import json
    from pathlib import Path
    from hecos.config.schemas.widgets_schema import WidgetPersistence
    from hecos.modules.web_ui.routes_widgets_room import (
        _base_widget_id,
        _resolve_slot_identity,
        _resolve_widget_manifest,
    )

    assert _base_widget_id("webcam_feed_pro") == "webcam_feed_pro"
    assert _base_widget_id("webcam_feed_pro__rtsp_hall") == "webcam_feed_pro"
    assert _base_widget_id("webcam_feed__rtsp_hall") == "webcam_feed"

    real_manifest = json.loads(
        Path(os.path.join(_REPO_ROOT, "hecos", "modules", "web_ui", "extensions", "webcam_feed_pro", "manifest.json")).read_text(encoding="utf-8")
    )
    assert real_manifest.get("multi_instance") is True
    assert real_manifest.get("slot_code_prefix") == "CAM"
    assert real_manifest.get("icon") == "fas fa-video"

    active_map = {
        "webcam_feed_pro": {
            **real_manifest,
            "extension_id": "webcam_feed_pro",
            "display_name": "Webcam Feed Pro",
            "styles": [],
            "scripts": [],
        }
    }
    cams = {"rtsp_hall": {"id": "rtsp_hall", "name": "Ingresso RTSP", "preselect": "vcam:rtsp_hall"}}
    virt = _resolve_widget_manifest("webcam_feed_pro__rtsp_hall", active_map, cams)
    assert virt is not None
    assert virt["extension_id"] == "webcam_feed_pro__rtsp_hall"
    assert virt["base_extension_id"] == "webcam_feed_pro"
    assert virt["preselect_camera"] == "vcam:rtsp_hall"
    assert virt["display_name"] == "Webcam Feed Pro"
    assert "Ingresso RTSP" in virt["cam_display_name"]
    assert virt["cam_code"] == "CAM-02"

    # Legacy alias fallback declared via manifest legacy_aliases
    legacy_virt = _resolve_widget_manifest("webcam_feed__rtsp_hall", active_map, cams)
    assert legacy_virt is not None and legacy_virt["base_extension_id"] == "webcam_feed_pro"

    base_manifest = _resolve_widget_manifest("webcam_feed_pro", active_map, {})
    assert base_manifest["cam_code"] == "CAM-01"
    assert base_manifest["display_name"] == "Webcam Feed Pro"
    assert base_manifest["cam_display_name"] == "Camera 1"

    slot = _resolve_widget_manifest("webcam_feed_pro__cam_2_ab12", active_map, {})
    assert slot is not None and slot["base_extension_id"] == "webcam_feed_pro" and slot["preselect_camera"] == ""
    assert slot["cam_code"] == "CAM-02" and slot["cam_display_name"] == "Camera 2"

    custom_cfg = {"widgets": {"per_widget": {"webcam_feed_pro__cam_3": {"display_name": "Camera Ufficio", "cam_number": 3}}}}
    ident_custom = _resolve_slot_identity("webcam_feed_pro__cam_3", active_map["webcam_feed_pro"], cfg=custom_cfg, slots_by_id={})
    assert ident_custom["cam_code"] == "CAM-03"
    assert ident_custom["display_name"] == "Camera Ufficio"
    wp = WidgetPersistence(display_name="Camera Ufficio", cam_number=3)
    assert wp.display_name == "Camera Ufficio" and wp.cam_number == 3

    # Verify control_room.html places Auto-Fit & Edit inside #room-pages-bar rather than #home-header
    home_src = Path(os.path.join(_REPO_ROOT, "hecos", "modules", "web_ui", "templates", "control_room.html")).read_text(encoding="utf-8")
    header_part = home_src.split("</header>", 1)[0]
    pages_bar_part = home_src.split('<div id="room-pages-bar"', 1)[1].split("<!-- Widget Grid", 1)[0]
    assert 'id="home-autofit-btn"' not in header_part
    assert 'id="home-edit-btn"' not in header_part
    assert 'id="home-autofit-btn"' in pages_bar_part
    assert 'id="home-edit-btn"' in pages_bar_part


def test_webcam_feed_pro_plugin_tools_slash_commands_and_bus(tmp_path):
    """Verify WEBCAM_PRO__* AI tools, HDCS slash commands, and real-time widget SSE command bus."""
    import json
    import threading
    import time
    from pathlib import Path
    from flask import Flask
    from flask_login import LoginManager

    from hecos.core.commands.registry import CommandRegistry
    from hecos.core.vision_core.monitor.telemetry_bus import VisionMonitorHub
    from hecos.hpm.webcam_feed_pro.main import WebcamFeedProPlugin
    from hecos.modules.web_ui.extensions.vision_core.main import init_routes

    # 1. Command bus enqueue + concurrent ACK roundtrip
    hub = VisionMonitorHub()
    assert hub.get_cmd_seq() == 0

    def _sim_browser():
        time.sleep(0.08)
        snap = hub.get_snapshot(since_seq=0, since_cmd_seq=0)
        assert len(snap["commands"]) == 1
        c = snap["commands"][0]
        assert c["action"] == "view" and c["params"]["zoom"] == 2.0
        hub.record_widget_command_ack(
            c["cmd_id"],
            ok=True,
            message="zoom 2.00x",
            data={"zoom": 2.0},
            state={"is_live": True, "cam_code": "CAM-01", "cam_display_name": "Camera 1", "zoom": 2.0},
            widget_instance="webcam_feed_pro",
        )

    t = threading.Thread(target=_sim_browser, daemon=True)
    t.start()
    bus_res = hub.enqueue_widget_command("view", {"zoom": 2.0}, target="CAM-01", timeout_sec=1.5)
    t.join(timeout=1.5)
    assert bus_res["ok"] is True and bus_res["acked"] is True
    assert bus_res["results"][0]["message"] == "zoom 2.00x"
    assert hub.get_widget_states()["webcam_feed_pro"]["zoom"] == 2.0

    # 2. REST endpoints for widget-command, ack, state
    app = Flask(__name__)
    app.secret_key = "test-wf-remote"
    app.config["LOGIN_DISABLED"] = True
    LoginManager().init_app(app)
    with patch("hecos.modules.web_ui.extensions.vision_core.main.start_vision_core"):
        init_routes(app)
    client = app.test_client()
    r_st = client.post(
        "/api/ext/vision_core/widget-state",
        json={"widget_instance": "webcam_feed_pro", "state": {"is_live": True, "cam_code": "CAM-01"}},
    )
    assert r_st.status_code == 200
    r_get_st = client.get("/api/ext/vision_core/widget-state")
    assert r_get_st.status_code == 200 and r_get_st.get_json()["widget_states"]["webcam_feed_pro"]["cam_code"] == "CAM-01"

    r_cmd = client.post(
        "/api/ext/vision_core/widget-command",
        json={"action": "power", "params": {"mode": "start"}, "timeout_sec": 0.05},
    )
    assert r_cmd.status_code == 200 and r_cmd.get_json()["dispatched"] is True

    # 3. Manifest tool_schema & slash_commands integrity (all 8 tools + 7 commands)
    plugin = WebcamFeedProPlugin()
    mf = json.loads(Path(_REPO_ROOT, "hecos", "hpm", "webcam_feed_pro", "manifest.json").read_text(encoding="utf-8"))
    assert len(mf["tool_schema"]) == 8
    tool_names = [t["function"]["name"] for t in mf["tool_schema"]]
    for req_tool in (
        "WEBCAM_PRO__camera_power",
        "WEBCAM_PRO__view_control",
        "WEBCAM_PRO__capture_photo",
        "WEBCAM_PRO__recording_control",
        "WEBCAM_PRO__playback_control",
        "WEBCAM_PRO__recordings_library",
        "WEBCAM_PRO__hud_and_vision",
        "WEBCAM_PRO__manage_cameras",
    ):
        assert req_tool in tool_names
        method_name = req_tool.split("__", 1)[1]
        assert callable(getattr(plugin, method_name))

    assert len(plugin.slash_commands) == 7
    for sc in plugin.slash_commands:
        assert callable(getattr(plugin, sc["method"]))

    # 4. Slash command adapters dispatch cleanly with mocked monitor hub
    with patch("hecos.hpm.webcam_feed_pro.main._get_monitor", return_value=hub):
        out_zoom = plugin._slash_camzoom("2.5")
        out_photo = plugin._slash_camphoto("nosend CAM-01")
        out_rec = plugin._slash_camrec("start")
        out_play = plugin._slash_camplay("latest")
        assert "zoom" in out_zoom or "view_control" in out_zoom
        assert "capture_photo" in out_photo or "Captured" in out_photo
        assert "recording" in out_rec or "Recording" in out_rec
        assert "playback" in out_play or "Playing" in out_play











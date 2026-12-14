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




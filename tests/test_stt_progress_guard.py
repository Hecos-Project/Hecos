import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from flask import Flask


def test_resolve_hf_ignore_patterns_skips_bin_when_safetensors_present():
    from hecos.setup.setup_stt import _resolve_hf_ignore_patterns

    fake_files = ["config.json", "model.safetensors", "pytorch_model.bin", "tokenizer.json"]
    with patch("huggingface_hub.HfApi.list_repo_files", return_value=fake_files):
        pats = _resolve_hf_ignore_patterns("openai/whisper-medium")
    assert "*.bin" in pats
    assert "pytorch_model*" in pats
    assert "*.msgpack" in pats


def test_hf_tqdm_advances_task_percent_past_25():
    from hecos.core.progress import progress
    from hecos.setup.setup_stt import _build_hf_progress_tqdm

    phases = [
        ("deps", 25, "Checking STT dependencies"),
        ("model", 75, "Preparing Whisper 'medium'"),
    ]
    with progress.task("test_whisper_medium", title="Whisper STT (medium)", source="VOICE", phases=phases) as task:
        task.phase("deps", message="STT dependencies ready.")
        task.phase("model", message="Downloading / loading Whisper 'medium'...")
        assert task.overall_percent() == 25.0

        tqdm_cls = _build_hf_progress_tqdm(task)
        assert tqdm_cls is not None

        bar = tqdm_cls(total=100 * 1024 * 1024, desc="model.safetensors")
        bar.update(50 * 1024 * 1024)
        # 25% (deps) + 75% * 50% (model) = 62.5%
        assert task.overall_percent() > 50.0
        assert task.bytes_total == 100 * 1024 * 1024
        assert task.bytes_done == 50 * 1024 * 1024
        bar.close()


def test_transcribe_route_defers_with_409_when_stt_downloading():
    from hecos.core.progress import progress
    from hecos.modules.web_ui.routes_audio_stream import init_audio_stream_routes

    app = Flask(__name__)
    cfg_mgr = SimpleNamespace(
        config={
            "language": "en",
            "audio": {
                "listening_status": True,
                "stt_engine": "whisper_local",
                "stt_whisper": {"model_size": "medium"},
            },
        }
    )
    logger = MagicMock()
    init_audio_stream_routes(app, cfg_mgr, None, logger)
    client = app.test_client()

    phases = [("deps", 25, "Deps"), ("model", 75, "Model")]
    with progress.task("stt_whisper_medium", title="Whisper STT (medium)", source="VOICE", phases=phases) as pt:
        pt.phase("model", message="Downloading...")
        pt.advance(bytes_done=50, total_bytes=100, percent=50.0)
        res = client.post(
            "/api/audio/transcribe",
            data={"audio_file": (io.BytesIO(b"RIFF0000WAVE"), "speech.wav")},
            content_type="multipart/form-data",
        )
        assert res.status_code == 409
        body = res.get_json()
        assert body["ok"] is False
        assert body["stt_not_ready"] is True
        assert body["state"] == "downloading"
        assert body["model_size"] == "medium"
        assert body["task_id"] == "stt_whisper_medium"
        assert body["percent"] > 25.0


def test_presenter_on_progress_event_emits_intermediate_milestones():
    from hecos.modules.web_ui.extensions.presenter.engine_events import PresenterEventHandler

    engine = SimpleNamespace(
        cfg=SimpleNamespace(
            enabled=True,
            notifications_enabled=True,
            feed=SimpleNamespace(persist=False),
        ),
        is_running=True,
    )
    handler = PresenterEventHandler(engine)
    captured = []

    def _fake_add(etype, text, session_id=None, persist=False):
        captured.append((etype, text))

    with patch("hecos.modules.web_ui.extensions.presenter.engine_events.add_feed_entry", side_effect=_fake_add):
        handler.on_progress_event({"payload": {"id": "t1", "title": "Whisper STT (medium)", "state": "running", "source": "VOICE", "percent": 0.0, "phase": {"key": "deps", "label": "Deps"}}})
        handler.on_progress_event({"payload": {"id": "t1", "title": "Whisper STT (medium)", "state": "running", "source": "VOICE", "percent": 25.0, "phase": {"key": "model", "label": "Model", "message": "Starting"}}})
        handler.on_progress_event({"payload": {"id": "t1", "title": "Whisper STT (medium)", "state": "running", "source": "VOICE", "percent": 55.0, "phase": {"key": "model", "label": "Model", "message": "Downloading 40%"}}})
        handler.on_progress_event({"payload": {"id": "t1", "title": "Whisper STT (medium)", "state": "running", "source": "VOICE", "percent": 80.0, "phase": {"key": "model", "label": "Model", "message": "Downloading 75%"}}})
        handler.on_progress_event({"payload": {"id": "t1", "title": "Whisper STT (medium)", "state": "done", "source": "VOICE", "percent": 100.0, "phase": {"key": "model", "label": "Model"}}})

    assert len(captured) == 5
    assert "Operation started" in captured[0][1]
    assert "Phase 'Model'" in captured[1][1]
    assert "55%" in captured[2][1]
    assert "80%" in captured[3][1]
    assert "completed successfully" in captured[4][1]


def test_whisper_bootstrap_skips_progress_bar_when_already_cached():
    from hecos.core.progress import progress
    from hecos.setup.setup_stt import download_whisper_stt_engine

    with patch("hecos.setup.setup_stt.ensure_whisper_dependencies", return_value=True), \
         patch("hecos.core.audio.stt.whisper_local_engine._resolve_backend", return_value="transformers"), \
         patch("hecos.setup.setup_stt.is_whisper_model_cached", return_value=True), \
         patch("hecos.core.audio.stt.whisper_local_engine.preload_whisper_local", return_value={"loaded": True}), \
         patch.object(progress, "task", wraps=progress.task) as spy_task:
        res = download_whisper_stt_engine({"model_size": "medium"}, preload_to_memory=True)
        assert res["loaded"] is True
        spy_task.assert_not_called()


def test_stt_runtime_endpoint_supports_start_restart_and_stop():
    from hecos.modules.web_ui.routes_audio_settings import register_audio_settings_routes

    app = Flask(__name__)
    logger = MagicMock()
    register_audio_settings_routes(app, SimpleNamespace(config={}), _REPO_ROOT, logger)
    client = app.test_client()

    with patch("hecos.core.audio.device_manager.get_audio_config", return_value={"stt_engine": "whisper_local", "stt_whisper": {"model_size": "medium", "autostart": True}}), \
         patch("hecos.core.audio.stt.preload_local_stt", return_value={"loaded": True, "model_size": "medium", "device": "cuda"}) as mock_pre, \
         patch("hecos.core.audio.stt.unload_local_stt") as mock_unload, \
         patch("hecos.core.audio.stt.get_stt_status", return_value={"ok": True, "ready": True, "autostart": True, "whisper": {"model_size": "medium", "loaded": True}}):
        res_start = client.post("/api/audio/stt/runtime", json={"action": "start", "async": False})
        assert res_start.status_code == 200
        assert res_start.get_json()["ok"] is True
        mock_pre.assert_called_once()

        res_restart = client.post("/api/audio/stt/runtime", json={"action": "restart", "async": False})
        assert res_restart.status_code == 200
        assert mock_unload.call_count == 1
        assert mock_pre.call_count == 2

        res_stop = client.post("/api/audio/stt/runtime", json={"action": "stop"})
        assert res_stop.status_code == 200
        assert mock_unload.call_count == 2



import json
import queue
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from flask import Flask

from hecos.core.agent.turn_control import (
    cancel_turn,
    complete_turn,
    is_turn_superseded,
    register_turn,
)
from hecos.modules.web_ui.routes_chat_api import init_chat_api_routes
from hecos.modules.web_ui.routes_chat_inference import _sessions, _sessions_lock


def test_superseded_old_stream_does_not_abort_new_turn():
    app = Flask(__name__)
    cfg_mgr = SimpleNamespace(config={"language": "en"})
    init_chat_api_routes(app, cfg_mgr, MagicMock())
    client = app.test_client()

    sid = "sess-overlap-regression-1"
    turn1, ev1 = register_turn(sid)
    sess1 = {
        "queue": queue.Queue(),
        "history": [],
        "done": False,
        "user_id": "admin",
        "turn_id": turn1,
        "cancel_event": ev1,
    }
    with _sessions_lock:
        _sessions[sid] = sess1

    collected = []
    stream_done = threading.Event()
    sm = SimpleNamespace(webui_stop_requested=False)

    def _consume_old_stream():
        with patch("hecos.modules.web_ui.server.get_state_manager", return_value=sm):
            resp = client.get(f"/api/stream/{sid}")
            raw = resp.get_data(as_text=True)
            collected.append(raw)
        stream_done.set()

    t_stream = threading.Thread(target=_consume_old_stream, daemon=True)
    t_stream.start()
    time.sleep(0.15)  # Ensure old stream is inside while True / queue.get(timeout=0.5)

    # Start Turn 2 on the same session_id while Turn 1's SSE stream is still open
    turn2, ev2 = register_turn(sid)
    sess2 = {
        "queue": queue.Queue(),
        "history": [],
        "done": False,
        "user_id": "admin",
        "turn_id": turn2,
        "cancel_event": ev2,
    }
    with _sessions_lock:
        _sessions[sid] = sess2

    try:
        assert stream_done.wait(timeout=3.0), "Old SSE stream did not terminate after being superseded"
        assert ev1.is_set()
        assert is_turn_superseded(sid, turn1) is True

        # Critical invariant: Turn 2 MUST remain alive & uncancelled!
        assert not ev2.is_set(), "Superseded Turn 1 stream accidentally cancelled Turn 2!"
        assert is_turn_superseded(sid, turn2) is False

        sse_text = "".join(collected)
        assert '"type": "superseded"' in sse_text
        assert "Generation aborted" not in sse_text

        with _sessions_lock:
            assert _sessions.get(sid) is sess2
    finally:
        complete_turn(turn1)
        complete_turn(turn2)
        with _sessions_lock:
            _sessions.pop(sid, None)


def test_cancel_turn_targets_only_specified_turn():
    sid = "sess-single-cancel-1"
    turn1, ev1 = register_turn(sid)
    turn2, ev2 = register_turn(sid)
    try:
        assert ev1.is_set()
        assert not ev2.is_set()
        assert cancel_turn(turn1, by_user=True) is True
        assert not ev2.is_set()
        assert cancel_turn(turn2, by_user=True) is True
        assert ev2.is_set()
    finally:
        complete_turn(turn1)
        complete_turn(turn2)


def test_active_stream_still_aborts_on_explicit_stop():
    app = Flask(__name__)
    cfg_mgr = SimpleNamespace(config={"language": "en"})
    init_chat_api_routes(app, cfg_mgr, MagicMock())
    client = app.test_client()

    sid = "sess-explicit-stop-1"
    turn1, ev1 = register_turn(sid)
    sess1 = {
        "queue": queue.Queue(),
        "history": [],
        "done": False,
        "user_id": "admin",
        "turn_id": turn1,
        "cancel_event": ev1,
    }
    with _sessions_lock:
        _sessions[sid] = sess1

    sm = SimpleNamespace(webui_stop_requested=True)
    try:
        with patch("hecos.modules.web_ui.server.get_state_manager", return_value=sm):
            resp = client.get(f"/api/stream/{sid}")
            raw = resp.get_data(as_text=True)
        assert ev1.is_set()
        assert "Generation aborted." in raw
    finally:
        complete_turn(turn1)
        with _sessions_lock:
            _sessions.pop(sid, None)

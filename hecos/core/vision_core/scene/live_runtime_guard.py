"""
hecos/core/vision_core/scene/live_runtime_guard.py
Lightweight RAM-only concurrency guard preventing Continuous Live Vision from
queuing a new VLM call on top of an active Proactive `vision.live.*` LLM
commentary generation targeting the same local GPU/Ollama worker.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Dict, Iterator

_LOCK = threading.RLock()
_ACTIVE_STARTED: Dict[int, float] = {}
_NEXT_TOKEN = 0


@contextmanager
def track_live_commentary() -> Iterator[None]:
    """Mark a `vision.live.*` proactive commentary generation as in-flight."""
    global _NEXT_TOKEN
    with _LOCK:
        _NEXT_TOKEN += 1
        tok = _NEXT_TOKEN
        _ACTIVE_STARTED[tok] = time.monotonic()
    try:
        yield
    finally:
        with _LOCK:
            _ACTIVE_STARTED.pop(tok, None)


def is_live_commentary_active(max_age_sec: float = 30.0) -> bool:
    """Return True if a `vision.live.*` commentary worker is actively running (with TTL safety)."""
    now = time.monotonic()
    with _LOCK:
        stale = [k for k, ts in _ACTIVE_STARTED.items() if (now - ts) > float(max_age_sec)]
        for k in stale:
            _ACTIVE_STARTED.pop(k, None)
        return bool(_ACTIVE_STARTED)

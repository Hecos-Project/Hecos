"""
hecos/modules/web_ui/extensions/presenter/log_bridge.py
Non-invasive logging.Handler bridge that surfaces curated, plain-language
important logs, system milestones, backend warnings, and critical errors
directly inside the Hecos Presenter (zero LLM cost, recursion-safe, rate-limited).
"""
from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from typing import Deque, Dict, Optional, Tuple

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_TAG_RE = re.compile(r"^\[([A-Z0-9_: -]{2,28})\]\s*")

# Ignore noisy third-party loggers so Presenter stays readable for non-technical users
_IGNORED_LOGGERS = (
    "werkzeug",
    "urllib3",
    "requests",
    "httpcore",
    "httpx",
    "fontTools",
    "matplotlib",
    "PIL",
    "numba",
    "watchfiles",
    "asyncio",
    "LiteLLM",
    "socketio",
    "engineio",
)

# Ignore self-referential or overly chatty internal tags
_IGNORED_SUBSTRINGS = (
    "[Presenter]",
    "presenter_feed",
    "SSE push error",
    "Dropped TTS self-echo",
    "Stage1 silence",
    "rule_cooldown",
    "Skipping voice_tts",
    "GlobalPresets",
    "auto_limit_history",
)

# Curated plain-language rewrites for non-technical clarity (checked before generic WARNING/ERROR)
_CURATED_RULES: Tuple[Tuple[str, str, str], ...] = (
    # Backend / LLM reachability
    ("ai backend offline", "system_warning", "AI backend is offline or unreachable — start Ollama or check your configured backend."),
    ("connection refused", "system_warning", "Connection refused by local service (e.g. Ollama not started)."),
    ("ai backend busy/timeout", "system_warning", "AI backend is busy or warming up — temporary timeout."),
    ("read timed out", "system_warning", "AI backend took too long to respond (busy or loading model)."),
    # Audio / STT / VAD
    ("stt unavailable", "system_warning", "Speech-to-Text offline — check internet connection or switch to local Whisper."),
    ("silero vad downloaded", "system_status", "Silero VAD voice filter downloaded and ready."),
    ("silero vad ready", "system_status", "Silero VAD voice filter ready."),
    # Vision / Camera
    ("vlm check failed", "system_warning", "Live Vision analysis failed — check camera or active vision model."),
    # Server / lifecycle milestones
    ("ollama already running", "system_status", "Local Ollama backend detected online."),
    ("ollama server launched", "system_status", "Local Ollama server launched in background."),
    ("hecos ready", "action_confirm", "Hecos is ready."),
)

_tls = threading.local()
_bridge_lock = threading.Lock()
_installed_handler: Optional["PresenterLogBridgeHandler"] = None


def _clean_text(msg: str, max_len: int = 165) -> str:
    txt = _ANSI_RE.sub("", str(msg or "")).replace("\r", " ").replace("\n", " ").strip()
    txt = re.sub(r"\s{2,}", " ", txt)
    if len(txt) > max_len:
        txt = txt[: max_len - 1].rstrip() + "…"
    return txt


def classify_log_for_presenter(levelno: int, message: str) -> Optional[Tuple[str, str]]:
    """
    Map a Python log record into `(presenter_event_type, clean_human_text)` or None to skip.
    Pure function for easy unit testing.
    """
    raw = _clean_text(message, max_len=240)
    if not raw:
        return None
    for sub in _IGNORED_SUBSTRINGS:
        if sub in raw:
            return None

    low = raw.lower()

    # 1. Curated plain-language rules (apply to INFO/WARNING/ERROR)
    for needle, p_type, friendly in _CURATED_RULES:
        if needle in low:
            # Skip redundant INFO matches on generic timeout words unless WARN+
            if needle == "read timed out" and levelno < logging.WARNING:
                continue
            return (p_type, friendly)

    # 2. Actionable ERROR / CRITICAL from any Hecos module -> Important Log
    if levelno >= logging.ERROR:
        cleaned = _clean_text(raw, max_len=165)
        return ("log_important", cleaned)

    # 3. Actionable WARNING -> System Warning
    if levelno >= logging.WARNING:
        # Filter noisy non-actionable warnings
        if any(tok in low for tok in ("deprecation", "futurewarning", "insecure request", "unverified https")):
            return None
        cleaned = _clean_text(raw, max_len=160)
        return ("system_warning", cleaned)

    return None


class PresenterLogBridgeHandler(logging.Handler):
    """Deduplicated, rate-limited logging handler forwarding key records to Presenter."""

    def __init__(self, *, dedup_sec: float = 30.0, max_per_window: int = 8, window_sec: float = 15.0) -> None:
        super().__init__(level=logging.INFO)
        self._dedup_sec = dedup_sec
        self._max_per_window = max_per_window
        self._window_sec = window_sec
        self._lock = threading.Lock()
        self._seen: Dict[str, float] = {}
        self._recent_ts: Deque[float] = deque()

    def _allow(self, p_type: str, text: str) -> bool:
        now = time.monotonic()
        sig = f"{p_type}:{_TAG_RE.sub('', text).strip().lower()[:90]}"
        with self._lock:
            last = self._seen.get(sig, 0.0)
            if (now - last) < self._dedup_sec:
                return False
            while self._recent_ts and (now - self._recent_ts[0]) > self._window_sec:
                self._recent_ts.popleft()
            if len(self._recent_ts) >= self._max_per_window:
                return False
            self._seen[sig] = now
            self._recent_ts.append(now)
            # Keep seen dict bounded
            if len(self._seen) > 256:
                cutoff = now - self._dedup_sec
                self._seen = {k: v for k, v in self._seen.items() if v >= cutoff}
            return True

    def emit(self, record: logging.LogRecord) -> None:
        if getattr(_tls, "active", False):
            return
        name = str(record.name or "")
        if any(name == p or name.startswith(p + ".") for p in _IGNORED_LOGGERS):
            return
        try:
            msg = record.getMessage()
        except Exception:
            return

        classified = classify_log_for_presenter(record.levelno, msg)
        if not classified:
            return
        p_type, text = classified
        if not self._allow(p_type, text):
            return

        _tls.active = True
        try:
            from hecos.modules.web_ui.extensions.presenter.feed import add_feed_entry
            add_feed_entry(p_type, text, session_id=None, persist=False)
        except Exception:
            pass
        finally:
            _tls.active = False


def install_presenter_log_bridge() -> PresenterLogBridgeHandler:
    """Attach the Presenter log bridge to the root logger once (idempotent)."""
    global _installed_handler
    with _bridge_lock:
        if _installed_handler is not None:
            return _installed_handler
        handler = PresenterLogBridgeHandler()
        root = logging.getLogger()
        root.addHandler(handler)
        _installed_handler = handler
        return handler

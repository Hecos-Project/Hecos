"""
hecos/core/audio/perception/context_buffer.py
RAM-only rolling Ambient Audio Context Buffer (45-60s) shared across:
  - Continuous Listening (fragment coalescing / stitching)
  - Live Vision prompt injection (`[RECENT AMBIENT AUDIO]`)
  - Episode Watch Mode timeline & final summary
  - Audio Config live debug monitor ("Last Heard / Decisions")
Automatically wiped in Incognito sessions.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from datetime import datetime
from typing import Any, Deque, Dict, List


class AudioContextBuffer:
    """Thread-safe RAM-only ring buffer for ambient audio cues and speech fragments."""

    def __init__(self, max_events: int = 80) -> None:
        self._lock = threading.RLock()
        self._entries: Deque[Dict[str, Any]] = deque(maxlen=max(10, int(max_events)))
        self._pending_fragment: Dict[str, Any] = {}

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._pending_fragment = {}

    def clear_pending_fragment(self) -> None:
        """Reset fragment stitching buffer after an utterance has been dispatched."""
        with self._lock:
            self._pending_fragment = {}

    def stitch_fragment(self, text: str, *, merge_window_sec: float = 1.8, now_ts: float | None = None) -> str:
        """
        Merge consecutive speech fragments arriving within `merge_window_sec`
        so split utterances ('aspetta...' + '...dimmi che ore sono') become one clean phrase.
        """
        clean = str(text or "").strip()
        if not clean:
            return ""
        now = time.time() if now_ts is None else float(now_ts)
        with self._lock:
            prev_txt = str(self._pending_fragment.get("text") or "")
            prev_ts = float(self._pending_fragment.get("ts") or 0.0)
            if prev_txt and (now - prev_ts) <= max(0.3, float(merge_window_sec or 1.8)):
                merged = f"{prev_txt} {clean}".strip()
                self._pending_fragment = {"text": merged, "ts": now}
                return merged
            self._pending_fragment = {"text": clean, "ts": now}
            return clean

    def record(
        self,
        *,
        acoustic_kind: str,
        transcript: str = "",
        decision: str = "ignore",
        reason: str = "",
        mode: str = "",
        vad_prob: float | None = None,
        vad_used: bool = False,
        rms: float = 0.0,
        duration_sec: float = 0.0,
        is_ptt: bool = False,
        now_ts: float | None = None,
    ) -> Dict[str, Any]:
        now = time.time() if now_ts is None else float(now_ts)
        entry = {
            "ts": round(now, 3),
            "time_str": datetime.fromtimestamp(now).strftime("%H:%M:%S"),
            "acoustic_kind": str(acoustic_kind or "unknown"),
            "transcript": str(transcript or "")[:240],
            "decision": str(decision or "ignore"),
            "reason": str(reason or "")[:140],
            "mode": str(mode or ""),
            "vad_prob": vad_prob,
            "vad_used": bool(vad_used),
            "rms": round(float(rms or 0.0), 5),
            "duration_sec": round(float(duration_sec or 0.0), 2),
            "is_ptt": bool(is_ptt),
        }
        with self._lock:
            self._entries.append(entry)
        return entry

    def get_recent(self, *, window_sec: float = 45.0, include_ignored: bool = False, now_ts: float | None = None) -> List[Dict[str, Any]]:
        now = time.time() if now_ts is None else float(now_ts)
        cutoff = now - max(5.0, float(window_sec or 45.0))
        with self._lock:
            out = []
            for e in self._entries:
                if float(e.get("ts") or 0.0) < cutoff:
                    continue
                if not include_ignored and e.get("decision") == "ignore":
                    continue
                out.append(dict(e))
            return out

    def get_debug_log(self, limit: int = 60, max_age_sec: float = 0.0) -> List[Dict[str, Any]]:
        now = time.time()
        with self._lock:
            items = list(self._entries)
            if max_age_sec and max_age_sec > 0:
                cutoff = now - float(max_age_sec)
                items = [e for e in items if float(e.get("ts") or 0.0) >= cutoff]
            items = items[-max(1, int(limit)):]
            items.reverse()
            return [dict(x) for x in items]

    def format_context_for_vision(self, *, window_sec: float = 45.0, max_lines: int = 5, now_ts: float | None = None) -> str:
        """Build a concise `[RECENT AMBIENT AUDIO]` block for Live Vision & Episode Watch Mode."""
        now = time.time() if now_ts is None else float(now_ts)
        items = self.get_recent(window_sec=window_sec, include_ignored=False, now_ts=now)
        if not items:
            return ""
        lines = [f"RECENT AMBIENT AUDIO (last {int(window_sec)}s, RAM-only):"]
        for e in items[-max_lines:]:
            age = max(0, int(round(now - float(e.get("ts") or now))))
            kind = e.get("acoustic_kind", "audio")
            txt = e.get("transcript", "")
            detail = f'"{txt}"' if txt else (e.get("reason") or kind)
            lines.append(f"- ({age}s ago) [{kind} / {e.get('decision')}] {detail}")
        return "\n".join(lines)

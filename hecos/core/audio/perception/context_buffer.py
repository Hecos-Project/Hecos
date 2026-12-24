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

import re
import threading
import time
from collections import deque
from datetime import datetime
from typing import Any, Deque, Dict, List, Optional

_TOKEN_RE = re.compile(r"[a-z0-9à-öø-ÿ]+", re.IGNORECASE)


def _norm_tokens(text: str) -> List[str]:
    return [t.lower() for t in _TOKEN_RE.findall(str(text or ""))]


class AudioContextBuffer:
    """Thread-safe RAM-only ring buffer for ambient audio cues and speech fragments."""

    def __init__(self, max_events: int = 80) -> None:
        self._lock = threading.RLock()
        self._entries: Deque[Dict[str, Any]] = deque(maxlen=max(10, int(max_events)))
        # Per-source pending fragments so simultaneous mics (PC + Phone Satellite) never merge together
        self._pending_by_source: Dict[str, Dict[str, Any]] = {}

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._pending_by_source.clear()

    def clear_pending_fragment(self, source_id: Optional[str] = None) -> None:
        """Reset fragment stitching buffer after an utterance has been dispatched."""
        with self._lock:
            if source_id:
                self._pending_by_source.pop(str(source_id), None)
            else:
                self._pending_by_source.clear()

    def stitch_fragment(
        self,
        text: str,
        *,
        source_id: str = "local:default",
        merge_window_sec: float = 1.8,
        now_ts: float | None = None,
    ) -> str:
        """
        Merge consecutive speech fragments arriving within `merge_window_sec`
        from the SAME `source_id`, preventing cross-mic concatenation/doubling.
        """
        clean = str(text or "").strip()
        if not clean:
            return ""
        sid = str(source_id or "local:default")
        now = time.time() if now_ts is None else float(now_ts)
        with self._lock:
            prev = self._pending_by_source.get(sid) or {}
            prev_txt = str(prev.get("text") or "")
            prev_ts = float(prev.get("ts") or 0.0)
            if prev_txt and (now - prev_ts) <= max(0.3, float(merge_window_sec or 1.8)):
                if prev_txt.lower() == clean.lower():
                    self._pending_by_source[sid] = {"text": clean, "ts": now}
                    return clean
                merged = f"{prev_txt} {clean}".strip()
                self._pending_by_source[sid] = {"text": merged, "ts": now}
                return merged
            self._pending_by_source[sid] = {"text": clean, "ts": now}
            return clean

    def find_cross_source_duplicate(
        self,
        text: str,
        *,
        source_id: str = "local:default",
        window_sec: float = 2.5,
        now_ts: float | None = None,
    ) -> str:
        """
        Return the other `source_id` if a DIFFERENT microphone already recorded
        substantially the same utterance within `window_sec`, else "".
        """
        if not window_sec or window_sec <= 0:
            return ""
        toks = _norm_tokens(text)
        if not toks:
            return ""
        t_set = set(toks)
        norm_str = " ".join(toks)
        sid = str(source_id or "local:default")
        now = time.time() if now_ts is None else float(now_ts)
        cutoff = now - float(window_sec)
        with self._lock:
            return self._find_dup_unlocked(norm_str, t_set, sid, cutoff)

    def _find_dup_unlocked(self, norm_str: str, t_set: set[str], sid: str, cutoff: float) -> str:
        for e in reversed(self._entries):
            e_ts = float(e.get("ts") or 0.0)
            if e_ts < cutoff:
                break
            e_sid = str(e.get("source_id") or "local:default")
            if e_sid == sid:
                continue
            if e.get("decision") == "ignore":
                continue
            e_txt = str(e.get("transcript") or "")
            e_toks = _norm_tokens(e_txt)
            if not e_toks:
                continue
            if " ".join(e_toks) == norm_str:
                return e_sid
            e_set = set(e_toks)
            inter = len(t_set & e_set)
            union = len(t_set | e_set)
            min_len = min(len(t_set), len(e_set))
            if union > 0 and (inter / union) >= 0.72:
                return e_sid
            if min_len >= 2 and (inter / min_len) >= 0.85:
                return e_sid
        return ""

    def claim_if_not_duplicate(
        self,
        text: str,
        *,
        source_id: str = "local:default",
        window_sec: float = 2.5,
        now_ts: float | None = None,
    ) -> str:
        """
        Atomically check if another source already claimed this phrase within `window_sec`.
        If NOT a duplicate, reserves an in-flight entry immediately under the same lock so two
        simultaneous mics finishing STT at the exact same millisecond NEVER both dispatch!
        Returns the winning `other_source_id` if duplicate, or "" when this caller won.
        """
        if not window_sec or window_sec <= 0:
            return ""
        toks = _norm_tokens(text)
        if not toks:
            return ""
        t_set = set(toks)
        norm_str = " ".join(toks)
        sid = str(source_id or "local:default")
        now = time.time() if now_ts is None else float(now_ts)
        cutoff = now - float(window_sec)
        with self._lock:
            dup = self._find_dup_unlocked(norm_str, t_set, sid, cutoff)
            if dup:
                return dup
            # Reserve immediately in the ring buffer so a concurrent thread loses atomically
            self._entries.append({
                "ts": round(now, 3),
                "time_str": datetime.fromtimestamp(now).strftime("%H:%M:%S"),
                "acoustic_kind": "speech",
                "transcript": str(text or "")[:240],
                "decision": "inflight",
                "reason": "dedup_claim",
                "mode": "",
                "vad_prob": None,
                "vad_used": False,
                "rms": 0.0,
                "duration_sec": 0.0,
                "is_ptt": False,
                "source_id": sid,
            })
            return ""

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
        source_id: str = "local:default",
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
            "source_id": str(source_id or "local:default"),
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
                if not include_ignored and e.get("decision") in ("ignore", "inflight"):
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

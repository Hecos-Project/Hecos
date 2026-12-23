"""
hecos/core/audio/perception/echo_guard.py
Lightweight semantic TTS self-echo filter enabling continuous barge-in listening.
Tracks recent TTS utterances in RAM (never persisted, wiped in Incognito) and detects
when the mic picks up Hecos's own speaker output vs genuine user speech/interruptions.
"""
from __future__ import annotations

import collections
import re
import threading
import time
import unicodedata
from typing import Any, Deque, Dict, List, Tuple

_STRIP_BRACKETS_RE = re.compile(r"\[[^\]]{1,40}\]")
_WORD_RE = re.compile(r"[a-z0-9à-öø-ÿ']+")

# Short explicit barge-in commands (IT/EN/ES/FR/DE) that should NOT be falsely swallowed
# by loose single-word overlap with a long TTS paragraph.
_BARGE_IN_WORDS = frozenset({
    "stop", "wait", "pause", "quiet", "silence", "no", "hey", "ok", "yes", "enough", "hold",
    "basta", "ferma", "fermati", "aspetta", "silenzio", "zitta", "zitto", "sì", "si", "scusa", "ehi",
    "para", "espera", "silencio", "oye", "calla",
    "arrête", "arrete", "attends", "tais", "oui",
    "stopp", "warte", "ruhe", "nein", "ja",
})


def _normalize_text(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    raw = _STRIP_BRACKETS_RE.sub(" ", raw)
    # Remove basic markdown decorators and URLs
    raw = re.sub(r"https?://\S+", " ", raw)
    raw = re.sub(r"[*_`~>#|]", " ", raw)
    raw = unicodedata.normalize("NFC", raw).lower()
    tokens = _WORD_RE.findall(raw)
    return " ".join(tokens)


def _tokenize(norm_text: str) -> List[str]:
    return [t for t in norm_text.split() if t]


def _bigrams(tokens: List[str]) -> set[Tuple[str, str]]:
    if len(tokens) < 2:
        return set()
    return {(tokens[i], tokens[i + 1]) for i in range(len(tokens) - 1)}


class SemanticEchoGuard:
    """Thread-safe RAM ring buffer comparing STT transcripts against recent TTS speech."""

    def __init__(self, max_items: int = 24, default_window_sec: float = 25.0) -> None:
        self._lock = threading.RLock()
        self._items: Deque[Tuple[float, str, List[str]]] = collections.deque(maxlen=max_items)
        self._default_window_sec = default_window_sec

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def record_tts_text(self, text: str) -> None:
        norm = _normalize_text(text)
        tokens = _tokenize(norm)
        if not tokens:
            return
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now, self._default_window_sec)
            # Avoid pushing exact duplicate consecutively (e.g. speak -> generate_wav)
            if self._items and self._items[-1][1] == norm and (now - self._items[-1][0]) < 3.0:
                self._items[-1] = (now, norm, tokens)
                return
            self._items.append((now, norm, tokens))

    def _prune_locked(self, now: float, window_sec: float) -> None:
        cutoff = now - max(2.0, float(window_sec))
        while self._items and self._items[0][0] < cutoff:
            self._items.popleft()

    def count_recent(self, window_sec: float | None = None) -> int:
        win = self._default_window_sec if window_sec is None else float(window_sec)
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now, win)
            return len(self._items)

    def match_echo(
        self,
        transcript: str,
        *,
        active_speaking: bool = False,
        window_sec: float | None = None,
    ) -> Dict[str, Any]:
        """
        Return `{"is_echo": bool, "score": float, "reason": str}` for a non-PTT transcript.
        Uses contiguous substring matching + token overlap + bigram overlap so partial
        mic captures of a longer TTS reply are reliably filtered while distinct user
        barge-in phrases pass through cleanly.
        """
        norm = _normalize_text(transcript)
        tokens = _tokenize(norm)
        if not tokens:
            return {"is_echo": False, "score": 0.0, "reason": "empty"}

        win = self._default_window_sec if window_sec is None else float(window_sec)
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now, win)
            snapshot = list(self._items)

        if not snapshot:
            return {"is_echo": False, "score": 0.0, "reason": "no_recent_tts"}

        # Protect short explicit barge-in commands ("stop", "basta", "aspetta", "no", etc.)
        if len(tokens) <= 2 and all(t in _BARGE_IN_WORDS for t in tokens):
            return {"is_echo": False, "score": 0.0, "reason": "barge_in_command"}

        # Also check short 1-2 word captures strictly: only filter if speaking right now AND exact substring
        # of a meaningful non-barge-in word (>=4 chars) or exact phrase match.
        t_set = set(tokens)
        t_bigrams = _bigrams(tokens)
        combined_tokens: List[str] = []
        for _, _, toks in snapshot:
            combined_tokens.extend(toks)
        combined_norm = " ".join(combined_tokens)
        combined_set = set(combined_tokens)
        combined_bigrams = _bigrams(combined_tokens)

        best_score = 0.0
        best_reason = ""

        # 1. Exact contiguous substring match (handles mid-sentence mic captures!)
        if (len(tokens) >= 3 or len(norm) >= 14) and norm in combined_norm:
            return {"is_echo": True, "score": 1.0, "reason": f"tts_substring:{len(tokens)}w"}

        if len(tokens) == 1:
            tok = tokens[0]
            if active_speaking and len(tok) >= 4 and tok in combined_set:
                return {"is_echo": True, "score": 0.85, "reason": f"tts_active_word:{tok}"}
            return {"is_echo": False, "score": 0.0, "reason": "single_word_not_echo"}

        # 2. Check per-utterance and combined overlap (token recall + bigram recall)
        candidates = [(u_norm, u_toks) for _, u_norm, u_toks in snapshot]
        candidates.append((combined_norm, combined_tokens))

        for u_norm, u_toks in candidates:
            u_set = set(u_toks)
            tok_overlap = sum(1 for t in tokens if t in u_set) / len(tokens)
            if t_bigrams:
                u_bi = _bigrams(u_toks) if u_norm != combined_norm else combined_bigrams
                bi_overlap = len(t_bigrams & u_bi) / len(t_bigrams)
                # Blend token + bigram overlap (weighted toward phrases that match word order)
                score = (0.55 * tok_overlap) + (0.45 * bi_overlap)
            else:
                score = tok_overlap

            if score > best_score:
                best_score = score
                best_reason = f"tts_overlap:{score:.2f}"

        # Tighter threshold when TTS is already silent; slightly looser while speaking or in echo tail
        threshold = 0.58 if active_speaking else 0.72
        if best_score >= threshold:
            return {"is_echo": True, "score": round(best_score, 3), "reason": best_reason}

        return {"is_echo": False, "score": round(best_score, 3), "reason": "user_speech"}

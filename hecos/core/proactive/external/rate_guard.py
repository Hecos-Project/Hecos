"""
hecos/core/proactive/external/rate_guard.py
Modular Outbound Anti-Spam, Rate-Limit, Deduplication & Circuit-Breaker Guard
for Proactive Companion External Notifications (`MAIL`, `MESSENGER`, etc.).
All thresholds are driven dynamically by `ExternalAntiSpamConfig` (zero hardcoded limits).
"""
from __future__ import annotations

import hashlib
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Deque, Dict, Optional, Tuple

from hecos.core.logging import logger

_SEVERITY_RANK = {"info": 0, "important": 1, "critical": 2}
_QUOTA_ERROR_MARKERS = (
    "5.4.5",
    "daily user sending limit",
    "sending limit exceeded",
    "quota exceeded",
    "rate limit",
    "too many requests",
    "429",
    "421 ",
    "550 ",
    "temporarily deferred",
)


@dataclass
class _ChannelState:
    sent_ts: Deque[float] = field(default_factory=deque)
    last_by_event_target: Dict[str, float] = field(default_factory=dict)
    last_by_digest: Dict[str, float] = field(default_factory=dict)
    consec_failures: int = 0
    tripped_until: float = 0.0
    last_trip_reason: str = ""
    suppressed_total: int = 0
    suppressed_by_reason: Dict[str, int] = field(default_factory=dict)


def _cfg_get(cfg: Any, key: str, default: Any) -> Any:
    if cfg is None:
        return default
    if isinstance(cfg, dict):
        return cfg.get(key, default)
    return getattr(cfg, key, default)


def _is_quota_or_rate_error(err_text: str) -> bool:
    low = str(err_text or "").lower()
    return any(marker in low for marker in _QUOTA_ERROR_MARKERS)


class ExternalRateGuard:
    """Thread-safe rolling-window rate limiter, dedup filter, and SMTP/API circuit breaker."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._channels: Dict[str, _ChannelState] = {}

    def _state(self, channel: str) -> _ChannelState:
        key = str(channel or "OTHER").upper().strip()
        st = self._channels.get(key)
        if st is None:
            st = _ChannelState()
            self._channels[key] = st
        return st

    def _prune(self, st: _ChannelState, now: float) -> None:
        cutoff_day = now - 86400.0
        while st.sent_ts and st.sent_ts[0] < cutoff_day:
            st.sent_ts.popleft()
        # Keep dictionaries bounded over long uptimes
        if len(st.last_by_event_target) > 512:
            st.last_by_event_target = {k: v for k, v in st.last_by_event_target.items() if now - v < 86400.0}
        if len(st.last_by_digest) > 512:
            st.last_by_digest = {k: v for k, v in st.last_by_digest.items() if now - v < 86400.0}

    @staticmethod
    def severity_passes(severity: str, anti_spam_cfg: Any) -> bool:
        if not bool(_cfg_get(anti_spam_cfg, "enabled", True)):
            return True
        min_sev = str(_cfg_get(anti_spam_cfg, "min_severity_for_external", "info") or "info").lower()
        cur_sev = str(severity or "info").lower()
        return _SEVERITY_RANK.get(cur_sev, 0) >= _SEVERITY_RANK.get(min_sev, 0)

    def _note_suppressed(self, st: _ChannelState, reason: str) -> None:
        st.suppressed_total += 1
        st.suppressed_by_reason[reason] = st.suppressed_by_reason.get(reason, 0) + 1

    def check_allowed(
        self,
        *,
        channel: str,
        event_type: str,
        target: str,
        severity: str,
        subject: str,
        body: str,
        anti_spam_cfg: Any,
        now: Optional[float] = None,
    ) -> Tuple[bool, str]:
        """Return `(allowed, block_reason)` for a single outbound send attempt."""
        if not bool(_cfg_get(anti_spam_cfg, "enabled", True)):
            return True, ""

        ts = time.time() if now is None else float(now)
        is_crit = str(severity or "info").lower() == "critical"
        crit_bypass = bool(_cfg_get(anti_spam_cfg, "allow_critical_bypass_hourly", True)) and is_crit

        max_hour = max(0, int(_cfg_get(anti_spam_cfg, "max_per_hour", 20) or 0))
        max_day = max(0, int(_cfg_get(anti_spam_cfg, "max_per_day", 80) or 0))
        min_ev_sec = max(0, int(_cfg_get(anti_spam_cfg, "min_interval_per_event_sec", 300) or 0))
        dedup_sec = max(0, int(_cfg_get(anti_spam_cfg, "dedup_window_sec", 600) or 0))

        with self._lock:
            st = self._state(channel)
            self._prune(st, ts)

            # 1. Circuit breaker (never bypassed — protects provider account from ban)
            if st.tripped_until > ts:
                rem_min = max(1, int((st.tripped_until - ts + 59) // 60))
                self._note_suppressed(st, "circuit_breaker_open")
                return False, f"circuit_breaker_open:{rem_min}m"

            # 2. Hard daily cap (protects Gmail/SMTP daily quota even for critical bursts)
            if max_day > 0 and len(st.sent_ts) >= max_day:
                self._note_suppressed(st, "rate_limit_daily")
                return False, f"rate_limit_daily:{len(st.sent_ts)}/{max_day}"

            # 3. Rolling hourly cap (critical can bypass if enabled)
            if max_hour > 0 and not crit_bypass:
                hour_cutoff = ts - 3600.0
                sent_last_hour = sum(1 for t in st.sent_ts if t >= hour_cutoff)
                if sent_last_hour >= max_hour:
                    self._note_suppressed(st, "rate_limit_hourly")
                    return False, f"rate_limit_hourly:{sent_last_hour}/{max_hour}"

            # 4. Per-(event_type, target) cooldown (critical can bypass if enabled)
            if min_ev_sec > 0 and not crit_bypass:
                ev_key = f"{event_type.strip().lower()}|{target.strip().lower()}"
                last_ev = st.last_by_event_target.get(ev_key, 0.0)
                if last_ev > 0.0 and (ts - last_ev) < min_ev_sec:
                    rem = int(min_ev_sec - (ts - last_ev))
                    self._note_suppressed(st, "event_cooldown")
                    return False, f"event_cooldown:{rem}s"

            # 5. Identical content deduplication window
            if dedup_sec > 0:
                norm = f"{target.strip().lower()}|{subject.strip()}|{body.strip()[:300]}"
                digest = hashlib.sha256(norm.encode("utf-8", errors="ignore")).hexdigest()[:16]
                last_dup = st.last_by_digest.get(digest, 0.0)
                if last_dup > 0.0 and (ts - last_dup) < dedup_sec:
                    rem = int(dedup_sec - (ts - last_dup))
                    self._note_suppressed(st, "duplicate_suppressed")
                    return False, f"duplicate_suppressed:{rem}s"

            return True, ""

    def record_success(
        self,
        *,
        channel: str,
        event_type: str,
        target: str,
        subject: str,
        body: str,
        now: Optional[float] = None,
    ) -> None:
        ts = time.time() if now is None else float(now)
        ev_key = f"{event_type.strip().lower()}|{target.strip().lower()}"
        norm = f"{target.strip().lower()}|{subject.strip()}|{body.strip()[:300]}"
        digest = hashlib.sha256(norm.encode("utf-8", errors="ignore")).hexdigest()[:16]
        with self._lock:
            st = self._state(channel)
            self._prune(st, ts)
            st.sent_ts.append(ts)
            st.last_by_event_target[ev_key] = ts
            st.last_by_digest[digest] = ts
            st.consec_failures = 0
            st.tripped_until = 0.0
            st.last_trip_reason = ""

    def record_failure(
        self,
        *,
        channel: str,
        error_text: str,
        anti_spam_cfg: Any,
        now: Optional[float] = None,
    ) -> bool:
        """Record a send error; returns True if the circuit breaker tripped."""
        if not bool(_cfg_get(anti_spam_cfg, "enabled", True)):
            return False
        threshold = max(0, int(_cfg_get(anti_spam_cfg, "circuit_breaker_threshold", 3) or 0))
        cooldown_min = max(1, int(_cfg_get(anti_spam_cfg, "circuit_breaker_cooldown_min", 60) or 60))
        if threshold == 0:
            return False

        ts = time.time() if now is None else float(now)
        immediate_trip = _is_quota_or_rate_error(error_text)
        with self._lock:
            st = self._state(channel)
            st.consec_failures += 1
            if immediate_trip or st.consec_failures >= threshold:
                st.tripped_until = ts + cooldown_min * 60.0
                st.last_trip_reason = str(error_text or "consecutive_send_errors")[:180]
                logger.warning(
                    f"[PROACTIVE:EXT:GUARD] Circuit breaker TRIPPED for channel='{channel.upper()}' "
                    f"for {cooldown_min}m (failures={st.consec_failures}, quota_err={immediate_trip}): {st.last_trip_reason}"
                )
                return True
        return False

    def get_status(self, anti_spam_cfg: Any = None, now: Optional[float] = None) -> Dict[str, Any]:
        ts = time.time() if now is None else float(now)
        hour_cutoff = ts - 3600.0
        max_hour = max(0, int(_cfg_get(anti_spam_cfg, "max_per_hour", 20) or 0))
        max_day = max(0, int(_cfg_get(anti_spam_cfg, "max_per_day", 80) or 0))
        channels_out: Dict[str, Any] = {}
        with self._lock:
            keys = sorted(set(["MAIL", "MESSENGER"] + list(self._channels.keys())))
            for ch in keys:
                st = self._channels.get(ch)
                if st is None:
                    channels_out[ch] = {
                        "sent_last_hour": 0,
                        "sent_last_day": 0,
                        "max_per_hour": max_hour,
                        "max_per_day": max_day,
                        "consec_failures": 0,
                        "circuit_open": False,
                        "circuit_remaining_sec": 0,
                        "last_trip_reason": "",
                        "suppressed_total": 0,
                        "suppressed_by_reason": {},
                    }
                    continue
                self._prune(st, ts)
                sent_hr = sum(1 for t in st.sent_ts if t >= hour_cutoff)
                rem_sec = max(0, int(st.tripped_until - ts)) if st.tripped_until > ts else 0
                channels_out[ch] = {
                    "sent_last_hour": sent_hr,
                    "sent_last_day": len(st.sent_ts),
                    "max_per_hour": max_hour,
                    "max_per_day": max_day,
                    "consec_failures": st.consec_failures,
                    "circuit_open": rem_sec > 0,
                    "circuit_remaining_sec": rem_sec,
                    "last_trip_reason": st.last_trip_reason if rem_sec > 0 else "",
                    "suppressed_total": st.suppressed_total,
                    "suppressed_by_reason": dict(st.suppressed_by_reason),
                }
        return {
            "enabled": bool(_cfg_get(anti_spam_cfg, "enabled", True)),
            "min_severity_for_external": str(_cfg_get(anti_spam_cfg, "min_severity_for_external", "info") or "info"),
            "channels": channels_out,
        }

    def reset(self, channel: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            if channel:
                key = str(channel).upper().strip()
                self._channels.pop(key, None)
                logger.info(f"[PROACTIVE:EXT:GUARD] Anti-spam counters & circuit breaker reset for channel='{key}'.")
            else:
                self._channels.clear()
                logger.info("[PROACTIVE:EXT:GUARD] Anti-spam counters & circuit breakers reset for ALL channels.")
        return {"ok": True, "reset_channel": channel or "ALL"}


_GUARD_SINGLETON = ExternalRateGuard()


def get_external_rate_guard() -> ExternalRateGuard:
    return _GUARD_SINGLETON

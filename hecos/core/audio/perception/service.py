"""
hecos/core/audio/perception/service.py
Shared Audio Perception Core singleton orchestrating:
  Stage 1 (acoustic_gate.py + vad_manager.py) -> Fragment Stitch -> Stage 2 (decision_gate.py)
  -> Shared RAM Context Buffer (context_buffer.py) -> Chat / Proactive Event Bus / Vision & Episodes.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, Optional

from hecos.core.audio.perception.acoustic_gate import analyze_acoustics, is_stt_hallucination
from hecos.core.audio.perception.context_buffer import AudioContextBuffer
from hecos.core.audio.perception.decision_gate import decide_deterministic, decide_with_ai_discretion
from hecos.core.audio.perception.echo_guard import SemanticEchoGuard
from hecos.core.audio.perception.journal import AudioPerceptionJournal, VALID_PERCEPTION_RETENTIONS
from hecos.core.audio.perception.vad_manager import ensure_silero_vad_async, get_vad_status
from hecos.core.events import bus as event_bus
from hecos.core.logging import logger


def _is_incognito_active() -> bool:
    try:
        from hecos.core.vision_core.config.store import is_incognito
        return bool(is_incognito())
    except Exception:
        return False


def _load_perception_cfg(audio_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    try:
        if not audio_cfg:
            from hecos.core.audio.device_manager import get_audio_config
            audio_cfg = get_audio_config() or {}
        raw = dict(audio_cfg.get("ambient_perception") or {})
    except Exception:
        raw = {}
    defaults = {
        "enabled": True,
        "mode": "ai_discretion",
        "share_with_vision": True,
        "context_window_sec": 45,
        "merge_window_sec": 1.8,
        "min_words_smart": 3,
        "wake_words_enabled": True,
        "wake_words": "",
        "alert_keywords": "",
        "log_retention_sec": 900,
        "journal_retention": "1_day",
        "echo_mode": "smart_barge_in",
        "post_tts_cooldown_sec": 0.7,
        "silero_vad_enabled": True,
        "silero_vad_auto_download": True,
        "silero_vad_threshold": 0.45,
        "filter_whisper_hallucinations": True,
        "debug_log_enabled": True,
    }
    defaults.update(raw)
    return defaults


class AudioPerceptionService:
    """Unified shared perception gate for continuous mic, PTT, Live Vision, Episodes & Proactive."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.buffer = AudioContextBuffer(max_events=80)
        self.echo_guard = SemanticEchoGuard(max_items=24, default_window_sec=25.0)
        self.journal = AudioPerceptionJournal()
        self._stats = {"total": 0, "ignored": 0, "context_only": 0, "proactive_react": 0, "chat_reply": 0}
        self._last_tts_end_ts: float = 0.0
        self._backend_error: str = ""
        self._backend_error_ts: float = 0.0
        self._last_offline_notify_ts: float = 0.0

    def record_tts_text(self, text: str) -> None:
        """Record spoken TTS text into the RAM ring buffer for semantic self-echo filtering."""
        if _is_incognito_active():
            self.echo_guard.clear()
            return
        self.echo_guard.record_tts_text(text)

    def get_echo_mode(self, audio_cfg: Optional[Dict[str, Any]] = None) -> str:
        cfg = _load_perception_cfg(audio_cfg)
        mode = str(cfg.get("echo_mode") or "smart_barge_in").strip().lower()
        return mode if mode in ("smart_barge_in", "mute_while_speaking") else "smart_barge_in"

    def _notify_backend_offline(self, err_msg: str, transcript: str = "") -> None:
        """Surface backend-offline errors clearly in logs, WebUI toast, and active Chat (rate-limited)."""
        now_m = time.monotonic()
        with self._lock:
            self._backend_error = str(err_msg or "AI backend unavailable")[:180]
            self._backend_error_ts = time.time()
            should_notify = (now_m - self._last_offline_notify_ts) >= 30.0
            if should_notify:
                self._last_offline_notify_ts = now_m

        logger.warning(f"[AUDIO:PERCEPTION] AI backend offline/unreachable ({err_msg}) — using Smart Filter fallback.")
        if not should_notify:
            return

        # Emit WebUI toast event + clear Chat/TTS notice matching normal typing behavior
        try:
            from hecos.core.audio.perception.decision_gate import resolve_active_audio_langs
            langs = resolve_active_audio_langs()
            is_it = "it" in langs
            is_es = "es" in langs
            if is_it:
                user_msg = (
                    "⚠️ **Backend AI non attivo** (es. Ollama non avviato). "
                    "Avvia Ollama o verifica il backend configurato per usare la modalità *AI Discretion*. "
                    "Nel frattempo sto usando il filtro *Smart Filter* di emergenza."
                )
            elif is_es:
                user_msg = (
                    "⚠️ **Backend de IA no activo** (p. ej. Ollama no está iniciado). "
                    "Inicia Ollama o revisa el backend configurado para usar *AI Discretion*. "
                    "Mientras tanto uso el filtro *Smart Filter*."
                )
            else:
                user_msg = (
                    "⚠️ **AI backend offline** (e.g. Ollama is not running). "
                    "Start Ollama or check your configured backend to use *AI Discretion*. "
                    "Falling back to *Smart Filter* in the meantime."
                )
            if transcript:
                heard_lbl = "Sentito" if is_it else ("Escuchado" if is_es else "Heard")
                user_msg += f"\n\n*({heard_lbl}: \"{transcript[:120]}\")*"

            from hecos.modules.web_ui.server import get_state_manager
            sm = get_state_manager()
            if sm is not None:
                sm.add_event("stt_error", {
                    "message": f"AI backend offline ({err_msg[:100]}) — start Ollama or switch to Smart Filter.",
                    "offline": True,
                })
                sm.add_event("chat_background_append", {
                    "role": "assistant",
                    "message": user_msg,
                    "persona_name": "Hecos System",
                })
        except Exception:
            pass

    def mark_tts_finished(self) -> None:
        with self._lock:
            self._last_tts_end_ts = time.monotonic()

    def is_in_post_tts_cooldown(self, audio_cfg: Optional[Dict[str, Any]] = None) -> bool:
        cfg = _load_perception_cfg(audio_cfg)
        cool = max(0.0, float(cfg.get("post_tts_cooldown_sec", 0.7) or 0.7))
        with self._lock:
            if self._last_tts_end_ts <= 0:
                return False
            return (time.monotonic() - self._last_tts_end_ts) < cool

    def bootstrap(self, audio_cfg: Optional[Dict[str, Any]] = None) -> None:
        cfg = _load_perception_cfg(audio_cfg)
        if cfg.get("enabled") and cfg.get("silero_vad_enabled") and cfg.get("silero_vad_auto_download"):
            ensure_silero_vad_async(auto_download=True)

    def clear_context(self) -> None:
        self.buffer.clear()
        self.echo_guard.clear()
        logger.info("[AUDIO:PERCEPTION] Cleared RAM ambient audio context & TTS echo buffers.")

    def clear_journal(self) -> bool:
        ok = self.journal.clear()
        with self._lock:
            self._stats = {"total": 0, "ignored": 0, "context_only": 0, "proactive_react": 0, "chat_reply": 0}
        logger.info("[AUDIO:PERCEPTION] Cleared Audio Perception Journal.")
        return ok

    def _record_event(self, **kwargs: Any) -> None:
        """Record into both the short 45s Vision RAM buffer and the persistent SQLite journal."""
        buf_kwargs = {k: v for k, v in kwargs.items() if k not in ("source_id", "source_label")}
        self.buffer.record(**buf_kwargs)
        self.journal.record(
            acoustic_kind=kwargs.get("acoustic_kind", "speech"),
            transcript=kwargs.get("transcript", ""),
            decision=kwargs.get("decision", "ignore"),
            reason=kwargs.get("reason", ""),
            mode=kwargs.get("mode", ""),
            vad_prob=kwargs.get("vad_prob"),
            vad_used=bool(kwargs.get("vad_used")),
            rms=float(kwargs.get("rms") or 0.0),
            duration_sec=float(kwargs.get("duration_sec") or 0.0),
            is_ptt=bool(kwargs.get("is_ptt")),
            source_id=str(kwargs.get("source_id") or "local:default"),
            source_label=str(kwargs.get("source_label") or ""),
        )

    def _bump_stat(self, decision: str) -> None:
        with self._lock:
            self._stats["total"] += 1
            if decision in self._stats:
                self._stats[decision] += 1

    def evaluate_raw_audio(self, audio_data: Any, *, audio_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Stage 1 pre-STT gate: decides whether raw mic audio deserves Whisper/Google transcription."""
        cfg = _load_perception_cfg(audio_cfg)
        if not cfg.get("enabled", True):
            return {"kind": "speech", "should_transcribe": True, "vad_used": False, "vad_prob": None, "rms": 0.0, "duration_sec": 0.0}

        if _is_incognito_active():
            self.buffer.clear()
            self.echo_guard.clear()

        ac = analyze_acoustics(
            audio_data,
            silero_enabled=bool(cfg.get("silero_vad_enabled", True)),
            silero_auto_download=bool(cfg.get("silero_vad_auto_download", True)),
            silero_threshold=float(cfg.get("silero_vad_threshold", 0.45) or 0.45),
        )
        if not ac["should_transcribe"]:
            dec = "context_only" if ac["kind"] == "ambient_steady" else "ignore"
            self._record_event(
                acoustic_kind=ac["kind"],
                transcript="",
                decision=dec,
                reason=f"stage1_pre_stt:{ac['kind']}",
                mode=str(cfg.get("mode") or "ai_discretion"),
                vad_prob=ac.get("vad_prob"),
                vad_used=bool(ac.get("vad_used")),
                rms=float(ac.get("rms") or 0.0),
                duration_sec=float(ac.get("duration_sec") or 0.0),
            )
            self._bump_stat(dec)
            if cfg.get("debug_log_enabled", True):
                logger.info(
                    f"[AUDIO:PERCEPTION] Stage1 {ac['kind']} -> {dec} "
                    f"(dur={ac['duration_sec']}s, rms={ac['rms']:.4f}, vad={ac.get('vad_prob')})"
                )
        return ac

    def route_capture(
        self,
        *,
        transcript: str,
        acoustics: Optional[Dict[str, Any]] = None,
        is_ptt: bool = False,
        audio_cfg: Optional[Dict[str, Any]] = None,
        llm_judge_fn: Optional[Callable[[str], str]] = None,
        emit_event_fn: Optional[Callable[..., Any]] = None,
    ) -> Dict[str, Any]:
        """Stage 2 semantic routing gate after STT (or directly for soft_sigh cues)."""
        cfg = _load_perception_cfg(audio_cfg)
        ac = dict(acoustics or {"kind": "speech", "vad_prob": None, "vad_used": False, "rms": 0.0, "duration_sec": 0.0})
        kind = str(ac.get("kind") or "speech")
        mode = str(cfg.get("mode") or "ai_discretion").strip().lower()
        incognito = _is_incognito_active()
        if incognito:
            self.buffer.clear()
            self.echo_guard.clear()

        clean = str(transcript or "").strip()

        # PTT is explicit user intent -> always forward to Chat AND record in context buffer
        if is_ptt:
            if not clean:
                return {"decision": "ignore", "text": "", "reason": "ptt_empty"}
            if not incognito:
                self._record_event(
                    acoustic_kind="speech",
                    transcript=clean,
                    decision="chat_reply",
                    reason="ptt_explicit",
                    mode="ptt",
                    vad_prob=ac.get("vad_prob"),
                    vad_used=bool(ac.get("vad_used")),
                    rms=float(ac.get("rms") or 0.0),
                    duration_sec=float(ac.get("duration_sec") or 0.0),
                    is_ptt=True,
                    source_id=str(ac.get("source_id") or "local:default"),
                    source_label=str(ac.get("source_label") or ""),
                )
            self._bump_stat("chat_reply")
            return {"decision": "chat_reply", "text": clean, "reason": "ptt_explicit"}

        # Disabled perception -> pass through legacy behavior
        if not cfg.get("enabled", True):
            return {"decision": "chat_reply" if clean else "ignore", "text": clean, "reason": "perception_disabled"}

        # Semantic TTS self-echo guard (allows barge-in while filtering Hecos's own voice)
        if clean and not incognito:
            active_tts = bool(ac.get("tts_active_during_capture")) or self.is_in_post_tts_cooldown(audio_cfg)
            echo_res = self.echo_guard.match_echo(clean, active_speaking=active_tts)
            if echo_res.get("is_echo"):
                self._record_event(
                    acoustic_kind=kind,
                    transcript=clean,
                    decision="ignore",
                    reason=str(echo_res.get("reason") or "tts_self_echo"),
                    mode=mode,
                    vad_prob=ac.get("vad_prob"),
                    vad_used=bool(ac.get("vad_used")),
                    rms=float(ac.get("rms") or 0.0),
                    duration_sec=float(ac.get("duration_sec") or 0.0),
                    source_id=str(ac.get("source_id") or "local:default"),
                    source_label=str(ac.get("source_label") or ""),
                )
                self._bump_stat("ignore")
                if cfg.get("debug_log_enabled", True):
                    logger.info(
                        f"[AUDIO:PERCEPTION] Dropped TTS self-echo ({echo_res.get('reason')}, active={active_tts}): {clean!r}"
                    )
                return {"decision": "ignore", "text": "", "reason": str(echo_res.get("reason") or "tts_self_echo")}

        # Whisper/STT hallucination scrub
        if clean and cfg.get("filter_whisper_hallucinations", True) and is_stt_hallucination(clean):
            self._record_event(
                acoustic_kind=kind,
                transcript=clean,
                decision="ignore",
                reason="stt_hallucination",
                mode=mode,
                vad_prob=ac.get("vad_prob"),
                vad_used=bool(ac.get("vad_used")),
                rms=float(ac.get("rms") or 0.0),
                duration_sec=float(ac.get("duration_sec") or 0.0),
            )
            self._bump_stat("ignore")
            if cfg.get("debug_log_enabled", True):
                logger.info(f"[AUDIO:PERCEPTION] Dropped STT hallucination: {clean!r}")
            return {"decision": "ignore", "text": "", "reason": "stt_hallucination"}

        # Merge split fragments before judging
        if clean and kind == "speech":
            clean = self.buffer.stitch_fragment(clean, merge_window_sec=float(cfg.get("merge_window_sec", 1.8) or 1.8))

        recent_ctx = self.buffer.format_context_for_vision(window_sec=float(cfg.get("context_window_sec", 45) or 45))
        if mode == "ai_discretion":
            verdict = decide_with_ai_discretion(
                acoustic_kind=kind,
                transcript=clean,
                recent_context=recent_ctx,
                cfg=cfg,
                llm_judge_fn=llm_judge_fn,
            )
        else:
            verdict = decide_deterministic(acoustic_kind=kind, transcript=clean, cfg=cfg)

        dec = str(verdict.get("decision") or "ignore")
        reason = str(verdict.get("reason") or "")
        severity = str(verdict.get("severity") or "info")
        b_err = str(verdict.get("backend_error") or "")
        b_state = str(verdict.get("backend_state") or ("ok" if not b_err else "offline"))
        if mode == "ai_discretion":
            if b_state == "offline":
                self._notify_backend_offline(b_err, transcript=clean)
            elif b_state == "busy":
                # Backend IS running (TCP connected) — just busy with Vision/Chat or cold-loading.
                # Clear any stale "offline" banner and avoid spamming a false "Ollama not started" alert!
                with self._lock:
                    self._backend_error = ""
                    self._backend_error_ts = 0.0
                logger.info(
                    f"[AUDIO:PERCEPTION] AI backend busy/timeout ({b_err}) — using Smart Filter fallback (no offline alert)."
                )
            elif b_state == "error":
                with self._lock:
                    self._backend_error = str(b_err or "AI backend error")[:180]
                    self._backend_error_ts = time.time()
                logger.warning(f"[AUDIO:PERCEPTION] AI backend error ({b_err}) — using Smart Filter fallback.")
            else:
                with self._lock:
                    self._backend_error = ""
                    self._backend_error_ts = 0.0
        if dec in ("chat_reply", "proactive_react"):
            self.buffer.clear_pending_fragment()

        self._record_event(
            acoustic_kind=kind,
            transcript=clean,
            decision=dec,
            reason=reason,
            mode=mode,
            vad_prob=ac.get("vad_prob"),
            vad_used=bool(ac.get("vad_used")),
            rms=float(ac.get("rms") or 0.0),
            duration_sec=float(ac.get("duration_sec") or 0.0),
            source_id=str(ac.get("source_id") or "local:default"),
            source_label=str(ac.get("source_label") or ""),
        )
        self._bump_stat(dec)

        if cfg.get("debug_log_enabled", True):
            logger.info(
                f"[AUDIO:PERCEPTION] mode={mode} kind={kind} -> {dec} ({reason}) "
                f"vad={ac.get('vad_prob')} text={clean!r}"
            )

        if dec == "proactive_react":
            ev_type = "audio.ambient.alert" if severity == "critical" else "audio.ambient.reaction"
            emit_fn = emit_event_fn or event_bus.emit
            try:
                emit_fn(
                    ev_type,
                    {
                        "acoustic_kind": kind,
                        "transcript": clean,
                        "reason": reason,
                        "severity": severity,
                    },
                    source="AUDIO_PERCEPTION",
                    severity=severity,
                    offline_safe=True,
                )
            except Exception as exc:
                logger.debug(f"[AUDIO:PERCEPTION] Event emit failed: {exc}")

        return {
            "decision": dec,
            "text": clean if dec == "chat_reply" else "",
            "transcript": clean,
            "reason": reason,
            "severity": severity,
            "acoustic_kind": kind,
        }

    def format_context_for_vision(self, audio_cfg: Optional[Dict[str, Any]] = None) -> str:
        """Shared context injector for Live Vision & Episode Watch Mode (respects `share_with_vision` & Incognito)."""
        cfg = _load_perception_cfg(audio_cfg)
        if not cfg.get("enabled", True) or not cfg.get("share_with_vision", True):
            return ""
        if _is_incognito_active():
            self.buffer.clear()
            self.echo_guard.clear()
            return ""
        return self.buffer.format_context_for_vision(window_sec=float(cfg.get("context_window_sec", 45) or 45))

    def get_status(self) -> Dict[str, Any]:
        cfg = _load_perception_cfg()
        from hecos.core.audio.perception.decision_gate import (
            resolve_effective_alert_keywords,
            resolve_effective_wake_words,
            resolve_system_lang_code,
        )
        with self._lock:
            stats = dict(self._stats)
        ret = str(cfg.get("journal_retention") or "1_day").strip().lower()
        if ret not in VALID_PERCEPTION_RETENTIONS:
            ret = "1_day"
        journal_entries = self.journal.get_recent(limit=1000, retention=ret)
        return {
            "ok": True,
            "enabled": bool(cfg.get("enabled", True)),
            "mode": str(cfg.get("mode") or "ai_discretion"),
            "echo_mode": self.get_echo_mode(cfg),
            "recent_tts_count": self.echo_guard.count_recent(),
            "share_with_vision": bool(cfg.get("share_with_vision", True)),
            "incognito_active": _is_incognito_active(),
            "system_lang": resolve_system_lang_code(),
            "log_retention_sec": int(cfg.get("log_retention_sec", 900) if cfg.get("log_retention_sec") is not None else 900),
            "journal_retention": ret,
            "wake_words_enabled": bool(cfg.get("wake_words_enabled", True)),
            "effective_wake_words": resolve_effective_wake_words(cfg),
            "effective_alert_keywords": resolve_effective_alert_keywords(cfg),
            "backend_error": self._backend_error,
            "backend_online": not bool(self._backend_error),
            "vad": get_vad_status(),
            "stats": stats,
            "recent_events": journal_entries,
            "journal_total": len(journal_entries),
            "vision_context_preview": self.format_context_for_vision(cfg),
        }


_SINGLETON = AudioPerceptionService()


def get_audio_perception() -> AudioPerceptionService:
    return _SINGLETON

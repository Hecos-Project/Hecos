"""
hecos/core/audio/perception/service.py
Shared Audio Perception Core singleton orchestrating:
  Stage 1 (acoustic_gate.py + vad_manager.py) -> Fragment Stitch -> Stage 2 (decision_gate.py)
  -> Shared RAM Context Buffer (context_buffer.py) -> Chat / Proactive Event Bus / Vision & Episodes.
"""
from __future__ import annotations

import re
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


def _extract_slash_after_wake_word(transcript: str, wake_word: str) -> str:
    """
    If `transcript` has `<wake_word> [punct/space] (slash|barra|/) <cmd...>`,
    strip the wake-word prefix and return the normalized `/<cmd...>` string.
    Example: 'haicos slash status' -> '/status', 'urania barra unmute' -> '/unmute'.
    Returns '' when the utterance is not a wake-word + slash command.
    """
    text = str(transcript or "").strip()
    ww = str(wake_word or "").strip()
    if not text or not ww:
        return ""
    m = re.search(
        rf"\b{re.escape(ww)}\b[\s,.:;!?-]*(?:slash\s+|barra\s+|/\s*)(\S.*)$",
        text,
        flags=re.IGNORECASE,
    )
    if not m:
        return ""
    rest = m.group(1).strip()
    if not rest:
        return ""
    return "/" + rest.lstrip("/").strip()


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
        "wake_word_sound_enabled": True,
        "wake_word_sound": "ptt_beep",
        "wake_word_window_sec": 12,
        "alert_keywords": "",
        "stt_corrections_enabled": True,
        "stt_corrections": "",
        "cross_source_dedup_sec": 2.5,
        "voice_aliases_enabled": True,
        "voice_alias_preset": "active",
        "voice_aliases": None,
        "log_retention_sec": 900,
        "journal_retention": "1_day",
        "echo_mode": "smart_barge_in",
        "post_tts_cooldown_sec": 0.7,
        "silero_vad_enabled": True,
        "silero_vad_auto_download": True,
        "silero_vad_threshold": 0.45,
        "filter_whisper_hallucinations": True,
        "debug_log_enabled": True,
        "sound_event_enabled": False,
        "sound_event_rms_threshold": 0.020,
        "sound_event_cooldown_sec": 10.0,
        "sound_event_kinds": "loud_impulse,soft_sigh,speech",
        "audio_clip_default_duration_sec": 15,
        "audio_clip_output_dir": "",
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
        self._stats = {"total": 0, "ignored": 0, "context_only": 0, "proactive_react": 0, "chat_reply": 0, "voice_alias": 0}
        self._last_tts_end_ts: float = 0.0
        self._backend_error: str = ""
        self._backend_error_ts: float = 0.0
        self._last_offline_notify_ts: float = 0.0
        self._last_sound_event_ts: Dict[str, float] = {}
        self._last_yamnet_emit_ts: Dict[tuple[str, str], float] = {}
        self._wake_armed_until: Dict[str, float] = {}
        self._wake_armed_label: Dict[str, str] = {}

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
            self._stats = {"total": 0, "ignored": 0, "context_only": 0, "proactive_react": 0, "chat_reply": 0, "voice_alias": 0}
        logger.info("[AUDIO:PERCEPTION] Cleared Audio Perception Journal.")
        return ok

    def _record_event(self, **kwargs: Any) -> None:
        """Record into both the short 45s Vision RAM buffer and the persistent SQLite journal."""
        buf_kwargs = {k: v for k, v in kwargs.items() if k != "source_label"}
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

    def _maybe_emit_sound_event(
        self,
        ac: Dict[str, Any],
        cfg: Dict[str, Any],
        *,
        source_id: str = "local:default",
        source_label: str = "Local Mic",
    ) -> bool:
        """Emit configurable `audio.sound.detected` directly on Event Bus (pre-STT, zero VRAM)."""
        if not cfg.get("sound_event_enabled", False):
            return False
        kind = str(ac.get("kind") or "silence").strip().lower()
        if kind == "silence":
            return False
        raw_kinds = str(cfg.get("sound_event_kinds") or "").strip()
        if raw_kinds:
            allowed = {k.strip().lower() for k in raw_kinds.split(",") if k.strip()}
            if allowed and kind not in allowed:
                return False
        rms = float(ac.get("rms") or 0.0)
        threshold = max(0.002, min(0.500, float(cfg.get("sound_event_rms_threshold") or 0.020)))
        if rms < threshold:
            return False
        cooldown = max(0.5, min(300.0, float(cfg.get("sound_event_cooldown_sec") or 10.0)))
        now = time.monotonic()
        with self._lock:
            prev_ts = self._last_sound_event_ts.get(source_id)
            if prev_ts is not None and (now - prev_ts) < cooldown:
                return False
            self._last_sound_event_ts[source_id] = now
        try:
            event_bus.emit(
                "audio.sound.detected",
                {
                    "source_id": str(source_id or "local:default"),
                    "source_label": str(source_label or source_id or "Local Mic"),
                    "acoustic_kind": kind,
                    "rms": round(rms, 4),
                    "threshold": round(threshold, 4),
                    "duration_sec": float(ac.get("duration_sec") or 0.0),
                    "vad_prob": ac.get("vad_prob"),
                },
                source="AUDIO_DSP",
                severity="info",
                offline_safe=True,
            )
            return True
        except Exception as exc:
            logger.debug(f"[AUDIO:PERCEPTION] sound event emit error: {exc}")
            return False

    def _maybe_classify_sound(
        self,
        audio_data: Any,
        cfg: Dict[str, Any],
        *,
        source_id: str,
        source_label: str,
    ) -> Optional[Dict[str, Any]]:
        """Run optional local CPU YAMNet AudioSet classification when yamnet_enabled=True."""
        if not bool(cfg.get("yamnet_enabled", False)):
            return None
        try:
            from hecos.core.audio.perception.yamnet_classifier import classify_pcm, is_yamnet_present
            if not is_yamnet_present():
                return None
            if hasattr(audio_data, "get_raw_data"):
                raw_pcm = audio_data.get_raw_data(convert_rate=16000, convert_width=2)
                res = classify_pcm(raw_pcm, sample_rate=16000, top_k=5, min_score=0.14)
            else:
                res = classify_pcm(audio_data, sample_rate=16000, top_k=5, min_score=0.14)
            if not res.get("ok") or not res.get("detections"):
                return None
            dets = res["detections"]
            top = dets[0]
            top_lbl = str(top["label"])
            top_sc = float(top["score"])
            if top_lbl.lower() == "silence" or top_sc < 0.22:
                return None
            dog_keywords = ("dog", "bark", "yip", "howl", "bow-wow", "whimper", "growling")
            is_dog_bark = any(
                any(kw in str(d.get("label") or "").lower() for kw in dog_keywords) and float(d.get("score") or 0.0) >= 0.18
                for d in dets[:4]
            )
            cat_hint = "dog_bark" if is_dog_bark else ""
            emit_key = (str(source_id or "local:default"), cat_hint or top_lbl.lower())
            now = time.monotonic()
            with self._lock:
                prev_ts = self._last_yamnet_emit_ts.get(emit_key)
                if prev_ts is not None and (now - prev_ts) < 5.0:
                    return res
                self._last_yamnet_emit_ts[emit_key] = now
            from hecos.core.onnx_registry.telemetry import emit_presenter, log_onnx
            payload = {
                "source_id": str(source_id or "local:default"),
                "source_label": str(source_label or source_id or "Local Mic"),
                "label": top_lbl,
                "score": round(top_sc, 3),
                "category_hint": cat_hint,
                "top_sounds": [{"label": d["label"], "score": d["score"]} for d in dets[:3]],
                "inference_ms": res.get("inference_ms", 0.0),
            }
            event_bus.emit(
                "audio.sound.classified",
                payload,
                source="AUDIO_YAMNET",
                severity="info",
                offline_safe=True,
            )
            log_onnx("info", f"[yamnet_audio] Sound classified: '{top_lbl}' ({top_sc:.2f}, hint={cat_hint or '-'}, {res.get('inference_ms')}ms)")
            if cat_hint or top_sc >= 0.45:
                emit_presenter(
                    "audio_sound_classified",
                    f"YAMNet heard: {top_lbl} ({int(round(top_sc * 100))}%){' [DOG BARK]' if is_dog_bark else ''}",
                    persist=False,
                )
            return res
        except Exception as exc:
            logger.debug(f"[AUDIO:YAMNET] classification skipped: {exc}")
            return None

    def evaluate_raw_audio(
        self,
        audio_data: Any,
        *,
        audio_cfg: Optional[Dict[str, Any]] = None,
        source_id: str = "local:default",
        source_label: str = "Local Mic",
    ) -> Dict[str, Any]:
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
        if not _is_incognito_active():
            self._maybe_emit_sound_event(ac, cfg, source_id=source_id, source_label=source_label)
            if ac.get("kind") != "silence":
                self._maybe_classify_sound(audio_data, cfg, source_id=source_id, source_label=source_label)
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

        # Source identity for isolated stitching & cross-device deduplication
        src_id = str(ac.get("source_id") or "local:default")
        src_label = str(ac.get("source_label") or "")

        # Merge split fragments PER SOURCE before judging (never merges PC + Phone!)
        if clean and kind == "speech":
            clean = self.buffer.stitch_fragment(
                clean,
                source_id=src_id,
                merge_window_sec=float(cfg.get("merge_window_sec", 1.8) or 1.8),
            )

        # Apply ONLY explicit, user-configured STT word corrections (zero hidden hardcoded words)
        applied_fixes: list[str] = []
        if clean and cfg.get("stt_corrections_enabled", True):
            try:
                from hecos.core.audio.perception.stt_corrections import apply_stt_corrections
                fixed_text, applied_fixes = apply_stt_corrections(clean, cfg)
                if applied_fixes:
                    if cfg.get("debug_log_enabled", True):
                        logger.info(
                            f"[AUDIO:PERCEPTION] STT correction ({', '.join(applied_fixes)}): {clean!r} -> {fixed_text!r}"
                        )
                    clean = fixed_text
            except Exception as _ce:
                logger.debug(f"[AUDIO:PERCEPTION] STT correction error: {_ce}")
        fix_suffix = f" | stt_fix:{','.join(applied_fixes)}" if applied_fixes else ""

        # Atomic cross-source dedup AFTER explicit corrections so two mics finishing STT
        # at the exact same millisecond (like PC + Phone on '/status') NEVER both dispatch!
        dedup_win = float(cfg.get("cross_source_dedup_sec", 2.5) or 0.0)
        if clean and kind == "speech" and dedup_win > 0:
            dup_src = self.buffer.claim_if_not_duplicate(clean, source_id=src_id, window_sec=dedup_win)
            if dup_src:
                self._record_event(
                    acoustic_kind=kind,
                    transcript=clean,
                    decision="ignore",
                    reason=f"cross_source_duplicate:{dup_src}{fix_suffix}",
                    mode=mode,
                    vad_prob=ac.get("vad_prob"),
                    vad_used=bool(ac.get("vad_used")),
                    rms=float(ac.get("rms") or 0.0),
                    duration_sec=float(ac.get("duration_sec") or 0.0),
                    source_id=src_id,
                    source_label=src_label,
                )
                self._bump_stat("ignore")
                if cfg.get("debug_log_enabled", True):
                    logger.info(
                        f"[AUDIO:PERCEPTION] Dropped cross-source duplicate from '{src_label or src_id}' "
                        f"(already handled by '{dup_src}'): {clean!r}"
                    )
                return {"decision": "ignore", "text": "", "transcript": clean, "reason": f"cross_source_duplicate:{dup_src}{fix_suffix}"}

        # Emit clean, echo-free, deduplicated utterance onto the Event Bus so proactive
        # keyword rules (e.g. `text contains montagne` -> `generate_image`) can react.
        if clean and kind == "speech" and not incognito:
            try:
                from hecos.core.events import bus as _event_bus
                _event_bus.emit(
                    "audio.transcript.heard",
                    {
                        "text": clean,
                        "source_id": src_id,
                        "source_label": src_label or src_id,
                        "acoustic_kind": kind,
                    },
                    source="AUDIO_PERCEPTION",
                    severity="info",
                    offline_safe=True,
                )
            except Exception:
                pass

        # Instant zero-LLM Voice Aliases (runs BEFORE Wake Words / AI Discretion; works even when Ollama is offline)
        if clean and cfg.get("voice_aliases_enabled", True):
            try:
                from hecos.core.audio.perception.voice_aliases import execute_voice_alias, match_voice_alias
                matched_alias = match_voice_alias(clean, cfg)
            except Exception as _ae:
                logger.debug(f"[AUDIO:ALIAS] Match check error: {_ae}")
                matched_alias = None
            if matched_alias is not None:
                res_alias = execute_voice_alias(
                    matched_alias,
                    transcript=clean,
                    source_id=src_id,
                    source_label=src_label,
                    voice_preset=str(cfg.get("voice_alias_preset") or "active"),
                )
                a_type = str(res_alias.get("action_type") or "reply")
                a_reason = f"alias_{a_type}:{res_alias.get('alias_id') or matched_alias.get('id')}{fix_suffix}"
                self.buffer.clear_pending_fragment(src_id)
                self._record_event(
                    acoustic_kind=kind,
                    transcript=clean,
                    decision="voice_alias",
                    reason=a_reason,
                    mode=mode,
                    vad_prob=ac.get("vad_prob"),
                    vad_used=bool(ac.get("vad_used")),
                    rms=float(ac.get("rms") or 0.0),
                    duration_sec=float(ac.get("duration_sec") or 0.0),
                    source_id=src_id,
                    source_label=src_label,
                )
                self._bump_stat("voice_alias")
                if cfg.get("debug_log_enabled", True):
                    logger.info(
                        f"[AUDIO:ALIAS] Triggered '{res_alias.get('matched_trigger')}' ({a_type}) "
                        f"-> {(res_alias.get('command') or res_alias.get('reply'))!r}"
                    )
                if a_type == "command":
                    return {
                        "decision": "chat_reply",
                        "text": str(res_alias.get("command") or ""),
                        "transcript": clean,
                        "reason": a_reason,
                        "severity": "info",
                        "acoustic_kind": kind,
                        "alias_id": str(res_alias.get("alias_id") or ""),
                        "action_type": "command",
                    }
                return {
                    "decision": "voice_alias",
                    "text": "",
                    "reply": str(res_alias.get("reply") or ""),
                    "audio_output": str(res_alias.get("audio_output") or ""),
                    "audio_url": str(res_alias.get("audio_url") or ""),
                    "chime_url": str(res_alias.get("chime_url") or ""),
                    "clip_id": str(res_alias.get("clip_id") or ""),
                    "played_on": list(res_alias.get("played_on") or []),
                    "transcript": clean,
                    "reason": a_reason,
                    "severity": "info",
                    "acoustic_kind": kind,
                    "alias_id": str(res_alias.get("alias_id") or ""),
                    "action_type": "reply",
                }

        # Two-phase Wake Word unlock ("Urania" -> chime + Listening toast -> next phrase runs directly!)
        if mode != "passive_only" and cfg.get("wake_words_enabled", True) is not False and kind == "speech":
            from hecos.core.audio.perception.decision_gate import resolve_effective_wake_words
            wake_kws = resolve_effective_wake_words(cfg)
            if wake_kws:
                now_ts = time.time()
                window_sec = max(3.0, min(60.0, float(cfg.get("wake_word_window_sec", 12) or 12)))
                bare_ww = self._match_bare_wake_word(clean, wake_kws)
                armed_until = self._wake_armed_until.get(src_id, 0.0)

                if bare_ww:
                    with self._lock:
                        self._wake_armed_until[src_id] = now_ts + window_sec
                        self._wake_armed_label[src_id] = clean.strip(" \t\r\n.,!?;:") or bare_ww
                    self.buffer.clear_pending_fragment(src_id)
                    self._play_wake_word_sound(
                        cfg,
                        source_id=src_id,
                        armed=True,
                        duration_ms=int(window_sec * 1000),
                    )
                    reason_arm = f"wake_word_armed:{bare_ww}" + fix_suffix
                    self._record_event(
                        acoustic_kind=kind,
                        transcript=clean,
                        decision="context_only",
                        reason=reason_arm,
                        mode=mode,
                        vad_prob=ac.get("vad_prob"),
                        vad_used=bool(ac.get("vad_used")),
                        rms=float(ac.get("rms") or 0.0),
                        duration_sec=float(ac.get("duration_sec") or 0.0),
                        source_id=str(ac.get("source_id") or "local:default"),
                        source_label=str(ac.get("source_label") or ""),
                    )
                    self._bump_stat("context_only")
                    if cfg.get("debug_log_enabled", True):
                        logger.info(
                            f"[AUDIO:PERCEPTION] Wake word unlocked '{bare_ww}' on {src_id} "
                            f"(listening window={window_sec:.0f}s, NOT sent to LLM)"
                        )
                    return {
                        "decision": "context_only",
                        "text": "",
                        "transcript": clean,
                        "reason": reason_arm,
                        "severity": "info",
                        "acoustic_kind": kind,
                    }

                if armed_until > now_ts:
                    with self._lock:
                        self._wake_armed_until.pop(src_id, None)
                        armed_lbl = self._wake_armed_label.pop(src_id, "")
                    self._emit_wake_disarmed(src_id, reason="consumed")
                    self.buffer.clear_pending_fragment(src_id)
                    # Preserve the spoken wake word in the forwarded text (unless it's a slash command)
                    combined_text = clean
                    if armed_lbl and not clean.lstrip().startswith("/"):
                        if armed_lbl.lower() not in clean.lower():
                            combined_text = f"{armed_lbl} {clean}"
                    reason_sess = "wake_session_armed" + fix_suffix
                    self._record_event(
                        acoustic_kind=kind,
                        transcript=combined_text,
                        decision="chat_reply",
                        reason=reason_sess,
                        mode=mode,
                        vad_prob=ac.get("vad_prob"),
                        vad_used=bool(ac.get("vad_used")),
                        rms=float(ac.get("rms") or 0.0),
                        duration_sec=float(ac.get("duration_sec") or 0.0),
                        source_id=str(ac.get("source_id") or "local:default"),
                        source_label=str(ac.get("source_label") or ""),
                    )
                    self._bump_stat("chat_reply")
                    if cfg.get("debug_log_enabled", True):
                        logger.info(
                            f"[AUDIO:PERCEPTION] Armed follow-up accepted on {src_id}: {combined_text!r}"
                        )
                    return {
                        "decision": "chat_reply",
                        "text": combined_text,
                        "transcript": combined_text,
                        "reason": reason_sess,
                        "severity": "info",
                        "acoustic_kind": kind,
                    }
                elif armed_until:
                    with self._lock:
                        self._wake_armed_until.pop(src_id, None)
                        self._wake_armed_label.pop(src_id, None)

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
        reason = str(verdict.get("reason") or "") + fix_suffix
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
            self.buffer.clear_pending_fragment(src_id)

        # Wake word + spoken slash command normalization (e.g. 'haicos slash status' -> '/status')
        # Keeps HDCS direct commands working cleanly over continuous Wake Word & remote satellites!
        if dec == "chat_reply" and reason.startswith("wake_word:"):
            self._play_wake_word_sound(cfg, source_id=src_id, armed=False, duration_ms=1400)
            hit_ww = reason.split(":", 1)[1].split("|", 1)[0].strip()
            norm_cmd = _extract_slash_after_wake_word(clean, hit_ww)
            if norm_cmd:
                if cfg.get("debug_log_enabled", True):
                    logger.info(f"[AUDIO:PERCEPTION] Wake-word slash command extracted: {clean!r} -> {norm_cmd!r}")
                clean = norm_cmd
                reason = f"{reason} | slash_cmd"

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

    @staticmethod
    def _match_bare_wake_word(text: str, wake_kws: list) -> str:
        """Return matched wake word if the utterance is ONLY a greeting + wake word (no command yet)."""
        import re
        norm = re.sub(r"[^\w\sà-öø-ÿ]+", " ", str(text or "").lower(), flags=re.UNICODE)
        norm = re.sub(r"\s+", " ", norm).strip()
        if not norm:
            return ""
        # Strip optional leading greeting filler words (e.g. "eh urania", "hey hecos", "ciao urania")
        fillers = {"hey", "ehi", "eh", "oh", "ciao", "ok", "okay", "scusa", "senti", "listen", "yo", "salve"}
        toks = norm.split()
        while len(toks) > 1 and toks[0] in fillers:
            toks.pop(0)
        core = " ".join(toks)
        for kw in sorted((str(k or "").strip().lower() for k in wake_kws if k), key=len, reverse=True):
            if core == kw:
                return kw
        return ""

    def _emit_wake_disarmed(self, source_id: str, *, reason: str = "consumed") -> None:
        try:
            from hecos.modules.web_ui.server import get_state_manager
            sm = get_state_manager()
            if sm is not None:
                sm.add_event("wake_word_disarmed", {"source_id": str(source_id or "local:default"), "reason": reason})
        except Exception as exc:
            logger.debug(f"[AUDIO:PERCEPTION] Wake word disarm SSE emit failed: {exc}")

    def _play_wake_word_sound(
        self,
        cfg: Dict[str, Any],
        *,
        source_id: str = "local:default",
        armed: bool = False,
        duration_ms: int = 1400,
    ) -> None:
        """Always emit SSE for the Listening toast; play confirmation sound when enabled."""
        sound_enabled = bool(cfg.get("wake_word_sound_enabled", True))
        snd = str(cfg.get("wake_word_sound") or "ptt_beep").strip() or "ptt_beep"
        play_browser_beep = sound_enabled and (snd == "ptt_beep")
        if sound_enabled and snd.lower().endswith(".wav"):
            try:
                from hecos.core.audio.perception.voice_aliases import _play_chime_async
                _play_chime_async(snd)
            except Exception as exc:
                logger.debug(f"[AUDIO:PERCEPTION] Wake word WAV chime failed: {exc}")
        try:
            from hecos.modules.web_ui.server import get_state_manager
            sm = get_state_manager()
            if sm is not None:
                sm.add_event("wake_word_chime", {
                    "sound": snd if play_browser_beep else "",
                    "source_id": str(source_id or "local:default"),
                    "armed": bool(armed),
                    "duration_ms": int(duration_ms),
                })
        except Exception as exc:
            logger.debug(f"[AUDIO:PERCEPTION] Wake word chime SSE emit failed: {exc}")

    def _get_effective_aliases(self, cfg: Dict[str, Any]) -> list:
        try:
            from hecos.core.audio.perception.voice_aliases import resolve_effective_voice_aliases
            return resolve_effective_voice_aliases(cfg)
        except Exception:
            return []

    def _get_alias_sounds(self) -> list:
        try:
            from hecos.core.audio.perception.voice_aliases import list_available_alias_sounds
            return list_available_alias_sounds()
        except Exception:
            return []

    def _get_voice_preset_choices(self) -> list:
        try:
            from hecos.core.audio.sources.voice_resolver import list_voice_preset_choices
            return list_voice_preset_choices()
        except Exception:
            return [
                {"id": "active", "label": "Follow Active Global Preset (Default)"},
                {"id": "system", "label": "System Default (audio.yaml / Piper)"},
            ]

    def get_status(self, *, include_journal: bool = True, journal_limit: int = 300) -> Dict[str, Any]:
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
        lim = max(1, min(1000, int(journal_limit or 300)))
        if include_journal:
            journal_entries = self.journal.get_recent(limit=lim, retention=ret)
            journal_total = len(journal_entries)
        else:
            journal_entries = None
            journal_total = self.journal.count_recent(retention=ret) if hasattr(self.journal, "count_recent") else 0
        payload = {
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
            "wake_word_sound_enabled": bool(cfg.get("wake_word_sound_enabled", True)),
            "wake_word_sound": str(cfg.get("wake_word_sound") or "ptt_beep").strip() or "ptt_beep",
            "effective_wake_words": resolve_effective_wake_words(cfg),
            "effective_alert_keywords": resolve_effective_alert_keywords(cfg),
            "stt_corrections_enabled": bool(cfg.get("stt_corrections_enabled", True)),
            "stt_corrections": str(cfg.get("stt_corrections") or ""),
            "cross_source_dedup_sec": float(cfg.get("cross_source_dedup_sec", 2.5) or 0.0),
            "voice_aliases_enabled": bool(cfg.get("voice_aliases_enabled", True)),
            "voice_alias_preset": str(cfg.get("voice_alias_preset") or "active"),
            "voice_preset_choices": self._get_voice_preset_choices(),
            "voice_aliases": self._get_effective_aliases(cfg),
            "available_alias_sounds": self._get_alias_sounds(),
            "backend_error": self._backend_error,
            "backend_online": not bool(self._backend_error),
            "vad": get_vad_status(),
            "stats": stats,
            "journal_total": journal_total,
            "vision_context_preview": self.format_context_for_vision(cfg),
        }
        if include_journal:
            payload["recent_events"] = journal_entries
        return payload


_SINGLETON = AudioPerceptionService()


def get_audio_perception() -> AudioPerceptionService:
    return _SINGLETON

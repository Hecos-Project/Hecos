"""
hecos/core/proactive/outbox.py
Lean multi-channel dispatcher and offline retry queue for Hecos Proactive Companion.
Delegates TTS WAV synthesis & speaker playback to ProactiveVoiceDispatcher.
"""
from __future__ import annotations

import threading
import uuid
from collections import deque
from datetime import datetime
from typing import Any, Callable, Deque, Dict, List, Optional

from hecos.core.logging import logger
from hecos.core.proactive.chat_bridge import (
    _resolve_active_session_id,
    append_proactive_message_to_active_session,
    build_proactive_model_info,
)
from hecos.core.proactive.composer import ComposedAnnouncement
from hecos.core.proactive.failover import is_network_offline
from hecos.core.proactive.journal import ProactiveJournal
from hecos.core.proactive.policy import PolicyDecision
from hecos.core.proactive.voice_dispatcher import (
    ProactiveVoiceDispatcher,
    is_global_voice_enabled,
    is_incognito,
)


class ProactiveOutbox:
    """Delivers composed announcements across channels with offline queueing."""

    def __init__(self, journal: ProactiveJournal):
        self._journal = journal
        self._voice = ProactiveVoiceDispatcher()
        self._lock = threading.RLock()
        self._offline_queue: Deque[Dict[str, Any]] = deque(maxlen=100)
        self._tray_listeners: List[Callable[[Dict[str, Any]], None]] = []
        self._ext_notif_listeners: List[Callable[[Dict[str, Any]], None]] = []

    def register_tray_listener(self, cb: Callable[[Dict[str, Any]], None]) -> None:
        with self._lock:
            if cb not in self._tray_listeners:
                self._tray_listeners.append(cb)

    def register_external_notification_listener(self, cb: Callable[[Dict[str, Any]], None]) -> None:
        with self._lock:
            if cb not in self._ext_notif_listeners:
                self._ext_notif_listeners.append(cb)

    def get_ram_audio(self, clip_id: str) -> Optional[bytes]:
        """Return and remove an Incognito RAM-only WAV clip."""
        return self._voice.pop_ram_audio(clip_id)

    def get_offline_queue_size(self) -> int:
        with self._lock:
            return len(self._offline_queue)

    def flush_offline_queue(self) -> int:
        """Deliver queued external notifications once connectivity is restored."""
        with self._lock:
            if not self._offline_queue:
                return 0
            pending = list(self._offline_queue)
            self._offline_queue.clear()
            listeners = list(self._ext_notif_listeners)

        flushed = 0
        for item in pending:
            for cb in listeners:
                try:
                    cb(item)
                except Exception as exc:
                    logger.warning(f"[PROACTIVE:OUTBOX] External flush listener error: {exc}")
            flushed += 1

        if flushed:
            logger.info(f"[PROACTIVE:OUTBOX] Flushed {flushed} queued offline notifications.")
        return flushed

    @staticmethod
    def _emit_webui_sse(event_name: str, payload: Dict[str, Any]) -> bool:
        try:
            from hecos.modules.web_ui.server import get_state_manager
            sm = get_state_manager()
            if sm is not None:
                sm.add_event(event_name, payload)
                return True
        except Exception as exc:
            logger.debug(f"[PROACTIVE:OUTBOX] WebUI SSE push unavailable: {exc}")
        return False

    def dispatch(
        self,
        event: Dict[str, Any],
        decision: PolicyDecision,
        composed: ComposedAnnouncement,
        *,
        voice_output: str = "auto",
        is_interactive_test: bool = False,
        dry_run: bool = False,
        afk_seen: bool = True,
    ) -> Dict[str, Any]:
        """Deliver announcement across all permitted channels and record to journal."""
        channels = list(decision.effective_channels or [])
        delivered_channels: List[str] = []
        audio_url = ""
        auto_play_browser = False
        event_id = str(event.get("id") or f"evt_{uuid.uuid4().hex[:8]}")

        # 1. Voice synthesis & playback routing (use clean spoken_text without raw Markdown cards)
        # Global sidebar/system Voice Output master toggle (`voice_status`) always takes precedence,
        # matching normal chat behavior identically, unless the caller explicitly sets `force_speak=True`.
        tts_text = (composed.spoken_text or composed.text or "").strip()
        target_sid = _resolve_active_session_id() or ""
        force_speak = bool((event.get("payload") or {}).get("force_speak", False))
        if "voice_tts" in channels and not is_global_voice_enabled():
            if force_speak:
                logger.info(
                    f"[PROACTIVE:OUTBOX] Bypassing global Voice Output (voice_status) OFF for "
                    f"'{decision.event_type}' (force_speak=True)."
                )
            else:
                logger.info(
                    f"[PROACTIVE:OUTBOX] Skipping voice_tts for '{decision.event_type}': "
                    "global Voice Output (voice_status) is OFF."
                )
                channels = [ch for ch in channels if ch != "voice_tts"]
        if "voice_tts" in channels and tts_text:
            audio_url, auto_play_browser = self._voice.synthesize_and_route(
                tts_text,
                composed.merged_config,
                voice_output=voice_output,
                is_interactive_test=is_interactive_test,
                dry_run=dry_run,
                session_id=target_sid,
                persona_name=composed.persona_name,
                force_speak=force_speak,
            )
            if audio_url or dry_run:
                delivered_channels.append("voice_tts")

        # 2. Build full model_info (matching normal chat & sidebar tooltips) + persist if `webui_chat` is active
        quiet_muted = bool(getattr(decision, "voice_muted_by_quiet_hours", False))
        quiet_win = str(getattr(decision, "quiet_hours_window", "") or "")
        rich_model_info = build_proactive_model_info(
            event_id=event_id,
            event_type=decision.event_type,
            severity=decision.severity,
            source=str(event.get("source") or "HECOS_CORE"),
            preset_id=composed.preset_id,
            preset_name=composed.preset_name,
            persona_name=composed.persona_name,
            backend_used=composed.backend_used,
            style_used=composed.style_used,
            failover_mode=composed.failover_mode,
            merged_config=composed.merged_config,
            audio_url=audio_url,
            quiet_hours_muted=quiet_muted,
            quiet_hours_window=quiet_win,
        )

        chat_session_id = None
        if "webui_chat" in channels and not dry_run and composed.text:
            chat_session_id = append_proactive_message_to_active_session(
                composed.text,
                event_id=event_id,
                event_type=decision.event_type,
                severity=decision.severity,
                source=str(event.get("source") or "HECOS_CORE"),
                preset_id=composed.preset_id,
                preset_name=composed.preset_name,
                persona_name=composed.persona_name,
                backend_used=composed.backend_used,
                style_used=composed.style_used,
                failover_mode=composed.failover_mode,
                merged_config=composed.merged_config,
                model_info_override=rich_model_info,
                audio_url=audio_url,
                quiet_hours_muted=quiet_muted,
                quiet_hours_window=quiet_win,
            )
            if chat_session_id and "webui_chat" not in delivered_channels:
                delivered_channels.append("webui_chat")

        sse_payload = {
            "event_id": event_id,
            "event_type": decision.event_type,
            "source": event.get("source", "HECOS_CORE"),
            "severity": decision.severity,
            "autonomy_profile": decision.autonomy_profile,
            "text": composed.text,
            "language": composed.language,
            "preset_id": composed.preset_id,
            "preset_name": composed.preset_name,
            "persona_name": composed.persona_name,
            "avatar_url": composed.avatar_url,
            "avatar_type": composed.avatar_type,
            "backend_used": composed.backend_used,
            "failover_mode": composed.failover_mode,
            "style_used": composed.style_used,
            "channels": channels,
            "audio_url": audio_url,
            "auto_play_browser": auto_play_browser,
            "force_speak": bool(force_speak),
            "quiet_hours_muted": quiet_muted,
            "quiet_hours_window": quiet_win,
            "model_info": rich_model_info,
            "is_interactive_test": bool(is_interactive_test),
            "show_toast": "webui_toast" in channels,
            "show_in_chat": "webui_chat" in channels,
            "afk_seen": bool(afk_seen),
            "session_id": chat_session_id or "",
            "dry_run": bool(dry_run),
            "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        }

        # 3. WebUI SSE (toast / chat / audio trigger)
        # Note: Every open WebUI browser (including Phone Satellites) already receives
        # `companion_event` and plays `audio_url` via `companion_chat_hook.js`, so we must
        # NOT also emit `satellite_audio_play` here (that would double-play the same audio!).
        sse_pushed = False
        if any(ch in channels for ch in ("webui_toast", "webui_chat", "voice_tts")):
            sse_pushed = self._emit_webui_sse("companion_event", sse_payload)
            if sse_pushed:
                for ch in ("webui_toast", "webui_chat"):
                    if ch in channels and ch not in delivered_channels:
                        delivered_channels.append(ch)
        logger.info(
            f"[PROACTIVE:OUTBOX] Dispatched '{decision.event_type}' (id={event_id}) | "
            f"channels={channels} delivered={delivered_channels} "
            f"show_in_chat={sse_payload['show_in_chat']} show_toast={sse_payload['show_toast']} "
            f"sse_pushed={sse_pushed} chat_session='{chat_session_id[:8] if chat_session_id else 'none'}'"
        )

        # 3. Optional Presenter feed mirror
        if "presenter_feed" in channels and not dry_run:
            try:
                from hecos.modules.web_ui.extensions.presenter.feed import add_feed_entry
                add_feed_entry(decision.event_type, composed.text, session_id="global", persist=not is_incognito())
                delivered_channels.append("presenter_feed")
            except Exception as exc:
                logger.debug(f"[PROACTIVE:OUTBOX] Presenter mirror skipped: {exc}")

        # 3b. Dedicated Sound Cue channel (`sound_cue`: Event -> Category -> Severity -> Default)
        if "sound_cue" in channels and not dry_run:
            try:
                from hecos.core.proactive.config.store import load_companion_config
                from hecos.core.proactive.sound_cues import play_sound_file_async, resolve_sound_for_event
                cmp_cfg = load_companion_config()
                sound_cfg = getattr(cmp_cfg, "sound_cues", None)
                rule_obj = (getattr(cmp_cfg, "rules", None) or {}).get(decision.event_type)
                ev_sound = str(getattr(rule_obj, "sound_file", "") or "") if rule_obj is not None else ""
                ev_cat = str(event.get("category") or sse_payload.get("category") or (decision.event_type.split(".", 1)[0] if "." in decision.event_type else ""))
                ev_sev = str(getattr(decision, "severity", "") or "info")
                # Respect Quiet Hours for non-critical alerts when configured
                qh_block = bool(
                    sound_cfg
                    and getattr(sound_cfg, "respect_quiet_hours", True)
                    and getattr(decision, "voice_muted_by_quiet_hours", False)
                    and ev_sev != "critical"
                )
                if not qh_block and not is_incognito():
                    chosen_sound = resolve_sound_for_event(
                        event_sound_file=ev_sound,
                        category=ev_cat,
                        severity=ev_sev,
                        sound_cfg=sound_cfg,
                    )
                    if chosen_sound and play_sound_file_async(
                        chosen_sound,
                        volume=float(getattr(sound_cfg, "volume", 0.85)),
                        max_duration_sec=float(getattr(sound_cfg, "max_duration_sec", 5.0)),
                    ):
                        delivered_channels.append("sound_cue")
            except Exception as exc:
                logger.debug(f"[PROACTIVE:OUTBOX] sound_cue playback error: {exc}")

        # 4. OS Tray hooks (ready for Phase 2 Hecos-Tray)
        if "os_tray" in channels and not dry_run:
            with self._lock:
                tray_cbs = list(self._tray_listeners)
            for cb in tray_cbs:
                try:
                    cb(sse_payload)
                except Exception as exc:
                    logger.debug(f"[PROACTIVE:OUTBOX] Tray listener error: {exc}")
            if tray_cbs:
                delivered_channels.append("os_tray")

        # 5. External notifications channel (offline queueing)
        if "notifications_ext" in channels and not dry_run:
            if is_network_offline():
                with self._lock:
                    self._offline_queue.append(sse_payload)
                logger.info(f"[PROACTIVE:OUTBOX] Queued external alert for '{decision.event_type}' while offline.")
            else:
                with self._lock:
                    ext_cbs = list(self._ext_notif_listeners)
                for cb in ext_cbs:
                    try:
                        cb(sse_payload)
                    except Exception as exc:
                        logger.debug(f"[PROACTIVE:OUTBOX] External listener error: {exc}")
                if ext_cbs:
                    delivered_channels.append("notifications_ext")

        # 6. Record in Journal (Incognito-safe)
        journal_entry = self._journal.record(
            event_id=event_id,
            event_type=decision.event_type,
            source=str(event.get("source") or "HECOS_CORE"),
            severity=decision.severity,
            payload=dict(event.get("payload") or {}),
            delivered_text=composed.text,
            channels=delivered_channels or channels,
            preset_used=composed.preset_name or composed.preset_id,
            failover_mode=composed.failover_mode,
            status="dry_run" if dry_run else "delivered",
            reason=decision.reason,
            afk_seen=bool(afk_seen),
        )

        return {
            "ok": True,
            "delivered": True,
            "event": sse_payload,
            "journal_entry": journal_entry,
        }
